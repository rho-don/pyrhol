import spy_ast.ast as ast

from py2many.ast_helpers import get_id
from py2many.declaration_extractor import DeclarationExtractor
from py2many.mutability_transformer import detect_mutable_vars
from py2many.pyrs.transpiler import RustTranspiler
from py2many.scope import add_scope_context


def test_method_assignments_are_not_class_assignments():
    source = """
class C:
    class_var: i32 = 1

    def m(self, x: i32) -> i32:
        y = x + 1
        y = y + 1
        return y
"""
    tree = ast.parse(source)
    add_scope_context(tree)
    detect_mutable_vars(tree)

    cls = tree.body[0]
    extractor = DeclarationExtractor(RustTranspiler())
    extractor.visit(cls)

    assert {get_id(target) for target in extractor.class_assignments} == {"class_var"}

    method = next(stmt for stmt in cls.body if isinstance(stmt, ast.FunctionDef))
    assignments = [stmt for stmt in ast.walk(method) if isinstance(stmt, ast.Assign)]
    assert len(assignments) == 2
    assert all(not getattr(node, "class_assignment", False) for node in assignments)
