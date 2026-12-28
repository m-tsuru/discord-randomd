from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import random
import re
from typing import Protocol, TypeVar

_ROLE_MENTION_RE = re.compile(r"^<@&(\d+)>$")
_USER_MENTION_RE = re.compile(r"^<@!?(\d+)>$")
_SYSTEM_RANDOM = random.SystemRandom()
T = TypeVar("T")


class ItemError(ValueError):
    """Error during item parsing, role expansion, or selection."""


@dataclass(frozen=True)
class ResolvedMember:
    id: int
    display_name: str
    mention: str


@dataclass(frozen=True)
class ExpandedItem:
    choice_text: str
    result_text: str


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

    async def resolve_member_id(self, user_id: int) -> ResolvedMember | None:
        """Return a member for user_id, or None if not found."""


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
) -> list[ExpandedItem]:
    """Tokenize items and expand Discord mentions so choices use plain names and results use mentions."""
    tokens = tokenize_items(raw)
    if not tokens:
        raise ItemError("項目またはロールメンションを指定してください。")

    expanded: list[ExpandedItem] = []
    seen_member_ids: set[int] = set()

    def _append_member(member: ResolvedMember, *, deduplicate: bool) -> None:
        if deduplicate and member.id in seen_member_ids:
            return
        seen_member_ids.add(member.id)
        expanded.append(
            ExpandedItem(
                choice_text=member.display_name,
                result_text=member.mention,
            )
        )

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
                _append_member(member, deduplicate=True)
            continue

        if token == "@everyone":
            if resolver is None:
                raise ItemError("ロールの展開はサーバー内でのみ使用できます。")
            members = await resolver.resolve_everyone(include_bots=include_bots)
            if not members:
                raise ItemError("該当するメンバーがいません。")
            for member in members:
                _append_member(member, deduplicate=True)
            continue

        user_match = _USER_MENTION_RE.match(token)
        if user_match is not None and resolver is not None:
            member = await resolver.resolve_member_id(int(user_match.group(1)))
            if member is not None:
                _append_member(member, deduplicate=False)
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
                    _append_member(member, deduplicate=True)
                continue

        expanded.append(ExpandedItem(choice_text=token, result_text=token))

    return expanded


def deduplicate_items(items: Sequence[T]) -> list[T]:
    """Return items with duplicates removed while preserving first-seen order."""
    return list(dict.fromkeys(items))


def shuffle_items(
    items: Sequence[T],
    *,
    rng: random.Random | None = None,
) -> list[T]:
    """Return a newly shuffled list of items."""
    if not items:
        raise ItemError("シャッフルする項目がありません。")
    generator = rng if rng is not None else _SYSTEM_RANDOM
    result = list(items)
    generator.shuffle(result)
    return result


def pick_items(
    items: Sequence[T],
    count: int = 1,
    *,
    rng: random.Random | None = None,
) -> list[T]:
    """Pick `count` distinct items at random without replacement."""
    unique_items = deduplicate_items(items)
    if not unique_items:
        raise ItemError("選択する項目がありません。")
    if count < 1:
        raise ItemError("選ぶ個数は 1 以上で指定してください。")
    if count > len(unique_items):
        raise ItemError(
            f"項目数 ({len(unique_items)}) より多い個数 ({count}) は選べません。"
        )
    generator = rng if rng is not None else _SYSTEM_RANDOM
    return generator.sample(unique_items, count)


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
    choices: Sequence[ExpandedItem],
    result: Sequence[ExpandedItem],
    *,
    choice_sep: str = ", ",
    result_sep: str = " ",
    max_length: int = 1900,
) -> str:
    """Format a response listing input choices (plain names) and the result (mentions)."""
    prefix_choices = "選択肢: "
    prefix_result = "\n結果: "
    overhead = len(prefix_choices) + len(prefix_result)
    available = max(20, max_length - overhead)

    result_budget = available // 2
    result_text = format_items_output(
        [item.result_text for item in result],
        sep=result_sep,
        max_length=result_budget,
    )
    choices_budget = available - len(result_text)
    choices_text = format_items_output(
        [item.choice_text for item in choices],
        sep=choice_sep,
        max_length=choices_budget,
    )
    return f"{prefix_choices}{choices_text}{prefix_result}{result_text}"
