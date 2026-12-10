"""JAQ (JDK 6 source level) target for pyq2x.

JAQ is the Java subset described in ``specs/jaq.md``.  The output is written
for ``javac --release 6`` and formatted with the workspace copy of
google-java-format when it is available.
"""

import os
from pathlib import Path

from py2many.language import LanguageSettings

from .transpiler import JavaTranspiler

_GOOGLE_JAVA_FORMAT = "google-java-format-1.9-all-deps.jar"


def _formatter():
    # lib/ lives at the repository root:
    # src/pyq2x/py2many/pyjaq/__init__.py -> repo/lib
    root = Path(__file__).resolve().parents[4]
    jar = root / "lib" / _GOOGLE_JAVA_FORMAT
    if not jar.is_file():
        return None
    return ["java", "-jar", str(jar), "--replace"]


def settings(args, env=os.environ):
    return LanguageSettings(
        JavaTranspiler(),
        ".java",
        "JAQ (JDK 6)",
        _formatter(),
        indent=4,
    )
