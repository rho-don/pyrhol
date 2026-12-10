"""Access/visibility encoding shared by JAQ->PYQ and pyq2x.

PYQ carries access in the identifier prefix (see specs/pyq.md):
  public        -> name
  default/pkg   -> _name
  private       -> _p_name

The prefix is stripped by backends that can express the intended scope.
"""

from __future__ import annotations

from enum import Enum


class Access(Enum):
    PUBLIC = "public"
    INTERNAL = "internal"  # Java default/package-private (and protected in JAQ)
    PRIVATE = "private"


def access_prefix(access: Access) -> str:
    if access is Access.PUBLIC:
        return ""
    if access is Access.INTERNAL:
        return "_"
    if access is Access.PRIVATE:
        return "_p_"
    raise ValueError(access)


def split_access_name(name: str) -> tuple[Access, str]:
    """Return (access, stripped_base_name) for a PYQ identifier."""
    if name.startswith("_p_") and len(name) > 3:
        return Access.PRIVATE, name[3:]
    # "_p_" alone is ambiguous; leave it unchanged.
    if name == "_p_":
        return Access.PUBLIC, name
    if name.startswith("_") and not name.startswith("__") and len(name) > 1:
        return Access.INTERNAL, name[1:]
    return Access.PUBLIC, name


def normalize_jaq_name(name: str, access: Access) -> tuple[str, str | None]:
    """Normalize a Java identifier and apply a PYQ access prefix.

    Returns (encoded_name, warning_or_none).
    """
    warning = None
    base = name
    if name.startswith("_"):
        # Discouraged; strip one leading underscore to avoid synthesizing '__'.
        base = name[1:] or name
        warning = (
            f"JAQ identifier '{name}' starts with '_' (discouraged); "
            f"normalized to base '{base}' before access encoding"
        )
    return f"{access_prefix(access)}{base}", warning
