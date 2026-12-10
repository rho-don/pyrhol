"""Unit tests for the reserved-word policy shared by both stages."""

from pyq_common import (
    JAQ_RESERVED,
    PYQ_INTRINSICS,
    escape_identifier,
    keywords_for,
)

REQUIRED_SHARED_WORDS = (
    # Python
    "lambda",
    "None",
    "self",
    # Rust
    "async",
    "dyn",
    "fn",
    "let",
    "match",
    # TypeScript / AssemblyScript
    "function",
    "interface",
    # Go
    "func",
    "range",
    # Kotlin
    "fun",
    "val",
    "when",
    # Swift
    "guard",
    "protocol",
    # Ruby
    "def",
    "elsif",
    "end",
    # C++
    "nullptr",
    "template",
    "typename",
    "virtual",
)


def test_shared_superset_covers_required_words():
    missing = sorted(set(REQUIRED_SHARED_WORDS) - JAQ_RESERVED)
    assert not missing, f"missing from JAQ_RESERVED: {missing}"


def test_escape_appends_one_underscore():
    for name in REQUIRED_SHARED_WORDS:
        assert escape_identifier(name, JAQ_RESERVED) == name + "_"


def test_jaq_avoids_collisions_with_trailing_underscores():
    assert (
        escape_identifier("match", JAQ_RESERVED, trailing_underscore=True) == "match_"
    )
    assert (
        escape_identifier("match_", JAQ_RESERVED, trailing_underscore=True) == "match__"
    )
    # The rule applies even when the original name is not otherwise reserved.
    assert (
        escape_identifier("safe_", JAQ_RESERVED, trailing_underscore=True) == "safe__"
    )


def test_pyq_does_not_double_escape():
    rust = keywords_for("rust")
    for already_safe in ("match_", "match__", "lambda_", "fn_", "let_"):
        assert escape_identifier(already_safe, rust) == already_safe


def test_targets_get_their_extra_words():
    rust = keywords_for("rust")
    assert {"let", "dyn", "async", "self"} <= rust
    assert {"when", "val", "fun"} <= keywords_for("kotlin")
    assert {"guard", "protocol"} <= keywords_for("swift")
    assert "virtual" in keywords_for("cpp")


def test_vlang_and_dlang_aliases():
    assert keywords_for("vlang") == keywords_for("v")
    assert keywords_for("dlang") == keywords_for("d")


def test_self_is_an_intrinsic_but_still_reserved_for_jaq():
    assert "self" in PYQ_INTRINSICS
    assert "self" in JAQ_RESERVED
