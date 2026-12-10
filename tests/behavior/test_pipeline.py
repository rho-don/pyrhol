import json
from pathlib import Path

import pytest

from jaq2jree.converter import (
    fix_mixed_long_int_arithmetic,
    make_generated_members_public,
)
from pyqcli.pipeline import find_tool, transpile

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples"
JAQ_CASES = ROOT / "conformance" / "golden" / "jaq" / "cases"
JREE_TOOLS = ("java2ts", "prettier")
JREE_AVAILABLE = all(find_tool(tool) is not None for tool in JREE_TOOLS)
TSC_AVAILABLE = find_tool("tsc") is not None


def test_java_to_langspec_python_to_rust(tmp_path):
    results = transpile([EXAMPLES / "HelloWorld.java"], tmp_path, ["rust"])

    python_source = results["python"][0].read_text()
    assert "class _HelloWorld:\n    @staticmethod" in python_source
    assert "def main(args: List[str]) -> None:" in python_source
    assert "def add(self, a: i32, b: i32) -> i32:" in python_source

    rust_source = results["rust"][0].read_text()
    assert "fn add" in rust_source
    assert "i32" in rust_source
    assert "return ((a as i64) + (b as i64)) as i32;" in rust_source


def test_python_only_stops_before_target(tmp_path):
    results = transpile(
        [EXAMPLES / "Expression.java"], tmp_path, stop_after_python=True
    )

    assert list(results) == ["python"]
    assert "return d" in results["python"][0].read_text()


def test_multiple_targets_and_jdk6_style_types(tmp_path):
    results = transpile([EXAMPLES / "Numbers.java"], tmp_path, ["rust", "cpp", "go"])

    assert "value: i64" in results["python"][0].read_text()
    assert "pub fn scale" in results["rust"][0].read_text()
    assert results["cpp"][0].stat().st_size > 0
    assert results["go"][0].stat().st_size > 0


def test_control_flow_example(tmp_path):
    results = transpile([EXAMPLES / "ControlFlow.java"], tmp_path, ["rust"])

    python_source = results["python"][0].read_text()
    assert "if x < 0:" in python_source
    assert "else:" in python_source
    assert "while i < n:" in python_source
    assert "i = i + 1" in python_source
    assert "x >= 0 and x < 10" in python_source
    assert "-> None:" in python_source
    assert "            return\n" in python_source

    rust_source = results["rust"][0].read_text()
    assert "if x < 0" in rust_source
    assert "while i < n" in rust_source
    assert "x >= 0" in rust_source
    assert "x < 10" in rust_source
    assert "let mut i" in rust_source
    assert "let mut sum" in rust_source
    assert "pub static i" not in rust_source
    assert "Union[" not in rust_source


@pytest.mark.skipif(find_tool("rustc") is None, reason="rustc not installed")
def test_generated_rust_type_checks(tmp_path):
    results = transpile(
        [EXAMPLES / "ControlFlow.java"], tmp_path, ["rust"], verify=True
    )

    rust_file = results["rust"][0]
    assert rust_file.with_suffix(".rmeta").exists()


def test_java_to_jaq_round_trip(tmp_path):
    results = transpile([EXAMPLES / "HelloWorld.java"], tmp_path, ["jaq"])

    source = results["jaq"][0].read_text()
    assert "class HelloWorld" in source
    assert 'System.out.println("Hello, world.");' in source
    assert "public int add(int a, int b)" in source


@pytest.mark.skipif(find_tool("javac") is None, reason="javac not installed")
def test_generated_jaq_compiles(tmp_path):
    results = transpile([EXAMPLES / "HelloWorld.java"], tmp_path, ["jaq"], verify=True)

    assert results["jaq"][0].is_file()


def test_java_to_assemblyscript_is_readable_typescript(tmp_path):
    results = transpile([EXAMPLES / "HelloWorld.java"], tmp_path, ["assemblyscript"])

    assert "python" in results
    ts_source = results["assemblyscript"][0].read_text()
    assert "class HelloWorld {" in ts_source
    assert "static main(args: string[]): void {" in ts_source
    assert 'jaqPrintln("Hello, world.");' in ts_source
    assert "add(a: i32, b: i32): i32 {" in ts_source
    assert "export function HelloWorld_add(a: i32, b: i32): i32 {" in ts_source
    assert "Union[" not in ts_source
    assert "@staticmethod" not in ts_source


def test_assemblyscript_control_flow_uses_native_syntax(tmp_path):
    results = transpile([EXAMPLES / "ControlFlow.java"], tmp_path, ["assemblyscript"])

    ts_source = results["assemblyscript"][0].read_text()
    assert "if (x < 0) {" in ts_source
    assert "} else {" in ts_source
    assert "while (i < n) {" in ts_source
    assert "let i: i32 = 0;" in ts_source
    assert "sum = sum + i;" in ts_source
    assert "return x >= 0 && x < 10;" in ts_source


@pytest.mark.skipif(find_tool("asc") is None, reason="asc not installed")
def test_generated_assemblyscript_compiles_to_wat(tmp_path):
    results = transpile(
        [EXAMPLES / "ControlFlow.java"],
        tmp_path,
        ["assemblyscript"],
        verify=True,
    )

    wat_file = results["assemblyscript"][0].with_suffix(".wat")
    wat = wat_file.read_text()
    assert wat_file.exists()
    assert "(module" in wat
    assert '(export "ControlFlow_sumTo"' in wat


def test_typescript_jree_normalizer_widens_long_int_arithmetic():
    source = """import { type long, type int } from "jree";

class Numbers {
    scale(value: long, factor: int): long {
        let result: long = value * factor;
        let other: long = factor + value;
        result *= factor;
        return result + 1;
    }
}
"""
    fixed, fixes = fix_mixed_long_int_arithmetic(source)

    assert "value * BigInt(factor)" in fixed
    assert "BigInt(factor) + value" in fixed
    assert "result *= BigInt(factor)" in fixed
    assert "result + BigInt(1)" in fixed
    assert fixes


def test_typescript_jree_normalizer_makes_members_public():
    source = """export class Foo {
    protected value: int;

    protected constructor(value: int) {
        this.value = value;
    }

    protected get(): int {
        return this.value;
    }
}
"""
    fixed = make_generated_members_public(source)

    assert "protected" not in fixed
    assert "public constructor(value: int)" in fixed
    assert "public get(): int" in fixed


@pytest.mark.skipif(not JREE_AVAILABLE, reason="java2ts/prettier not installed")
def test_java_to_typescript_jree_is_readable(tmp_path):
    results = transpile([EXAMPLES / "Numbers.java"], tmp_path, ["typescript-jree"])

    source = results["typescript-jree"][0].read_text()
    assert "// Generated by jaq2jree via java2typescript + JREE." in source
    assert "// Source: Numbers.java" in source
    assert 'from "jree"' in source
    assert "export class Numbers extends JavaObject" in source
    assert "BigInt(factor)" in source
    assert "Union[" not in source

    config = json.loads((tmp_path / "typescript-jree" / "tsconfig.json").read_text())
    assert config["compilerOptions"]["noEmit"] is True


@pytest.mark.skipif(
    not (JREE_AVAILABLE and TSC_AVAILABLE), reason="TypeScript toolchain not installed"
)
def test_generated_typescript_jree_type_checks(tmp_path):
    java_files = sorted(EXAMPLES.glob("*.java"))
    transpile(java_files, tmp_path, ["typescript-jree"], verify=True)

    assert (tmp_path / "typescript-jree" / "tsconfig.json").is_file()


def test_sample_derived_features_to_rust(tmp_path):
    results = transpile([EXAMPLES / "CmyBits.java"], tmp_path, ["rust"])
    python_source = results["python"][0].read_text()
    rust_source = results["rust"][0].read_text()

    assert "_CMY_MAGIC_LEN: i32 = 3" in python_source
    assert "samples: List[i32] = [0 for _ in range(3)]" in python_source
    assert "samples[2] = _CMY_HD_FULL" in python_source
    assert "while i < len(samples)" in python_source
    assert "_CMY_HD_MASK if n > _CMY_MAGIC_LEN else n" in python_source
    assert "left == right" in python_source
    assert "value if value >= 0 else -(value)" in python_source
    assert "pub(crate) const CMY_MAGIC_LEN: i32 = 3;" in rust_source
    assert "Vec<i32>" in rust_source


def test_sample_derived_features_to_assemblyscript(tmp_path):
    results = transpile([EXAMPLES / "CmyBits.java"], tmp_path, ["assemblyscript"])
    ts_source = results["assemblyscript"][0].read_text()

    assert "const CMY_MAGIC_LEN: i32 = 3;" in ts_source
    assert "for (let i: i32 = 0; i < samples.length; i++)" in ts_source
    assert "n > CMY_MAGIC_LEN ? CMY_HD_MASK : n" in ts_source
    assert "value < 0 ? -(value) : value" in ts_source


def test_dynamic_array_creation_and_string_mapping(tmp_path):
    source = tmp_path / "MappedCalls.java"
    source.write_text(
        """class MappedCalls {
    static int run(String text, int n) {
        int[] vals = new int[n];
        vals[0] = n;
        String lower = text.toLowerCase();
        return lower.endsWith("x") ? vals[0] : text.length();
    }
}
"""
    )
    results = transpile([source], tmp_path, [])
    python_source = results["python"][0].read_text()

    assert "vals: List[i32] = [0 for _ in range(n)]" in python_source
    assert "text.lower()" in python_source
    assert 'lower.endswith("x")' in python_source


def test_simple_enums_and_switches_to_targets(tmp_path):
    results = transpile(
        [JAQ_CASES / "EnumSwitch.java"], tmp_path, ["rust", "assemblyscript"]
    )
    python_source = results["python"][0].read_text()
    rust_source = results["rust"][0].read_text()
    ts_source = results["assemblyscript"][0].read_text()

    assert "from enum import IntEnum" in python_source
    assert "class _Color(IntEnum):" in python_source
    assert "if color == _Color.RED:" in python_source
    assert "elif color == _Color.GREEN or color == _Color.BLUE:" in python_source
    assert "elif size == 1 or size == 2:" in python_source

    assert "pub(crate) enum Color" in rust_source
    assert "Color::RED" in rust_source
    assert "Color::GREEN || color == Color::BLUE" in rust_source

    assert "enum Color {" in ts_source
    assert "case Color.RED: {" in ts_source
    assert "case Color.GREEN:\n      case Color.BLUE: {" in ts_source
    assert "case 1:\n      case 2: {" in ts_source


@pytest.mark.skipif(find_tool("asc") is None, reason="asc not installed")
def test_generated_assemblyscript_enums_and_switches_compile(tmp_path):
    results = transpile(
        [JAQ_CASES / "EnumSwitch.java"],
        tmp_path,
        ["assemblyscript"],
        verify=True,
    )
    assert results["assemblyscript"][0].with_suffix(".wat").is_file()


def test_immutable_arrays_to_targets(tmp_path):
    results = transpile(
        [JAQ_CASES / "Immutability.java"], tmp_path, ["rust", "assemblyscript"]
    )
    python_source = results["python"][0].read_text()
    rust_source = results["rust"][0].read_text()
    ts_source = results["assemblyscript"][0].read_text()

    assert "def sumValues(self, values: Tuple[i32, ...]) -> i32:" in python_source
    assert "offset: Final[i32] = 1" in python_source
    assert "data: Final[bytes] = bytes([1, 2, 3])" in python_source
    assert 'names: Final[Tuple[str, ...]] = ("a", "b")' in python_source
    assert "nums: Final[Tuple[i32, ...]] = (4, 5, 6)" in python_source

    assert "pub fn sumValues(&self, values: &[i32]) -> i32" in rust_source
    assert "let offset: i32 = 1;" in rust_source
    assert "let data: &[u8] = &[1, 2, 3];" in rust_source
    assert 'let names: &[&str] = &["a", "b"];' in rust_source
    assert "let nums: &[i32] = &[4, 5, 6];" in rust_source
    assert "let mut offset" not in rust_source

    assert "sumValues(values: i32[]): i32" in ts_source
    assert "const offset: i32 = 1;" in ts_source
    assert "const data: i8[] = [1, 2, 3];" in ts_source
    assert 'const names: string[] = ["a", "b"];' in ts_source
    assert "const nums: i32[] = [4, 5, 6];" in ts_source


def test_object_arrays_to_targets(tmp_path):
    results = transpile(
        [JAQ_CASES / "ObjectArrays.java"], tmp_path, ["rust", "assemblyscript"]
    )
    python_source = results["python"][0].read_text()
    rust_source = results["rust"][0].read_text()
    ts_source = results["assemblyscript"][0].read_text()

    assert "def count(self, values: List[Any]) -> i32:" in python_source
    assert "def countFrozen(self, values: Tuple[Any, ...]) -> i32:" in python_source
    assert 'values: List[Any] = [1, "a"]' in python_source
    assert 'values: Final[Tuple[Any, ...]] = (1, "a")' in python_source
    assert "values: List[Any] = [0 for _ in range(n)]" in python_source
    assert (
        "values: Final[Tuple[Any, ...]] = tuple([0 for _ in range(n)])" in python_source
    )
    assert "value in values" in python_source

    assert (
        "pub fn count(&self, values: &Vec<std::rc::Rc<dyn std::any::Any>>) -> i32"
        in rust_source
    )
    assert (
        "pub fn countFrozen(&self, values: &[std::rc::Rc<dyn std::any::Any>]) -> i32"
        in rust_source
    )
    assert "let values: &[std::rc::Rc<dyn std::any::Any>] = &[" in rust_source
    assert "std::rc::Rc::new(1) as std::rc::Rc<dyn std::any::Any>" in rust_source
    assert (
        'std::rc::Rc::new("a".to_string()) as std::rc::Rc<dyn std::any::Any>'
        in rust_source
    )
    assert "return values[0 as usize].clone();" in rust_source
    assert "for value in values.iter().cloned()" in rust_source
    assert "return *value;" not in rust_source

    assert "class ObjectArrayItem {" in ts_source
    assert "count(values: ObjectArrayItem[]): i32" in ts_source
    assert (
        "let values: ObjectArrayItem[] = "
        '[ObjectArrayItem.from(1), ObjectArrayItem.from("a")];' in ts_source
    )
    assert "new Array<ObjectArrayItem>(n)" in ts_source
    assert "let value: ObjectArrayItem = values[__jaq_i0];" in ts_source


@pytest.mark.skipif(find_tool("asc") is None, reason="asc not installed")
def test_generated_assemblyscript_object_arrays_compiles(tmp_path):
    results = transpile(
        [JAQ_CASES / "ObjectArrays.java"],
        tmp_path,
        ["assemblyscript"],
        verify=True,
    )
    assert results["assemblyscript"][0].with_suffix(".wat").is_file()


@pytest.mark.skipif(find_tool("rustc") is None, reason="rustc not installed")
def test_generated_rust_object_arrays_type_checks(tmp_path):
    results = transpile(
        [JAQ_CASES / "ObjectArrays.java"], tmp_path, ["rust"], verify=True
    )
    assert results["rust"][0].with_suffix(".rmeta").exists()


def test_simple_interfaces_to_targets(tmp_path):
    results = transpile(
        [JAQ_CASES / "Interfaces.java"], tmp_path, ["rust", "assemblyscript"]
    )
    python_source = results["python"][0].read_text()
    rust_source = results["rust"][0].read_text()
    ts_source = results["assemblyscript"][0].read_text()

    assert "from typing import Protocol" in python_source
    assert "class _Counter(Protocol):" in python_source
    assert "class _StepCounter(_Counter):" in python_source

    assert "pub(crate) trait Counter" in rust_source
    assert "fn matches(&self, value: i32) -> bool;" in rust_source
    assert "impl Counter for StepCounter" in rust_source
    assert "return self.matches(value);" in rust_source

    assert "interface Counter {" in ts_source
    assert "matches(value: i32): bool;" in ts_source
    assert "class StepCounter implements Counter {" in ts_source


@pytest.mark.skipif(find_tool("asc") is None, reason="asc not installed")
def test_generated_assemblyscript_interfaces_compile(tmp_path):
    results = transpile(
        [JAQ_CASES / "Interfaces.java"],
        tmp_path,
        ["assemblyscript"],
        verify=True,
    )
    assert results["assemblyscript"][0].with_suffix(".wat").is_file()


def test_simple_user_class_to_targets(tmp_path):
    results = transpile(
        [JAQ_CASES / "UserClass.java"], tmp_path, ["rust", "assemblyscript"]
    )
    python_source = results["python"][0].read_text()
    rust_source = results["rust"][0].read_text()
    ts_source = results["assemblyscript"][0].read_text()

    assert "from dataclasses import dataclass" in python_source
    assert "def __init__(self, value: i32):" in python_source
    assert "self._value = value" in python_source
    assert "def _get(self) -> i32:" in python_source
    assert "counter: _Counter = _Counter(start)" in python_source
    assert "counter._increment() + counter._get()" in python_source

    assert "pub(crate) struct Counter" in rust_source
    assert "Counter { value: start }" in rust_source
    assert "pub(crate) fn get(&self) -> i32" in rust_source

    assert "constructor(value: i32)" in ts_source
    assert "let counter: Counter = new Counter(start);" in ts_source
    assert "return this.value;" in ts_source


@pytest.mark.skipif(find_tool("asc") is None, reason="asc not installed")
def test_generated_assemblyscript_user_class_compiles(tmp_path):
    results = transpile(
        [JAQ_CASES / "UserClass.java"],
        tmp_path,
        ["assemblyscript"],
        verify=True,
    )
    assert results["assemblyscript"][0].with_suffix(".wat").is_file()


@pytest.mark.skipif(
    not (JREE_AVAILABLE and TSC_AVAILABLE), reason="TypeScript toolchain not installed"
)
def test_generated_typescript_jree_enums_and_switches_type_check(tmp_path):
    results = transpile(
        [JAQ_CASES / "EnumSwitch.java"],
        tmp_path,
        ["typescript-jree"],
        verify=True,
    )
    source = results["typescript-jree"][0].read_text()

    assert "class Color extends java.lang.Enum<Color>" in source
    assert "case Color.RED:" in source
    assert "case Color.GREEN:" in source
    assert "case Color.BLUE:" in source


@pytest.mark.skipif(
    not (JREE_AVAILABLE and TSC_AVAILABLE), reason="TypeScript toolchain not installed"
)
def test_generated_typescript_jree_interfaces_type_check(tmp_path):
    results = transpile(
        [JAQ_CASES / "Interfaces.java"],
        tmp_path,
        ["typescript-jree"],
        verify=True,
    )
    source = results["typescript-jree"][0].read_text()

    assert "interface Counter {" in source
    assert "export class StepCounter extends JavaObject implements Counter" in source
    assert "matches(value: int):" in source
    assert "boolean" in source


@pytest.mark.skipif(
    not (JREE_AVAILABLE and TSC_AVAILABLE), reason="TypeScript toolchain not installed"
)
def test_generated_typescript_jree_user_class_type_checks(tmp_path):
    results = transpile(
        [JAQ_CASES / "UserClass.java"],
        tmp_path,
        ["typescript-jree"],
        verify=True,
    )
    source = results["typescript-jree"][0].read_text()

    assert "public constructor(value: int)" in source
    assert "public get(): int" in source
    assert "new Counter(start)" in source


@pytest.mark.skipif(find_tool("rustc") is None, reason="rustc not installed")
def test_generated_rust_array_copy_type_checks(tmp_path):
    results = transpile([JAQ_CASES / "ArrayCopy.java"], tmp_path, ["rust"], verify=True)
    assert results["rust"][0].with_suffix(".rmeta").exists()


@pytest.mark.skipif(find_tool("javac") is None, reason="javac not installed")
def test_generated_jaq_array_copy_compiles(tmp_path):
    results = transpile([JAQ_CASES / "ArrayCopy.java"], tmp_path, ["jaq"], verify=True)
    assert results["jaq"][0].is_file()


@pytest.mark.skipif(find_tool("asc") is None, reason="asc not installed")
def test_generated_assemblyscript_array_copy_compiles(tmp_path):
    results = transpile(
        [JAQ_CASES / "ArrayCopy.java"],
        tmp_path,
        ["assemblyscript"],
        verify=True,
    )
    assert results["assemblyscript"][0].with_suffix(".wat").is_file()
