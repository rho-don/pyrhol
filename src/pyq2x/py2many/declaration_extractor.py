from typing import Any, Dict, Tuple

import spy_ast.ast as ast

from py2many.ast_helpers import get_id


class DeclarationExtractor(ast.NodeVisitor):
    def __init__(self, transpiler):
        self.transpiler = transpiler
        # maps name -> (type, default_value)
        self.annotated_members: Dict[str, Tuple[str, Any]] = {}
        # maps member name -> pyq access (or None)
        self.member_access: Dict[str, Any] = {}
        self.class_assignments = {}
        self.member_assignments = {}
        self.typed_function_args = {}
        # A plain assignment inside a method is a local variable, not a class
        # attribute. Track method nesting so only assignments directly in a
        # class body are treated as class-level declarations.
        self._function_depth = 0

    def _maybe_rename_key(self, key):
        if key in self.transpiler._keywords:
            return key + "_"
        else:
            return key

    def get_declarations(self):
        # strip out default values for backward compat with callers
        typed_members = {k: v[0] for k, v in self.annotated_members.items()}
        for member, var in self.member_assignments.items():
            if member in self.annotated_members:
                continue

            if var in self.typed_function_args:
                typed_members[member] = self.typed_function_args[var]

        for member, value in self.member_assignments.items():
            if member not in typed_members:
                typed_members[member] = self.transpiler._typename_from_annotation(value)

        typed_members = {self._maybe_rename_key(k): v for k, v in typed_members.items()}
        return typed_members

    def get_declarations_with_defaults(self):
        typed_members = self.annotated_members
        for member, var in self.member_assignments.items():
            if member in self.annotated_members:
                continue

            if var in self.typed_function_args:
                typed_members[member] = (self.typed_function_args[var], None)

        for member, value in self.member_assignments.items():
            if member not in typed_members:
                typed_members[member] = (
                    self.transpiler._typename_from_annotation(value),
                    None,
                )

        return typed_members

    def visit_ClassDef(self, node: ast.ClassDef):
        decorators = [get_id(d) for d in node.decorator_list]
        if len(node.decorator_list) > 0 and "dataclass" in decorators:
            node.is_dataclass = True
            dataclass_members = []
            for child in node.body:
                if isinstance(child, ast.AnnAssign):
                    self.visit_AnnAssign(child, dataclass=True)
                    dataclass_members.append(child)
            for m in dataclass_members:
                node.body.remove(m)
        else:
            node.is_dataclass = False
            self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node):
        self.visit_FunctionDef(node)

    def visit_FunctionDef(self, node):
        types, names = self.transpiler.visit(node.args)

        for i in range(len(names)):
            typename = types[i]
            if typename and typename != "T":
                if names[i] not in self.typed_function_args:
                    self.typed_function_args[names[i]] = typename

        self._function_depth += 1
        try:
            self.generic_visit(node)
        finally:
            self._function_depth -= 1

    def visit_AnnAssign(self, node, dataclass=False):
        target = node.target
        target_id = get_id(target)
        if target_id is None:
            return

        # Preserve string based types (Forward refs) instead of converting them
        # to default type
        type_str = None
        if isinstance(node.annotation, ast.Constant):
            type_str = node.annotation.value
        if type_str is None:
            type_str = self.transpiler._typename_from_annotation(node)
        if self.is_member(target) or self._function_depth == 0:
            # An annotated assignment inside a method is a local variable,
            # unless it targets ``self``. Do not promote locals to struct
            # fields.
            if target_id not in self.annotated_members:
                self.annotated_members[target_id] = (type_str, node.value)
                access = getattr(target, "pyq_access", None)
                if access is not None:
                    self.member_access[target_id] = access

        if not self.is_member(target) and self._function_depth == 0:
            node.class_assignment = True
            if target not in self.class_assignments:
                self.class_assignments[target] = node.value

        if dataclass:
            type_str = self.transpiler._typename_from_annotation(node)
            if target_id not in self.annotated_members:
                self.annotated_members[target_id] = (type_str, node.value)
            access = getattr(target, "pyq_access", None)
            if access is not None:
                self.member_access[target_id] = access

    def visit_Assign(self, node):
        target = node.targets[0]
        if self.is_member(target):
            if target.attr not in self.member_assignments:
                self.member_assignments[target.attr] = node.value
            access = getattr(target, "pyq_access", None)
            if access is not None:
                self.member_access.setdefault(target.attr, access)
        elif self._function_depth == 0:
            node.class_assignment = True
            target_id = get_id(target)
            if target_id not in self.class_assignments:
                self.class_assignments[target_id] = node.value
            access = getattr(target, "pyq_access", None)
            if access is not None and target_id is not None:
                self.member_access.setdefault(target_id, access)

    def visit_With(self, node):
        if self._function_depth == 0:
            for item in node.items:
                if item.optional_vars:
                    target = get_id(item.optional_vars)
                    if target and target not in self.class_assignments:
                        self.class_assignments[target] = item.context_expr
        self.generic_visit(node)

    def get_declaration_access(self):
        return dict(self.member_access)

    def is_member(self, node):
        if hasattr(node, "value"):
            if self.transpiler.visit(node.value) == "self":
                return True
        return False
