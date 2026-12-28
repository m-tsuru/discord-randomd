from __future__ import annotations

from dataclasses import dataclass
import random
import re

MAX_DICE_PER_TERM = 100
MAX_TOTAL_DICE = 500
MAX_DICE_SIDES = 1_000_000
MAX_ROLL_DISPLAY = 30

_TOKEN_RE = re.compile(r"\s*([+-]?)\s*(?:(\d*)[dD](\d+)|(\d+))\s*")
_SYSTEM_RANDOM = random.SystemRandom()


class DiceError(ValueError):
    """Invalid dice notation or roll parameter."""


@dataclass(frozen=True)
class DiceTerm:
    sign: int  # +1 or -1
    count: int
    sides: int


@dataclass(frozen=True)
class ModifierTerm:
    sign: int  # +1 or -1
    value: int


Term = DiceTerm | ModifierTerm


@dataclass(frozen=True)
class RolledDiceTerm:
    term: DiceTerm
    rolls: tuple[int, ...]

    @property
    def subtotal(self) -> int:
        return self.term.sign * sum(self.rolls)


@dataclass(frozen=True)
class RolledModifierTerm:
    term: ModifierTerm

    @property
    def subtotal(self) -> int:
        return self.term.sign * self.term.value


RolledTerm = RolledDiceTerm | RolledModifierTerm


@dataclass(frozen=True)
class DiceRollResult:
    expression: str
    terms: tuple[RolledTerm, ...]
    total: int

    def format(self) -> str:
        """Format the roll result as a concise Discord message."""
        if (
            len(self.terms) == 1
            and isinstance(self.terms[0], RolledDiceTerm)
            and self.terms[0].term.sign == 1
            and self.terms[0].term.count == 1
        ):
            return f"🎲 `{self.expression}` → **{self.total}**"

        parts: list[str] = []
        for idx, rolled in enumerate(self.terms):
            sign = rolled.term.sign
            prefix = ""
            if idx == 0:
                if sign < 0:
                    prefix = "-"
            else:
                prefix = " + " if sign > 0 else " - "

            if isinstance(rolled, RolledDiceTerm):
                rolls = rolled.rolls
                if len(rolls) > MAX_ROLL_DISPLAY:
                    shown = ", ".join(str(r) for r in rolls[:MAX_ROLL_DISPLAY])
                    body = f"[{shown}, ... ({len(rolls)}個)]"
                else:
                    body = "[" + ", ".join(str(r) for r in rolls) + "]"
                parts.append(f"{prefix}{body}")
            else:
                parts.append(f"{prefix}{rolled.term.value}")

        detail = "".join(parts)
        return f"🎲 `{self.expression}` → {detail} = **{self.total}**"


def parse_dice_expression(expression: str) -> tuple[Term, ...]:
    """Parse a dice notation string such as '1d100', 'd20', or '2d6+1d4-1'."""
    text = expression.strip()
    if not text:
        raise DiceError("ダイス記法を入力してください（例: `1d100`, `2d6+3`）。")

    terms: list[Term] = []
    pos = 0
    total_dice = 0
    has_dice = False

    while pos < len(text):
        match = _TOKEN_RE.match(text, pos)
        if match is None:
            raise DiceError(
                f"無効なダイス記法です: `{expression}`（例: `1d100`, `2d6+3`）"
            )

        sign_str, count_str, sides_str, mod_str = match.groups()
        if terms and not sign_str:
            raise DiceError(
                f"無効なダイス記法です: `{expression}`（項の間には `+` または `-` が必要です）"
            )

        sign = -1 if sign_str == "-" else 1

        if sides_str is not None:
            has_dice = True
            count = int(count_str) if count_str else 1
            sides = int(sides_str)
            if count < 1 or count > MAX_DICE_PER_TERM:
                raise DiceError(
                    f"ダイスの個数は 1〜{MAX_DICE_PER_TERM} の範囲で指定してください。"
                )
            if sides < 1 or sides > MAX_DICE_SIDES:
                raise DiceError(
                    f"ダイスの面数は 1〜{MAX_DICE_SIDES} の範囲で指定してください。"
                )
            total_dice += count
            if total_dice > MAX_TOTAL_DICE:
                raise DiceError(
                    f"1回に振れるダイスの合計は最大 {MAX_TOTAL_DICE} 個です。"
                )
            terms.append(DiceTerm(sign=sign, count=count, sides=sides))
        else:
            assert mod_str is not None
            terms.append(ModifierTerm(sign=sign, value=int(mod_str)))

        pos = match.end()

    if not has_dice:
        raise DiceError(
            f"ダイス指定が含まれていません: `{expression}`（例: `1d100`, `2d6+3`）"
        )

    return tuple(terms)


def _canonical_expression(terms: tuple[Term, ...]) -> str:
    parts: list[str] = []
    for idx, term in enumerate(terms):
        prefix = ""
        if idx == 0:
            if term.sign < 0:
                prefix = "-"
        else:
            prefix = "+" if term.sign > 0 else "-"

        if isinstance(term, DiceTerm):
            parts.append(f"{prefix}{term.count}d{term.sides}")
        else:
            parts.append(f"{prefix}{term.value}")
    return "".join(parts)


def roll_dice(
    expression: str,
    *,
    rng: random.Random | None = None,
) -> DiceRollResult:
    """Parse and roll a dice expression."""
    terms = parse_dice_expression(expression)
    generator = rng if rng is not None else _SYSTEM_RANDOM

    rolled_terms: list[RolledTerm] = []
    total = 0

    for term in terms:
        if isinstance(term, DiceTerm):
            rolls = tuple(generator.randint(1, term.sides) for _ in range(term.count))
            rolled = RolledDiceTerm(term=term, rolls=rolls)
        else:
            rolled = RolledModifierTerm(term=term)
        rolled_terms.append(rolled)
        total += rolled.subtotal

    return DiceRollResult(
        expression=_canonical_expression(terms),
        terms=tuple(rolled_terms),
        total=total,
    )
