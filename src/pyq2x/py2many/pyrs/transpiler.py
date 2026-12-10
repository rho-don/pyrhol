import ast
import textwrap
from pathlib import Path
from typing import List, Optional, Tuple, Union

from py2many.analysis import (
    FunctionTransformer,
    get_id,
    is_global,
    is_mutable,
    is_void_function,
)
from py2many.clike import class_for_typename
from py2many.declaration_extractor import DeclarationExtractor
from py2many.exceptions import AstClassUsedBeforeDeclaration, AstNotImplementedError
from py2many.inference import is_reference
from py2many.rewriters import camel_case
from py2many.tracer import defined_before, is_class_or_module, is_list

from .clike import CLikeTranspiler
from .inference import (
    RUST_ANY_TYPE,
    get_inferred_rust_type,
    is_rust_reference,
    map_type,
)
from .plugins import (
    ATTR_DISPATCH_TABLE,
    CLASS_DISPATCH_TABLE,
    DISPATCH_MAP,
    FUNC_DISPATCH_TABLE,
    FUNC_USINGS_MAP,
    MODULE_DISPATCH_TABLE,
    SMALL_DISPATCH_MAP,
    SMALL_USINGS_MAP,
)
from .rust_ast import (
    RustAssignment,
    RustAugAssignment,
    RustAwait,
    RustCall,
    RustExprStatement,
    RustForLoop,
    RustFunction,
    RustIf,
    RustLet,
    RustLoop,
    RustMacroCall,
    RustNode,
    RustRenderer,
    RustReturn,
    RustSourceFile,
    RustWhileLoop,
    RustYield,
)
from pyq_common import Access

# Python str methods -> Rust. A value is the Rust method to append to the
# receiver (`s.to_lowercase()`); None marks a method whose translation needs
# extra logic, handled explicitly in _visit_str_method.
_STR_METHODS = {
    "lower": "to_lowercase()",
    "upper": "to_uppercase()",
    "strip": "trim()",
    "lstrip": "trim_start()",
    "rstrip": "trim_end()",
    "split": None,
    "replace": None,
    "find": None,
    "startswith": None,
    "endswith": None,
    "capitalize": None,
}

# Python str.is*() predicates -> the per-char Rust check.
_CHAR_PREDICATE = {
    "isdigit": "is_ascii_digit()",
    "isalpha": "is_alphabetic()",
    "isalnum": "is_alphanumeric()",
    "isspace": "is_whitespace()",
    "isupper": "is_uppercase()",
    "islower": "is_lowercase()",
}


class RustLoopIndexRewriter(ast.NodeTransformer):
    def visit_For(self, node):
        if hasattr(node.iter, "id"):
            definition = node.scopes.find(node.iter.id)
            if is_reference(definition):
                node.target.needs_dereference = True
        return node


class RustNoneCompareRewriter(ast.NodeTransformer):
    def visit_Compare(self, node):
        right = self.visit(node.comparators[0])
        if isinstance(right, ast.Constant) and right.value is None:
            node.left = ast.Call(
                func=ast.Name(id="Some", ctx=ast.Load()),
                args=[node.left],
                lineno=node.left.lineno,
                keywords=[],
            )
        return node


class RustStringJoinRewriter(ast.NodeTransformer):
    def visit_Call(self, node):
        self.generic_visit(node)
        if isinstance(node.func, ast.Attribute) and node.func.attr == "join":
            if hasattr(node.func.value, "value") and isinstance(
                node.func.value.value, str
            ):
                new_call = ast.Call(
                    ast.Attribute(value=node.args[0], attr=node.func.attr, ctx="Load"),
                    args=[node.func.value],
                    keywords=[],
                )
                new_call.lineno = node.lineno
                new_call.col_offset = node.col_offset
                new_call.scopes = node.scopes
                new_call.func.scopes = node.scopes
                ast.fix_missing_locations(new_call)
                return new_call
        return node


def _mutates_self(node) -> bool:
    """True when the method body assigns to a ``self`` field (``self.x = ...``)."""
    for n in ast.walk(node):
        if isinstance(n, (ast.Assign, ast.AugAssign)):
            target = n.targets[0] if isinstance(n, ast.Assign) else n.target
            if (
                isinstance(target, ast.Attribute)
                and isinstance(target.value, ast.Name)
                and target.value.id == "self"
            ):
                return True
    return False


def _returns_self(node) -> bool:
    """True when the method body returns ``self``."""
    for n in ast.walk(node):
        if (
            isinstance(n, ast.Return)
            and isinstance(n.value, ast.Name)
            and n.value.id == "self"
        ):
            return True
    return False


class RustTranspiler(CLikeTranspiler):
    NAME = "rust"

    def __getattribute__(self, name):
        attr = super().__getattribute__(name)
        if not callable(attr):
            return attr
        if not (name.startswith("visit_") or name.startswith("_visit_")):
            return attr

        def rust_node_visitor(*args, **kwargs):
            result = attr(*args, **kwargs)
            if isinstance(result, str):
                return RustNode(result)
            return result

        return rust_node_visitor

    def __init__(self, extension: bool = False, no_prologue: bool = False):
        super().__init__()
        CLikeTranspiler._default_type = "_"
        self._extension = extension
        self._rust_ignored_module_set = {"argparse_dataclass"}
        self._no_prologue = no_prologue
        self._dispatch_map = DISPATCH_MAP
        self._small_dispatch_map = SMALL_DISPATCH_MAP
        self._small_usings_map = SMALL_USINGS_MAP
        self._func_dispatch_table = FUNC_DISPATCH_TABLE
        self._func_usings_map = FUNC_USINGS_MAP
        self._attr_dispatch_table = ATTR_DISPATCH_TABLE
        self._allows = set()
        self._rust_mods = set()
        self._int_enum_names = set()
        self._str_enum_names = set()
        self._raises_cache = {}
        self._rust_result_context = 0
        self._rust_try_counter = 0
        self._rust_pending_finally = None

    def visit(self, node) -> RustNode:
        result = super().visit(node)
        if isinstance(result, str):
            return RustNode(result)
        return result

    def visit_Module(self, node) -> RustNode:
        rust_ast = self.visit_Module_ast(node)
        return RustNode(RustRenderer().render(rust_ast))

    def visit_Module_ast(self, node) -> RustSourceFile:
        docstring = getattr(node, "docstring_comment", None)
        items = [self.comment(docstring.value)] if docstring is not None else []
        filename = getattr(node, "__file__", None)
        self._reset()
        if filename is not None:
            self._module = Path(filename).stem

        body_items = {}
        for b in node.body:
            if not isinstance(b, ast.FunctionDef):
                body_items[b] = self.visit(b)
        # Second pass to handle functiondefs whose body may refer to other
        # members of node.body.
        for b in node.body:
            if isinstance(b, ast.FunctionDef):
                body_items[b] = self.visit(b)

        items += [body_items[b] for b in node.body]
        return RustSourceFile.from_items(items)

    def usings(self):
        if self._extension:
            self._usings.add("pyo3::prelude::*")
            self._usings.add("pyo3::wrap_pyfunction")
        usings = sorted(list(set(self._usings)))
        deps = sorted(
            {
                mod.split("::")[0]
                for mod in usings
                if not mod.startswith(("std:", "crate::"))
            }
        )
        crates = [dep.replace("-", "_") for dep in deps]
        externs = [f"extern crate {dep};" for dep in crates]
        externs += [f"mod {dep};" for dep in self._rust_mods]
        deps_str = "\n//! ".join([f'{dep} = "*"' for dep in deps])
        externs = "\n".join(externs)
        uses = [
            mod.replace("-", "_")
            for mod in usings
            if mod not in ("strum", "lazy_static", "float-ord") and mod not in deps
        ]
        uses = "\n".join(f"use {mod};" for mod in uses)
        # This should not contain lints which mask possibly erroneous semantics, e.g. float_cmp
        # Those, and lints triggered by explicitly bad test logic, belong in
        # .github/workflows/clippy.yml
        lint_ignores = (
            textwrap.dedent(
                """
        #![allow(clippy::assertions_on_constants)]
        #![allow(clippy::bool_comparison)]
        #![allow(clippy::collapsible_else_if)]
        #![allow(clippy::comparison_to_empty)]
        #![allow(clippy::double_parens)] // https://github.com/adsharma/py2many/issues/17
        #![allow(clippy::eq_op)]
        #![allow(clippy::let_with_type_underscore)]
        #![allow(clippy::map_identity)]
        #![allow(clippy::needless_return)]
        #![allow(clippy::nonminimal_bool)]
        #![allow(clippy::partialeq_to_none)]
        #![allow(clippy::print_literal)]
        #![allow(clippy::ptr_arg)]
        #![allow(clippy::redundant_static_lifetimes)] // https://github.com/adsharma/py2many/issues/266
        #![allow(clippy::unnecessary_cast)]
        #![allow(clippy::upper_case_acronyms)]
        #![allow(clippy::useless_vec)]
        #![allow(non_camel_case_types)]
        #![allow(non_snake_case)]
        #![allow(non_upper_case_globals)]
        #![allow(unused_imports)]
        #![allow(unused_mut)]
        #![allow(unused_parens)]
        """
            )
            if not self._no_prologue
            else ""
        )
        lint_ignores += "\n".join(f"#![allow({allow})]" for allow in self._allows)
        cargo_toml = f"""\
        //! ```cargo
        //! [package]
        //! edition = "2021"
        //! [dependencies]
        //! {deps_str}
        //! ```
        """
        return f"{cargo_toml}\n{lint_ignores}\n\n{externs}\n{uses}\n"

    def features(self):
        if self._features:
            features = ", ".join(sorted(list(set(self._features))))
            return f"#![feature({features})]"

    def extension_module(self, tree) -> str:
        if self._extension:
            funcs = []
            tx = FunctionTransformer()
            tx.visit(tree)
            for f in tree.defined_functions:
                fname = f.name
                if fname.startswith("_"):
                    continue
                funcs.append(f"m.add_function(wrap_pyfunction!({fname}, m)?)?;")
            funcs_str = "\n".join(funcs)
            module_name = Path(tree.__file__).stem
            return textwrap.dedent(
                f"""\
            #[pymodule]
            fn {module_name}(_py: Python, m: &PyModule) -> PyResult<()> {{
                {funcs_str}

                Ok(())
            }}
            """
            )
        return ""

    def visit_Expr(self, node) -> RustNode:
        if hasattr(node, "unused"):
            self._allows.add("clippy::no_effect")
        expression = self.visit(node.value)
        if isinstance(node.value, ast.Constant) and node.value.value is Ellipsis:
            return expression
        if not expression:
            return RustNode("")
        return RustExprStatement(expression)

    @staticmethod
    def _enclosing_fndef(node):
        for scope in getattr(node, "scopes", []):
            if isinstance(scope, ast.FunctionDef):
                return scope
        return None

    def _resolve_call_fndef(self, node):
        func = node.func
        if isinstance(func, ast.Name):
            name = func.id
        elif isinstance(func, ast.Attribute):
            name = func.attr
        else:
            return None
        scopes = getattr(node, "scopes", None)
        if scopes is None:
            return None
        fndef = scopes.find(name)
        return fndef if isinstance(fndef, ast.FunctionDef) else None

    def _returns_result_annotation(self, fndef) -> bool:
        ret = getattr(fndef, "returns", None)
        return isinstance(ret, ast.Subscript) and get_id(ret.value) == "Result"

    def _returns_none(self, fndef) -> bool:
        ret = getattr(fndef, "returns", None)
        if ret is None:
            return is_void_function(fndef)
        if isinstance(ret, ast.Constant):
            return ret.value is None
        if isinstance(ret, ast.Name):
            return ret.id == "None"
        return False

    def _result_inner_type_node(self, fndef):
        ret = getattr(fndef, "returns", None)
        if isinstance(ret, ast.Subscript) and get_id(ret.value) == "Result":
            inner = CLikeTranspiler._slice_value(ret)
            if isinstance(inner, ast.Tuple) and inner.elts:
                inner = inner.elts[0]
            return inner
        return ret

    def _set_result_inner_annotation(self, node, inner) -> None:
        if inner is None:
            return
        old_ann = getattr(node, "annotation", None)
        node.annotation = inner
        if old_ann is None or old_ann is inner:
            return
        try:
            old_ann.__dict__.clear()
            old_ann.__dict__.update(inner.__dict__)
            old_ann.__class__ = inner.__class__
        except Exception:
            pass

    def _callee_raises(self, node) -> bool:
        if not isinstance(node, ast.Call):
            return False
        fndef = self._resolve_call_fndef(node)
        return fndef is not None and self._function_raises(fndef)

    def _is_result_constructor(self, node) -> bool:
        if not isinstance(node, ast.Call):
            return False
        name = get_id(node.func) or ""
        return name.split(".")[-1] in {"Ok", "Error", "Err"}

    def _node_raises(self, node, caught=False) -> bool:
        if isinstance(
            node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)
        ):
            return False
        if isinstance(node, ast.Raise):
            return not caught
        if isinstance(node, ast.Try):
            body_caught = caught or bool(node.handlers)
            if self._stmts_raise(node.body, body_caught):
                return True
            for handler in node.handlers:
                if self._stmts_raise(handler.body, caught):
                    return True
            if self._stmts_raise(node.orelse, caught):
                return True
            if self._stmts_raise(node.finalbody, caught):
                return True
            return False
        if isinstance(node, ast.Call) and not caught and self._callee_raises(node):
            return True
        return any(
            self._node_raises(child, caught) for child in ast.iter_child_nodes(node)
        )

    def _stmts_raise(self, stmts, caught=False) -> bool:
        return any(self._node_raises(stmt, caught) for stmt in stmts)

    def _function_raises(self, fndef) -> bool:
        if not isinstance(fndef, ast.FunctionDef):
            return False
        key = id(fndef)
        cached = self._raises_cache.get(key)
        if cached is not None:
            return cached
        # Guard against recursive call graphs.
        self._raises_cache[key] = False
        result = self._stmts_raise(fndef.body)
        self._raises_cache[key] = result
        return result

    def _exception_message(self, node) -> str:
        exc = node.exc
        if exc is None:
            return '"exception"'
        if isinstance(exc, ast.Call):
            name = get_id(exc.func) or ""
            if name.split(".")[-1] in {"Exception", "RuntimeException"}:
                if exc.args:
                    return self.visit(exc.args[0])
                return '"exception"'
        return self.visit(exc)

    def _try_body_returns(self, node) -> bool:
        return any(self._node_returns(stmt) for stmt in node.body)

    def _node_returns(self, node) -> bool:
        if isinstance(
            node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)
        ):
            return False
        if isinstance(node, ast.Return):
            return True
        return any(self._node_returns(child) for child in ast.iter_child_nodes(node))

    def _rust_return_typename(self, fndef) -> Optional[str]:
        if fndef is None:
            return None
        if self._returns_none(fndef):
            return "()"
        if fndef.returns is None:
            return "RT"
        typename = self._typename_from_annotation(fndef, attr="returns")
        if getattr(
            fndef.returns, "rust_needs_reference", False
        ) and not typename.startswith("&"):
            typename = f"&{typename}"
        if getattr(fndef, "rust_pyresult_type", False):
            typename = map_type(typename, extension=True, return_type=True)
        return None if typename == "_" else typename

    def _outer_result_kind(self, fndef) -> Optional[str]:
        if self._returns_result_annotation(fndef):
            return "explicit"
        if self._function_raises(fndef):
            return "inferred"
        return None

    def _visited_body(self, stmts) -> str:
        body = "\n".join([self.visit(n) for n in stmts])
        return self._indent_lines(body) if body else ""

    @staticmethod
    def _indent_lines(text: str, spaces: int = 4) -> str:
        pad = " " * spaces
        return "\n".join(pad + line if line else line for line in text.splitlines())

    def _handler_body(self, handler) -> Tuple[str, str]:
        name = getattr(handler, "name", None) or "_"
        body = self._visited_body(handler.body)
        return name, body

    def visit_FunctionDef(self, node, async_prefix="") -> RustNode:
        inferred_raises = self._function_raises(node)
        body = "\n".join([self.visit(n) for n in node.body])
        typenames, args = self.visit(node.args)

        args_list = []
        if args and args[0] == "self":
            del typenames[0]
            del args[0]
            # Methods that mutate ``self`` fields or return ``self`` take a
            # mutable receiver so the mutation is reflected in the returned
            # reference, matching Python's object semantics.
            if _mutates_self(node) or _returns_self(node):
                args_list.append("&mut self")
            else:
                args_list.append("&self")

        is_python_main = getattr(node, "python_main", False)
        if is_python_main:
            self._usings.add("anyhow::Result")

        typedecls = []
        index = 0
        for i in range(len(args)):
            typename = typenames[i]
            arg = args[i]

            if typename == "T":
                typename = f"T{index}"
                typedecls.append(typename)
                index += 1
            args_list.append(f"{arg}: {typename}")

        return_type = "" if not is_python_main else "-> Result<()>"
        if node.returns:
            typename = self._typename_from_annotation(node, attr="returns")
            if _returns_self(node):
                # ``return self`` yields the mutable receiver itself.
                typename = f"&mut {typename}"
            if getattr(node.returns, "rust_needs_reference", False) and not (
                typename.startswith("&")
            ):
                typename = f"&{typename}"
            if getattr(node, "rust_pyresult_type", False):
                if node.no_return:
                    typename = None
                else:
                    typename = CLikeTranspiler._generic_typename_from_type_node(
                        node.returns
                    )
                typename = map_type(typename, extension=True, return_type=True)
            if (
                inferred_raises
                and self._returns_none(node)
                and not is_python_main
                and not getattr(node, "rust_pyresult_type", False)
                and not self._returns_result_annotation(node)
            ):
                return_type = "-> Result<(), String>"
            elif typename != "_":
                return_type = f"-> {typename}"
                if (
                    inferred_raises
                    and not is_python_main
                    and not getattr(node, "rust_pyresult_type", False)
                    and not self._returns_result_annotation(node)
                ):
                    return_type = f"-> Result<{typename}, String>"
        else:
            if not is_void_function(node):
                return_type = "-> RT"
                typedecls.append("RT")
            if (
                inferred_raises
                and not is_python_main
                and not getattr(node, "rust_pyresult_type", False)
            ):
                inner = "()" if is_void_function(node) else "RT"
                return_type = f"-> Result<{inner}, String>"

        template = ""
        if len(typedecls) > 0:
            template = "<{}>".format(", ".join(typedecls))

        args_list = ", ".join(args_list)
        access = getattr(node, "pyq_access", Access.PUBLIC)
        if access == Access.PRIVATE:
            fn_vis = ""
        elif access == Access.INTERNAL:
            fn_vis = "pub(crate) "
        else:
            fn_vis = "pub "
        signature = (
            f"{fn_vis}{async_prefix}fn {node.name}{template}({args_list}) {return_type}"
        )
        return_success = "Ok(())" if is_python_main else ""
        if inferred_raises and self._returns_none(node) and not is_python_main:
            return_success = "Ok(())"
        extension = "#[pyfunction]\n" if self.extension else ""
        return RustFunction(
            signature, [body], return_success=return_success, prefix=extension
        )

    def visit_arg(self, node):
        id = get_id(node)
        if id == "self":
            return (None, "self")
        typename = "T"
        if node.annotation:
            if not self._extension:
                typename = self._typename_from_annotation(node)
                typename = map_type(typename)
            else:
                typename = self._generic_typename_from_annotation(node)
                typename = map_type(typename, extension=True)
            mut = "mut " if is_mutable(node.scopes, id) else ""
            # TODO: Should we make this if not primitive instead of checking
            # for container types? That way we cover user defined structs too.
            if hasattr(node, "container_type") and not typename.startswith("&"):
                # Python passes by reference by default. Rust needs explicit borrowing
                typename = f"&{mut}{typename}"
        return (typename, id)

    def _finish_return(self, value=None) -> RustNode:
        result = RustReturn() if value is None else RustReturn(value)
        pending = getattr(self, "_rust_pending_finally", None)
        if pending:
            return f"{pending}\n{result}"
        return result

    def _return_value_typename(self, value, return_type):
        value_type = get_inferred_rust_type(value)
        if isinstance(value, ast.BinOp):
            # ``visit_BinOp`` widens operands using the generic annotation
            # (e.g. ``i32 + i32`` becomes an ``i64`` expression). When the
            # declared return type matches the Rust inference type, the
            # widened expression still needs an explicit narrowing cast.
            arithmetic_type = self._typename_from_annotation(value)
            if (
                arithmetic_type
                and arithmetic_type != self._default_type
                and arithmetic_type != value_type
                and return_type == value_type
            ):
                return arithmetic_type
        return value_type

    def visit_Return(self, node) -> RustNode:
        fndef = None
        for scope in node.scopes:
            if isinstance(scope, ast.FunctionDef):
                fndef = scope
                break
        if node.value:
            if isinstance(node.value, ast.Name) and node.value.id == "self":
                # ``self`` already has the right reference type (``&mut T``).
                return self._finish_return("self")
            if (
                fndef is not None
                and self._is_variadic_tuple_annotation(fndef.returns)
                and isinstance(node.value, ast.Tuple)
            ):
                node.value.is_frozen_tuple = True
            setattr(node.value, "_in_return", True)
            ret = self.visit(node.value)
            wrap_result = (
                fndef is not None
                and (self._function_raises(fndef) or self._rust_result_context > 0)
                and not self._returns_result_annotation(fndef)
                and not getattr(fndef, "rust_pyresult_type", False)
                and not self._callee_raises(node.value)
                and not self._is_result_constructor(node.value)
            )
            if wrap_result:
                return_type = self._typename_from_annotation(fndef, attr="returns")
                value_type = self._return_value_typename(node.value, return_type)
                if return_type != value_type and value_type is not None:
                    ret = f"{ret} as {return_type}"
                return self._finish_return(f"Ok({ret})")
            if fndef:
                if getattr(fndef, "rust_pyresult_type", False):
                    # TODO: Design a more robust solution for this
                    # For now, PyResult and references don't mix
                    if ret.startswith("&"):
                        ret = ret[1:]
                    ret = f"Ok({ret})"
                return_type = self._typename_from_annotation(fndef, attr="returns")
                value_type = self._return_value_typename(node.value, return_type)
                if is_rust_reference(node.value) and not getattr(
                    fndef.returns, "rust_needs_reference", True
                ):
                    # TODO: Handle other container types
                    ret = f"{ret}.to_vec()"
                if return_type != value_type and value_type is not None:
                    return self._finish_return(f"{ret} as {return_type}")
            return self._finish_return(ret)
        if fndef:
            if getattr(fndef, "rust_pyresult_type", False):
                return self._finish_return("Ok(())")
            if (
                self._function_raises(fndef) or self._rust_result_context > 0
            ) and not self._returns_result_annotation(fndef):
                return self._finish_return("Ok(())")
        return self._finish_return()

    def visit_Lambda(self, node) -> RustNode:
        _, args = self.visit(node.args)
        args_string = ", ".join(args)
        body = self.visit(node.body)
        return f"|{args_string}| {body}"

    def visit_Attribute(self, node) -> RustNode:
        attr = node.attr
        if attr in self._keywords:
            attr = attr + "_"

        value_id = self.visit(node.value)

        if value_id == "sys":
            if attr == "argv":
                self._usings.add("std::env")
                return "env::args().map(|s| &*Box::leak(s.into_boxed_str())).collect()"

        if is_list(node.value):
            if node.attr == "append":
                attr = "push"
        if not value_id:
            value_id = ""

        if is_class_or_module(value_id, node.scopes):
            return f"{value_id}::{attr}"

        def _is_enum_typed(expr, enum_names):
            if isinstance(expr, ast.Attribute):
                base_id = get_id(expr.value)
                if base_id in enum_names:
                    return True
            ann = getattr(expr, "annotation", None)
            if ann is not None and get_id(ann) in enum_names:
                return True
            inferred = getattr(expr, "inferred_type", None)
            if inferred is not None and get_id(inferred) in enum_names:
                return True
            # definition lookup
            if hasattr(expr, "scopes"):
                defn = expr.scopes.find(get_id(expr))
                if defn is not None:
                    ann = getattr(defn, "annotation", None)
                    if ann is not None and get_id(ann) in enum_names:
                        return True
                    inferred = getattr(defn, "inferred_type", None)
                    if inferred is not None and get_id(inferred) in enum_names:
                        return True
            return False

        if attr == "value":
            int_enums = getattr(self, "_int_enum_names", set())
            str_enums = getattr(self, "_str_enum_names", set())
            if _is_enum_typed(node.value, int_enums):
                return f"(({value_id} as i32))"
            if _is_enum_typed(node.value, str_enums):
                return f"{value_id}.to_string()"
        if attr == "name":
            int_enums = getattr(self, "_int_enum_names", set())
            str_enums = getattr(self, "_str_enum_names", set())
            if isinstance(node.value, ast.Attribute):
                base_id = get_id(node.value.value)
                member = node.value.attr
                if base_id in int_enums or base_id in str_enums:
                    return f'"{member}"'
            if _is_enum_typed(node.value, int_enums | str_enums):
                return f"{value_id}.name()"

        ret = f"{value_id}.{attr}"
        if ret in self._attr_dispatch_table:
            ret = self._attr_dispatch_table[ret]
            return ret(self, node, value_id, attr)
        return ret

    def _func_for_lookup(self, fname) -> Union[str, object]:
        fname_for_lookup = fname.replace("::", ".")
        return super()._func_for_lookup(fname_for_lookup)

    def _func_name_split(self, fname: str) -> Tuple[str, str]:
        # string based fallback
        splits = fname.rsplit("::", maxsplit=1)
        if len(splits) == 2:
            return tuple(splits)
        else:
            return ("", splits[0])

    def _visit_struct_literal(self, node, fname: str, fndef: ast.ClassDef) -> RustNode:
        vargs = []  # visited args
        if not hasattr(fndef, "declarations"):
            raise AstClassUsedBeforeDeclaration(fndef, node)
        if node.args:
            for arg, decl in zip(node.args, fndef.declarations.keys()):
                arg = self.visit(arg)
                if decl in self._keywords:
                    decl += "_"
                vargs += [f"{decl}: {arg}"]
        if node.keywords:
            for kw in node.keywords:
                value = self.visit(kw.value)
                if kw.arg in self._keywords:
                    kw.arg += "_"
                vargs += [f"{kw.arg}: {value}"]
        args = ", ".join(vargs)
        return f"{fname}{{{args}}}"

    def _visit_str_method(self, node) -> Optional[str]:
        """Map Python str methods onto Rust &str/String equivalents."""
        attr = node.func.attr
        obj = self.visit(node.func.value)
        args = [self.visit(a) for a in node.args]

        # Simple one-to-one method replacements (no args).
        easy = _STR_METHODS.get(attr)
        if easy is not None:
            return f"{obj}.{easy}"

        if attr == "split":
            inner = f"split({args[0]})" if args else "split_whitespace()"
            return f"{obj}.{inner}.collect::<Vec<&str>>()"
        if attr == "replace" and len(args) == 2:
            return f"{obj}.replace({args[0]}, {args[1]})"
        if attr == "find" and len(args) == 1:
            return f"{obj}.find({args[0]}).map(|i| i as i32).unwrap_or(-1)"
        if attr == "startswith" and args:
            return f"{obj}.starts_with({args[0]})"
        if attr == "endswith" and args:
            return f"{obj}.ends_with({args[0]})"
        if attr == "capitalize":
            return (
                f"{{ let mut __c = {obj}.chars(); match __c.next() {{ "
                "Some(__f) => __f.to_uppercase().collect::<String>() "
                "+ &__c.as_str().to_lowercase(), None => String::new() } }"
            )

        char_pred = _CHAR_PREDICATE.get(attr)
        if char_pred:
            # is_empty on a string literal is a clippy const_is_empty lint, but
            # the guard is needed for runtime correctness ("" -> False).
            self._allows.add("clippy::const_is_empty")
            return f"(!{obj}.is_empty() && {obj}.chars().all(|c| c.{char_pred}))"
        return None

    def visit_Call(self, node) -> RustNode:
        # Python str methods -> Rust (lists/dicts don't share these names; still
        # skip when the receiver is a known list to be safe).
        if (
            isinstance(node.func, ast.Attribute)
            and (node.func.attr in _STR_METHODS or node.func.attr in _CHAR_PREDICATE)
            and not is_list(node.func.value)
        ):
            ret = self._visit_str_method(node)
            if ret is not None:
                return ret

        fname = self.visit(node.func)
        fndef = node.scopes.find(fname)
        callee_fndef = fndef if isinstance(fndef, ast.FunctionDef) else None
        callee_raises = callee_fndef is not None and self._function_raises(callee_fndef)

        if isinstance(fndef, ast.ClassDef):
            return self._visit_struct_literal(node, fname, fndef)

        # Bare call to a class method (staticmethod/instance method referenced
        # without receiver in Python class scope) must be qualified in Rust.
        if (
            isinstance(fndef, ast.FunctionDef)
            and isinstance(node.func, ast.Name)
            and getattr(fndef, "self_type", None)
            and "::" not in fname
        ):
            fname = f"Self::{fname}"

        vargs = []  # visited args
        if node.args:
            vargs += [self.visit(a) for a in node.args]
        if node.keywords:
            vargs += [self.visit(kw.value) for kw in node.keywords]

        # ``bytes([...])``/``tuple([...])`` are used by the Java front-end to
        # freeze array literals. Emit a borrowed slice instead of a call.
        if fname in ("bytes", "tuple") and len(node.args) == 1:
            arg = node.args[0]
            if isinstance(arg, ast.List):
                elements = ", ".join(self._list_elements(arg))
                return f"&[{elements}]"
            if isinstance(arg, (ast.ListComp, ast.GeneratorExp)):
                return f"&{vargs[0]}"
            if isinstance(arg, ast.Subscript) and isinstance(arg.slice, ast.Slice):
                # A copied slice is an owned Vec; borrow it for the frozen
                # PYQ type. Rust extends the temporary in a `let` initializer.
                return f"&{self.visit(arg)}"

        if fname == "cast" and len(vargs) == 2:
            src = node.args[1]
            target_type = None
            if len(node.args) >= 1:
                ann = node.args[0]
                try:
                    target_type = self._typename_from_type_node(ann)
                except Exception:
                    target_type = None
            if target_type:
                rust_target = target_type
                if rust_target == "&str" and not self._is_any_expression(src):
                    rust_target = "&str"
                if rust_target == "&str" and self._is_any_expression(src):
                    # Any-cast to str produces an owned String leaked to &str.
                    node.rust_annotation = map_type("&str")
                    node.result_type = "&str"
                    return self._cast_from_any(vargs[1], "&str", src)
                node.rust_annotation = map_type(rust_target)
                node.result_type = rust_target
                if self._is_any_expression(src):
                    return self._cast_from_any(vargs[1], rust_target, src)
                numeric = {
                    "i8",
                    "i16",
                    "i32",
                    "i64",
                    "i128",
                    "isize",
                    "u8",
                    "u16",
                    "u32",
                    "u64",
                    "u128",
                    "usize",
                    "f32",
                    "f64",
                    "bool",
                }
                if rust_target in numeric:
                    return f"({vargs[1]} as {rust_target})"

        ret = self._dispatch(node, fname, vargs)
        node_result_type = getattr(node, "result_type", False)
        node_func_result_type = getattr(node.func, "result_type", False)
        if ret is not None:
            if ret.startswith("std::process::exit("):
                node_result_type = False
            unwrap = "?" if node_result_type or node_func_result_type else ""
            if (
                callee_raises
                and not unwrap
                and not getattr(node, "_in_return", False)
                and fname not in {"Ok", "Error", "Err"}
            ):
                enclosing = self._enclosing_fndef(node)
                if (
                    enclosing is not None and self._function_raises(enclosing)
                ) or self._rust_result_context > 0:
                    unwrap = "?"
                    self._set_result_inner_annotation(
                        node, self._result_inner_type_node(callee_fndef)
                    )
                    node.result_type = False
                    node._result_propagated = True
            # If this is a Result-returning call inside a Result-returning fn,
            # propagate with `?` unless this expression is being wrapped as a
            # return value (e.g. explicit `return Ok(...)`/`return f()`).
            if (
                not unwrap
                and not getattr(node, "_in_return", False)
                and fname not in {"Ok", "Error", "Err"}
                and isinstance(getattr(node, "annotation", None), ast.Subscript)
                and get_id(node.annotation.value) == "Result"
            ):
                fndef = None
                if hasattr(node, "scopes"):
                    for scope in node.scopes:
                        if isinstance(scope, ast.FunctionDef):
                            fndef = scope
                            break
                if (
                    isinstance(fndef, ast.FunctionDef)
                    and isinstance(getattr(fndef, "returns", None), ast.Subscript)
                    and get_id(fndef.returns.value) == "Result"
                ):
                    unwrap = "?"
                    # After `?`, expression type is the Ok inner type.
                    inner = CLikeTranspiler._slice_value(node.annotation)
                    if isinstance(inner, ast.Tuple) and inner.elts:
                        inner = inner.elts[0]
                    if inner is not None:
                        old_ann = node.annotation
                        node.annotation = inner
                        # mutate old annotation object in place so existing refs
                        # (e.g. assignment targets inferred earlier) see inner type.
                        try:
                            old_ann.__dict__.clear()
                            old_ann.__dict__.update(inner.__dict__)
                            old_ann.__class__ = inner.__class__
                        except Exception:
                            pass
                    node.result_type = False
                    node._result_propagated = True
            return f"{ret}{unwrap}"

        # Check if some args need to be passed by reference
        ref_args = []
        if fndef and hasattr(fndef, "args"):
            for varg, fnarg, node_arg in zip(vargs, fndef.args.args, node.args):
                if is_reference(fnarg) and not is_rust_reference(node_arg):
                    ref_args.append(f"&{varg}")
                else:
                    ref_args.append(varg)
        else:
            ref_args = vargs

        unwrap = "?" if node_result_type or node_func_result_type else ""
        if (
            callee_raises
            and not unwrap
            and not getattr(node, "_in_return", False)
            and fname not in {"Ok", "Error", "Err"}
        ):
            enclosing = self._enclosing_fndef(node)
            if (
                enclosing is not None and self._function_raises(enclosing)
            ) or self._rust_result_context > 0:
                unwrap = "?"
                self._set_result_inner_annotation(
                    node, self._result_inner_type_node(callee_fndef)
                )
                node.result_type = False
                node._result_propagated = True
        if (
            not unwrap
            and not getattr(node, "_in_return", False)
            and fname not in {"Ok", "Error", "Err"}
            and isinstance(getattr(node, "annotation", None), ast.Subscript)
            and get_id(node.annotation.value) == "Result"
        ):
            fndef2 = None
            if hasattr(node, "scopes"):
                for scope in node.scopes:
                    if isinstance(scope, ast.FunctionDef):
                        fndef2 = scope
                        break
            if (
                isinstance(fndef2, ast.FunctionDef)
                and isinstance(getattr(fndef2, "returns", None), ast.Subscript)
                and get_id(fndef2.returns.value) == "Result"
            ):
                unwrap = "?"
                inner = CLikeTranspiler._slice_value(node.annotation)
                if isinstance(inner, ast.Tuple) and inner.elts:
                    inner = inner.elts[0]
                if inner is not None:
                    old_ann = node.annotation
                    node.annotation = inner
                    try:
                        old_ann.__dict__.clear()
                        old_ann.__dict__.update(inner.__dict__)
                        old_ann.__class__ = inner.__class__
                    except Exception:
                        pass
                node.result_type = False
                node._result_propagated = True
        return RustCall(fname, ref_args, suffix=unwrap)

    def visit_For(self, node) -> RustNode:
        it = self.visit(node.iter)
        iterates_any = self._is_any_type(self._container_element_type(node.iter))
        if iterates_any and isinstance(node.target, ast.Name):
            # Iterating a Vec/slice yields borrows; Java's loop variable is a
            # shared object reference, so clone the lightweight Rc handle.
            # The cloned Rc is already the loop value; do not dereference it
            # into an unsized ``dyn Any`` in the body.
            it = f"{it}.iter().cloned()"
            node.target.needs_dereference = False
        target = self.visit(node.target)
        return RustForLoop(target, it, [self.visit(c) for c in node.body])

    def visit_Str(self, node) -> RustNode:
        return "" + super().visit_Str(node) + ""

    def visit_Bytes(self, node) -> RustNode:
        bytes_str = self._get_bytes(node)
        escaped = []
        for byte in bytes_str:
            if byte == 0x22:  # "
                escaped.append('\\"')
            elif byte == 0x5C:  # backslash
                escaped.append("\\\\")
            elif 0x20 <= byte <= 0x7E:
                escaped.append(chr(byte))
            else:
                escaped.append(f"\\x{byte:02x}")
        return f'b"{"".join(escaped)}"'

    def visit_Compare(self, node) -> RustNode:
        left = self.visit(node.left)
        right = self.visit(node.comparators[0])

        if hasattr(node.comparators[0], "annotation"):
            self._generic_typename_from_annotation(node.comparators[0])
            value_type = getattr(
                node.comparators[0].annotation, "generic_container_type", None
            )
            if value_type and value_type[0] == "Dict":
                right += ".keys()"

        cmpop = "contains"
        left = f"&{left}"
        if right.endswith(".keys()"):
            right = right[:-7]  # remove the .keys()
            cmpop = "contains_key"
        elif right.endswith(".values()"):
            if isinstance(node.ops[0], ast.In):
                return f"{right}.any(|x| x == {left})"
            elif isinstance(node.ops[0], ast.NotIn):
                return f"{right}.all(|x| x != {left})"

        if isinstance(node.ops[0], ast.In):
            return f"{right}.{cmpop}({left})"
        elif isinstance(node.ops[0], ast.NotIn):
            return f"!{right}.{cmpop}({left})"

        return super().visit_Compare(node)

    def visit_Name(self, node) -> RustNode:
        if node.id == "None":
            return "None"
        else:
            ret = super().visit_Name(node)
            definition = node.scopes.find(node.id)
            if (
                definition
                and definition != node
                and getattr(definition, "needs_dereference", False)
            ):
                return f"*{ret}"
            return ret

    def visit_NameConstant(self, node) -> RustNode:
        if node.value is True:
            return "true"
        elif node.value is False:
            return "false"
        elif node.value is None:
            return "None"
        else:
            return super().visit_NameConstant(node)

    def visit_If(self, node) -> RustNode:
        body_vars = {get_id(v) for v in node.scopes[-1].body_vars}
        orelse_vars = {get_id(v) for v in node.scopes[-1].orelse_vars}
        node.common_vars = body_vars.intersection(orelse_vars)

        if self.is_block(node):
            return f"{self._make_block(node)};"

        # TODO find out if this can be useful
        var_definitions = []
        # for cv in node.common_vars:
        #     definition = node.scopes.find(cv)
        #     var_type = decltype(definition)
        #     var_definitions.append("{0} {1};\n".format(var_type, cv))
        ret = "".join(var_definitions) + RustIf(
            self.visit(node.test),
            [self.visit(child) for child in node.body],
            [self.visit(child) for child in node.orelse],
        )
        # Sometimes if True: ... gets compiled into an expression, needing a semicolon
        make_block = (
            isinstance(node.test, ast.Constant)
            and node.test.value
            and node.orelse == []
        )
        if make_block:
            return f"{ret};"
        return ret

    def visit_While(self, node) -> RustNode:
        test = self.visit(node.test)
        if test == "true":
            return RustLoop([self.visit(n) for n in node.body])
        return RustWhileLoop(test, [self.visit(n) for n in node.body])

    def visit_UnaryOp(self, node) -> RustNode:
        if isinstance(node.op, ast.USub):
            if isinstance(node.operand, ast.Call) or self._is_number(node.operand):
                # Shortcut if parenthesis are not needed
                return f"-{self.visit(node.operand)}"
            else:
                return f"-({self.visit(node.operand)})"
        else:
            return super().visit_UnaryOp(node)

    def visit_BinOp(self, node) -> RustNode:
        if (
            isinstance(node.left, ast.List)
            and isinstance(node.op, ast.Mult)
            and (
                isinstance(node.right, ast.Constant)
                and isinstance(node.right.value, int)
            )
        ):
            elt, n = self.visit(node.left.elts[0]), self.visit(node.right)
            return f"vec![{elt};{n}]"
        else:
            return super().visit_BinOp(node)

    def visit_sealed_class(self, node) -> RustNode:
        variants = []
        accessors = []
        tag_checkers = []
        camel_node_name = camel_case(node.name)
        for member, var in node.class_assignments.items():
            member_id = get_id(member)
            camel_member_id = camel_case(member_id)
            lower_member_id = member_id.lower()
            typename = node.declarations_with_defaults.get(member_id, None)
            if typename is None:
                variants.append(f"{member_id},")
            else:
                typename, _ = typename
                variants.append(f"{member_id}({typename}),")
            tag_check = textwrap.dedent(
                f"""
                    fn is_{lower_member_id}(&self) -> bool {{
                        matches!(*self, {camel_node_name}::{camel_member_id}(_))
                    }}"""
            )
            tag_checkers.append(tag_check)
            accessor = textwrap.dedent(
                f"""
                    fn {lower_member_id}(&self) -> Option<&{typename}>{{
                        if let {camel_node_name}::{camel_member_id}(val) = self {{
                            Some(val)
                        }} else {{
                            None
                        }}
                    }}"""
            )
            accessors.append(accessor)
        body_str = "\n".join(variants)
        impl_str = "\n".join(accessors) + "\n" + "\n".join(tag_checkers)
        return f"enum {camel_node_name} {{ {body_str} }}\n\n impl {camel_node_name} {{ {impl_str} }}\n\n"

    @staticmethod
    def _is_protocol_class(node) -> bool:
        return isinstance(node, ast.ClassDef) and any(
            get_id(base) in {"Protocol", "typing.Protocol"} for base in node.bases
        )

    def _find_class_definition(self, node, name):
        for scope in reversed(getattr(node, "scopes", [])):
            for item in getattr(scope, "body", []) or []:
                if isinstance(item, ast.ClassDef) and item.name == name:
                    return item
        return None

    def _function_signature_parts(self, node):
        typenames, args = self.visit(node.args)

        args_list = []
        if args and args[0] == "self":
            del typenames[0]
            del args[0]
            if _mutates_self(node) or _returns_self(node):
                args_list.append("&mut self")
            else:
                args_list.append("&self")

        typedecls = []
        index = 0
        for i in range(len(args)):
            typename = typenames[i]
            arg = args[i]
            if typename == "T":
                typename = f"T{index}"
                typedecls.append(typename)
                index += 1
            args_list.append(f"{arg}: {typename}")

        return_type = ""
        if node.returns:
            typename = self._typename_from_annotation(node, attr="returns")
            if _returns_self(node):
                typename = f"&mut {typename}"
            if getattr(node.returns, "rust_needs_reference", False) and not (
                typename.startswith("&")
            ):
                typename = f"&{typename}"
            if getattr(node, "rust_pyresult_type", False):
                if node.no_return:
                    typename = None
                else:
                    typename = CLikeTranspiler._generic_typename_from_type_node(
                        node.returns
                    )
                typename = map_type(typename, extension=True, return_type=True)
            if typename != "_":
                return_type = f"-> {typename}"
        elif not is_void_function(node):
            return_type = "-> RT"
            typedecls.append("RT")

        return args_list, return_type, typedecls

    def _trait_method(self, node) -> str:
        args_list, return_type, typedecls = self._function_signature_parts(node)
        template = ""
        if typedecls:
            template = "<{}>".format(", ".join(typedecls))
        ret = f" {return_type}" if return_type else ""
        return f"fn {node.name}{template}({', '.join(args_list)}){ret};"

    def _trait_impl_method(self, node) -> str:
        args_list, return_type, typedecls = self._function_signature_parts(node)
        _, args = self.visit(node.args)
        call_args = args[1:] if args and args[0] == "self" else args
        call = f"self.{node.name}({', '.join(call_args)})"
        body = f"return {call};" if return_type else f"{call};"
        template = ""
        if typedecls:
            template = "<{}>".format(", ".join(typedecls))
        ret = f" {return_type}" if return_type else ""
        return f"fn {node.name}{template}({', '.join(args_list)}){ret} " f"{{ {body} }}"

    def visit_protocol_class(self, node) -> RustNode:
        methods = [
            self._trait_method(member)
            for member in node.body
            if isinstance(member, ast.FunctionDef)
        ]
        body = "\n".join(methods)
        access = getattr(node, "pyq_access", Access.PUBLIC)
        trait_vis = "" if access == Access.PRIVATE else ("pub(crate) " if access == Access.INTERNAL else "pub ")
        return f"{trait_vis}trait {node.name} {{\n{body}\n}}\n"

    def _protocol_trait_impls(self, node) -> str:
        impls = []
        for base in node.bases:
            base_name = get_id(base)
            if base_name in {"Protocol", "typing.Protocol"}:
                continue
            definition = self._find_class_definition(node, base_name)
            if definition is None or not self._is_protocol_class(definition):
                continue
            methods = [
                self._trait_impl_method(member)
                for member in definition.body
                if isinstance(member, ast.FunctionDef)
            ]
            body = "\n".join(f"    {method}" for method in methods)
            impls.append(f"impl {base_name} for {node.name} {{\n{body}\n}}\n")
        return "".join(impls)

    def visit_ClassDef(self, node) -> RustNode:
        extractor = DeclarationExtractor(RustTranspiler())
        extractor.visit(node)
        node.declarations = declarations = extractor.get_declarations()
        node.declarations_with_defaults = extractor.get_declarations_with_defaults()
        node.class_assignments = extractor.class_assignments
        ret = super().visit_ClassDef(node)
        if ret is not None:
            return ret

        if self._is_protocol_class(node):
            return self.visit_protocol_class(node)

        decorators = [get_id(d) for d in node.decorator_list]
        if "sealed" in decorators:
            # TODO: handle cases where sealed is stacked with other decorators
            return self.visit_sealed_class(node)

        decorators = [
            class_for_typename(t, None, self._imported_names) for t in decorators
        ]
        for d in decorators:
            if d in CLASS_DISPATCH_TABLE:
                ret = CLASS_DISPATCH_TABLE[d](self, node)
                if ret is not None:
                    return ret

        member_access = extractor.get_declaration_access()
        fields = []
        index = 0
        for declaration, typename in declarations.items():
            if typename is None:
                typename = f"ST{index}"
                index += 1
            access = member_access.get(declaration, Access.PUBLIC)
            if access in (Access.PRIVATE, Access.INTERNAL):
                # PYQ private is class-private, which a Rust module cannot
                # express. Keep the field crate-visible so the struct-literal
                # constructor works from other modules of the same crate.
                field_vis = "pub(crate) "
            else:
                field_vis = "pub "
            fields.append(f"{field_vis}{declaration}: {typename},")

        for b in node.body:
            if isinstance(b, ast.FunctionDef):
                b.self_type = node.name

        extension = "#[pyclass]\n" if self.extension else ""
        access = getattr(node, "pyq_access", Access.PUBLIC)
        if access == Access.PRIVATE:
            struct_vis = ""
        elif access == Access.INTERNAL:
            struct_vis = "pub(crate) "
        else:
            struct_vis = "pub "
        struct_def = "{2}struct {0} {{\n{1}\n}}\n\n".format(
            node.name, "\n".join(fields), struct_vis
        )
        impl_extension = "#[pymethods]\n" if self.extension else ""
        impl_def = f"{impl_extension}impl {node.name} {{\n"
        buf = [self.visit(b) for b in node.body]
        buf_str = "\n".join(buf)
        trait_impls = self._protocol_trait_impls(node)
        return f"{extension}{struct_def}{impl_def}{buf_str} \n}}\n{trait_impls}"

    def visit_IntEnum(self, node) -> RustNode:
        fields = []
        members = []
        for member, var in node.class_assignments.items():
            var = self.visit(var)
            if var == "auto()":
                fields.append(f"{member},")
            else:
                fields.append(f"{member} = {var},")
            members.append(member)
        fields = "\n".join(fields)
        if not hasattr(self, "_int_enum_names"):
            self._int_enum_names = set()
        self._int_enum_names.add(node.name)
        if not hasattr(self, "_enum_members"):
            self._enum_members = {}
        self._enum_members[node.name] = members
        impl = ""
        if members:
            match_arms = "\n".join(
                [f'            {node.name}::{m} => "{m}",' for m in members]
            )
            access = getattr(node, "pyq_access", Access.PUBLIC)
            method_vis = "" if access == Access.PRIVATE else ("pub(crate) " if access == Access.INTERNAL else "pub ")
            impl = (
                f"impl {node.name} {{\n"
                f"    {method_vis}fn name(&self) -> &'static str {{\n"
                f"        match self {{\n"
                f"{match_arms}\n"
                f"        }}\n"
                f"    }}\n"
                f"}}\n\n"
            )
        access = getattr(node, "pyq_access", Access.PUBLIC)
        enum_vis = "" if access == Access.PRIVATE else ("pub(crate) " if access == Access.INTERNAL else "pub ")
        return (
            f"#[derive(Clone, Debug, Eq, Hash, PartialEq)]\n"
            f"{enum_vis}enum {node.name} {{\n{fields}\n}}\n\n{impl}"
        )

    def visit_StrEnum(self, node) -> RustNode:
        self._usings.add("strum")
        self._usings.add("strum_macros::{Display, EnumString, VariantNames}")

        fields = []
        for member, var in node.class_assignments.items():
            var = self.visit(var)
            if var == "auto()":
                fields.append(f"{member},")
            else:
                fields.append(f"#[strum(serialize = {var})]{member},")
        fields = "\n".join(fields)

        derives = (
            "#[derive(Clone, Debug, Display, EnumString, VariantNames, "
            "Eq, Hash, PartialEq)]"
        )
        if not hasattr(self, "_str_enum_names"):
            self._str_enum_names = set()
        self._str_enum_names.add(node.name)
        members = list(node.class_assignments.keys())
        impl = ""
        if members:
            match_arms = "\n".join(
                [f'            {node.name}::{m} => "{m}",' for m in members]
            )
            access = getattr(node, "pyq_access", Access.PUBLIC)
            method_vis = "" if access == Access.PRIVATE else ("pub(crate) " if access == Access.INTERNAL else "pub ")
            impl = (
                f"impl {node.name} {{\n"
                f"    {method_vis}fn name(&self) -> &'static str {{\n"
                f"        match self {{\n"
                f"{match_arms}\n"
                f"        }}\n"
                f"    }}\n"
                f"}}\n\n"
            )
        access = getattr(node, "pyq_access", Access.PUBLIC)
        enum_vis = "" if access == Access.PRIVATE else ("pub(crate) " if access == Access.INTERNAL else "pub ")
        return f"{derives}\n{enum_vis}enum {node.name} {{\n{fields}\n}}\n\n{impl}"

    def visit_IntFlag(self, node) -> RustNode:
        self._usings.add("flagset::flags")
        self._usings.add("std::os::raw::c_int")
        fields = []
        for member, var in node.class_assignments.items():
            var = self.visit(var)
            if var == "auto()":
                fields.append(f"{member},")
            else:
                fields.append(f"{member} = {var},")
        fields = "\n".join(["    " * 2 + f for f in fields])
        access = getattr(node, "pyq_access", Access.PUBLIC)
        enum_vis = "" if access == Access.PRIVATE else ("pub(crate) " if access == Access.INTERNAL else "pub ")
        return (
            f"flags! {{\n    {enum_vis}enum {node.name}: c_int {{\n{fields}\n    }}\n}}\n\n"
        )

    def _import(self, name: str) -> str:
        if name not in self._rust_ignored_module_set:
            self._usings.add(name)
        return ""

    def _import_from(self, module_name: str, names: List[str], level: int = 0) -> str:
        if module_name in self._rust_ignored_module_set:
            return ""
        # A dotted module is a PYQ package, so it lives in this crate rather
        # than in an external one; reference it by crate path, never as
        # `extern crate a.b.C` (which is not valid Rust).
        packaged = level == 0 and "." in module_name
        if level > 0:
            self._rust_mods.add(module_name)
        elif not packaged:
            # The `use ...::{name};` line below is the whole import for a
            # package module, and adding the module path as well would import
            # the same name twice.
            self._usings.add(module_name)
        if len(names) == 1:
            # TODO: make this more generic so it works for len(names) > 1
            name = names[0]
            lookup = f"{module_name}.{name}"
            if lookup in MODULE_DISPATCH_TABLE:
                rust_use = MODULE_DISPATCH_TABLE[lookup]
                return f"use {rust_use};"
        module_path = module_name.replace(".", "::")
        if packaged:
            module_path = f"crate::{module_path}"
        names = ", ".join(names)
        return f"use {module_path}::{{{names}}};"

    def _is_any_type(self, typename) -> bool:
        return isinstance(typename, str) and "dyn std::any::Any" in typename

    def _container_element_type(self, node):
        """Return the mapped target element type for an annotated container."""
        if node is None or not getattr(node, "annotation", None):
            return None
        try:
            self._typename_from_annotation(node)
        except Exception:
            return None
        container = getattr(node, "container_type", None)
        if not isinstance(container, tuple) or len(container) != 2:
            return None
        kind, payload = container
        if kind == "VariadicTuple":
            return payload[0] if isinstance(payload, list) and payload else None
        if isinstance(payload, str):
            return payload
        if isinstance(payload, list) and len(payload) == 1:
            return payload[0]
        return None

    def _is_any_expression(self, node) -> bool:
        if node is None:
            return False
        if getattr(node, "annotation", None) is not None:
            try:
                if self._is_any_type(self._typename_from_annotation(node)):
                    return True
            except Exception:
                pass
        if isinstance(node, ast.Name) and hasattr(node, "scopes"):
            definition = node.scopes.find(get_id(node))
            if (
                definition is not None
                and definition is not node
                and getattr(definition, "annotation", None) is not None
            ):
                try:
                    return self._is_any_type(self._typename_from_annotation(definition))
                except Exception:
                    pass
        return False

    def _owned_any_value(self, expression, node):
        """Turn borrowed Python values into owned values for ``dyn Any``."""
        if node is None:
            return expression
        try:
            inferred = get_inferred_rust_type(node)
        except Exception:
            inferred = None
        if isinstance(inferred, str) and inferred in {"str", "&str"}:
            # ``&str`` may borrow from a parameter; ``Any`` requires 'static.
            return f"{expression}.to_string()"
        if not is_rust_reference(node):
            return expression
        try:
            annotated = self._typename_from_annotation(node)
        except Exception:
            annotated = None
        for typename in (inferred, annotated):
            if not isinstance(typename, str):
                continue
            if typename.startswith(("Vec<", "&[")):
                return f"{expression}.to_vec()"
            if typename.startswith(("HashSet<", "HashMap<")):
                return f"{expression}.clone()"
        return expression

    def _box_any(self, expression, node=None):
        """Erase a concrete value into the shared Java-object representation."""
        if self._is_any_expression(node):
            return expression
        value = self._owned_any_value(expression, node)
        return f"std::rc::Rc::new({value}) as {RUST_ANY_TYPE}"

    def _cast_from_any(self, expression, target_type, node=None):
        """Checked narrowing from Any/Rc<dyn Any> to a concrete PYQ type.

        JAQ/PYQ casts are intentionally narrow and unchecked by proof; invalid
        casts panic at runtime in Rust. Boxing/unboxing is not supported.
        """
        if not isinstance(target_type, str) or not target_type:
            return expression
        if self._is_any_type(target_type):
            return expression
        # Primitive-like values are stored by value inside Rc<dyn Any>.
        if target_type in {
            "i8",
            "i16",
            "i32",
            "i64",
            "u8",
            "u16",
            "u32",
            "u64",
            "isize",
            "usize",
            "f32",
            "f64",
            "bool",
        }:
            return (
                f"*({expression}).downcast_ref::<{target_type}>()"
                f'.expect("invalid JAQ cast to {target_type}")'
            )
        if target_type in {"&str", "String"}:
            value = (
                f"({expression}).downcast_ref::<String>()"
                f'.expect("invalid JAQ cast to String").clone()'
            )
            if target_type == "&str":
                return f"Box::leak(({value}).into_boxed_str())"
            return value
        # Containers/objects are stored as owned values inside Rc<dyn Any>.
        return (
            f"({expression}).downcast_ref::<{target_type}>()"
            f'.expect("invalid JAQ cast to {target_type}").clone()'
        )

    def _list_elements(self, node):
        self._typename_from_annotation(node)
        element_type = self._container_element_type(node)
        elements = []
        for element in node.elts:
            text = self.visit(element)
            if self._is_any_type(element_type):
                text = self._box_any(text, element)
            elements.append(text)
        return elements

    def visit_List(self, node) -> RustNode:
        self._typename_from_annotation(node)
        if len(node.elts) > 0:
            return "vec![{}]".format(", ".join(self._list_elements(node)))

        element_type = self._typename_from_annotation(node)
        if element_type == self._default_type or "[" not in element_type:
            element_type = self._default_type
        else:
            element_type = element_type.split("[", 1)[1].rsplit("]", 1)[0]
        return f"Vec::<{element_type}>::new()"

    def visit_Dict(self, node) -> RustNode:
        self._usings.add("std::collections::HashMap")
        if len(node.keys) > 0:
            self._usings.add("std::collections::HashMap")
            kv_string = []
            for i in range(len(node.keys)):
                # we hit this case when using d1 = {..., **d2}
                # The generated code isn't quite right, but it fixes a test error
                key = self.visit(node.keys[i]) if node.keys[i] else "_"
                value = self.visit(node.values[i])
                kv_string.append(f"({key}, {value})")
            initialization = "[{0}].iter().cloned().collect::<HashMap<_,_>>()"
            return initialization.format(", ".join(kv_string))
        else:
            return "HashMap::new()"

    def _cast(self, name: str, to) -> str:
        return f"{name} as {to}"

    def _visit_slice_subscript(self, node) -> RustNode:
        """Lower restricted PYQ read slices to independent Rust Vecs.

        PYQ allows only ``a[:]`` and ``a[lo:hi]`` with non-negative, ordered
        bounds.  ``to_vec`` copies (rather than borrowing), matching JAQ array
        clone/copyOfRange semantics.
        """
        slice_node = node.slice
        if isinstance(getattr(node, "ctx", None), (ast.Store, ast.Del)):
            raise AstNotImplementedError(
                "slice assignment/deletion is not supported", node
            )
        if slice_node.step is not None:
            raise AstNotImplementedError("slice steps are not supported", node)
        for bound in (slice_node.lower, slice_node.upper):
            if (
                isinstance(bound, ast.UnaryOp)
                and isinstance(bound.op, ast.USub)
                and isinstance(bound.operand, ast.Constant)
                and isinstance(bound.operand.value, int)
            ):
                raise AstNotImplementedError(
                    "negative slice bounds are not supported", node
                )
        full = slice_node.lower is None and slice_node.upper is None
        if not full and (slice_node.lower is None or slice_node.upper is None):
            raise AstNotImplementedError(
                "PYQ slices require both bounds or neither (use a[:] to clone)",
                node,
            )
        base = self.visit(node.value)
        if full:
            text = f"{base}.to_vec()"
        else:
            lower = self._cast(self.visit(slice_node.lower), "usize")
            upper = self._cast(self.visit(slice_node.upper), "usize")
            text = f"{base}[({lower})..({upper})].to_vec()"
        owned_type = self._owned_slice_type(node.value)
        if owned_type is not None:
            node.rust_annotation = owned_type
        return text

    def _owned_slice_type(self, value_node) -> Optional[str]:
        try:
            base_type = self._typename_from_annotation(value_node)
        except Exception:
            base_type = None
        if isinstance(base_type, str):
            if base_type.startswith("&Vec<"):
                return base_type[1:]
            if base_type.startswith("&[") and base_type.endswith("]"):
                return f"Vec<{base_type[2:-1]}>"
            if base_type.startswith("Vec<"):
                return base_type
        element = self._container_element_type(value_node)
        if isinstance(element, str):
            return f"Vec<{element}>"
        return None

    def visit_Subscript(self, node) -> RustNode:
        if isinstance(node.slice, ast.Slice):
            return self._visit_slice_subscript(node)
        value = self.visit(node.value)
        index = self.visit(node.slice)
        if hasattr(node, "is_annotation"):
            if value in self._container_type_map:
                self._usings.add("std::collections")
                value = self._container_type_map[value]
            if value == "Tuple":
                return f"({index})"
            return f"{value}<{index}>"
        # TODO: optimize this. We need to compute value_type once per definition
        self._generic_typename_from_annotation(node.value)
        if hasattr(node.value, "annotation"):
            value_type = getattr(node.value.annotation, "generic_container_type", None)
            is_list = value_type is not None and value_type[0] == "List"
            if is_list:
                index_typename = get_inferred_rust_type(self._slice_value(node))
                if index_typename != "u64" or index_typename != "usize":
                    index = self._cast(index, "usize")
            is_dict = value_type is not None and value_type[0] == "Dict"
            if is_dict:
                value_type = getattr(node.value.annotation, "container_type", None)
                index_typename = get_inferred_rust_type(self._slice_value(node))
                if index_typename == value_type[1][0]:
                    index = "&" + index
        if not isinstance(getattr(node, "ctx", None), ast.Store):
            element_type = None
            if getattr(node, "annotation", None) is not None:
                try:
                    element_type = self._typename_from_annotation(node)
                except Exception:
                    element_type = None
            if element_type is None:
                element_type = self._container_element_type(node.value)
            if self._is_any_type(element_type):
                return f"{value}[{index}].clone()"
        return f"{value}[{index}]"

    def visit_Index(self, node) -> RustNode:
        return self.visit(node.value)

    def visit_Slice(self, node) -> RustNode:
        lower = ""
        if node.lower:
            lower = self.visit(node.lower)
        upper = ""
        if node.upper:
            upper = self.visit(node.upper)

        return f"{lower}..{upper}"

    def visit_Tuple(self, node) -> RustNode:
        if hasattr(node, "is_annotation"):
            return ", ".join(self.visit(e) for e in node.elts)
        self._typename_from_annotation(node)
        element_type = self._container_element_type(node)
        elements = []
        for element in node.elts:
            text = self.visit(element)
            if self._is_any_type(element_type):
                text = self._box_any(text, element)
            elements.append(text)
        elts = ", ".join(elements)
        if getattr(node, "is_frozen_tuple", False):
            return f"&[{elts}]"
        return f"({elts})"

    @classmethod
    def _is_variadic_tuple_annotation(cls, node) -> bool:
        if node is None:
            return False
        if cls._variadic_tuple_element_node(node) is not None:
            return True
        inner = cls._final_inner_node(node)
        return inner is not None and cls._is_variadic_tuple_annotation(inner)

    def visit_Assert(self, node) -> RustNode:
        return RustMacroCall("assert", [self.visit(node.test)])

    def _compute_kw(self, node, target) -> str:
        kw = "let"
        mut = is_mutable(node.scopes, get_id(target))
        if is_global(node) or getattr(node, "class_assignment", False):
            access = getattr(target, "pyq_access", Access.PUBLIC)
            if access == Access.PRIVATE:
                vis = ""
            elif access == Access.INTERNAL:
                vis = "pub(crate) "
            else:
                vis = "pub "
            # Note that static are not really supported, as modifying them requires adding
            # "unsafe" blocks, which pyrs does not do.
            kw = f"{vis}static" if mut else f"{vis}const"
        elif mut:
            kw = "let mut"
        return kw

    def visit_AnnAssign(self, node) -> RustNode:
        if self._is_variadic_tuple_annotation(
            getattr(node, "annotation", None)
        ) and isinstance(node.value, ast.Tuple):
            node.value.is_frozen_tuple = True
        target, type_str, val = super().visit_AnnAssign(node)
        kw = self._compute_kw(node, node.target)
        if self._is_final_annotation(getattr(node, "annotation", None)):
            kw = "let"
        return RustLet(target, val, keyword=kw, typename=type_str)

    @classmethod
    def _is_final_annotation(cls, node) -> bool:
        return cls._subscript_name(node) == "Final"

    def _needs_cast(self, left, right) -> bool:
        if not hasattr(left, "annotation") or not hasattr(right, "annotation"):
            return False
        left_type = self._typename_from_annotation(left)
        # populate right.rust_annotation
        get_inferred_rust_type(right)
        right_type = self._typename_from_annotation(right)
        return left_type != right_type and left_type != self._default_type

    def _assign_cast(
        self, value_str: str, cast_to: str, python_annotation, rust_annotation
    ) -> str:
        # python/rust annotations provided to customize the cast if necessary
        return f"{value_str} as {cast_to}"

    def visit_AugAssign(self, node) -> RustNode:
        self._reject_final_assignment(node.target, node)
        target = node.target
        target_str = self.visit(node.target)
        op = self.visit(node.op)
        value = self.visit(node.value)

        needs_cast = self._needs_cast(target, node.value)
        if needs_cast:
            target_type = self._typename_from_annotation(target)
            value = self._assign_cast(
                value, target_type, target.annotation, node.value.rust_annotation
            )
        return RustAugAssignment(target_str, op, value)

    def _visit_AssignOne(self, node, target) -> RustNode:
        kw = self._compute_kw(node, target)

        if isinstance(node.scopes[-1], ast.If):
            outer_if = node.scopes[-1]
            target_id = self.visit(target)
            if target_id in outer_if.common_vars:
                value = self.visit(node.value)
                return RustAssignment(target_id, value)

        if isinstance(target, ast.Subscript) or isinstance(target, ast.Attribute):
            self._reject_final_assignment(target, node)
            target = self.visit(target)
            value = self.visit(node.value)
            if value is None:
                value = "None"
            return RustAssignment(target, value)

        definition = node.scopes.parent_scopes.find(get_id(target))
        if definition is None:
            definition = node.scopes.find(get_id(target))
        if isinstance(target, ast.Name) and defined_before(definition, node):
            needs_cast = self._needs_cast(target, node.value)
            target_str = self.visit(target)
            value = self.visit(node.value)
            if needs_cast:
                target_type = self._typename_from_annotation(target)
                value = self._assign_cast(
                    value, target_type, target.annotation, node.value.rust_annotation
                )
            return RustAssignment(target_str, value)
        elif isinstance(node.value, ast.List) and kw.startswith("pub "):
            count = len(node.value.elts)
            target = self.visit(target)
            value = self.visit(node.value)
            # populate node.value.container_type
            self._typename_from_annotation(node.value)
            # Use arrays instead of Vec as globals must have fixed size
            if value.startswith("vec!"):
                value = value.replace("vec!", "&")
            element_type = self._default_type
            if hasattr(node.value, "container_type"):
                container_type, element_type = node.value.container_type
            return f"{kw} {target}: &[{element_type}; {count}] = {value};"
        elif isinstance(node.value, ast.Set) and kw.startswith("pub "):
            target = self.visit(target)
            value = self.visit(node.value)
            typename = self._typename_from_annotation(node.value)

            self._usings.add("lazy_static::lazy_static")
            if "str" in typename:
                typename = typename.replace("str", "'static str")
            return f"lazy_static! {{ pub static ref {target}: {typename} = {value}; }}"
        elif isinstance(node.value, ast.Dict) and kw.startswith("pub "):
            target = self.visit(target)
            value = self.visit(node.value)
            typename = self._typename_from_annotation(node.value)

            self._usings.add("lazy_static::lazy_static")
            if hasattr(node.value, "container_type"):
                container_type, element_type = node.value.container_type
                key_typename, value_typename = element_type
                if key_typename == "&str":
                    key_typename = "&'static str"
                if value_typename == "&str":
                    value_typename = "&'static str"
                typename = f"{key_typename}, {value_typename}"

            return f"lazy_static! {{ pub static ref {target}: HashMap<{typename}> = {value}; }}"
        else:
            typename = self._typename_from_annotation(target)
            needs_cast = self._needs_cast(target, node.value)
            target_str = self.visit(target)
            value_node = node.value
            value = self.visit(value_node)
            if getattr(value_node, "_result_propagated", False):
                # ? propagation changed the value type to the Ok inner type.
                typename = self._typename_from_annotation(value_node)
                needs_cast = False
            if needs_cast:
                value = self._assign_cast(
                    value, typename, target.annotation, value_node.annotation
                )
            if hasattr(value_node, "container_type") and not getattr(value_node, "_result_propagated", False):
                mut = "mut " if is_mutable(node.scopes, target_str) else ""
                typename = f"&{mut}{typename}"
                value = f"&{mut}{value}"
            optional_typename = typename if typename != self._default_type else None
            return RustLet(target_str, value, keyword=kw, typename=optional_typename)

    def visit_Delete(self, node) -> RustNode:
        target = node.targets[0]
        target_str = self.visit(target)
        return RustCall("drop", [target_str], suffix=";")

    def visit_Raise(self, node) -> RustNode:
        return RustReturn(f"Err({self._exception_message(node)}.to_string())")

    def visit_Await(self, node) -> RustNode:
        value = self.visit(node.value)
        return RustAwait(value)

    def visit_AsyncFunctionDef(self, node) -> RustNode:
        return self.visit_FunctionDef(node, async_prefix="async ")

    def visit_Yield(self, node) -> RustNode:
        self._features.add("generators")
        self._features.add("generator_trait")
        self._usings.add("std::ops::Generator")
        self._usings.add("std::ops::GeneratorState")
        if node.value is not None:
            value = self.visit(node.value)
            return RustYield(value)
        else:
            return RustYield("None")

    def visit_Print(self, node) -> RustNode:
        buf = []
        for n in node.values:
            value = self.visit(n)
            buf.append(RustMacroCall("println", ['"{:?}"', value], separator=","))
        return "\n".join(buf)

    def visit_GeneratorExp(self, node) -> RustNode:
        elt = self.visit(node.elt)
        generator = node.generators[0]
        target = self.visit(generator.target)
        iter = self.visit(generator.iter)

        is_range = (
            ("range" in get_id(generator.iter.func))
            if isinstance(generator.iter, ast.Call) and get_id(generator.iter.func)
            else False
        )
        # HACK for dictionary iterators to work
        if not (iter.endswith("keys()") or iter.endswith("values()")) and not is_range:
            iter += ".iter()"

        map_str = f".map(|{target}| {elt})"
        filter_str = ""
        if generator.ifs:
            filter_str = ".cloned().filter(|&{}| {})".format(
                target, self.visit(generator.ifs[0])
            )

        element_type = "_"
        container_type = getattr(node, "container_type", None)
        if isinstance(container_type, tuple) and container_type:
            _, index_type = container_type
            if isinstance(index_type, str):
                element_type = index_type
            elif isinstance(index_type, list) and index_type:
                element_type = index_type[0]
        if element_type == "_":
            ann = getattr(node, "annotation", None)
            if isinstance(ann, ast.Subscript):
                elt_node = CLikeTranspiler._slice_value(ann)
                mapped = self._typename_from_type_node(elt_node)
                if isinstance(mapped, str) and mapped not in {"", self._default_type}:
                    element_type = mapped
        if self._is_any_type(element_type):
            elt = self._box_any(elt, node.elt)
            map_str = f".map(|{target}| {elt})"
        return f"{iter}{filter_str}{map_str}.collect::<Vec<{element_type}>>()"

    def visit_ListComp(self, node) -> RustNode:
        self._typename_from_annotation(node)
        return self.visit_GeneratorExp(node)  # right now they are the same

    def visit_Global(self, node) -> RustNode:
        return "//global {}".format(", ".join(node.names))

    def visit_Starred(self, node) -> RustNode:
        return f"starred!({self.visit(node.value)})/*unsupported*/"

    def visit_Set(self, node) -> RustNode:
        self._usings.add("std::collections::HashSet")
        elts = []
        for i in range(len(node.elts)):
            elt = self.visit(node.elts[i])
            elts.append(elt)

        if elts:
            initialization = "[{0}].iter().cloned().collect::<HashSet<_>>()"
            return initialization.format(", ".join(elts))
        else:
            return "HashSet::new()"

    def visit_IfExp(self, node) -> RustNode:
        body = self.visit(node.body)
        orelse = self.visit(node.orelse)
        test = self.visit(node.test)
        return f"if {test} {{ {body} }} else {{ {orelse} }}"

    def visit_Try(self, node, finallybody=None) -> RustNode:
        self._rust_try_counter += 1
        name = f"__try_result_{self._rust_try_counter}"
        fndef = self._enclosing_fndef(node)
        kind = self._outer_result_kind(fndef) if fndef is not None else None
        value_mode = self._try_body_returns(node)
        finally_source = node.finalbody or (finallybody or [])
        finally_text = "\n".join([self.visit(n) for n in finally_source])
        finally_block = self._indent_lines(finally_text) if finally_text else ""

        self._rust_result_context += 1
        try:
            body_text = "\n".join([self.visit(n) for n in node.body])
        finally:
            self._rust_result_context -= 1
        body_block = self._indent_lines(body_text)

        lines = []
        if value_mode:
            inner = self._rust_return_typename(fndef)
            closure_type = f"Result<{inner}, String>" if inner else None
            if closure_type:
                lines.append(f"let {name} = (|| -> {closure_type} {{")
            else:
                lines.append(f"let {name} = (|| {{")
            if body_block:
                lines.append(body_block)
            lines.append("})();")
            lines.append(f"match {name} {{")
            lines.append("Ok(value) => {")
            if finally_block:
                lines.append(finally_block)
            if kind == "inferred":
                if inner == "()":
                    lines.append("return Ok(());")
                else:
                    lines.append("return Ok(value);")
            elif kind == "explicit":
                lines.append("return value;")
            elif inner == "()":
                lines.append("return;")
            else:
                lines.append("return value;")
            lines.append("}")
            if node.handlers:
                previous_finally = self._rust_pending_finally
                self._rust_pending_finally = finally_block or None
                try:
                    handler_name, handler_text = self._handler_body(node.handlers[0])
                finally:
                    self._rust_pending_finally = previous_finally
                lines.append(f"Err({handler_name}) => {{")
                if handler_text:
                    lines.append(self._indent_lines(handler_text))
                if finally_block:
                    lines.append(finally_block)
                lines.append("}")
            else:
                lines.append("Err(__error) => {")
                if finally_block:
                    lines.append(finally_block)
                if kind is None:
                    lines.append('unreachable!("unexpected try error");')
                else:
                    lines.append("return Err(__error);")
                lines.append("}")
            lines.append("}")
            return "\n".join(lines)

        lines.append(f"let {name}: Result<(), String> = (|| -> Result<(), String> {{")
        if body_block:
            lines.append(body_block)
        lines.append("Ok(())")
        lines.append("})();")
        lines.append(f"match {name} {{")
        lines.append("Ok(()) => {")
        if finally_block:
            lines.append(finally_block)
        lines.append("}")
        if node.handlers:
            previous_finally = self._rust_pending_finally
            self._rust_pending_finally = finally_block or None
            try:
                handler_name, handler_text = self._handler_body(node.handlers[0])
            finally:
                self._rust_pending_finally = previous_finally
            lines.append(f"Err({handler_name}) => {{")
            if handler_text:
                lines.append(self._indent_lines(handler_text))
            if finally_block:
                lines.append(finally_block)
            lines.append("}")
        else:
            lines.append("Err(__error) => {")
            if finally_block:
                lines.append(finally_block)
            if kind is None:
                lines.append('unreachable!("unexpected try error");')
            else:
                lines.append("return Err(__error);")
            lines.append("}")
        lines.append("}")
        return "\n".join(lines)

    def visit_ExceptHandler(self, node) -> RustNode:
        name = getattr(node, "name", None) or "_"
        body = "\n".join([self.visit(n) for n in node.body])
        return f"{name} => {{ {body} }}"
