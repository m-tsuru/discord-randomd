from __future__ import annotations

import random

import pytest

from discord_randomd.dice import (
    MAX_DICE_PER_TERM,
    MAX_DICE_SIDES,
    MAX_ROLL_DISPLAY,
    DiceError,
    DiceTerm,
    ModifierTerm,
    parse_dice_expression,
    roll_dice,
)


def test_parse_basic_dice() -> None:
    assert parse_dice_expression("1d100") == (DiceTerm(sign=1, count=1, sides=100),)
    assert parse_dice_expression("D20") == (DiceTerm(sign=1, count=1, sides=20),)
    assert parse_dice_expression("  3d6 ") == (DiceTerm(sign=1, count=3, sides=6),)


def test_parse_multiple_terms_and_modifiers() -> None:
    assert parse_dice_expression("2d6 + 1d4 - 3") == (
        DiceTerm(sign=1, count=2, sides=6),
        DiceTerm(sign=1, count=1, sides=4),
        ModifierTerm(sign=-1, value=3),
    )


def test_roll_single_die_format() -> None:
    rng = random.Random(42)
    expected = random.Random(42).randint(1, 100)
    result = roll_dice("1d100", rng=rng)
    assert result.expression == "1d100"
    assert result.total == expected
    assert result.format() == f"🎲 `1d100` → **{expected}**"


def test_roll_multiple_dice_and_modifier_format() -> None:
    rng = random.Random(7)
    ref = random.Random(7)
    r1, r2 = ref.randint(1, 6), ref.randint(1, 6)
    result = roll_dice("2d6+3", rng=rng)
    assert result.total == r1 + r2 + 3
    assert result.format() == f"🎲 `2d6+3` → [{r1}, {r2}] + 3 = **{r1 + r2 + 3}**"


def test_roll_truncates_many_dice_display() -> None:
    rng = random.Random(0)
    result = roll_dice("50d6", rng=rng)
    formatted = result.format()
    assert f"... (50個)" in formatted
    assert str(result.total) in formatted
    assert len(formatted) < 500
    assert MAX_ROLL_DISPLAY < 50


@pytest.mark.parametrize(
    "bad_expr",
    [
        "",
        "   ",
        "abc",
        "100",
        "0d6",
        "1d0",
        "1d6 2d6",
        "1d6+",
        f"{MAX_DICE_PER_TERM + 1}d6",
        f"1d{MAX_DICE_SIDES + 1}",
        "100d6+100d6+100d6+100d6+100d6+1d6",
    ],
)
def test_invalid_expressions_raise(bad_expr: str) -> None:
    with pytest.raises(DiceError):
        roll_dice(bad_expr)
