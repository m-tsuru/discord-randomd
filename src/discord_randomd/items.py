from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import random
import re
from typing import Protocol

_ROLE_MENTION_RE = re.compile(r"^<@&(\d+)>$")
_SYSTEM_RANDOM = random.SystemRandom()


class ItemError(ValueError):
    """Error during item parsing, role expansion, or selection."""


@dataclass(frozen=True)
class ResolvedMember:
    id: int
    display: str


class RoleResolver(Protocol):
    async def resolve_role_id(
        self, role_id: int, *, include_bots: bool
    ) -> tuple[str, list[ResolvedMember]] | None:
        """Return (role_name, members) for role_id, or None if not found."""

    async def resolve_role_name(
        self, role_name: str, *, include_bots: bool
    ) -> tuple[str, list[ResolvedMember]] | None:
        """Return (role_name, members) for an exact role name, or None if not found."""

    async def resolve_everyone(
        self, *, include_bots: bool
    ) -> list[ResolvedMember]:
        """Return members for @everyone."""


def tokenize_items(raw: str) -> list[str]:
    """Split input text into items on whitespace (ASCII & full-width), honoring quotes."""
    text = raw.strip()
    if not text:
        return []

    tokens: list[str] = []
    buf: list[str] = []
    quote_char: str | None = None
    in_token = False

    for ch in text:
        if quote_char is not None:
            if ch == quote_char:
                quote_char = None
            else:
                buf.append(ch)
        elif ch in ('"', "'") and not in_token:
            quote_char = ch
            in_token = True
        elif ch.isspace():
            if in_token:
                tokens.append("".join(buf))
                buf.clear()
                in_token = False
        else:
            buf.append(ch)
            in_token = True

    if quote_char is not None:
        # Unmatched quote: fall back to simple whitespace split
        return [tok for tok in text.split() if tok]

    if in_token:
        tokens.append("".join(buf))

    return [tok for tok in tokens if tok]


async def expand_items(
    raw: str,
    resolver: RoleResolver | None = None,
    *,
    include_bots: bool = False,
) -> list[str]:
    """Tokenize items and expand any Discord role mentions into member displays."""
    tokens = tokenize_items(raw)
    if not tokens:
        raise ItemError("項目またはロールメンションを指定してください。")

    expanded: list[str] = []
    seen_member_ids: set[int] = set()

    for token in tokens:
        role_match = _ROLE_MENTION_RE.match(token)
        if role_match is not None:
            if resolver is None:
                raise ItemError("ロールの展開はサーバー内でのみ使用できます。")
            role_id = int(role_match.group(1))
            resolved = await resolver.resolve_role_id(
                role_id, include_bots=include_bots
            )
            if resolved is None:
                raise ItemError(f"ロール `{token}` が見つかりません。")
            role_name, members = resolved
            if not members:
                raise ItemError(
                    f"ロール `@{role_name}` に該当するメンバーがいません。"
                )
            for member in members:
                if member.id not in seen_member_ids:
                    seen_member_ids.add(member.id)
                    expanded.append(member.display)
            continue

        if token == "@everyone":
            if resolver is None:
                raise ItemError("ロールの展開はサーバー内でのみ使用できます。")
            members = await resolver.resolve_everyone(include_bots=include_bots)
            if not members:
                raise ItemError("該当するメンバーがいません。")
            for member in members:
                if member.id not in seen_member_ids:
                    seen_member_ids.add(member.id)
                    expanded.append(member.display)
            continue

        if token.startswith("@") and len(token) > 1 and resolver is not None:
            resolved = await resolver.resolve_role_name(
                token[1:], include_bots=include_bots
            )
            if resolved is not None:
                role_name, members = resolved
                if not members:
                    raise ItemError(
                        f"ロール `@{role_name}` に該当するメンバーがいません。"
                    )
                for member in members:
                    if member.id not in seen_member_ids:
                        seen_member_ids.add(member.id)
                        expanded.append(member.display)
                continue

        expanded.append(token)

    return expanded


def shuffle_items(
    items: Sequence[str],
    *,
    rng: random.Random | None = None,
) -> list[str]:
    """Return a newly shuffled list of items."""
    if not items:
        raise ItemError("シャッフルする項目がありません。")
    generator = rng if rng is not None else _SYSTEM_RANDOM
    result = list(items)
    generator.shuffle(result)
    return result


def pick_items(
    items: Sequence[str],
    count: int = 1,
    *,
    rng: random.Random | None = None,
) -> list[str]:
    """Pick `count` distinct items at random without replacement."""
    if not items:
        raise ItemError("選択する項目がありません。")
    if count < 1:
        raise ItemError("選ぶ個数は 1 以上で指定してください。")
    if count > len(items):
        raise ItemError(
            f"項目数 ({len(items)}) より多い個数 ({count}) は選べません。"
        )
    generator = rng if rng is not None else _SYSTEM_RANDOM
    return generator.sample(list(items), count)


def format_items_output(
    items: Sequence[str],
    *,
    sep: str = " ",
    max_length: int = 1900,
) -> str:
    """Join items with `sep` while staying safely under Discord's message length limit."""
    joined = sep.join(items)
    if len(joined) <= max_length:
        return joined

    parts: list[str] = []
    current_len = 0
    for idx, item in enumerate(items):
        sep_len = len(sep) if parts else 0
        remaining = len(items) - idx
        suffix = f"{sep}... (他 {remaining} 件)"
        if current_len + sep_len + len(item) + len(suffix) > max_length:
            if not parts:
                return item[: max(0, max_length - 3)] + "..."
            parts.append(f"... (他 {remaining} 件)")
            break
        parts.append(item)
        current_len += sep_len + len(item)

    return sep.join(parts)


def format_command_result(
    choices: Sequence[str],
    result: Sequence[str],
    *,
    choice_sep: str = ", ",
    result_sep: str = " ",
    max_length: int = 1900,
) -> str:
    """Format a response listing both the input choices and the result."""
    prefix_choices = "選択肢: "
    prefix_result = "\n結果: "
    overhead = len(prefix_choices) + len(prefix_result)
    available = max(20, max_length - overhead)

    result_budget = available // 2
    result_text = format_items_output(
        result, sep=result_sep, max_length=result_budget
    )
    choices_budget = available - len(result_text)
    choices_text = format_items_output(
        choices, sep=choice_sep, max_length=choices_budget
    )
    return f"{prefix_choices}{choices_text}{prefix_result}{result_text}"
