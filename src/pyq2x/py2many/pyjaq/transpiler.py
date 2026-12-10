"""PYQ -> JAQ (JDK 6 source level) emitter.

The backend assumes that the PYQ input stays inside the JAQ surface described
in ``specs/jaq.md``.  Constructs that JAQ cannot express are rejected with a
located error instead of being guessed at.

Java requires a static type for every local, while PYQ normally leaves locals
unannotated.  A small function-local inference pass recovers those types from
annotations, parameters, assignments, loop iterables, and return types; when a
local cannot be recovered the emitter falls back to ``int`` (or ``Object`` for
reference-ish expressions) and emits a warning.
"""

from __future__ import annotations

import ast
import json
import warnings
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

from py2many.analysis import get_id
from py2many.exceptions import AstNotImplementedError, AstTypeNotSupported
from pyq_common import Access, split_access_name

JType = str

# PYQ spelling -> JAQ spelling.  ``u32``/``u64`` only occur in the canonical
# lowering of ``>>>`` and are handled by the shift pattern, never as storage
# types.
_PRIMITIVES: Dict[str, Optional[str]] = {
    "i8": "byte",
    "i16": None,
    "i32": "int",
    "i64": "long",
    "u8": None,
    "u16": "char",
    "u32": None,
    "u64": None,
    "short": None,
    "bool": "boolean",
    "boolean": "boolean",
    "str": "String",
    "float": "double",
    "double": "double",
    "int": "int",
    "long": "long",
    "byte": "byte",
    "char": "char",
    "Any": "Object",
    "bytes": "byte[]",
    "None": "void",
    "void": "void",
}

_CONTAINER_HEADS = frozenset({"List", "Tuple", "Final", "Dict", "Set", "Optional"})

# Names that py2many's shared NamePolicyRewriter may escape (append ``_``)
# because some other target reserves them.
_INTRINSICS = frozenset(
    {
        "Any",
        "Final",
        "List",
        "Dict",
        "Set",
        "Optional",
        "Tuple",
        "abs",
        "bytes",
        "cast",
        "len",
        "print",
        "range",
        "tuple",
        "int",
        "long",
        "byte",
        "char",
        "short",
        "float",
        "double",
        "bool",
        "str",
    }
)

_NUMERIC = frozenset({"byte", "char", "int", "long", "double"})
_INTEGRAL = frozenset({"byte", "char", "int", "long"})
_PRIMITIVE_ARRAYS = {
    "int": "containsInt",
    "long": "containsLong",
    "byte": "containsByte",
    "char": "containsChar",
    "boolean": "containsBoolean",
    "double": "containsDouble",
}

_STRING_METHODS = {
    "lower": "toLowerCase",
    "upper": "toUpperCase",
    "strip": "trim",
    "startswith": "startsWith",
    "endswith": "endsWith",
    "replace": "replace",
    "split": "split",
    "find": "indexOf",
}

_STRING_RETURNING = frozenset({"toLowerCase", "toUpperCase", "trim", "replace"})
_STRING_BOOLEAN = frozenset({"startsWith", "endsWith"})

_JAVA_TYPE_NAMES = frozenset(
    {
        "Boolean",
        "Byte",
        "Character",
        "Double",
        "Float",
        "Integer",
        "Long",
        "Object",
        "Short",
        "String",
        "System",
    }
)

_INT_MIN = -(2**31)
_INT_MAX = 2**31 - 1
_LONG_MIN = -(2**63)
_LONG_MAX = 2**63 - 1


def _intrinsic(name: str) -> str:
    """Undo the shared name policy's escape for known PYQ intrinsics."""
    if name in _INTRINSICS:
        return name
    if name.endswith("_") and name[:-1] in _INTRINSICS:
        return name[:-1]
    return name


def _type_name(name: str) -> str:
    """Normalize a type-ish name (``Any_`` -> ``Any``, ``_Foo`` -> ``Foo``)."""
    _, base = split_access_name(name)
    base = _intrinsic(base)
    return base


def _is_array(typename: Optional[JType]) -> bool:
    return isinstance(typename, str) and typename.endswith("[]")


def _element(typename: JType) -> JType:
    return typename[:-2]


def _array_of(typename: JType) -> JType:
    return f"{typename}[]"


def _promote(left: Optional[JType], right: Optional[JType]) -> Optional[JType]:
    if left is None:
        return right
    if right is None:
        return left
    if left == right:
        return left
    if left == "double" or right == "double":
        return "double"
    if left == "long" or right == "long":
        return "long"
    if left in _NUMERIC and right in _NUMERIC:
        return "int"
    return None


def _fits_int(value: int) -> bool:
    return _INT_MIN <= value <= _INT_MAX


def _access(node) -> Access:
    return getattr(node, "pyq_access", None) or Access.PUBLIC


def _modifier(access: Access, *, top_level: bool = False) -> str:
    if access is Access.PUBLIC:
        return "public "
    if access is Access.PRIVATE and not top_level:
        return "private "
    return ""


def _indent(text: str, levels: int = 1) -> str:
    pad = "  " * levels
    return "\n".join(f"{pad}{line}" if line else line for line in text.splitlines())


def _block(header: str, body: str) -> str:
    if not body:
        return f"{header} {{\n}}"
    return f"{header} {{\n{_indent(body)}\n}}"


class _MethodInfo:
    def __init__(
        self,
        name: str,
        static: bool,
        return_type: JType,
        params: List[Tuple[str, JType, bool]],
        final_params: Set[str],
    ) -> None:
        self.name = name
        self.static = static
        self.return_type = return_type
        self.params = params
        self.final_params = final_params


class _ClassInfo:
    def __init__(self) -> None:
        self.node: ast.ClassDef
        self.name = ""
        self.kind = "class"
        self.access = Access.INTERNAL
        self.bases: List[str] = []
        self.protocols: List[str] = []
        self.fields: Dict[str, JType] = {}
        self.field_final: Dict[str, bool] = {}
        self.field_access: Dict[str, Access] = {}
        self.field_values: Dict[str, Optional[ast.AST]] = {}
        self.field_order: List[str] = []
        self.methods: Dict[str, _MethodInfo] = {}
        self.method_order: List[str] = []
        self.enum_constants: List[Tuple[str, Optional[ast.AST]]] = []
        self.enum_value_type: Optional[JType] = None
        self.dataclass = False


class JavaTranspiler(ast.NodeVisitor):
    """Emit JDK 6 source level Java from the PYQ subset produced by JAQ."""

    NAME = "jaq"
    _main_signature_arg_names: List[str] = []
    _keywords = frozenset()

    def __init__(self) -> None:
        self._rethrow = True
        self._reset_state()

    # ------------------------------------------------------------------
    # framework hooks
    # ------------------------------------------------------------------
    def _reset_state(self) -> None:
        self._class_infos: Dict[str, _ClassInfo] = {}
        self._class_order: List[str] = []
        self._primary: Optional[str] = None
        self._module_constants: Dict[str, Tuple[JType, Optional[ast.AST], Access]] = {}
        self._module: Optional[str] = None
        self._package: Optional[str] = None
        self._usings: Set[str] = set()
        self._external_types: Set[str] = set()
        self._helpers: Dict[str, str] = {}
        self._helper_class = "__JaQHelpers"
        self._env: Dict[str, JType] = {}
        self._declared: Set[str] = set()
        self._final_locals: Set[str] = set()
        self._return_type: JType = "void"
        self._current_class: Optional[_ClassInfo] = None
        self._expected: Optional[JType] = None
        self._throwing: Set[str] = set()

    def set_continue_on_unimplemented(self) -> None:
        self._rethrow = False

    @property
    def extension(self) -> bool:
        return False

    def headers(self, meta=None) -> str:
        return ""

    def features(self) -> str:
        return ""

    def usings(self) -> str:
        """Package declaration and workspace imports for this file."""
        lines = []
        if self._package:
            lines.append(f"package {self._package};")
        lines.extend(f"import {name};" for name in sorted(self._usings))
        return "\n".join(lines) + "\n\n" if lines else ""

    @staticmethod
    def _package_for(filename) -> Optional[str]:
        """Package named by the module's path inside the PYQ tree.

        Directory mode passes paths relative to the PYQ root, so
        ``com/acme/util/Foo.py`` is package ``com.acme.util``.  A flat or
        absolute input path keeps the default package.
        """
        if not filename:
            return None
        path = Path(filename)
        if path.is_absolute() or ".." in path.parts:
            return None
        parts = path.with_suffix("").parts[:-1]
        return ".".join(parts) if parts else None

    @staticmethod
    def _workspace_imports(node: ast.Module) -> Set[str]:
        """Dotted modules imported by the file; typing/ctypes imports are flat."""
        modules: Set[str] = set()
        for stmt in node.body:
            if isinstance(stmt, ast.ImportFrom) and stmt.module:
                if "." in stmt.module:
                    modules.add(stmt.module)
            elif isinstance(stmt, ast.Import):
                modules.update(alias.name for alias in stmt.names if "." in alias.name)
        return modules

    def aliases(self) -> str:
        return ""

    def comment(self, text: str) -> str:
        return f"// {text}"

    # ------------------------------------------------------------------
    # module
    # ------------------------------------------------------------------
    def visit_Module(self, node: ast.Module) -> str:
        self._reset_state()
        filename = getattr(node, "__file__", None)
        self._module = Path(filename).stem if filename else None
        self._package = self._package_for(filename)
        self._usings = self._workspace_imports(node)
        # Types from other modules are referenced by name; only their owning
        # package is new to this file.
        self._external_types = {
            alias.asname or alias.name
            for stmt in node.body
            if isinstance(stmt, ast.ImportFrom) and stmt.module and "." in stmt.module
            for alias in stmt.names
        }

        classes: List[ast.ClassDef] = []
        for stmt in node.body:
            if isinstance(stmt, ast.ClassDef):
                classes.append(stmt)
            elif isinstance(stmt, (ast.Import, ast.ImportFrom)):
                continue
            elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                typename, _ = self._annotation(stmt.annotation, stmt)
                if typename is None:
                    raise AstTypeNotSupported(
                        "module constant needs a JAQ type annotation", stmt
                    )
                self._module_constants[stmt.target.id] = (
                    typename,
                    stmt.value,
                    _access(stmt.target),
                )
            elif (
                isinstance(stmt, ast.Expr)
                and isinstance(stmt.value, ast.Constant)
                and isinstance(stmt.value.value, str)
            ):
                continue
            else:
                self._raise(
                    "top-level statements are not supported by JAQ "
                    "(expected classes and static final constants)",
                    stmt,
                )

        if not classes:
            self._raise("JAQ output requires at least one class", node)

        self._build_class_infos(classes)
        self._throwing = self._find_throwing_functions(classes)

        publics = [
            name
            for name in self._class_order
            if self._class_infos[name].access is Access.PUBLIC
        ]
        if len(publics) > 1:
            self._raise(
                "a JAQ file may contain at most one public class, found: "
                + ", ".join(publics),
                self._class_infos[publics[1]].node,
            )
        if len(publics) == 1:
            public = self._class_infos[publics[0]]
            if self._module and self._module != "test" and public.name != self._module:
                self._raise(
                    f"public class '{public.name}' must be declared in "
                    f"'{public.name}.java' (the input is '{self._module}.py')",
                    public.node,
                )

        self._primary = publics[0] if publics else self._class_order[0]

        parts = [
            self._emit_class(self._class_infos[name], name == self._primary)
            for name in self._class_order
        ]
        if self._helpers:
            parts.append(self._emit_helper_class())
        return "\n\n".join(parts)

    # ------------------------------------------------------------------
    # class analysis
    # ------------------------------------------------------------------
    def _build_class_infos(self, classes: Sequence[ast.ClassDef]) -> None:
        for node in classes:
            if node.name in self._class_infos:
                self._raise(f"duplicate class '{node.name}'", node)
            info = _ClassInfo()
            info.node = node
            info.name = node.name
            info.access = _access(node)
            info.bases = [get_id(base) for base in node.bases if get_id(base)]
            info.dataclass = any(
                _intrinsic(get_id(dec) or "") == "dataclass"
                for dec in node.decorator_list
            )
            if "Protocol" in info.bases:
                info.kind = "interface"
            elif any(base in {"IntEnum", "Enum"} for base in info.bases):
                info.kind = "enum"
            else:
                info.kind = "class"
            self._class_infos[info.name] = info
            self._class_order.append(info.name)

        for name in self._class_order:
            info = self._class_infos[name]
            if info.kind == "class":
                for base in info.bases:
                    target = self._class_infos.get(base)
                    if target is not None and target.kind == "interface":
                        info.protocols.append(base)
                    elif base == "object":
                        continue
                    elif target is not None:
                        self._raise(
                            "class inheritance is not supported in JAQ "
                            f"('{info.name}' extends '{base}')",
                            info.node,
                        )
                    else:
                        self._raise(
                            f"unknown base type '{base}' for class '{info.name}'",
                            info.node,
                        )
            elif info.kind == "interface":
                extra = [base for base in info.bases if base != "Protocol"]
                if extra:
                    self._raise(
                        "interface inheritance is not supported in JAQ", info.node
                    )
            else:
                extra = [
                    base
                    for base in info.bases
                    if base not in {"IntEnum", "Enum", "str"}
                ]
                if extra:
                    self._raise(
                        f"unsupported enum base(s): {', '.join(extra)}", info.node
                    )

        for name in self._class_order:
            info = self._class_infos[name]
            if info.kind == "interface":
                self._collect_interface_members(info)
            elif info.kind == "enum":
                self._collect_enum_members(info)
            else:
                self._collect_class_members(info)

        for name in self._class_order:
            if name in _JAVA_TYPE_NAMES:
                self._raise(
                    f"class name '{name}' collides with a java.lang type",
                    self._class_infos[name].node,
                )

    def _collect_class_members(self, info: _ClassInfo) -> None:
        for stmt in info.node.body:
            if isinstance(stmt, ast.AnnAssign):
                if not isinstance(stmt.target, ast.Name):
                    self._raise("class field must be a simple name", stmt)
                typename, final = self._annotation(stmt.annotation, stmt)
                if typename is None:
                    self._raise(
                        f"cannot infer the type of field '{stmt.target.id}'", stmt
                    )
                name = stmt.target.id
                if name in info.fields:
                    self._raise(f"duplicate field '{name}'", stmt)
                info.fields[name] = typename
                info.field_final[name] = final
                info.field_access[name] = _access(stmt.target)
                info.field_values[name] = stmt.value
                info.field_order.append(name)
            elif isinstance(stmt, ast.FunctionDef):
                self._collect_method(info, stmt)
            elif isinstance(stmt, ast.Pass):
                continue
            elif (
                isinstance(stmt, ast.Expr)
                and isinstance(stmt.value, ast.Constant)
                and isinstance(stmt.value.value, str)
            ):
                continue
            else:
                self._raise(
                    f"unsupported class member '{type(stmt).__name__}' in JAQ",
                    stmt,
                )

    def _collect_interface_members(self, info: _ClassInfo) -> None:
        for stmt in info.node.body:
            if isinstance(stmt, ast.FunctionDef):
                signature = self._signature(info, stmt)
                if signature.name in info.methods:
                    self._raise(f"duplicate method '{signature.name}'", stmt)
                info.methods[signature.name] = signature
                info.method_order.append(signature.name)
                for child in stmt.body:
                    if isinstance(child, ast.Pass):
                        continue
                    if (
                        isinstance(child, ast.Expr)
                        and isinstance(child.value, ast.Constant)
                        and (
                            child.value.value is Ellipsis
                            or isinstance(child.value.value, str)
                        )
                    ):
                        continue
                    self._raise(
                        "interfaces may only contain method signatures in JAQ", child
                    )
            elif isinstance(stmt, ast.Pass):
                continue
            elif (
                isinstance(stmt, ast.Expr)
                and isinstance(stmt.value, ast.Constant)
                and isinstance(stmt.value.value, str)
            ):
                continue
            else:
                self._raise(
                    "interfaces may only contain method signatures in JAQ", stmt
                )

    def _collect_enum_members(self, info: _ClassInfo) -> None:
        has_string = False
        has_values = False
        for stmt in info.node.body:
            if isinstance(stmt, ast.Assign):
                if len(stmt.targets) != 1 or not isinstance(stmt.targets[0], ast.Name):
                    self._raise("enum constants must be simple names", stmt)
                name = stmt.targets[0].id
                value = self._literal_value(stmt.value, stmt)
                if isinstance(value, str):
                    has_string = True
                has_values = True
                info.enum_constants.append((name, stmt.value))
            elif isinstance(stmt, ast.Pass):
                continue
            elif (
                isinstance(stmt, ast.Expr)
                and isinstance(stmt.value, ast.Constant)
                and isinstance(stmt.value.value, str)
            ):
                continue
            else:
                self._raise("enums may only contain literal constants in JAQ", stmt)
        if has_string:
            info.enum_value_type = "String"
        elif has_values:
            info.enum_value_type = "int"

    def _collect_method(self, info: _ClassInfo, fn: ast.FunctionDef) -> None:
        signature = self._signature(info, fn)
        if signature.name in info.methods:
            self._raise(
                f"overloaded or duplicate method '{signature.name}' is not "
                "supported by JAQ",
                fn,
            )
        info.methods[signature.name] = signature
        info.method_order.append(signature.name)

    def _signature(self, info: _ClassInfo, fn: ast.FunctionDef) -> _MethodInfo:
        decorators = [_intrinsic(get_id(dec) or "") for dec in fn.decorator_list]
        unknown = [
            name for name in decorators if name not in {"staticmethod", "dataclass"}
        ]
        if unknown:
            self._raise(f"unsupported method decorator(s): {', '.join(unknown)}", fn)
        static = "staticmethod" in decorators

        args = list(fn.args.args)
        if not static and args and args[0].arg == "self":
            args = args[1:]
        elif not static and fn.name != "__init__":
            self._raise(
                f"instance method '{fn.name}' must take 'self' as its first "
                "parameter",
                fn,
            )

        params: List[Tuple[str, JType, bool]] = []
        final_params: Set[str] = set()
        for arg in args:
            if arg.annotation is None:
                self._raise(
                    f"parameter '{arg.arg}' of '{fn.name}' needs a JAQ type "
                    "annotation",
                    arg,
                )
            typename, final = self._annotation(arg.annotation, arg)
            if typename is None:
                self._raise(f"cannot infer the type of '{arg.arg}'", arg)
            params.append((arg.arg, typename, final))
            if final:
                final_params.add(arg.arg)

        if fn.returns is not None:
            return_type, _ = self._annotation(fn.returns, fn)
            if return_type is None:
                self._raise(f"cannot infer the return type of '{fn.name}'", fn)
        else:
            return_type = self._infer_return_type(info, fn, params)

        return _MethodInfo(fn.name, static, return_type, params, final_params)

    def _infer_return_type(
        self, info: _ClassInfo, fn: ast.FunctionDef, params
    ) -> JType:
        env: Dict[str, JType] = {"self": info.name}
        for name, typename, _ in params:
            env[name] = typename
        env.update(info.fields)
        found: List[JType] = []
        for stmt in ast.walk(fn):
            if isinstance(stmt, ast.Return) and stmt.value is not None:
                inferred = self._infer(stmt.value, env)
                if inferred is not None:
                    found.append(inferred)
        if not found:
            return "void"
        result = found[0]
        for typename in found[1:]:
            result = _promote(result, typename) or result
        return result

    def _annotation(
        self, node: Optional[ast.AST], site: ast.AST
    ) -> Tuple[Optional[JType], bool]:
        if node is None:
            return None, False
        if isinstance(node, ast.Constant):
            if node.value is None:
                return "void", False
            if isinstance(node.value, str):
                return self._named_type(node.value, site), False
            self._raise(f"unsupported type annotation {node.value!r}", site)
        if isinstance(node, ast.Name):
            return self._named_type(node.id, site), False
        if isinstance(node, ast.Attribute):
            return self._named_type(node.attr, site), False
        if isinstance(node, ast.Subscript):
            head = (_type_name(get_id(node.value) or "")).rsplit(".", 1)[-1]
            slice_node = node.slice
            if head == "Final":
                typename, _ = self._annotation(slice_node, site)
                return typename, True
            if head == "List":
                typename, _ = self._annotation(slice_node, site)
                if typename is None:
                    return None, False
                return _array_of(typename), False
            if head == "Tuple":
                if isinstance(slice_node, ast.Tuple):
                    elts = slice_node.elts
                    if (
                        len(elts) == 2
                        and isinstance(elts[1], ast.Constant)
                        and elts[1].value is Ellipsis
                    ):
                        typename, _ = self._annotation(elts[0], site)
                        if typename is None:
                            return None, True
                        return _array_of(typename), True
                    types = [self._annotation(elt, site)[0] for elt in elts]
                    if not types or any(typename is None for typename in types):
                        return None, True
                    if all(typename == types[0] for typename in types):
                        return _array_of(types[0]), True
                    return "Object[]", True
                typename, _ = self._annotation(slice_node, site)
                if typename is None:
                    return None, True
                return _array_of(typename), True
            if head in {"Dict", "Set", "Optional", "Union"}:
                self._raise(f"container type '{head}' is not supported by JAQ", site)
        self._raise(f"unsupported type annotation {ast.dump(node)}", site)

    def _named_type(self, name: str, site: ast.AST) -> JType:
        base = _type_name(name).rsplit(".", 1)[-1]
        if base in _PRIMITIVES:
            mapped = _PRIMITIVES[base]
            if mapped is None:
                self._raise(f"type '{base}' does not exist in JAQ", site)
            return mapped
        info = self._class_infos.get(base)
        if info is not None:
            return info.name
        if base in self._external_types:
            return base
        self._raise(f"unknown type '{base}'", site)

    # ------------------------------------------------------------------
    # throwing-function analysis
    # ------------------------------------------------------------------
    def _find_throwing_functions(self, classes: Sequence[ast.ClassDef]) -> Set[str]:
        direct: Set[str] = set()
        calls: Dict[str, Set[str]] = {}

        for cls in classes:
            for stmt in cls.body:
                if not isinstance(stmt, ast.FunctionDef):
                    continue
                fn_calls: Set[str] = set()
                raises = False
                for child in ast.walk(stmt):
                    if isinstance(child, ast.Raise):
                        raises = True
                    elif isinstance(child, ast.Call):
                        if isinstance(child.func, ast.Name):
                            fn_calls.add(child.func.id)
                        elif isinstance(child.func, ast.Attribute):
                            fn_calls.add(child.func.attr)
                calls[stmt.name] = fn_calls
                if raises:
                    direct.add(stmt.name)

        throwing = set(direct)
        changed = True
        while changed:
            changed = False
            throwing_constructors = {
                name
                for name, info in self._class_infos.items()
                if "__init__" in info.methods and "__init__" in throwing
            }
            for name, called in calls.items():
                if name in throwing:
                    continue
                if (called & throwing) or (called & throwing_constructors):
                    throwing.add(name)
                    changed = True
        return throwing

    # ------------------------------------------------------------------
    # class emission
    # ------------------------------------------------------------------
    def _emit_class(self, info: _ClassInfo, include_constants: bool) -> str:
        if info.kind == "enum":
            return self._emit_enum(info, include_constants)
        if info.kind == "interface":
            return self._emit_interface(info, include_constants)
        return self._emit_plain_class(info, include_constants)

    def _emit_plain_class(self, info: _ClassInfo, include_constants: bool) -> str:
        previous = self._current_class
        self._current_class = info
        try:
            header = _modifier(info.access, top_level=True) + f"class {info.name}"
            if info.protocols:
                header += " implements " + ", ".join(info.protocols)

            parts: List[str] = []
            if include_constants:
                parts.extend(self._emit_module_constants())
            for name in info.field_order:
                parts.append(self._emit_field(info, name))
            for name in info.method_order:
                parts.append(self._emit_method(info, info.methods[name]))
            body = "\n\n".join(part for part in parts if part)
            return _block(header, body)
        finally:
            self._current_class = previous

    def _emit_module_constants(self) -> List[str]:
        lines = []
        for name, (typename, value, access) in self._module_constants.items():
            modifier = _modifier(access)
            if (
                self._current_class is not None
                and self._current_class.kind == "interface"
            ):
                # Interface fields are implicitly public static final.
                modifier = ""
            rendered = "static final"
            if value is None:
                self._raise(f"module constant '{name}' needs an initializer", value)
            expr = self._expr(value, typename)
            lines.append(f"{modifier}{rendered} {typename} {name} = {expr};")
        return lines

    def _emit_field(self, info: _ClassInfo, name: str) -> str:
        typename = info.fields[name]
        access = info.field_access[name]
        modifier = _modifier(access)
        final = "final " if info.field_final[name] else ""
        value = info.field_values[name]
        if value is None:
            return f"{modifier}{final}{typename} {name};"
        return f"{modifier}{final}{typename} {name} = {self._expr(value, typename)};"

    def _emit_interface(self, info: _ClassInfo, include_constants: bool) -> str:
        previous = self._current_class
        self._current_class = info
        try:
            header = _modifier(info.access, top_level=True) + f"interface {info.name}"
            parts: List[str] = []
            if include_constants:
                parts.extend(self._emit_module_constants())
            for name in info.method_order:
                parts.append(self._emit_interface_method(info, info.methods[name]))
            return _block(header, "\n\n".join(parts))
        finally:
            self._current_class = previous

    def _emit_interface_method(self, info: _ClassInfo, signature: _MethodInfo) -> str:
        params = self._render_params(signature, interface=True)
        throws = self._throws(signature)
        return f"{signature.return_type} {signature.name}({params}){throws};"

    def _emit_enum(self, info: _ClassInfo, include_constants: bool) -> str:
        previous = self._current_class
        self._current_class = info
        try:
            header = _modifier(info.access, top_level=True) + f"enum {info.name}"
            if not info.enum_constants:
                return _block(header, "")

            value_type = info.enum_value_type or "int"
            constants = []
            for name, value in info.enum_constants:
                rendered = self._expr(value, value_type)
                constants.append(f"{name}({rendered})")
            parts: List[str] = []
            if include_constants:
                parts.extend(self._emit_module_constants())
            parts.append(f"final {value_type} value;")
            parts.append(
                _block(
                    f"{info.name}({value_type} value)",
                    "this.value = value;",
                )
            )
            body = ",\n".join(constants) + ";\n\n" + "\n\n".join(parts)
            return _block(header, body)
        finally:
            self._current_class = previous

    # ------------------------------------------------------------------
    # method emission
    # ------------------------------------------------------------------
    def _render_params(self, signature: _MethodInfo, *, interface: bool = False) -> str:
        rendered = []
        for name, typename, final in signature.params:
            prefix = "final " if final and not interface else ""
            rendered.append(f"{prefix}{typename} {name}")
        return ", ".join(rendered)

    def _throws(self, signature: _MethodInfo) -> str:
        return " throws Exception" if signature.name in self._throwing else ""

    def _emit_method(self, info: _ClassInfo, signature: _MethodInfo) -> str:
        node = self._find_function(info, signature.name)
        is_constructor = signature.name == "__init__"
        access = _access(node)
        modifier = _modifier(access)

        params = self._render_params(signature)
        throws = self._throws(signature)
        if is_constructor:
            header = f"{modifier}{info.name}({params}){throws}"
        else:
            static = "static " if signature.static else ""
            header = (
                f"{modifier}{static}{signature.return_type} "
                f"{signature.name}({params}){throws}"
            )

        env, finals = self._infer_function_locals(info, node, signature)
        previous_env = self._env
        previous_declared = self._declared
        previous_finals = self._final_locals
        previous_return = self._return_type
        self._env = env
        self._final_locals = finals
        self._declared = {name for name, _, _ in signature.params}
        if not signature.static:
            self._declared.add("self")
        self._return_type = "void" if is_constructor else signature.return_type
        try:
            body = self._emit_statements(node.body, skip_docstring=True)
        finally:
            self._env = previous_env
            self._declared = previous_declared
            self._final_locals = previous_finals
            self._return_type = previous_return
        return _block(header, body)

    def _find_function(self, info: _ClassInfo, name: str) -> ast.FunctionDef:
        for stmt in info.node.body:
            if isinstance(stmt, ast.FunctionDef) and stmt.name == name:
                return stmt
        raise AssertionError(f"missing function {name}")

    # ------------------------------------------------------------------
    # local type inference
    # ------------------------------------------------------------------
    def _infer_function_locals(
        self, info: _ClassInfo, fn: ast.FunctionDef, signature: _MethodInfo
    ) -> Tuple[Dict[str, JType], Set[str]]:
        env: Dict[str, JType] = {"self": info.name}
        finals: Set[str] = set()
        for name, typename, final in signature.params:
            env[name] = typename
            if final:
                finals.add(name)
        env.update(info.fields)

        assigns: List[Tuple[str, ast.AST]] = []
        annotated: List[str] = []
        bare: List[str] = []
        loop_targets: List[Tuple[str, ast.AST]] = []
        augs: List[Tuple[str, ast.AST]] = []
        returns: List[ast.AST] = []

        owner = self

        class Collector(ast.NodeVisitor):
            def visit_FunctionDef(self, node):  # noqa: N802
                return

            def visit_AsyncFunctionDef(self, node):  # noqa: N802
                return

            def visit_ClassDef(self, node):  # noqa: N802
                return

            def visit_Lambda(self, node):  # noqa: N802
                return

            def visit_AnnAssign(self, node):  # noqa: N802
                if isinstance(node.target, ast.Name):
                    name = node.target.id
                    typename, final = owner._annotation(node.annotation, node)
                    env.setdefault(name, typename)
                    annotated.append(name)
                    if final:
                        finals.add(name)
                    if node.value is not None:
                        assigns.append((name, node.value))
                else:
                    self.visit(node.target)
                if node.value is not None:
                    self.visit(node.value)

            def visit_Assign(self, node):  # noqa: N802
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        name = target.id
                        env.setdefault(name, None)
                        assigns.append((name, node.value))
                    else:
                        self.visit(target)
                self.visit(node.value)

            def visit_For(self, node):  # noqa: N802
                if isinstance(node.target, ast.Name):
                    name = node.target.id
                    env.setdefault(name, None)
                    loop_targets.append((name, node.iter))
                else:
                    self.visit(node.target)
                self.visit(node.iter)
                for stmt in node.body:
                    self.visit(stmt)

            def visit_Expr(self, node):  # noqa: N802
                if isinstance(node.value, ast.Name):
                    name = node.value.id
                    env.setdefault(name, None)
                    bare.append(name)
                else:
                    self.visit(node.value)

            def visit_Return(self, node):  # noqa: N802
                if node.value is not None:
                    returns.append(node.value)
                    self.visit(node.value)

            def visit_AugAssign(self, node):  # noqa: N802
                if isinstance(node.target, ast.Name):
                    name = node.target.id
                    env.setdefault(name, None)
                    augs.append((name, node.value))
                else:
                    self.visit(node.target)
                self.visit(node.value)

        for stmt in fn.body:
            Collector().visit(stmt)

        class Propagate(ast.NodeVisitor):
            def visit_BinOp(self, node):  # noqa: N802
                _propagate_pair(owner, env, node.left, node.right)
                self.generic_visit(node)

            def visit_Compare(self, node):  # noqa: N802
                operands = [node.left, *node.comparators]
                for left, right in zip(operands, operands[1:]):
                    _propagate_pair(owner, env, left, right)
                self.generic_visit(node)

            def visit_For(self, node):  # noqa: N802
                self.generic_visit(node)

        def _propagate_pair(owner, env, left, right):
            left_type = owner._infer(left, env)
            right_type = owner._infer(right, env)
            if isinstance(left, ast.Name) and env.get(left.id) is None:
                if right_type is not None and right_type not in {"void", "boolean"}:
                    env[left.id] = right_type
            if isinstance(right, ast.Name) and env.get(right.id) is None:
                if left_type is not None and left_type not in {"void", "boolean"}:
                    env[right.id] = left_type

        return_type = "void" if signature.name == "__init__" else signature.return_type
        for _ in range(8):
            changed = False
            for name, rhs in assigns:
                current = env.get(name)
                if current is None:
                    inferred = self._infer(rhs, env)
                    if inferred is not None:
                        env[name] = inferred
                        changed = True
                elif isinstance(rhs, ast.Name) and env.get(rhs.id) is None:
                    env[rhs.id] = current
                    changed = True
            for name, iterable in loop_targets:
                if env.get(name) is None:
                    if (
                        isinstance(iterable, ast.Call)
                        and _intrinsic(get_id(iterable.func) or "") == "range"
                    ):
                        env[name] = "int"
                        changed = True
                        continue
                    inferred = self._infer(iterable, env)
                    if inferred is not None and _is_array(inferred):
                        env[name] = _element(inferred)
                        changed = True
            for name, value in augs:
                if env.get(name) is None:
                    inferred = self._infer(value, env)
                    if inferred is not None and inferred not in {"void", "boolean"}:
                        env[name] = inferred
                        changed = True
            if return_type not in {"void", None}:
                for expr in returns:
                    if isinstance(expr, ast.Name) and env.get(expr.id) is None:
                        env[expr.id] = return_type
                        changed = True
            Propagate().visit(fn)
            if not changed:
                break

        for name in list(env):
            if env[name] is not None:
                continue
            if name in annotated and any(name == item for item, _ in assigns):
                inferred = None
                for item, rhs in assigns:
                    if item == name:
                        inferred = self._infer(rhs, env)
                        if inferred is not None:
                            break
                env[name] = inferred or "int"
            elif name in bare and any(name == item for item, _ in assigns):
                inferred = None
                for item, rhs in assigns:
                    if item == name:
                        inferred = self._infer(rhs, env)
                        if inferred is not None:
                            break
                env[name] = inferred or "int"
            else:
                env[name] = "int"
            if name not in {"self", "_"}:
                warnings.warn(
                    f"jaq backend could not infer the type of '{name}' in "
                    f"'{fn.name}'; assuming {env[name]}",
                    stacklevel=2,
                )
        return env, finals

    # ------------------------------------------------------------------
    # statements
    # ------------------------------------------------------------------
    def _emit_statements(self, statements, *, skip_docstring: bool = False) -> str:
        rendered: List[str] = []
        for index, stmt in enumerate(statements):
            if (
                skip_docstring
                and index == 0
                and isinstance(stmt, ast.Expr)
                and isinstance(stmt.value, ast.Constant)
                and isinstance(stmt.value.value, str)
            ):
                continue
            text = self.visit(stmt)
            if text:
                rendered.append(text)
        return "\n".join(rendered)

    def visit_If(self, node: ast.If) -> str:
        lines = [
            _block(f"if ({self._expr(node.test)})", self._emit_statements(node.body))
        ]
        if node.orelse:
            if len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
                nested = self.visit(node.orelse[0])
                lines.append("else " + nested)
            else:
                lines.append(_block("else", self._emit_statements(node.orelse)))
        return "\n".join(lines)

    def visit_While(self, node: ast.While) -> str:
        return _block(
            f"while ({self._expr(node.test)})", self._emit_statements(node.body)
        )

    def visit_For(self, node: ast.For) -> str:
        if not isinstance(node.target, ast.Name):
            self._raise("tuple targets in for loops are not supported by JAQ", node)
        target = node.target.id

        iterable = node.iter
        if (
            isinstance(iterable, ast.Call)
            and _intrinsic(get_id(iterable.func) or "") == "range"
        ):
            return self._emit_range_for(node, target)

        typename = self._infer(iterable, self._env)
        if typename is None or not _is_array(typename):
            self._raise(
                f"cannot iterate over '{ast.unparse(iterable)}' without a JAQ "
                "array type",
                node,
            )
        element = _element(typename)
        self._env.setdefault(target, element)
        self._declared.add(target)
        old_env = self._env.get(target)
        self._env[target] = element
        try:
            body = self._emit_statements(node.body)
        finally:
            if old_env is None:
                self._env.pop(target, None)
            else:
                self._env[target] = old_env
        return _block(f"for ({element} {target} : {self._expr(iterable)})", body)

    def _emit_range_for(self, node: ast.For, target: str) -> str:
        call = node.iter
        args = list(call.args)
        if any(isinstance(arg, ast.Starred) for arg in args):
            self._raise("starred range arguments are not supported", node)
        if len(args) == 1:
            start, stop, step = ast.Constant(0), args[0], ast.Constant(1)
        elif len(args) == 2:
            start, stop = args
            step = ast.Constant(1)
        elif len(args) == 3:
            start, stop, step = args
        else:
            self._raise("range() expects one to three arguments", node)

        loop_name = target
        if loop_name == "_":
            loop_name = "__i"
            if loop_name in self._declared:
                index = 1
                while f"__i{index}" in self._declared:
                    index += 1
                loop_name = f"__i{index}"
        self._env.setdefault(loop_name, "int")
        self._declared.add(loop_name)

        step_value = None
        if isinstance(step, ast.Constant) and isinstance(step.value, int):
            step_value = step.value
        if step_value is not None and step_value < 0:
            condition = f"{loop_name} > {self._expr(stop)}"
            update = (
                f"{loop_name}--"
                if step_value == -1
                else f"{loop_name} -= {-step_value}"
            )
        elif step_value == 1:
            condition = f"{loop_name} < {self._expr(stop)}"
            update = f"{loop_name}++"
        else:
            condition = f"{loop_name} < {self._expr(stop)}"
            update = f"{loop_name} += {self._expr(step)}"
        header = (
            f"for (int {loop_name} = {self._expr(start)}; " f"{condition}; {update})"
        )
        return _block(header, self._emit_statements(node.body))

    def visit_Break(self, node: ast.Break) -> str:
        return "break;"

    def visit_Continue(self, node: ast.Continue) -> str:
        return "continue;"

    def visit_Pass(self, node: ast.Pass) -> str:
        return ""

    def visit_Return(self, node: ast.Return) -> str:
        if node.value is None:
            return "return;"
        if self._return_type == "void":
            self._raise("cannot return a value from a void method", node)
        return f"return {self._expr(node.value, self._return_type)};"

    def visit_Assign(self, node: ast.Assign) -> str:
        return "\n".join(
            self._assign_one(target, node.value, node) for target in node.targets
        )

    def _assign_one(self, target, value, site) -> str:
        if isinstance(target, ast.Name):
            name = target.id
            if name in self._declared:
                if name in self._final_locals:
                    self._raise(f"cannot assign to final binding '{name}'", site)
                return f"{name} = {self._expr(value, self._env.get(name))};"
            typename = self._env.get(name) or self._infer(value, self._env)
            if typename is None:
                typename = "int"
            self._declared.add(name)
            self._env[name] = typename
            final = "final " if name in self._final_locals else ""
            return f"{final}{typename} {name} = {self._expr(value, typename)};"
        if isinstance(target, ast.Subscript):
            if isinstance(target.slice, ast.Slice):
                self._raise("slice assignment is not supported by JAQ", site)
            self._reject_final_write(target.value, site)
            base = self._receiver(target.value)
            index = self._expr(target.slice)
            return f"{base}[{index}] = {self._expr(value)};"
        if isinstance(target, ast.Attribute):
            self._reject_final_write(target.value, site)
            if isinstance(target.value, ast.Name) and target.value.id == "self":
                if (
                    self._current_class is not None
                    and self._current_class.field_final.get(target.attr)
                ):
                    self._raise(f"cannot assign to final field '{target.attr}'", site)
                receiver = "this"
            else:
                receiver = self._receiver(target.value)
            return f"{receiver}.{target.attr} = {self._expr(value)};"
        self._raise("unsupported assignment target for JAQ", site)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> str:
        if not isinstance(node.target, ast.Name):
            self._raise("annotated assignment must target a simple name", node)
        name = node.target.id
        typename, final = self._annotation(node.annotation, node)
        if typename is None:
            self._raise(f"cannot infer the type of '{name}'", node)
        self._env[name] = typename
        self._declared.add(name)
        if final:
            self._final_locals.add(name)
        prefix = "final " if name in self._final_locals else ""
        if node.value is None:
            return f"{prefix}{typename} {name};"
        return f"{prefix}{typename} {name} = {self._expr(node.value, typename)};"

    def visit_AugAssign(self, node: ast.AugAssign) -> str:
        if isinstance(node.target, ast.Name):
            name = node.target.id
            if name not in self._declared:
                self._raise(f"augmented assignment to undeclared '{name}'", node)
            if name in self._final_locals:
                self._raise(f"cannot assign to final binding '{name}'", node)
            target = name
        elif isinstance(node.target, ast.Subscript):
            if isinstance(node.target.slice, ast.Slice):
                self._raise("slice assignment is not supported by JAQ", node)
            self._reject_final_write(node.target.value, node)
            target = (
                f"{self._receiver(node.target.value)}"
                f"[{self._expr(node.target.slice)}]"
            )
        elif isinstance(node.target, ast.Attribute):
            self._reject_final_write(node.target.value, node)
            if (
                isinstance(node.target.value, ast.Name)
                and node.target.value.id == "self"
            ):
                if (
                    self._current_class is not None
                    and self._current_class.field_final.get(node.target.attr)
                ):
                    self._raise(
                        f"cannot assign to final field '{node.target.attr}'", node
                    )
                target = f"this.{node.target.attr}"
            else:
                target = f"{self._receiver(node.target.value)}.{node.target.attr}"
        else:
            self._raise("unsupported augmented assignment target", node)
        op = self._binary_operator(node.op, node)
        return f"{target} {op}= {self._expr(node.value)};"

    def visit_Expr(self, node: ast.Expr) -> str:
        if isinstance(node.value, ast.Constant):
            if node.value.value is Ellipsis:
                return ""
            if isinstance(node.value.value, str):
                return ""
        if isinstance(node.value, ast.Name):
            name = node.value.id
            if name in self._declared:
                return ""
            typename = self._env.get(name) or "int"
            self._env[name] = typename
            self._declared.add(name)
            return f"{typename} {name};"
        return f"{self._expr(node.value)};"

    def visit_Raise(self, node: ast.Raise) -> str:
        if node.exc is None:
            self._raise("bare raise is not supported by JAQ", node)
        if isinstance(node.exc, ast.Call):
            name = _intrinsic(get_id(node.exc.func) or "")
            args = ", ".join(self._expr(arg) for arg in node.exc.args)
            return f"throw new {name}({args});"
        if isinstance(node.exc, ast.Name):
            return f"throw new {node.exc.id}();"
        self._raise("unsupported raise expression in JAQ", node)

    def visit_Try(self, node: ast.Try) -> str:
        lines = [_block("try", self._emit_statements(node.body))]
        for handler in node.handlers:
            if handler.type is None:
                name = handler.name or "e"
                lines.append(
                    _block(
                        f"catch (Exception {name})", self._emit_statements(handler.body)
                    )
                )
                continue
            typename = get_id(handler.type) or ""
            if typename not in {"Exception", "RuntimeException"}:
                self._raise(
                    f"unsupported catch type '{typename}' (JAQ supports "
                    "Exception and RuntimeException)",
                    handler,
                )
            name = handler.name or "e"
            lines.append(
                _block(
                    f"catch ({typename} {name})", self._emit_statements(handler.body)
                )
            )
        if node.orelse:
            self._raise("try/else is not supported by JAQ", node)
        if node.finalbody:
            lines.append(_block("finally", self._emit_statements(node.finalbody)))
        if len(lines) == 1:
            self._raise("try must have a catch or finally clause", node)
        return "\n".join(lines)

    def visit_Assert(self, node: ast.Assert) -> str:
        if node.msg is not None:
            return f"assert {self._expr(node.test)} : {self._expr(node.msg)};"
        return f"assert {self._expr(node.test)};"

    def visit_Global(self, node) -> str:
        self._raise("global statements are not supported by JAQ", node)

    def visit_Nonlocal(self, node) -> str:
        self._raise("nonlocal statements are not supported by JAQ", node)

    # ------------------------------------------------------------------
    # expressions
    # ------------------------------------------------------------------
    def _expr(self, node: ast.AST, expected: Optional[JType] = None) -> str:
        previous = self._expected
        self._expected = expected
        try:
            return self.visit(node)
        finally:
            self._expected = previous

    def _receiver(self, node: ast.AST) -> str:
        text = self._expr(node)
        if isinstance(
            node, (ast.Name, ast.Attribute, ast.Subscript, ast.Call, ast.Constant)
        ):
            return text
        return f"({text})"

    def visit_Constant(self, node: ast.Constant) -> str:
        value = node.value
        if value is None:
            return "null"
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, int):
            return self._int_literal(value, node)
        if isinstance(value, float):
            if value != value or value in (float("inf"), float("-inf")):
                self._raise("non-finite floating point literals are not JAQ", node)
            text = repr(value)
            if "." not in text and "e" not in text and "E" not in text:
                text += ".0"
            return text
        if isinstance(value, str):
            return json.dumps(value)
        if isinstance(value, bytes):
            return "new byte[] {" + ", ".join(str(byte) for byte in value) + "}"
        self._raise(f"unsupported literal {value!r}", node)

    def _int_literal(self, value: int, node: ast.AST) -> str:
        if _fits_int(value):
            return str(value)
        if _LONG_MIN <= value <= _LONG_MAX:
            return f"{value}L"
        self._raise(f"integer literal {value} does not fit in a JAQ long", node)

    def visit_Name(self, node: ast.Name) -> str:
        name = node.id
        if name == "self":
            return "this"
        if name in self._module_constants and name not in self._declared:
            return f"{self._primary}.{name}"
        return name

    def visit_Attribute(self, node: ast.Attribute) -> str:
        if isinstance(node.value, ast.Name) and node.value.id == "self":
            receiver = "this"
        else:
            receiver = self._receiver(node.value)
        receiver_type = self._infer(node.value, self._env)
        info = self._class_infos.get(receiver_type) if receiver_type else None
        if info is not None and info.kind == "enum":
            if node.attr == "name":
                return f"{receiver}.name()"
            if node.attr == "value":
                return f"{receiver}.value"
        return f"{receiver}.{node.attr}"

    def visit_Subscript(self, node: ast.Subscript) -> str:
        if isinstance(node.slice, ast.Slice):
            return self._visit_slice(node)
        base = self._receiver(node.value)
        index = self._expr(node.slice)
        return f"{base}[{index}]"

    def _visit_slice(self, node: ast.Subscript) -> str:
        """Lower a restricted PYQ array slice to a Java array copy.

        JAQ supports only ``a[:]`` (clone) and ``a[lo:hi]`` with both bounds.
        Step slices and half-open slices are rejected; bounds are assumed
        non-negative and ordered as documented in ``specs/pyq.md``.
        """
        slice_node = node.slice
        container = self._infer(node.value, self._env)
        if not _is_array(container):
            self._raise("slicing is only supported for array values in JAQ", node)
        if slice_node.step is not None:
            self._raise("slice steps are not supported by JAQ", node)
        if slice_node.lower is None and slice_node.upper is None:
            return f"{self._receiver(node.value)}.clone()"
        if slice_node.lower is None or slice_node.upper is None:
            self._raise(
                "JAQ slices require both bounds or neither (use a[:] to clone)",
                node,
            )
        for bound in (slice_node.lower, slice_node.upper):
            if self._is_negative_literal(bound):
                self._raise("negative slice bounds are not supported by JAQ", node)
        lower = self._expr(slice_node.lower, "int")
        upper = self._expr(slice_node.upper, "int")
        base = self._receiver(node.value)
        return f"java.util.Arrays.copyOfRange({base}, {lower}, {upper})"

    @staticmethod
    def _is_negative_literal(node: ast.AST) -> bool:
        return (
            isinstance(node, ast.UnaryOp)
            and isinstance(node.op, ast.USub)
            and isinstance(node.operand, ast.Constant)
            and isinstance(node.operand.value, int)
            and not isinstance(node.operand.value, bool)
        )

    def visit_Call(self, node: ast.Call) -> str:
        if node.keywords:
            return self._visit_keyword_call(node)

        function = node.func
        if isinstance(function, ast.Name):
            name = _intrinsic(function.id)
            if name == "cast":
                return self._visit_cast(node)
            if name == "len":
                return self._visit_len(node)
            if name == "print":
                return self._visit_print(node)
            if name == "bytes":
                return self._visit_bytes(node)
            if name == "tuple":
                return self._visit_tuple_call(node)
            if name == "abs":
                if len(node.args) != 1:
                    self._raise("abs() expects one argument", node)
                return f"Math.abs({self._expr(node.args[0])})"
            if function.id in self._class_infos:
                info = self._class_infos[function.id]
                if info.kind == "enum":
                    self._raise("JAQ enums cannot be instantiated", node)
                args, _ = self._render_args(node, info.methods.get("__init__"))
                return f"new {info.name}({args})"
            if function.id in self._external_types:
                # A class from another package: the import supplies the name.
                args, _ = self._render_args(node, None)
                return f"new {function.id}({args})"
            if function.id in {"Exception", "RuntimeException"}:
                args = ", ".join(self._expr(arg) for arg in node.args)
                return f"new {function.id}({args})"
            signature = (
                self._current_class.methods.get(function.id)
                if self._current_class is not None
                else None
            )
            if signature is not None:
                args, _ = self._render_args(node, signature)
                return f"{function.id}({args})"
            self._raise(
                f"cannot resolve call to '{function.id}'; JAQ has no top-level "
                "functions",
                node,
            )

        if isinstance(function, ast.Attribute):
            receiver = function.value
            method = function.attr
            receiver_type = self._infer(receiver, self._env)
            info = self._class_infos.get(receiver_type) if receiver_type else None
            if info is not None:
                signature = info.methods.get(method)
                args, _ = self._render_args(node, signature)
                return f"{self._expr(receiver)}.{method}({args})"
            if receiver_type == "String" and method in _STRING_METHODS:
                args, _ = self._render_args(node, None)
                return f"{self._expr(receiver)}.{_STRING_METHODS[method]}({args})"
            args, _ = self._render_args(node, None)
            return f"{self._expr(receiver)}.{method}({args})"

        self._raise("unsupported call target in JAQ", node)

    def _render_args(
        self, node: ast.Call, signature: Optional[_MethodInfo]
    ) -> Tuple[str, List[JType]]:
        expected: List[Optional[JType]] = [None] * len(node.args)
        if signature is not None:
            for index, arg in enumerate(node.args):
                if index < len(signature.params):
                    expected[index] = signature.params[index][1]
        rendered = [
            self._expr(arg, expected[index]) for index, arg in enumerate(node.args)
        ]
        return ", ".join(rendered), [item for item in expected if item is not None]

    def _visit_keyword_call(self, node: ast.Call) -> str:
        function = node.func
        if isinstance(function, ast.Name) and _intrinsic(function.id) == "print":
            keywords = {kw.arg: kw.value for kw in node.keywords}
            end = keywords.get("end")
            sep = keywords.get("sep")
            if end is not None and not (
                isinstance(end, ast.Constant) and end.value == ""
            ):
                self._raise("print(end=...) other than '' is not supported", node)
            if sep is not None and not isinstance(sep, ast.Constant):
                self._raise("print(sep=...) needs a literal separator", node)
            separator = '" "'
            if sep is not None:
                separator = json.dumps(sep.value)
            args = [self._expr(arg) for arg in node.args]
            stream = "print" if end is not None else "println"
            if not args:
                return f"System.out.{stream}()"
            joined = f" + {separator} + ".join(args)
            return f"System.out.{stream}({joined})"
        self._raise("keyword arguments are not supported by JAQ", node)

    def _visit_cast(self, node: ast.Call) -> str:
        if len(node.args) != 2:
            self._raise("typing.cast expects two arguments", node)
        target_node = node.args[0]
        raw = _type_name(get_id(target_node) or "").rsplit(".", 1)[-1]

        # ``>>>`` is represented as cast(i32, cast(u32, x) >> n).  Recognize
        # that canonical form and emit a native logical shift.
        if raw in {"i32", "i64"}:
            shifted = self._unsigned_shift(node, _PRIMITIVES[raw] or raw)
            if shifted is not None:
                return shifted

        if raw in {"u32", "u64", "u8"}:
            self._raise(
                f"unsigned type '{raw}' only appears inside a lowered '>>>'; "
                "it has no JAQ storage type",
                node,
            )
        typename, _ = self._annotation(target_node, node)
        if typename is None:
            self._raise("cannot resolve cast target type", node)
        if raw in {"Any", "Object", "object"} or typename == "Object":
            self._raise(
                "casts to Any/Object are not supported by JAQ (no boxing)",
                node,
            )
        value = self._expr(node.args[1], typename)
        return f"(({typename}) ({value}))"

    def _unsigned_shift(self, node: ast.Call, target: str) -> Optional[str]:
        inner = node.args[1]
        if not (
            isinstance(inner, ast.BinOp)
            and isinstance(inner.op, ast.RShift)
            and isinstance(inner.left, ast.Call)
            and isinstance(inner.left.func, ast.Name)
            and _intrinsic(inner.left.func.id) == "cast"
            and len(inner.left.args) == 2
        ):
            return None
        unsigned = _type_name(get_id(inner.left.args[0]) or "").rsplit(".", 1)[-1]
        if unsigned not in {"u32", "u64"}:
            return None
        value = self._expr(inner.left.args[1])
        count = self._expr(inner.right)
        return f"(({target}) (({value}) >>> ({count})))"

    def _visit_len(self, node: ast.Call) -> str:
        if len(node.args) != 1:
            self._raise("len() expects one argument", node)
        argument = node.args[0]
        typename = self._infer(argument, self._env)
        if typename == "String":
            return f"({self._expr(argument)}).length()"
        return f"({self._expr(argument)}).length"

    def _visit_print(self, node: ast.Call) -> str:
        if len(node.args) == 1 and self._is_bool_print_wrapper(node.args[0]):
            # py2many's shared PrintBoolRewriter turns ``print(bool)`` into
            # ``print('True' if cond else 'False')`` for Python-style output.
            # JAQ's System.out.println already prints true/false, so undo it.
            return f"System.out.println({self._expr(node.args[0].test)})"
        args = [self._expr(arg) for arg in node.args]
        if not args:
            return "System.out.println()"
        joined = ' + " " + '.join(args)
        return f"System.out.println({joined})"

    def _is_bool_print_wrapper(self, node: ast.AST) -> bool:
        if not isinstance(node, ast.IfExp):
            return False
        body = node.body
        orelse = node.orelse
        if not (isinstance(body, ast.Constant) and isinstance(orelse, ast.Constant)):
            return False
        if (body.value, orelse.value) not in {
            ("True", "False"),
            ("true", "false"),
        }:
            return False
        return self._infer(node.test, self._env) == "boolean"

    def _visit_bytes(self, node: ast.Call) -> str:
        if len(node.args) != 1:
            self._raise("bytes() expects one argument", node)
        argument = node.args[0]
        if isinstance(argument, (ast.List, ast.Tuple)):
            values = ", ".join(self._expr(elt) for elt in argument.elts)
            return f"new byte[] {{{values}}}"
        if isinstance(argument, ast.Subscript) and isinstance(
            argument.slice, ast.Slice
        ):
            return self._expr(argument)
        self._raise("bytes() requires a literal byte sequence", node)

    def _visit_tuple_call(self, node: ast.Call) -> str:
        if len(node.args) != 1:
            self._raise("tuple() expects one argument", node)
        argument = node.args[0]
        if isinstance(argument, ast.ListComp):
            return self._array_comprehension(argument)
        if isinstance(argument, (ast.List, ast.Tuple)):
            return self._array_literal(argument.elts)
        if isinstance(argument, ast.Subscript) and isinstance(
            argument.slice, ast.Slice
        ):
            return self._expr(argument)
        self._raise("tuple() requires a list or tuple literal", node)

    def _array_literal(self, elts: Sequence[ast.AST]) -> str:
        expected = self._expected
        typename = expected if _is_array(expected) else None
        if typename is None:
            inferred = self._infer_sequence(elts)
            typename = inferred or "Object[]"
        element = _element(typename)
        if not elts:
            return f"new {element}[0]"
        rendered = ", ".join(self._expr(elt, element) for elt in elts)
        return f"new {typename} {{{rendered}}}"

    def _array_comprehension(self, node: ast.ListComp) -> str:
        expected = self._expected
        typename = expected if _is_array(expected) else "int[]"
        element = _element(typename)
        if element != "Object" and element != "int":
            self._raise(
                "array comprehensions can only zero-initialize int or Object "
                "arrays in JAQ",
                node,
            )
        if (
            len(node.generators) != 1
            or node.generators[0].ifs
            or not isinstance(node.generators[0].target, ast.Name)
        ):
            self._raise("unsupported array comprehension in JAQ", node)
        generator = node.generators[0]
        iterable = generator.iter
        if not (
            isinstance(iterable, ast.Call)
            and _intrinsic(get_id(iterable.func) or "") == "range"
            and len(iterable.args) == 1
        ):
            self._raise("array comprehensions must iterate over range(n)", node)
        if not (
            isinstance(node.elt, ast.Constant)
            and isinstance(node.elt.value, int)
            and not isinstance(node.elt.value, bool)
            and node.elt.value == 0
        ):
            self._raise("array comprehensions may only zero-fill in JAQ", node)
        return f"new {element}[{self._expr(iterable.args[0])}]"

    def visit_List(self, node: ast.List) -> str:
        return self._array_literal(node.elts)

    def visit_Tuple(self, node: ast.Tuple) -> str:
        return self._array_literal(node.elts)

    def visit_ListComp(self, node: ast.ListComp) -> str:
        return self._array_comprehension(node)

    def visit_BinOp(self, node: ast.BinOp) -> str:
        op = self._binary_operator(node.op, node)
        left = self._expr(node.left)
        right = self._expr(node.right)
        return f"({left} {op} {right})"

    def _reject_final_write(self, receiver: ast.AST, site: ast.AST) -> None:
        root = receiver
        while isinstance(root, (ast.Attribute, ast.Subscript)):
            root = root.value
        if isinstance(root, ast.Name) and root.id in self._final_locals:
            self._raise(f"cannot assign through final binding '{root.id}'", site)

    def _binary_operator(self, op: ast.operator, node: ast.AST) -> str:
        mapping = {
            ast.Add: "+",
            ast.Sub: "-",
            ast.Mult: "*",
            ast.Div: "/",
            ast.FloorDiv: "/",
            ast.Mod: "%",
            ast.LShift: "<<",
            ast.RShift: ">>",
            ast.BitAnd: "&",
            ast.BitOr: "|",
            ast.BitXor: "^",
        }
        for cls, symbol in mapping.items():
            if isinstance(op, cls):
                return symbol
        self._raise(f"operator '{type(op).__name__}' is not supported by JAQ", node)

    def visit_UnaryOp(self, node: ast.UnaryOp) -> str:
        if isinstance(node.op, ast.Not):
            return f"(!({self._expr(node.operand)}))"
        if isinstance(node.op, ast.USub):
            if isinstance(node.operand, ast.Constant) and isinstance(
                node.operand.value, int
            ):
                value = -node.operand.value
                return self._int_literal(value, node)
            return f"(-({self._expr(node.operand)}))"
        if isinstance(node.op, ast.UAdd):
            return f"(+({self._expr(node.operand)}))"
        if isinstance(node.op, ast.Invert):
            return f"(~({self._expr(node.operand)}))"
        self._raise(f"unsupported unary operator {type(node.op).__name__}", node)

    def visit_BoolOp(self, node: ast.BoolOp) -> str:
        operator = " && " if isinstance(node.op, ast.And) else " || "
        values = [f"({self._expr(value)})" for value in node.values]
        return operator.join(values)

    def visit_Compare(self, node: ast.Compare) -> str:
        if len(node.ops) == 1:
            return self._compare(node.left, node.ops[0], node.comparators[0], node)
        comparisons = []
        operands = [node.left, *node.comparators]
        for index, op in enumerate(node.ops):
            comparisons.append(
                self._compare(operands[index], op, operands[index + 1], node)
            )
        return " && ".join(f"({item})" for item in comparisons)

    def _compare(self, left_node, op, right_node, site) -> str:
        left = self._expr(left_node)
        right = self._expr(right_node)

        if isinstance(op, ast.In):
            return self._contains(left_node, right_node, site)
        if isinstance(op, ast.NotIn):
            return f"!({self._contains(left_node, right_node, site)})"

        if isinstance(op, ast.Is):
            return f"({left} == {right})"
        if isinstance(op, ast.IsNot):
            return f"({left} != {right})"

        if isinstance(op, (ast.Eq, ast.NotEq)):
            if (isinstance(right_node, ast.Constant) and right_node.value is None) or (
                isinstance(left_node, ast.Constant) and left_node.value is None
            ):
                symbol = "==" if isinstance(op, ast.Eq) else "!="
                return f"({left} {symbol} {right})"
            left_type = self._infer(left_node, self._env)
            right_type = self._infer(right_node, self._env)
            if (
                left_type in {"String", "Object"}
                or right_type in {"String", "Object"}
                or (
                    left_type in self._class_infos
                    and self._enum_name(left_type) is None
                )
            ):
                equals = f"({left}).equals({right})"
                return equals if isinstance(op, ast.Eq) else f"!({equals})"

        symbols = {
            ast.Eq: "==",
            ast.NotEq: "!=",
            ast.Lt: "<",
            ast.LtE: "<=",
            ast.Gt: ">",
            ast.GtE: ">=",
        }
        for cls, symbol in symbols.items():
            if isinstance(op, cls):
                return f"({left} {symbol} {right})"
        self._raise(f"unsupported comparison {type(op).__name__}", site)

    def _enum_name(self, typename: Optional[JType]) -> Optional[JType]:
        info = self._class_infos.get(typename) if typename else None
        return typename if info is not None and info.kind == "enum" else None

    def _contains(self, left_node, right_node, site) -> str:
        collection = self._infer(right_node, self._env)
        left = self._expr(left_node)
        right = self._expr(right_node)
        if collection == "String":
            return f"({right}).contains({left})"
        if _is_array(collection):
            element = _element(collection)
            helper = _PRIMITIVE_ARRAYS.get(element)
            if helper is not None:
                name = self._ensure_helper(element, helper)
                return f"{self._helper_class}.{name}({right}, {left})"
        return f"java.util.Arrays.asList({right}).contains({left})"

    def _ensure_helper(self, element: JType, base_name: str) -> str:
        name = base_name
        if name in self._helpers:
            return name
        self._helpers[name] = (
            f"static boolean {name}({element}[] values, {element} value) {{\n"
            f"  for ({element} item : values) {{\n"
            "    if (item == value) {\n"
            "      return true;\n"
            "    }\n"
            "  }\n"
            "  return false;\n"
            "}"
        )
        return name

    def _emit_helper_class(self) -> str:
        name = self._helper_class
        while name in self._class_infos:
            name += "_"
        methods = "\n\n".join(self._helpers.values())
        body = _block(f"private {name}()", "") + "\n\n" + methods
        return _block(f"final class {name}", body)

    def visit_IfExp(self, node: ast.IfExp) -> str:
        test = self._expr(node.test)
        body = self._expr(node.body)
        orelse = self._expr(node.orelse)
        return f"({test} ? {body} : {orelse})"

    # ------------------------------------------------------------------
    # inference
    # ------------------------------------------------------------------
    def _infer(self, node: ast.AST, env: Dict[str, JType]) -> Optional[JType]:
        if isinstance(node, ast.Constant):
            value = node.value
            if value is None:
                return "void"
            if isinstance(value, bool):
                return "boolean"
            if isinstance(value, int):
                return "int" if _fits_int(value) else "long"
            if isinstance(value, float):
                return "double"
            if isinstance(value, str):
                return "String"
            if isinstance(value, bytes):
                return "byte[]"
            return None
        if isinstance(node, ast.Name):
            if node.id == "self":
                if "self" in env:
                    return env["self"]
                return self._current_class.name if self._current_class else None
            if node.id in env:
                return env[node.id]
            if node.id in self._module_constants:
                return self._module_constants[node.id][0]
            if node.id in self._class_infos:
                return node.id
            return None
        if isinstance(node, ast.Attribute):
            receiver_type = self._infer(node.value, env)
            info = self._class_infos.get(receiver_type) if receiver_type else None
            if info is not None:
                if info.kind == "enum":
                    if node.attr == "name":
                        return "String"
                    if node.attr == "value":
                        return info.enum_value_type
                    return info.name
                return info.fields.get(node.attr)
            return None
        if isinstance(node, ast.Subscript):
            container = self._infer(node.value, env)
            if isinstance(node.slice, ast.Slice):
                return container if _is_array(container) else None
            if _is_array(container):
                return _element(container)
            return None
        if isinstance(node, ast.BinOp):
            left = self._infer(node.left, env)
            right = self._infer(node.right, env)
            if isinstance(node.op, ast.Add) and (left == "String" or right == "String"):
                return "String"
            if isinstance(node.op, (ast.LShift, ast.RShift)):
                return "long" if left == "long" else "int"
            return _promote(left, right)
        if isinstance(node, ast.UnaryOp):
            if isinstance(node.op, ast.Not):
                return "boolean"
            return self._infer(node.operand, env)
        if isinstance(node, ast.BoolOp):
            return "boolean"
        if isinstance(node, ast.Compare):
            return "boolean"
        if isinstance(node, ast.IfExp):
            body = self._infer(node.body, env)
            orelse = self._infer(node.orelse, env)
            return _promote(body, orelse) or body or orelse
        if isinstance(node, ast.Call):
            return self._infer_call(node, env)
        if isinstance(node, (ast.List, ast.Tuple)):
            return self._infer_sequence(node.elts, env)
        if isinstance(node, ast.ListComp):
            expected = self._expected
            return expected if _is_array(expected) else "int[]"
        return None

    def _infer_call(self, node: ast.Call, env: Dict[str, JType]) -> Optional[JType]:
        function = node.func
        if isinstance(function, ast.Name):
            name = _intrinsic(function.id)
            if name == "cast" and len(node.args) == 2:
                raw = _type_name(get_id(node.args[0]) or "").rsplit(".", 1)[-1]
                if raw == "u32":
                    return "int"
                if raw == "u64":
                    return "long"
                return self._annotation(node.args[0], node)[0]
            if name == "len":
                return "int"
            if name == "print":
                return "void"
            if name == "bytes":
                return "byte[]"
            if name == "tuple" and node.args:
                return self._infer(node.args[0], env)
            if name == "abs" and node.args:
                return self._infer(node.args[0], env)
            info = self._class_infos.get(function.id)
            if info is not None:
                return info.name
            if function.id in {"Exception", "RuntimeException"}:
                return "void"
            signature = (
                self._current_class.methods.get(function.id)
                if self._current_class is not None
                else None
            )
            if signature is not None:
                return signature.return_type
            return None
        if isinstance(function, ast.Attribute):
            receiver_type = self._infer(function.value, env)
            info = self._class_infos.get(receiver_type) if receiver_type else None
            if info is not None:
                signature = info.methods.get(function.attr)
                if signature is not None:
                    return signature.return_type
                return None
            if receiver_type == "String" and function.attr in _STRING_METHODS:
                java_name = _STRING_METHODS[function.attr]
                if java_name in _STRING_BOOLEAN:
                    return "boolean"
                if java_name == "split":
                    return "String[]"
                return "String"
            return None
        return None

    def _infer_sequence(
        self, elts: Sequence[ast.AST], env: Optional[Dict[str, JType]] = None
    ) -> Optional[JType]:
        if not elts:
            return None
        scope = self._env if env is None else env
        types = [self._infer(elt, scope) for elt in elts]
        if any(typename is None for typename in types):
            return None
        first = types[0]
        if all(typename == first for typename in types):
            return _array_of(first)
        return "Object[]"

    def _literal_value(self, node: ast.AST, site: ast.AST):
        if isinstance(node, ast.Constant):
            if isinstance(node.value, (bool, int, str)):
                return node.value
            self._raise("enum constants must be literal integers or strings", site)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            value = self._literal_value(node.operand, site)
            if isinstance(value, bool) or not isinstance(value, int):
                self._raise("unsupported enum constant", site)
            return -value
        self._raise("enum constants must be literals in JAQ", site)

    # ------------------------------------------------------------------
    # errors
    # ------------------------------------------------------------------
    def _raise(self, message: str, node: Optional[ast.AST]):
        if node is None or not hasattr(node, "lineno"):

            class _SyntheticNode:
                lineno = 0
                col_offset = 0

            node = _SyntheticNode()
        raise AstNotImplementedError(message, node)

    def visit(self, node) -> str:
        if node is None:
            self._raise("empty node", None)
        if not self._rethrow:
            try:
                return super().visit(node)
            except AstNotImplementedError as error:
                return self.comment(f"unsupported: {error}")
        return super().visit(node)

    def generic_visit(self, node) -> str:
        self._raise(
            f"PYQ construct '{type(node).__name__}' is not supported by JAQ",
            node,
        )
