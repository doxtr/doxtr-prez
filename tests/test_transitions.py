"""Unit tests for the 3-level slide transition cascade and Beamer mapping."""

from __future__ import annotations

from doxtr_prez.transitions import (
    extract_entry_transition,
    resolve_speed,
    resolve_transition,
    transition_to_beamer,
    validate_speed,
    validate_transition,
)


def test_validate_single_and_asymmetric_transitions() -> None:
    assert validate_transition("fade") == ("fade", True)
    assert validate_transition("  ZOOM ") == ("zoom", True)
    assert validate_transition("zoom-in   fade-out") == ("zoom-in fade-out", True)
    assert validate_transition("none") == ("none", True)
    assert validate_transition(None) == (None, True)

    val, ok = validate_transition("bogus-fx", fallback="slide")
    assert ok is False
    assert val == "slide"


def test_validate_speed() -> None:
    assert validate_speed("FAST") == ("fast", True)
    assert validate_speed("default") == ("default", True)
    assert validate_speed("slow") == ("slow", True)
    assert validate_speed("turbo") == ("default", False)


def test_three_level_transition_cascade() -> None:
    # Global default wins when deck and slide are unset.
    assert resolve_transition("convex", None, None) == "convex"
    # Deck local-global overrides global.
    assert resolve_transition("convex", "zoom", None) == "zoom"
    # Slide inline overrides both deck and global — including explicit "none".
    assert resolve_transition("convex", "zoom", "none") == "none"
    assert resolve_transition("convex", "zoom", "flip") == "flip"
    assert resolve_transition("slide", "fade", "zoom-in fade-out") == "zoom-in fade-out"


def test_three_level_speed_cascade() -> None:
    assert resolve_speed("slow", None, None) == "slow"
    assert resolve_speed("slow", "fast", None) == "fast"
    assert resolve_speed("slow", "fast", "default") == "default"


def test_extract_entry_and_beamer_mapping() -> None:
    assert extract_entry_transition("zoom-in fade-out") == "zoom"
    assert extract_entry_transition("fade-out blur-in") == "blur"
    assert transition_to_beamer("none", "fast") == ""
    assert transition_to_beamer("fade", "fast") == r"\transfade[duration=0.3]"
    assert transition_to_beamer("slide", "default") == r"\transpush[duration=0.6, direction=0]"
    assert transition_to_beamer("zoom-in fade-out", "slow") == r"\transboxout[duration=1.2]"
    assert transition_to_beamer("blur", "default") == r"\transdissolve[duration=0.6]"
    assert transition_to_beamer("flip", "fast") == r"\transsplitverticalout[duration=0.3]"
    assert transition_to_beamer("concave", "default") == r"\transwipe[duration=0.6, direction=180]"
