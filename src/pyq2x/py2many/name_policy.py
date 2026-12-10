"""Central identifier normalisation for every py2many backend.

The vendored backends each had their own partial keyword handling: a name was
escaped when it was read, but not when a function, argument, class, or local
declaration was emitted.  Doing the renaming once on the AST keeps declarations
and all of their references in sync and lets every backend share one policy.
"""

from __future__ import annotations

import builtins
from typing import AbstractSet, Iterable

import spy_ast.ast as ast

from pyq_common import PYQ_INTRINSICS, escape_identifier, keywords_for, split_access_name

_PYTHON_BUILTINS = frozenset(dir(builtins))


class NamePolicyRewriter(ast.NodeTransformer):
    """Append ``_`` to user identifiers that are reserved in the target.

    Also strips PYQ access prefixes (``_``/``_p_``) so backends see the base
    name; the original access is stored on ``node.pyq_access``/``pyq_access``
    for declaration nodes where useful.

    Access prefixes are only meaningful for module/class-level symbols and
    attributes/method names. Local variables and parameters are never
    access-stripped (a leading underscore there is just a normal name).
    """

    def __init__(
        self,
        language: str,
        extra_reserved: Iterable[str] = (),
    ) -> None:
        super().__init__()
        reserved = keywords_for(language)
        self._reserved: AbstractSet[str] = reserved | frozenset(extra_reserved)
        # Stack of local-name sets (args/locals) for nested functions.
        self._local_scopes: list[set[str]] = []

    def _in_function(self) -> bool:
        return bool(self._local_scopes)

    def _is_local_name(self, name: str) -> bool:
        return any(name in scope for scope in self._local_scopes)

    def _push_locals(self, names: Iterable[str] = ()) -> None:
        self._local_scopes.append(set(names))

    def _pop_locals(self) -> None:
        self._local_scopes.pop()

    def _add_local(self, name: str) -> None:
        if self._local_scopes:
            self._local_scopes[-1].add(name)

    def _strip_access(self, name: str):
        if name in PYQ_INTRINSICS:
            return name, None
        # Dunder/magic names are not access-encoded.
        if name.startswith("__") and name.endswith("__"):
            return name, None
        access, base = split_access_name(name)
        if base == name:
            return name, None
        return base, access

    def _rename(self, name: str, *, strip_access: bool = False) -> tuple[str, object]:
        access = None
        base = name
        if strip_access:
            base, access = self._strip_access(name)
        return escape_identifier(base, self._reserved), access

    def _rename_reference(self, node: ast.Name) -> str:
        name = node.id
        if name in PYQ_INTRINSICS:
            return name
        # A Python builtin such as ``range`` or ``map`` is part of PYQ's
        # expression language, not a user identifier.  Only rename it when it
        # resolves to a declaration in scope (i.e. the program shadows it).
        if name in _PYTHON_BUILTINS and not node.scopes.find(name):
            return name
        # Never strip access prefixes from locals/params.
        strip = not self._is_local_name(name)
        renamed, access = self._rename(name, strip_access=strip)
        if access is not None:
            node.pyq_access = access
        return renamed

    def visit_Name(self, node: ast.Name) -> ast.Name:
        original = node.id
        node.id = self._rename_reference(node)
        ctx = getattr(node, "ctx", None)
        if isinstance(ctx, (ast.Store, ast.Param)) and self._in_function():
            self._add_local(original)
            self._add_local(node.id)
        return node

    def visit_arg(self, node: ast.arg) -> ast.arg:
        if node.arg not in PYQ_INTRINSICS:
            original = node.arg
            # Args/params are locals, not access-controlled declarations.
            node.arg, access = self._rename(node.arg, strip_access=False)
            if access is not None:
                node.pyq_access = access
            self._add_local(original)
            self._add_local(node.arg)
        self.generic_visit(node)
        return node

    def _function_arg_names(self, node: ast.AST) -> set[str]:
        args = node.args
        names = set()
        for group in (
            args.posonlyargs,
            args.args,
            args.kwonlyargs,
        ):
            for a in group:
                names.add(a.arg)
        if args.vararg is not None:
            names.add(args.vararg.arg)
        if args.kwarg is not None:
            names.add(args.kwarg.arg)
        return names

    def _collect_local_names(self, node: ast.AST) -> set[str]:
        """Collect names bound locally in a function (not nested defs/classes)."""
        names = self._function_arg_names(node)
        class Collector(ast.NodeVisitor):
            def visit_FunctionDef(self, n):
                # nested def name is local to this scope, but don't descend
                names.add(n.name)
            def visit_AsyncFunctionDef(self, n):
                names.add(n.name)
            def visit_ClassDef(self, n):
                names.add(n.name)
            def visit_Name(self, n):
                if isinstance(getattr(n, "ctx", None), ast.Store):
                    names.add(n.id)
            def visit_arg(self, n):
                names.add(n.arg)
            def visit_NamedExpr(self, n):
                # walrus binds in current function scope
                if isinstance(n.target, ast.Name):
                    names.add(n.target.id)
                self.generic_visit(n)
            def visit_For(self, n):
                self.generic_visit(n)
            def visit_AsyncFor(self, n):
                self.generic_visit(n)
        # walk body only (args already handled)
        for stmt in node.body:
            Collector().visit(stmt)
        for stmt in getattr(node, 'orelse', []):
            Collector().visit(stmt)
        return names

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.FunctionDef:
        node.name, access = self._rename(node.name, strip_access=True)
        if access is not None:
            node.pyq_access = access
        self._push_locals(self._collect_local_names(node))
        try:
            self.generic_visit(node)
        finally:
            self._pop_locals()
        return node

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AsyncFunctionDef:
        node.name, access = self._rename(node.name, strip_access=True)
        if access is not None:
            node.pyq_access = access
        self._push_locals(self._collect_local_names(node))
        try:
            self.generic_visit(node)
        finally:
            self._pop_locals()
        return node

    def visit_ClassDef(self, node: ast.ClassDef) -> ast.ClassDef:
        node.name, access = self._rename(node.name, strip_access=True)
        if access is not None:
            node.pyq_access = access
        # Class body is not a function-local scope for our purposes.
        self._push_locals(())
        try:
            self.generic_visit(node)
        finally:
            self._pop_locals()
        return node

    def visit_Attribute(self, node: ast.Attribute) -> ast.Attribute:
        node.attr, access = self._rename(node.attr, strip_access=True)
        if access is not None:
            node.pyq_access = access
        self.generic_visit(node)
        return node

    def visit_keyword(self, node: ast.keyword) -> ast.keyword:
        if node.arg is not None:
            node.arg, access = self._rename(node.arg, strip_access=True)
            if access is not None:
                node.pyq_access = access
        self.generic_visit(node)
        return node

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> ast.ExceptHandler:
        if node.name is not None:
            node.name, access = self._rename(node.name, strip_access=True)
            if access is not None:
                node.pyq_access = access
        self.generic_visit(node)
        return node

    def visit_alias(self, node: ast.alias) -> ast.alias:
        # Imported names are module-level symbols, so the same access-prefix
        # policy applies to them as to the declarations in the other module.
        # Dotted module paths (PYQ package names) are not identifiers.
        if "." not in node.name:
            node.name, access = self._rename(node.name, strip_access=True)
            if access is not None:
                node.pyq_access = access
        if node.asname is not None:
            node.asname, access = self._rename(node.asname, strip_access=False)
            if access is not None:
                node.pyq_access = access
        return node

    def visit_Import(self, node: ast.Import) -> ast.Import:
        node.names = [self.visit(alias) for alias in node.names]
        return node

    def visit_ImportFrom(self, node: ast.ImportFrom) -> ast.ImportFrom:
        node.names = [self.visit(alias) for alias in node.names]
        return node

    def visit_Global(self, node: ast.Global) -> ast.Global:
        node.names = [self._rename(name, strip_access=True)[0] for name in node.names]
        return node

    def visit_Nonlocal(self, node: ast.Nonlocal) -> ast.Nonlocal:
        node.names = [self._rename(name, strip_access=True)[0] for name in node.names]
        return node
