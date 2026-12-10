"""Shared policies used by both the JAQ and PYQ-to-target stages."""

from .keywords import (
    COMMON_RESERVED,
    JAQ_RESERVED,
    PYQ_INTRINSICS,
    PYTHON_KEYWORDS,
    PYTHON_RESERVED,
    PYTHON_SOFT_KEYWORDS,
    TARGET_RESERVED,
    escape_identifier,
    keywords_for,
)
from .access import Access, access_prefix, normalize_jaq_name, split_access_name
from .version import __version__

__all__ = [
    "Access",
    "COMMON_RESERVED",
    "JAQ_RESERVED",
    "PYQ_INTRINSICS",
    "PYTHON_KEYWORDS",
    "PYTHON_RESERVED",
    "PYTHON_SOFT_KEYWORDS",
    "TARGET_RESERVED",
    "access_prefix",
    "escape_identifier",
    "keywords_for",
    "normalize_jaq_name",
    "split_access_name",
    "__version__",
]
