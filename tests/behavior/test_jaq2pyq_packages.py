"""JAQ package declarations become PYQ package directories."""

from pathlib import Path

import pytest

from jaq2pyq.cli import main as jaq2pyq_main
from jaq2pyq.packages import plan, write_all
from pyq2x.cli import main as pyq2x_main
from pyqcli.pipeline import find_tool, transpile

ROOT = Path(__file__).resolve().parents[2]
CASE = ROOT / "conformance" / "extra" / "jaq2pyq_pkg" / "cases"


def _pyq(result: dict, root: Path) -> dict[str, Path]:
    return {path.relative_to(root).as_posix(): path for path in result["python"]}


def test_packages_become_directories_with_imports(tmp_path: Path):
    result = transpile([CASE], tmp_path, stop_after_python=True)
    pyq = _pyq(result, tmp_path / "langspec_python")

    assert set(pyq) == {
        "Plain.py",
        "com/acme/app/Main.py",
        "com/acme/report/Report.py",
        "com/acme/util/Foo.py",
        "com/acme/util/Helper.py",
    }

    main = pyq["com/acme/app/Main.py"].read_text()
    assert "from com.acme.util.Foo import Foo" in main
    # Platform imports are not workspace modules.
    assert "java.util" not in main

    report = pyq["com/acme/report/Report.py"].read_text()
    # A wildcard expands only to the types the source mentions.
    assert "from com.acme.util.Foo import Foo" in report
    assert "Helper" not in report

    foo = pyq["com/acme/util/Foo.py"].read_text()
    # Java hides same-package access; PYQ makes it explicit and keeps the
    # access encoding of the imported names.
    assert "from com.acme.util.Helper import _Helper" in foo
    assert "_Helper._bump()" in foo

    for path in result["python"]:
        compile(path.read_text(), str(path), "exec")


def test_default_package_stays_at_the_root(tmp_path: Path):
    source = tmp_path / "Root.java"
    source.write_text(
        "public class Root {\n    public static int one() {\n        return 1;\n    }\n}\n"
    )

    assert write_all([source], tmp_path / "out") == [tmp_path / "out" / "Root.py"]


def test_same_name_in_different_packages_does_not_collide(tmp_path: Path):
    body = "package {0};\n\npublic class Util {{\n    public static int one() {{\n        return 1;\n    }}\n}}\n"
    paths = []
    for package in ("a", "b"):
        path = tmp_path / package / "Util.java"
        path.parent.mkdir(parents=True)
        path.write_text(body.format(package))
        paths.append(path)

    outputs = plan(paths, tmp_path / "out")

    assert [path.path.relative_to(tmp_path / "out").as_posix() for path in outputs] == [
        "a/Util.py",
        "b/Util.py",
    ]


def test_same_name_in_one_package_is_rejected(tmp_path: Path):
    body = "package p;\n\npublic class Util {{\n    public static int one() {{\n        return 1;\n    }}\n}}\n"
    paths = []
    for directory in ("x", "y"):
        path = tmp_path / directory / "Util.java"
        path.parent.mkdir(parents=True)
        path.write_text(body)
        paths.append(path)

    with pytest.raises(ValueError, match="collide"):
        plan(paths, tmp_path / "out")


def test_public_class_keeps_public_access(tmp_path: Path):
    public = tmp_path / "Public.java"
    public.write_text(
        "public class Public {\n    public static int one() {\n        return 1;\n    }\n}\n"
    )
    hidden = tmp_path / "Hidden.java"
    hidden.write_text(
        "class Hidden {\n    static int one() {\n        return 1;\n    }\n}\n"
    )

    outputs = write_all([public, hidden], tmp_path / "out")

    assert "class Public:" in outputs[0].read_text()
    assert "class _Hidden:" in outputs[1].read_text()


def test_rust_package_is_one_crate(tmp_path: Path):
    result = transpile([CASE], tmp_path, ["rust"])
    rust = tmp_path / "rust"

    assert (rust / "lib.rs").read_text() == "pub mod Plain;\npub mod com;\n"
    assert (rust / "com" / "acme" / "mod.rs").read_text() == (
        "pub mod app;\npub mod report;\npub mod util;\n"
    )

    main = (rust / "com" / "acme" / "app" / "Main.rs").read_text()
    assert "crate::com::acme::util::Foo" in main
    assert "extern crate com" not in main

    foo = (rust / "com" / "acme" / "util" / "Foo.rs").read_text()
    # Static calls to an imported class use the Rust qualified form.
    assert "Helper::bump()" in foo
    assert result["rust"]


@pytest.mark.skipif(find_tool("rustc") is None, reason="rustc not installed")
def test_rust_package_verifies_as_one_crate(tmp_path: Path):
    transpile([CASE], tmp_path, ["rust"], verify=True)

    assert (tmp_path / "rust" / "lib.rmeta").is_file()


def test_go_package_is_one_module(tmp_path: Path):
    result = transpile([CASE], tmp_path, ["go"])
    go = tmp_path / "go"

    assert (go / "go.mod").read_text() == "module pyq\n\ngo 1.21\n"
    assert (go / "Plain.go").read_text().startswith("package pyq")

    foo = (go / "com" / "acme" / "util" / "Foo.go").read_text()
    assert foo.startswith("package util")
    # Go exports by capitalization and cannot construct an unexported struct
    # from another package, so classes get a New<Type> constructor.
    assert "func NewFoo(value int32) Foo" in foo
    assert "func (self Foo) Get() int32" in foo
    assert "HelperBump()" in foo
    # A same-package import would be an import cycle.
    assert "pyq/com/acme/util" not in foo

    helper = (go / "com" / "acme" / "util" / "Helper.go").read_text()
    assert "func HelperBump() int32" in helper

    main = (go / "com" / "acme" / "app" / "Main.go").read_text()
    assert main.startswith("package app")
    assert '. "pyq/com/acme/util"' in main
    assert "NewFoo(3)" in main
    assert "foo.Get()" in main
    assert result["go"]


@pytest.mark.skipif(find_tool("go") is None, reason="go not installed")
def test_direct_go_directory_run_writes_the_module(tmp_path: Path):
    transpile([CASE], tmp_path, stop_after_python=True)
    pyq = tmp_path / "langspec_python"

    assert (
        pyq2x_main(
            [
                "--go",
                "--ignore-formatter-errors",
                "--outdir",
                str(tmp_path / "go"),
                str(pyq),
            ]
        )
        == 0
    )

    assert (tmp_path / "go" / "go.mod").read_text() == "module pyq\n\ngo 1.21\n"


@pytest.mark.skipif(find_tool("go") is None, reason="go not installed")
def test_go_package_verifies_as_one_module(tmp_path: Path):
    transpile([CASE], tmp_path, ["go"], verify=True)

    assert (tmp_path / "go" / "go.mod").is_file()
    assert (tmp_path / "go" / "com" / "acme" / "app" / "Main.go").is_file()


def test_jaq_round_trip_keeps_packages(tmp_path: Path):
    transpile([CASE], tmp_path, ["jaq"])
    jaq = tmp_path / "jaq"

    main = (jaq / "com" / "acme" / "app" / "Main.java").read_text()
    assert main.startswith("package com.acme.app;")
    assert "import com.acme.util.Foo;" in main
    assert "public class Main" in main

    foo = (jaq / "com" / "acme" / "util" / "Foo.java").read_text()
    assert foo.startswith("package com.acme.util;")
    assert "public class Foo" in foo


@pytest.mark.skipif(find_tool("javac") is None, reason="javac not installed")
def test_jaq_package_output_compiles(tmp_path: Path):
    transpile([CASE], tmp_path, ["jaq"], verify=True)

    assert (tmp_path / "jaq" / "com" / "acme" / "util" / "Foo.java").is_file()


def test_cli_writes_the_package_tree(tmp_path: Path):
    java_files = sorted(CASE.rglob("*.java"))

    assert jaq2pyq_main(["--outdir", str(tmp_path), *map(str, java_files)]) == 0

    assert (tmp_path / "com" / "acme" / "util" / "Foo.py").is_file()
    assert (tmp_path / "Plain.py").is_file()
