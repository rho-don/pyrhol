import ast
import importlib.util
import sys
import unittest

import pytest

from py2many.inference import infer_types, infer_types_typpete
from py2many.scope import add_scope_context

typpete_required = pytest.mark.skipif(
    importlib.util.find_spec("typpete") is None,
    reason="typpete not installed",
)


def parse(*args):
    return ast.parse("\n".join(args))


class TestInference:
    def test_infer_types(self):
        tree = parse("a = [10, 20]")
        assert not hasattr(tree.body[0].targets[0], "annotation")
        infer_types(tree)
        assert hasattr(tree.body[0].targets[0], "annotation")
        assert tree.body[0].targets[0].annotation.value.id == "List"
        if sys.version_info[1] != 8:
            assert tree.body[0].targets[0].annotation.slice.id == "int"

    def test_explicit_return_annotation_is_not_widened(self):
        tree = parse(
            "def f() -> i32:",
            "    return 1",
        )
        add_scope_context(tree)
        # core_transformers runs inference twice on the way to a target.
        infer_types(tree)
        infer_types(tree)
        assert tree.body[0].returns.id == "i32"
        assert tree.body[0].return_type_mismatch == ("i32", "int")


@typpete_required
class TestInferenceTyppete(unittest.TestCase):
    def test_infer_types_list_failure(self):
        tree = parse("a = [10, 20]")
        if sys.version_info[1] == 8:
            # TODO: This should be true; c.f. non-typpete test
            assert not hasattr(tree.body[0].targets[0], "annotation")
        else:
            with self.assertRaises(AttributeError):
                infer_types_typpete(tree)

    def test_infer_types_print_exception(self):
        tree = parse("print(10)")
        if sys.version_info[1] == 8:
            with self.assertRaises(NameError):
                infer_types_typpete(tree)
        else:
            with self.assertRaises(AttributeError):
                infer_types_typpete(tree)
