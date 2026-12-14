"""Three-level slide transition validation, cascade resolution, and Beamer mapping."""

from __future__ import annotations

BASE_TRANSITIONS: frozenset[str] = frozenset(
    {"none", "fade", "slide", "convex", "concave", "zoom", "flip", "blur"}
)
VALID_SPEEDS: frozenset[str] = frozenset({"fast", "default", "slow"})

_SPEED_DURATIONS: dict[str, str] = {
    "fast": "0.3",
    "default": "0.6",
    "slow": "1.2",
}


def validate_transition(value: str | None, *, fallback: str = "slide") -> tuple[str | None, bool]:
    """Validate and normalize a Reveal/Doxtr transition specification.

    Supports single transition names (``fade``, ``slide``, ``zoom``, ``flip``,
    ``blur``, ``convex``, ``concave``, ``none``) and asymmetric pairs such as
    ``zoom-in fade-out``. Returns ``(normalized, is_valid)``.
    """
    if value is None:
        return None, True
    cleaned = " ".join(str(value).strip().lower().split())
    if not cleaned:
        return None, True
    if cleaned in BASE_TRANSITIONS:
        return cleaned, True

    parts = cleaned.split(" ")
    if len(parts) == 2:
        p0, p1 = parts
        valid_pair = (p0.endswith("-in") and p1.endswith("-out")) or (
            p0.endswith("-out") and p1.endswith("-in")
        )
        if valid_pair:
            b0 = p0.rsplit("-", 1)[0]
            b1 = p1.rsplit("-", 1)[0]
            if b0 in BASE_TRANSITIONS and b1 in BASE_TRANSITIONS:
                return f"{p0} {p1}", True

    return fallback, False


def validate_speed(value: str | None, *, fallback: str = "default") -> tuple[str | None, bool]:
    """Validate and normalize a transition speed (``fast``, ``default``, ``slow``)."""
    if value is None:
        return None, True
    cleaned = str(value).strip().lower()
    if not cleaned:
        return None, True
    if cleaned in VALID_SPEEDS:
        return cleaned, True
    return fallback, False


def resolve_transition(
    global_val: str | None,
    deck_val: str | None,
    slide_val: str | None,
    *,
    default: str = "slide",
) -> str:
    """Resolve effective transition via 3-level cascade: slide > deck > global."""
    for candidate in (slide_val, deck_val, global_val):
        if candidate is not None and str(candidate).strip() != "":
            norm, ok = validate_transition(candidate, fallback=default)
            return norm if ok and norm is not None else default
    return default


def resolve_speed(
    global_val: str | None,
    deck_val: str | None,
    slide_val: str | None,
    *,
    default: str = "default",
) -> str:
    """Resolve effective transition speed via 3-level cascade: slide > deck > global."""
    for candidate in (slide_val, deck_val, global_val):
        if candidate is not None and str(candidate).strip() != "":
            norm, ok = validate_speed(candidate, fallback=default)
            return norm if ok and norm is not None else default
    return default


def extract_entry_transition(transition: str) -> str:
    """Return the primary/in transition token for systems with one effect per boundary."""
    cleaned = " ".join(transition.strip().lower().split())
    if not cleaned:
        return "slide"
    if cleaned in BASE_TRANSITIONS:
        return cleaned
    for token in cleaned.split(" "):
        if token.endswith("-in"):
            return token[:-3]
    first = cleaned.split(" ")[0]
    if "-" in first:
        return first.rsplit("-", 1)[0]
    return first


def transition_to_beamer(transition: str, speed: str = "default") -> str:
    """Convert a transition + speed into the matching LaTeX Beamer ``\\trans*`` command."""
    entry = extract_entry_transition(transition)
    if entry == "none":
        return ""
    dur = _SPEED_DURATIONS.get(speed.strip().lower(), "0.6")
    mapping = {
        "fade": f"\\transfade[duration={dur}]",
        "blur": f"\\transdissolve[duration={dur}]",
        "slide": f"\\transpush[duration={dur}, direction=0]",
        "convex": f"\\transwipe[duration={dur}, direction=0]",
        "concave": f"\\transwipe[duration={dur}, direction=180]",
        "zoom": f"\\transboxout[duration={dur}]",
        "flip": f"\\transsplitverticalout[duration={dur}]",
    }
    return mapping.get(entry, "")
