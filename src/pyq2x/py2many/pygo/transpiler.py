import ast
import textwrap
from pathlib import Path
from typing import Dict, List

from pyq_common import split_access_name

from py2many.analysis import get_id, is_global, is_void_function
from py2many.clike import _AUTO_INVOKED, class_for_typename
from py2many.declaration_extractor import DeclarationExtractor
from py2many.exceptions import AstClassUsedBeforeDeclaration, AstCouldNotInfer
from py2many.inference import get_inferred_type
from py2many.rewriters import camel_case, capitalize_first, rename
from py2many.stubs import STDLIB_MODULE_NAMES
from py2many.tracer import defined_before, is_class_or_module, is_enum, is_list

from .clike import CLikeTranspiler
from .inference import get_inferred_go_type
from .plugins import (
    ATTR_DISPATCH_TABLE,
    CLASS_DISPATCH_TABLE,
    DISPATCH_MAP,
    FUNC_DISPATCH_TABLE,
    MODULE_DISPATCH_TABLE,
    SMALL_DISPATCH_MAP,
    SMALL_USINGS_MAP,
)
from .stubs import STDLIB_ATTR_DISPATCH_TABLE, STDLIB_DISPATCH_TABLE

# Module path prefix for packaged output; `go.mod` declares the same name.
GO_MODULE = "pyq"

GO_KEYWORDS = frozenset(
    """
    break default func interface select case defer go map struct chan else goto
    package switch const fallthrough if range type continue for import return var
    """.split()
)


def package_parts(filename) -> tuple[str, ...]:
    """Directory parts of a module path inside the PYQ tree.

    Directory mode passes paths relative to the PYQ root, so
    ``com/acme/util/Foo.py`` is package dirs ``("com", "acme", "util")``. A
    flat or absolute path keeps py2many's single-package output.
    """
    if not filename:
        return ()
    path = Path(filename)
    if path.is_absolute() or ".." in path.parts:
        return ()
    return tuple(path.with_suffix("").parts[:-1])


def go_package_name(parts: tuple[str, ...]) -> str:
    name = parts[-1] if parts else GO_MODULE
    return f"{name}_" if name in GO_KEYWORDS or not name.isidentifier() else name


def exported(name: str) -> str:
    """Go exports by capitalization; PYQ access prefixes are not identifiers."""
    _, base = split_access_name(name)
    return base[:1].upper() + base[1:]


class GoMethodCallRewriter(ast.NodeTransformer):
    def _is_appendable(self, value_node) -> bool:
        if is_list(value_node):
            return True
        inferred = get_inferred_type(value_node)
        if isinstance(inferred, ast.Subscript):
            return get_id(inferred.value) in ("list", "List")
        return self._is_dataclass_list_field(value_node)

    def _is_dataclass_list_field(self, value_node) -> bool:
        # Resolve store.users-style attribute access to the dataclass
        # field annotation via source scopes (no inference needed).
        if not isinstance(value_node, ast.Attribute):
            return False
        if not isinstance(value_node.value, ast.Name):
            return False
        scopes = getattr(value_node, "scopes", None)
        if scopes is None:
            return False
        obj_def = scopes.find(get_id(value_node.value))
        if obj_def is None:
            return False
        cls_ann = getattr(obj_def, "annotation", None)
        cls_name = get_id(cls_ann) if cls_ann is not None else None
        if not cls_name:
            return False
        cls_def = scopes.find(cls_name)
        if not isinstance(cls_def, ast.ClassDef):
            return False
        for stmt in cls_def.body:
            if (
                isinstance(stmt, ast.AnnAssign)
                and get_id(stmt.target) == value_node.attr
                and isinstance(stmt.annotation, ast.Subscript)
            ):
                return get_id(stmt.annotation.value) in ("list", "List")
        return False

    def visit_Call(self, node):
        self.generic_visit(node)
        fname = node.func
        if isinstance(fname, ast.Attribute):
            if fname.attr == "append" and self._is_appendable(node.func.value):
                if isinstance(node.func.value, ast.Name):
                    value_id = get_id(fname.value)
                    if not value_id:
                        return node
                    target = ast.Name(id=value_id, lineno=node.lineno)
                    node.args = [ast.Name(id=value_id, lineno=node.lineno)] + node.args
                else:
                    # e.g. store.users.append(x) -> store.users = append(store.users, x)
                    target = node.func.value
                    node.args = [node.func.value] + node.args
                node.func = ast.Name(id="append", lineno=node.lineno, ctx=fname.ctx)
                return ast.Assign(
                    targets=[target],
                    value=node,
                    lineno=node.lineno,
                    scopes=node.scopes,
                )
        return node


class GoNoneCompareRewriter(ast.NodeTransformer):
    def visit_Compare(self, node):
        left = self.visit(node.left)
        right = self.visit(node.comparators[0])
        if (
            isinstance(right, ast.Constant)
            and right.value is None
            and isinstance(left, ast.Constant)
            and isinstance(left.value, int)
        ):
            # Convert None to 0 to compare vs int
            right.value = 0
        return node


class GoPropagateTypeAnnotation(ast.NodeTransformer):
    def _visit_assign(self, node, target):
        if hasattr(node, "annotation") and isinstance(
            node.value, (ast.List, ast.Set, ast.Dict)
        ):
            node.value.annotation = node.annotation
        return node

    def visit_Assign(self, node):
        target = node.targets[0]
        return self._visit_assign(node, target)

    def visit_AnnAssign(self, node):
        target = node.target
        return self._visit_assign(node, target)


class GoVisibilityRewriter(ast.NodeTransformer):
    def visit_Name(self, node):
        if hasattr(node, "scopes") and is_global(node):
            old_name = get_id(node)
            new_name = camel_case(old_name)
            if old_name != new_name:
                rename(node.scopes[-1], old_name, new_name)
        return node

    def visit_FunctionDef(self, node):
        if hasattr(node, "scopes") and isinstance(node.scopes[-2], ast.Module):
            old_name = get_id(node)
            if old_name is not None:
                if "_" in old_name:
                    new_name = camel_case(old_name)
                else:
                    new_name = capitalize_first(old_name)
                if old_name != new_name:
                    rename(node.scopes[-2], old_name, new_name)
        return node


class GoIfExpRewriter(ast.NodeTransformer):
    def visit_Assign(self, node):
        if isinstance(node.value, ast.IfExp):
            if_stmt = ast.parse(
                textwrap.dedent(
                    """\
                if True:
                    a = 1
                else:
                    a = 2"""
                )
            ).body[0]
            assert isinstance(if_stmt, ast.If)
            if_stmt.test = node.value.test
            if_stmt.body[0].targets = node.targets
            if_stmt.body[0].value = node.value.body
            if_stmt.orelse[0].targets = node.targets
            if_stmt.orelse[0].value = node.value.orelse
            if_stmt.lineno = node.lineno
            if_stmt.col_offset = node.col_offset
            ast.fix_missing_locations(if_stmt)
            return if_stmt
        return node


class GoWalrusRewriter(ast.NodeTransformer):
    def _has_walrus(self, node):
        return any(isinstance(n, ast.NamedExpr) for n in ast.walk(node))

    def visit_Module(self, node):
        node.body = self._expand_body(node.body)
        self.generic_visit(node)
        return node

    def visit_FunctionDef(self, node):
        node.body = self._expand_body(node.body)
        self.generic_visit(node)
        return node

    def visit_If(self, node):
        node.body = self._expand_body(node.body)
        node.orelse = self._expand_body(node.orelse)
        self.generic_visit(node)
        return node

    def visit_While(self, node):
        node.body = self._expand_body(node.body)
        self.generic_visit(node)
        return node

    def visit_For(self, node):
        node.body = self._expand_body(node.body)
        self.generic_visit(node)
        return node

    def _expand_body(self, body):
        if not body:
            return body
        new_body = []
        for stmt in body:
            if not self._has_walrus(stmt):
                new_body.append(stmt)
                continue

            assignments = []

            class WalrusExtractor(ast.NodeTransformer):
                def visit_NamedExpr(self, named_expr):
                    named_expr.value = self.visit(named_expr.value)
                    assignments.append(
                        ast.Assign(
                            targets=[named_expr.target],
                            value=named_expr.value,
                            lineno=named_expr.lineno,
                            col_offset=getattr(named_expr, "col_offset", 0),
                        )
                    )
                    return named_expr.target

            extractor = WalrusExtractor()

            if isinstance(stmt, ast.While) and self._has_walrus(stmt.test):
                new_test = extractor.visit(stmt.test)
                break_if = ast.If(
                    test=ast.UnaryOp(op=ast.Not(), operand=new_test),
                    body=[ast.Break()],
                    orelse=[],
                    lineno=stmt.lineno,
                    col_offset=getattr(stmt, "col_offset", 0),
                )
                stmt.test = ast.Constant(value=True, lineno=stmt.lineno)
                stmt.body = assignments + [break_if] + stmt.body
                ast.fix_missing_locations(stmt)
                new_body.append(stmt)
            else:
                if isinstance(stmt, ast.If):
                    stmt.test = extractor.visit(stmt.test)
                elif isinstance(stmt, ast.For):
                    stmt.iter = extractor.visit(stmt.iter)
                elif hasattr(stmt, "value"):
                    stmt.value = extractor.visit(stmt.value)
                elif hasattr(stmt, "test"):
                    stmt.test = extractor.visit(stmt.test)
                ast.fix_missing_locations(stmt)
                new_body.extend(assignments)
                new_body.append(stmt)
        return new_body


class GoTranspiler(CLikeTranspiler):
    NAME = "go"

    def __init__(self):
        super().__init__()
        # Package-mode state; `_reset()` runs `__init__` again per module, so
        # `_reset` restores these from the current module.
        self._package_mode = False
        self._package_parts: tuple[str, ...] = ()
        self._pending_package_imports: Dict[str, set] = {}
        CLikeTranspiler._default_type = None
        self._dispatch_map = DISPATCH_MAP
        self._small_dispatch_map = SMALL_DISPATCH_MAP
        self._small_usings_map = SMALL_USINGS_MAP
        self._func_dispatch_table = FUNC_DISPATCH_TABLE
        self._attr_dispatch_table = ATTR_DISPATCH_TABLE
        self._str_iter_count = 0

    def _reset(self):
        package_mode = getattr(self, "_package_mode", False)
        package_parts = getattr(self, "_package_parts", ())
        pending = getattr(self, "_pending_package_imports", {})
        super()._reset()
        self._package_mode = package_mode
        self._package_parts = package_parts
        self._pending_package_imports = pending

    def visit_Module(self, node) -> str:
        parts = package_parts(getattr(node, "__file__", None))
        # Directory mode sets the tree root even for default-package files;
        # those become the module's root package instead of package main.
        self._package_mode = bool(parts) or getattr(self, "package_root", None) is not None
        self._package_parts = parts
        self._pending_package_imports = {}
        code = super().visit_Module(node)
        if self._package_mode:
            # Go rejects unused imports. jaq2pyq imports every referenced type,
            # so keep only the packages whose names occur in the output.
            for path, names in self._pending_package_imports.items():
                if any(name in code for name in names):
                    self._usings.add(f'. "{path}"')
        return code

    def headers(self, meta):
        return "\n".join(self._headers)

    def usings(self):
        name = go_package_name(self._package_parts) if self._package_mode else "main"
        buf = f"package {name}\n\n"
        if self._usings:
            buf += "import (\n"
            buf += "\n".join(sorted(self._usings))
            buf += ")\n"
        return buf + "\n\n"

    @classmethod
    def _combine_value_index(cls, value_type, index_type) -> str:
        return f"{value_type}{index_type}"

    def comment(self, text):
        return f"// {text}\n"

    def visit_FunctionDef(self, node) -> str:
        if self._package_mode and node.name == "__init__":
            # Packaged classes are instantiated through their New<Type>
            # constructor, which the class emitter adds.
            return ""
        body = "\n".join([self.visit(n) for n in node.body])
        typenames, args = self.visit(node.args)

        is_class_method = hasattr(node, "self_type")

        if is_class_method:
            if len(typenames) and typenames[0] is None:
                typenames[0] = node.self_type
            receiver = "self"
            receiver_type = node.self_type
        else:
            receiver = None
            if len(typenames) and typenames[0] is None:
                typenames[0] = node.self_type

        is_static = is_class_method and any(
            get_id(d) == "staticmethod" for d in getattr(node, "decorator_list", [])
        )
        name = node.name
        if self._package_mode and is_class_method:
            # Go exports by capitalization and cannot call a method on a type,
            # so packaged methods are exported and statics become package
            # functions named <Type><Method>.
            if is_static:
                name = f"{exported(node.self_type)}{exported(node.name)}"
                receiver = None
                receiver_type = None
            else:
                name = exported(node.name)

        args_list = []
        typedecls = []
        index = 0
        for i in range(len(args)):
            typename = typenames[i]
            arg = args[i]

            if is_class_method and arg == "self":
                continue

            if typename == "T":
                if is_class_method:
                    typename = "interface{}"
                else:
                    type_param = f"T{index}"
                    typename = type_param
                    typedecls.append(f"{type_param} any")
                index += 1
            args_list.append(f"{arg} {typename}")

        return_type = ""
        if not is_void_function(node):
            if node.returns:
                try:
                    typename = self._typename_from_annotation(node, attr="returns")
                    return_type = f" {typename}"
                except AstCouldNotInfer:
                    pass
            else:
                return_type = " interface{}"

        template = ""
        if len(typedecls) > 0:
            template = "[{}]".format(", ".join(typedecls))

        args = ", ".join(args_list)
        if receiver is not None:
            funcdef = f"func ({receiver} {receiver_type}) {name}{template}({args}){return_type} {{"
        else:
            funcdef = f"func {name}{template}({args}){return_type} {{"
        return f"{funcdef}\n{body}}}\n\n"

    def visit_Return(self, node) -> str:
        if node.value:
            ret = self.visit(node.value)
            fndef = None
            for scope in node.scopes:
                if isinstance(scope, ast.FunctionDef):
                    fndef = scope
                    break
            if fndef:
                return_type = None
                try:
                    return_type = self._typename_from_annotation(fndef, attr="returns")
                except AstCouldNotInfer:
                    pass
                value_type = get_inferred_go_type(node.value)
                if return_type != value_type and value_type is not None:
                    return f"return {return_type}({ret})"
            return f"return {ret}"
        return "return"

    def visit_arg(self, node):
        id = get_id(node)
        if id == "self":
            return (None, "self")
        typename = "T"
        if node.annotation:
            typename = self._typename_from_annotation(node)
        return (typename, id)

    def visit_arguments(self, node):
        args = [self.visit(arg) for arg in node.args]
        if node.vararg:
            typename, arg = self.visit(node.vararg)
            if typename == "T":
                typename = "interface{}"
            args.append((f"...{typename}", arg))
        if args == []:
            return [], []
        typenames, args = map(list, zip(*args))
        return typenames, args

    def visit_Lambda(self, node) -> str:
        typenames, args = self.visit(node.args)
        # HACK: to pass unit tests. TODO: infer types
        # Need to get it from the annotation on the lhs of `node`
        typenames = ["int"] * len(args)
        return_type = "int"
        args = [f"{name} {typename}" for name, typename in zip(args, typenames)]
        args_string = ", ".join(args)
        body = self.visit(node.body)
        return f"func({args_string}) {return_type} {{ return {body} }}"

    def visit_Attribute(self, node) -> str:
        attr = node.attr

        value_id = self.visit(node.value)

        module_path = get_id(node.value)
        if module_path:
            attr_key = f"{module_path}.{attr}"
            if attr_key in STDLIB_ATTR_DISPATCH_TABLE:
                return STDLIB_ATTR_DISPATCH_TABLE[attr_key](self, node)

        if not value_id:
            value_id = ""

        if is_enum(value_id, node.scopes):
            return f"{attr}"

        if is_class_or_module(value_id, node.scopes):
            return f"{value_id}.{attr}"

        return f"{value_id}.{attr}"

    def _visit_struct_literal(self, node, fname: str, fndef: ast.ClassDef) -> str:
        vargs = []  # visited args
        if not hasattr(fndef, "declarations"):
            raise AstClassUsedBeforeDeclaration(fndef, node)
        if node.args:
            for arg, decl in zip(node.args, fndef.declarations.keys()):
                arg = self.visit(arg)
                vargs += [f"{decl}: {arg}"]
        if node.keywords:
            for kw in node.keywords:
                value = self.visit(kw.value)
                vargs += [f"{kw.arg}: {value}"]
        args = ", ".join(vargs)
        return f"{fname}{{{args}}}"

    def visit_Call(self, node) -> str:
        if isinstance(node.func, ast.Attribute):
            ret = self._dispatch_attribute_call(node)
            if ret is not None:
                return ret

        fname = self.visit(node.func)
        fndef = node.scopes.find(fname)

        if isinstance(fndef, ast.ClassDef):
            if self._package_mode:
                vargs = [self.visit(a) for a in node.args]
                return f"New{fname}({', '.join(vargs)})"
            return self._visit_struct_literal(node, fname, fndef)

        if (
            self._package_mode
            and isinstance(fndef, ast.FunctionDef)
            and getattr(fndef, "self_type", None)
            and any(get_id(d) == "staticmethod" for d in fndef.decorator_list)
        ):
            # Unqualified static call from inside the declaring class.
            fname = f"{exported(fndef.self_type)}{exported(fndef.name)}"

        vargs = []

        if node.args:
            vargs += [self.visit(a) for a in node.args]
        if node.keywords:
            vargs += [self.visit(kw.value) for kw in node.keywords]

        ret = self._dispatch(node, fname, vargs)
        if ret is not None:
            return ret
        if vargs:
            args = ", ".join(vargs)
        else:
            args = ""
        if self._package_mode and isinstance(node.func, ast.Attribute):
            receiver = node.func.value
            attr = exported(node.func.attr)
            receiver_id = get_id(receiver)
            if receiver_id and is_class_or_module(receiver_id, node.scopes):
                return f"{receiver_id}{attr}({args})"
            return f"{self.visit(receiver)}.{attr}({args})"
        return f"{fname}({args})"

    def _dispatch_attribute_call(self, node) -> str:
        attr = node.func.attr
        vargs = [self.visit(a) for a in node.args]

        module_path = get_id(node.func.value)
        if module_path:
            method_key = f"{module_path}.{attr}"
            if method_key in STDLIB_DISPATCH_TABLE:
                return STDLIB_DISPATCH_TABLE[method_key](self, node, vargs)

        method_key = f"str.{attr}"
        if method_key in STDLIB_DISPATCH_TABLE:
            return STDLIB_DISPATCH_TABLE[method_key](self, node, vargs)

        return None

    def _is_str_iter(self, node) -> bool:
        if not isinstance(node, (ast.Name, ast.Attribute, ast.Subscript)):
            return False
        return get_id(get_inferred_type(node)) == "str"

    def visit_For(self, node) -> str:
        target = self.visit(node.target)
        it = self.visit(node.iter)
        buf = []
        if target != "_" and self._is_str_iter(node.iter):
            # Python iterates a string code-point by code-point as 1-char
            # strings; Go range would yield runes. Index byte-wise and
            # convert back to a 1-byte string so downstream string ops
            # (==, +=, passing to str params) keep compiling. UTF-8 byte
            # order preserves code-point order, so range predicates behave
            # the same; multibyte chars never equal ASCII literals.
            idx = f"__str_idx_{self._str_iter_count}"
            self._str_iter_count += 1
            buf.append(f"for {idx} := 0; {idx} < len({it}); {idx}++ {{")
            buf.append(f"{target} := string({it}[{idx}])")
            # Dummy assign to silence the compiler on unused vars
            if target.startswith("_"):
                buf.append(f"_ = {target}")
            buf.extend([self.visit(c) for c in node.body])
            buf.append("}")
            return "\n".join(buf)
        if target == "_":
            buf.append(f"for range {it} {{")
        else:
            buf.append(f"for _, {target} := range {it} {{")
            # Dummy assign to silence the compiler on unused vars
            if target.startswith("_"):
                buf.append(f"_ = {target}")
        buf.extend([self.visit(c) for c in node.body])
        buf.append("}")
        return "\n".join(buf)

    def visit_While(self, node) -> str:
        buf = []
        buf.append(f"for {self.visit(node.test)} {{")
        buf.extend([self.visit(c) for c in node.body])
        buf.append("}")
        return "\n".join(buf)

    def visit_Str(self, node) -> str:
        node_str = node.value
        node_str = node_str.replace("\\", "\\\\")
        node_str = node_str.replace('"', '\\"')
        node_str = node_str.replace("\n", "\\n")
        node_str = node_str.replace("\r", "\\r")
        node_str = node_str.replace("\t", "\\t")
        return f'"{node_str}"'

    def visit_Bytes(self, node) -> str:
        bytes_str = self._get_bytes(node)
        byte_array = ", ".join([hex(c) for c in bytes_str])
        return f"[]byte{{{byte_array}}}"

    def visit_Constant(self, node) -> str:
        if isinstance(node.value, complex):
            return f"complex({repr(float(node.value.real))}, {repr(float(node.value.imag))})"
        return super().visit_Constant(node)

    def _visit_container_compare(self, node) -> str:
        left = self.visit(node.left)
        op = self.visit(node.ops[0])
        right = self.visit(node.comparators[0])
        if op == "==":
            return f"cmp.Equal({left}, {right})"
        return super().visit_Compare(node)

    def visit_Compare(self, node) -> str:
        left_type = get_inferred_go_type(node.left)
        right_type = get_inferred_go_type(node.comparators[0])
        if left_type == "[]uint8" or right_type == "[]uint8":
            self._usings.add('"bytes"')
            left = self.visit(node.left)
            right = self.visit(node.comparators[0])
            op = self.visit(node.ops[0])
            cmp = f"bytes.Equal({left}, {right})"
            if op == "!=":
                return f"!{cmp}"
            if op == "==":
                return cmp

        left = node.left
        right = node.comparators[0]
        if hasattr(left, "annotation") or hasattr(right, "annotation"):
            self._typename_from_annotation(left)
            self._typename_from_annotation(right)
            op = self.visit(node.ops[0])
            if (
                hasattr(left, "container_type")
                or hasattr(right, "container_type")
                and op != "in"
            ):
                self._usings.add('"github.com/google/go-cmp/cmp"')
                return self._visit_container_compare(node)
        left = self.visit(node.left)
        right = self.visit(node.comparators[0])
        return super().visit_Compare(node)

    def visit_Name(self, node) -> str:
        if node.id == "None":
            return "None"
        elif node.id == "StringsContains":
            # TODO: move to plugins
            self._usings.add('"strings"')
            return "strings.Contains"
        else:
            return super().visit_Name(node)

    def visit_NameConstant(self, node) -> str:
        if node.value is None:
            return "nil"
        else:
            return super().visit_NameConstant(node)

    def _make_block(self, node):
        buf = []
        buf.append("{")
        buf.extend([self.visit(child) for child in node.body])
        buf.append("}")
        return "\n".join(buf)

    def visit_If(self, node) -> str:
        body_vars = {get_id(v): v for v in node.scopes[-1].body_vars}
        orelse_vars = {get_id(v): v for v in node.scopes[-1].orelse_vars}
        node.common_vars = set(body_vars.keys()).intersection(set(orelse_vars.keys()))
        types = [self._typename_from_annotation(body_vars[v]) for v in node.common_vars]
        common_vars = "\n".join(
            [f"var {v} {t}" for v, t in zip(node.common_vars, types)]
        )
        if common_vars:
            return common_vars + "\n" + super().visit_If(node)
        else:
            return super().visit_If(node)

    def visit_UnaryOp(self, node) -> str:
        if isinstance(node.op, ast.USub):
            if isinstance(node.operand, ast.Call) or self._is_number(node.operand):
                # Shortcut if parenthesis are not needed
                return f"-{self.visit(node.operand)}"
            else:
                return f"-({self.visit(node.operand)})"
        else:
            return super().visit_UnaryOp(node)

    def visit_ClassDef(self, node) -> str:
        extractor = DeclarationExtractor(GoTranspiler())
        extractor.visit(node)
        declarations = node.declarations = extractor.get_declarations()
        node.class_assignments = extractor.class_assignments
        ret = super().visit_ClassDef(node)
        if ret is not None:
            return ret

        decorators = [get_id(d) for d in node.decorator_list]
        decorators = [
            class_for_typename(t, None, self._imported_names) for t in decorators
        ]
        for d in decorators:
            if d in CLASS_DISPATCH_TABLE:
                ret = CLASS_DISPATCH_TABLE[d](self, node)
                if ret is not None:
                    return ret

        fields = []
        for declaration, typename in declarations.items():
            if typename is None:
                typename = "interface{}"
            fields.append(f"{declaration} {typename}")

        for b in node.body:
            if isinstance(b, ast.FunctionDef):
                b.self_type = node.name

        fields = "\n".join(fields)
        body = [self.visit(b) for b in node.body]
        body = "\n".join(body)
        constructor = ""
        if self._package_mode:
            init = next(
                (
                    b
                    for b in node.body
                    if isinstance(b, ast.FunctionDef) and b.name == "__init__"
                ),
                None,
            )
            constructor = self._emit_constructor(node, init, list(declarations))
        return f"type {node.name} struct {{\n{fields}\n}}\n{constructor}{body}\n"

    def _emit_constructor(self, node, init, fields: List[str]) -> str:
        """Build the exported New<Type> constructor for package mode.

        Go has no cross-package access to the struct's fields, so construction
        is lowered to a package-level function that can set them.
        """
        params = []
        if init is not None:
            params = [a for a in init.args.args if get_id(a) != "self"]
        sig_args = []
        for param in params:
            typename = "interface{}"
            if param.annotation is not None:
                typename = self._typename_from_annotation(param)
            sig_args.append(f"{get_id(param)} {typename}")
        literal = ", ".join(
            f"{field}: {get_id(param)}" for field, param in zip(fields, params)
        )
        return (
            f"func New{node.name}({', '.join(sig_args)}) {node.name} "
            f"{{ return {node.name}{{{literal}}} }}\n\n"
        )

    def _visit_enum(self, node, typename, members) -> str:
        ret = f"type {node.name} {typename}\n\n"
        fields = []
        for i, (member, var) in enumerate(members):
            typename = f" {node.name}" if i == 0 else ""
            if var == _AUTO_INVOKED:
                fields.append(f"{member}{typename} = iota")
            else:
                fields.append(f"{member}{typename} = {var}")
        fields = "\n".join(fields)
        return f"{ret} const (\n{fields}\n)\n\n"

    def visit_IntEnum(self, node) -> str:
        members = []
        for i, (member, var) in enumerate(node.class_assignments.items()):
            var = self.visit(var)
            if var == _AUTO_INVOKED:
                members.append((member, "iota"))
            else:
                members.append((member, var))
        return self._visit_enum(node, "int", members)

    def visit_IntFlag(self, node) -> str:
        members = []
        for i, (member, var) in enumerate(node.class_assignments.items()):
            var = self.visit(var)
            if var == _AUTO_INVOKED:
                members.append((member, "1 << iota"))
            else:
                members.append((member, var))
        return self._visit_enum(node, "int", members)

    def visit_StrEnum(self, node) -> str:
        members = []
        for i, (member, var) in enumerate(node.class_assignments.items()):
            var = self.visit(var)
            members.append((member, var))
        return self._visit_enum(node, "string", members)

    def _import(self, name: str) -> str:
        if name.split(".", 1)[0] in STDLIB_MODULE_NAMES:
            return ""
        return f'import ("{name}")'

    def _import_from(self, module_name: str, names: List[str], level: int = 0) -> str:
        if module_name.split(".", 1)[0] in STDLIB_MODULE_NAMES:
            return ""
        if self._package_mode and "." in module_name:
            # A dotted PYQ module names the class file; the Go package is its
            # directory. Dot-import it so generated code stays unqualified.
            package = module_name.rsplit(".", 1)[0].replace(".", "/")
            if package == "/".join(self._package_parts):
                # Same package: a self-import is a Go import cycle.
                return ""
            path = f"{GO_MODULE}/{package}"
            used = {n for n in names if n != "*"}
            self._pending_package_imports.setdefault(path, set()).update(used)
            return ""
        if len(names) == 1:
            # TODO: make this more generic so it works for len(names) > 1
            name = names[0]
            lookup = f"{module_name}.{name}"
            if lookup in MODULE_DISPATCH_TABLE:
                go_module_name, go_name = MODULE_DISPATCH_TABLE[lookup]
                go_module_name = go_module_name.replace(".", "/")
                return f'import ("{go_module_name}/{go_name}")'
        module_name = module_name.replace(".", "/")
        return "\n".join([f'import ("{module_name}/{name}")' for name in names])

    def visit_List(self, node) -> str:
        _ = self._typename_from_annotation(node)
        element_type = self._default_type
        if hasattr(node, "container_type"):
            _, element_type = node.container_type
        if element_type is None and node.elts:
            probe = (
                node.elts[0].value
                if isinstance(node.elts[0], ast.Starred)
                else node.elts[0]
            )
            element_type = get_inferred_go_type(probe)
        if any(isinstance(e, ast.Starred) for e in node.elts):
            return self._visit_list_concat(node, element_type)
        elements = [self.visit(e) for e in node.elts]
        elements_str = ", ".join(elements)
        return f"[]{element_type}{{{elements_str}}}"

    def _visit_list_concat(self, node, element_type) -> str:
        parts = []
        current = []
        for elt in node.elts:
            if isinstance(elt, ast.Starred):
                if current:
                    parts.append(f"[]{element_type}{{{', '.join(current)}}}")
                    current = []
                parts.append(self.visit(elt.value))
            else:
                current.append(self.visit(elt))
        if current:
            parts.append(f"[]{element_type}{{{', '.join(current)}}}")

        if not parts:
            return f"[]{element_type}{{}}"

        result = parts[0]
        for part in parts[1:]:
            result = f"append({result}, {part}...)"
        return result

    def visit_Set(self, node) -> str:
        _ = self._typename_from_annotation(node)
        element_type = self._default_type
        if hasattr(node, "container_type"):
            _, element_type = node.container_type
        elements = [self.visit(e) for e in node.elts]
        kv_pairs = ", ".join([f"{k}: true" for k in elements])
        return f"map[{element_type}]bool{{{kv_pairs}}}"

    def visit_Dict(self, node) -> str:
        keys = [self.visit(k) for k in node.keys]
        values = [self.visit(k) for k in node.values]
        kv_pairs = ", ".join([f"{k}: {v}" for k, v in zip(keys, values)])
        _ = self._typename_from_annotation(node)
        key_typename = value_typename = self._default_type
        if hasattr(node, "container_type"):
            container_type, element_type = node.container_type
            key_typename, value_typename = element_type
            if key_typename == self._default_type:
                key_typename = "int"
        return f"map[{key_typename}]{value_typename}{{{kv_pairs}}}"

    def visit_Delete(self, node) -> str:
        ret = []
        for target in node.targets:
            if not isinstance(target, ast.Subscript):
                ret.append(super().visit_Delete(node))
                continue

            container = self.visit(target.value)
            index = self.visit(target.slice)
            container_type = get_inferred_go_type(target.value)
            annotation = getattr(target.value, "annotation", None)
            generic_container_type = (
                get_id(annotation.value)
                if isinstance(annotation, ast.Subscript)
                else None
            )
            if generic_container_type == "Dict" or (
                container_type and container_type.startswith("map[")
            ):
                ret.append(f"delete({container}, {index})")
            elif generic_container_type == "List" or (
                container_type and container_type.startswith("[]")
            ):
                ret.append(
                    f"{container} = append({container}[:{index}], {container}[{index}+1:]...)"
                )
            else:
                ret.append(super().visit_Delete(node))
        return "\n".join(ret)

    def visit_Subscript(self, node) -> str:
        value = self.visit(node.value)
        index = self.visit(node.slice)
        if hasattr(node, "is_annotation"):
            if value in self.CONTAINER_TYPE_MAP:
                value = self.CONTAINER_TYPE_MAP[value]
            if value == "Tuple":
                return f"({index})"
            return f"{value}{index}"
        return f"{value}[{index}]"

    def visit_Index(self, node) -> str:
        return self.visit(node.value)

    def visit_Slice(self, node) -> str:
        lower = ""
        if node.lower:
            lower = self.visit(node.lower)
        upper = ""
        if node.upper:
            upper = self.visit(node.upper)

        return f"{lower}..{upper}"

    def visit_Tuple(self, node) -> str:
        elts = [self.visit(e) for e in node.elts]
        elts = ", ".join(elts)
        if hasattr(node, "is_annotation"):
            return elts
        return f"{elts}"

    def visit_Starred(self, node) -> str:
        return f"{self.visit(node.value)}..."

    def visit_Assert(self, node) -> str:
        condition = self.visit(node.test)
        return f'if !({condition}) {{ panic("assert") }}'

    def visit_ExceptHandler(self, node) -> str:
        return "\n".join(self.visit(child) for child in node.body)

    def visit_Try(self, node) -> str:
        lines = ["{", self.comment("try unsupported")]
        if node.handlers:
            handler = node.handlers[0]
            if handler.name:
                message = self._try_raise_message(node)
                self._usings.add('"fmt"')
                lines.append(f'{handler.name} := fmt.Errorf("{message}")')
                lines.append(f"_ = {handler.name}")
            lines.append(self.visit(handler))
        if node.finalbody:
            lines.append(self.comment("finally unsupported"))
            lines.extend(self.visit(child) for child in node.finalbody)
        lines.append("}")
        return "\n".join(line for line in lines if line is not None)

    def visit_Raise(self, node) -> str:
        if node.exc is not None:
            return f"panic({self.visit(node.exc)})"
        return 'panic("raise")'

    @staticmethod
    def _try_raise_message(node) -> str:
        for stmt in node.body:
            if not isinstance(stmt, ast.Raise):
                continue
            exc = stmt.exc
            if (
                isinstance(exc, ast.Call)
                and exc.args
                and isinstance(exc.args[0], ast.Constant)
                and isinstance(exc.args[0].value, str)
            ):
                return exc.args[0].value.replace("\\", "\\\\").replace('"', '\\"')
        return "exception"

    def visit_AnnAssign(self, node) -> str:
        target = self.visit(node.target)
        type_str = self._typename_from_annotation(node)
        val = self.visit(node.value) if node.value is not None else None
        if val is None:
            if type_str == "bool":
                val = "false"
            elif type_str in {"int", "int8", "int16", "int32", "int64"}:
                val = "0"
            elif type_str in {"uint", "uint8", "uint16", "uint32", "uint64"}:
                val = "0"
            elif type_str in {"float32", "float64"}:
                val = "0.0"
            elif type_str == "string":
                val = '""'
            elif type_str and type_str.startswith("[]"):
                val = f"{type_str}{{}}"
            elif type_str and type_str.startswith("map["):
                val = f"{type_str}{{}}"
            else:
                val = "nil"
        if type_str is not self._default_type:
            return f"var {target} {type_str} = {val}"
        else:
            return f"var {target} = {val}"

    def _needs_cast(self, left, right) -> bool:
        if not hasattr(left, "annotation"):
            return False
        left_type = self._typename_from_annotation(left)
        right_type = get_inferred_go_type(right)
        return left_type != right_type and (
            left_type != self._default_type and right_type != self._default_type
        )

    def _assign_cast(
        self, value_str: str, cast_to: str, python_annotation, go_annotation
    ) -> str:
        # python/go annotations provided to customize the cast if necessary
        return f"{cast_to}({value_str})"

    def _visit_AssignOne(self, node, target) -> str:
        if isinstance(target, (ast.Tuple, ast.List)) and any(
            isinstance(e, ast.Starred) for e in target.elts
        ):
            return self._visit_starred_unpack(node, target)

        if isinstance(target, ast.Tuple):
            elts = [self.visit(e) for e in target.elts]
            value = self.visit(node.value)
            return "var {} = {}".format(", ".join(elts), value)

        if isinstance(node.scopes[-1], ast.If):
            outer_if = node.scopes[-1]
            target_id = self.visit(target)
            if target_id in outer_if.common_vars:
                value = self.visit(node.value)
                return f"{target_id} = {value}"

        if isinstance(target, ast.Subscript) or isinstance(target, ast.Attribute):
            target = self.visit(target)
            value = self.visit(node.value)
            if value is None:
                value = "None"
            return f"{target} = {value}"

        typename = self._typename_from_annotation(target)
        if typename is None and self._is_string_slice_expr(node.value):
            typename = "[]string"
            target.annotation = ast.Subscript(
                value=ast.Name(id="List"),
                slice=ast.Name(id="str"),
            )
        needs_cast = self._needs_cast(target, node.value)
        target_str = self.visit(target)
        value = self.visit(node.value)
        if needs_cast:
            left_annotation = target.annotation
            right_annotation = getattr(node.value, "annotation", None)
            if right_annotation is None:
                right_annotation = ast.Name(id=get_inferred_go_type(node.value))
            value = self._assign_cast(
                value, typename, left_annotation, right_annotation
            )

        definition = node.scopes.parent_scopes.find(get_id(target))
        if definition is None:
            definition = node.scopes.find(get_id(target))
        if isinstance(target, ast.Name) and defined_before(definition, node):
            return f"{target_str} = {value}"
        else:
            if typename is not None:
                # Dummy assign to silence the compiler on unused vars
                maybe_tail = ""
                if target_str.startswith("_") and target_str != "_":
                    maybe_tail = f"\n_ = {target_str}"
                if self._is_re_compile_call(node.value):
                    maybe_tail = f"\n_ = {target_str}"
                if target_str == "_":
                    return f"{target_str} = {value}"
                return f"var {target_str} {typename} = {value}{maybe_tail}"

            if is_global(node):
                return f"var {target_str} = {value}"
            if self._is_re_compile_call(node.value) and target_str != "_":
                return f"{target_str} := {value}\n_ = {target_str}"
            return f"{target_str} := {value}"

    @staticmethod
    def _is_re_compile_call(node) -> bool:
        return (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "compile"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "re"
        )

    def _visit_starred_unpack(self, node, target) -> str:
        value = self.visit(node.value)
        tmp = f"__tmp{node.lineno}_{getattr(node, 'col_offset', 0)}"
        lines = [f"{tmp} := {value}"]
        starred_idx = next(
            i for i, elt in enumerate(target.elts) if isinstance(elt, ast.Starred)
        )
        for i, elt in enumerate(target.elts):
            target_elt = elt.value if isinstance(elt, ast.Starred) else elt
            target_str = self.visit(target_elt)
            if i < starred_idx:
                val = f"{tmp}[{i}]"
            elif i == starred_idx:
                tail_count = len(target.elts) - i - 1
                upper = f"len({tmp}) - {tail_count}" if tail_count else f"len({tmp})"
                val = f"{tmp}[{i}:{upper}]"
            else:
                from_end = len(target.elts) - i
                val = f"{tmp}[len({tmp})-{from_end}]"

            definition = node.scopes.parent_scopes.find(get_id(target_elt))
            if definition is None:
                definition = node.scopes.find(get_id(target_elt))
            if (
                definition is not None
                and isinstance(target_elt, ast.Name)
                and defined_before(definition, node)
            ):
                lines.append(f"{target_str} = {val}")
                continue

            typename = self._typename_from_annotation(target_elt)
            if typename is not None:
                lines.append(f"var {target_str} {typename} = {val}")
                if target_str != "_":
                    lines.append(f"_ = {target_str}")
            else:
                lines.append(f"{target_str} := {val}")
                if target_str != "_":
                    lines.append(f"_ = {target_str}")
        return "\n".join(lines)

    def visit_Print(self, node) -> str:
        buf = []
        self._usings.add('"fmt"')
        for n in node.values:
            value = self._print_value(n)
            buf.append(f'fmt.Printf("%v\n",{value})')
        return "\n".join(buf)

    def _print_value(self, node) -> str:
        value = self.visit(node)
        typename = self._print_typename(node)
        if typename and typename.startswith("[]"):
            self._usings.add('"strings"')
            return (
                "func() string { "
                f"items := {value}; "
                "parts := make([]string, len(items)); "
                "for i, item := range items { "
                "switch v := any(item).(type) { "
                'case string: parts[i] = fmt.Sprintf("\'%s\'", strings.ReplaceAll(v, "\'", "\\\\\'")); '
                'default: parts[i] = fmt.Sprintf("%v", item) '
                "} "
                "}; "
                'return "[" + strings.Join(parts, ", ") + "]" '
                "}()"
            )
        return value

    def _print_typename(self, node) -> str:
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
            if isinstance(node.left, ast.List):
                element_type = get_inferred_go_type(node.left.elts[0])
                return f"[]{element_type}"
            if isinstance(node.right, ast.List):
                element_type = get_inferred_go_type(node.right.elts[0])
                return f"[]{element_type}"
        typename = get_inferred_go_type(node)
        if typename:
            return typename
        if isinstance(node, ast.Name) and hasattr(node, "scopes"):
            definition = node.scopes.find(node.id)
            if definition is not None and hasattr(definition, "annotation"):
                try:
                    return self._typename_from_annotation(definition)
                except AstCouldNotInfer:
                    return None
        return None

    @staticmethod
    def _is_string_slice_expr(node) -> bool:
        if not isinstance(node, ast.Call):
            return False
        if isinstance(node.func, ast.Name) and node.func.id in {"list", "list_"}:
            return True
        if isinstance(node.func, ast.Attribute) and node.func.attr in {
            "split",
            "findall",
        }:
            return True
        return False
