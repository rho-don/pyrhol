"""The workspace exposes one release version through every console script."""

import json
import tomllib
from pathlib import Path

import pytest

from jaq2as.cli import main as jaq2as_main
from jaq2jree.cli import main as jaq2jree_main
from jaq2pyq.cli import main as jaq2pyq_main
from pyq2x.cli import main as pyq2x_main
from pyq_common import __version__
from pyqcli.cli import main as java2x_main

ROOT = Path(__file__).resolve().parents[2]
VERSION = "0.12.12"


def test_release_version_is_the_only_source():
    assert __version__ == VERSION

    config = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert config["project"]["dynamic"] == ["version"]
    assert (
        config["tool"]["setuptools"]["dynamic"]["version"]["attr"]
        == "pyq_common.version.__version__"
    )

    # The npm workspace mirrors the release for its scripts/banner.
    manifest = json.loads((ROOT / "package.json").read_text())
    assert manifest["version"] == __version__


@pytest.mark.parametrize(
    ("main", "name"),
    [
        (jaq2pyq_main, "jaq2pyq"),
        (jaq2as_main, "jaq2as"),
        (jaq2jree_main, "jaq2jree"),
        (java2x_main, "java2x"),
    ],
)
def test_console_script_prints_version(main, name: str, capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])

    assert exc.value.code == 0
    assert capsys.readouterr().out == f"{name} {VERSION}\n"


def test_pyq2x_prints_workspace_version(capsys):
    # pyq2x delegates to py2many, whose own --version must not leak through.
    assert pyq2x_main(["--version"]) == 0
    assert capsys.readouterr().out == f"pyq2x {VERSION}\n"
