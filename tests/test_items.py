from __future__ import annotations

import random

import pytest

from discord_randomd.items import (
    ExpandedItem,
    ItemError,
    ResolvedMember,
    expand_items,
    format_command_result,
    format_items_output,
    pick_items,
    shuffle_items,
    tokenize_items,
)


class FakeRoleResolver:
    def __init__(
        self,
        roles: dict[int, tuple[str, list[tuple[int, str, str, bool]]]],
        everyone: list[tuple[int, str, str, bool]] | None = None,
    ) -> None:
        self._roles = roles
        self._everyone = everyone or []
        self._members: dict[int, ResolvedMember] = {}
        for _, members in roles.values():
            for mid, name, mention, _ in members:
                self._members[mid] = ResolvedMember(
                    id=mid, display_name=name, mention=mention
                )
        for mid, name, mention, _ in self._everyone:
            self._members[mid] = ResolvedMember(
                id=mid, display_name=name, mention=mention
            )

    @staticmethod
    def _filter(
        members: list[tuple[int, str, str, bool]], include_bots: bool
    ) -> list[ResolvedMember]:
        return [
            ResolvedMember(id=mid, display_name=name, mention=mention)
            for mid, name, mention, is_bot in members
            if include_bots or not is_bot
        ]

    async def resolve_role_id(
        self, role_id: int, *, include_bots: bool
    ) -> tuple[str, list[ResolvedMember]] | None:
        if role_id not in self._roles:
            return None
        name, members = self._roles[role_id]
        return name, self._filter(members, include_bots)

    async def resolve_role_name(
        self, role_name: str, *, include_bots: bool
    ) -> tuple[str, list[ResolvedMember]] | None:
        for name, members in self._roles.values():
            if name == role_name:
                return name, self._filter(members, include_bots)
        return None

    async def resolve_everyone(
        self, *, include_bots: bool
    ) -> list[ResolvedMember]:
        return self._filter(self._everyone, include_bots)

    async def resolve_member_id(self, user_id: int) -> ResolvedMember | None:
        return self._members.get(user_id)


def test_tokenize_items() -> None:
    assert tokenize_items("a b c") == ["a", "b", "c"]
    assert tokenize_items("a　b  c") == ["a", "b", "c"]
    assert tokenize_items('"team a" \'team b\' c') == ["team a", "team b", "c"]
    assert tokenize_items('"unclosed a b') == ['"unclosed', "a", "b"]
    assert tokenize_items("   ") == []


async def test_expand_plain_items() -> None:
    assert await expand_items("a b c") == [
        ExpandedItem("a", "a"),
        ExpandedItem("b", "b"),
        ExpandedItem("c", "c"),
    ]
    # Explicit duplicate text items are preserved (useful for weighted pick)
    assert await expand_items("a a b") == [
        ExpandedItem("a", "a"),
        ExpandedItem("a", "a"),
        ExpandedItem("b", "b"),
    ]


async def test_expand_role_mention_excludes_bots_by_default() -> None:
    resolver = FakeRoleResolver(
        roles={
            111: (
                "Players",
                [
                    (1, "Alice", "<@1>", False),
                    (2, "Bob", "<@2>", False),
                    (3, "Bot", "<@3>", True),
                ],
            )
        }
    )
    assert await expand_items("<@&111>", resolver=resolver) == [
        ExpandedItem("Alice", "<@1>"),
        ExpandedItem("Bob", "<@2>"),
    ]
    assert await expand_items(
        "<@&111>", resolver=resolver, include_bots=True
    ) == [
        ExpandedItem("Alice", "<@1>"),
        ExpandedItem("Bob", "<@2>"),
        ExpandedItem("Bot", "<@3>"),
    ]


async def test_expand_multiple_roles_deduplicates_members_and_mixes_text() -> None:
    resolver = FakeRoleResolver(
        roles={
            111: (
                "TeamA",
                [(1, "Alice", "<@1>", False), (2, "Bob", "<@2>", False)],
            ),
            222: (
                "TeamB",
                [(2, "Bob", "<@2>", False), (3, "Charlie", "<@3>", False)],
            ),
        }
    )
    expanded = await expand_items("<@&111> <@&222> Guest", resolver=resolver)
    assert expanded == [
        ExpandedItem("Alice", "<@1>"),
        ExpandedItem("Bob", "<@2>"),
        ExpandedItem("Charlie", "<@3>"),
        ExpandedItem("Guest", "Guest"),
    ]


async def test_expand_user_mention_role_name_and_everyone() -> None:
    resolver = FakeRoleResolver(
        roles={
            111: (
                "TeamA",
                [(1, "Alice", "<@1>", False), (2, "Bob", "<@2>", False)],
            )
        },
        everyone=[
            (1, "Alice", "<@1>", False),
            (2, "Bob", "<@2>", False),
            (9, "Bot", "<@9>", True),
        ],
    )
    assert await expand_items("<@1> <@!2>", resolver=resolver) == [
        ExpandedItem("Alice", "<@1>"),
        ExpandedItem("Bob", "<@2>"),
    ]
    assert await expand_items("@TeamA", resolver=resolver) == [
        ExpandedItem("Alice", "<@1>"),
        ExpandedItem("Bob", "<@2>"),
    ]
    assert await expand_items("@everyone", resolver=resolver) == [
        ExpandedItem("Alice", "<@1>"),
        ExpandedItem("Bob", "<@2>"),
    ]
    # Non-matching @token stays as literal text
    assert await expand_items("@unknown a", resolver=resolver) == [
        ExpandedItem("@unknown", "@unknown"),
        ExpandedItem("a", "a"),
    ]


async def test_expand_role_errors() -> None:
    resolver = FakeRoleResolver(
        roles={111: ("Empty", [(9, "Bot", "<@9>", True)])},
    )
    with pytest.raises(ItemError, match="サーバー内"):
        await expand_items("<@&111>", resolver=None)
    with pytest.raises(ItemError, match="見つかりません"):
        await expand_items("<@&999>", resolver=resolver)
    with pytest.raises(ItemError, match="メンバーがいません"):
        await expand_items("<@&111>", resolver=resolver, include_bots=False)
    with pytest.raises(ItemError):
        await expand_items("   ", resolver=resolver)


def test_shuffle_and_pick() -> None:
    items = ["a", "b", "c"]
    shuffled = shuffle_items(items, rng=random.Random(1))
    assert sorted(shuffled) == ["a", "b", "c"]
    assert items == ["a", "b", "c"]  # original not mutated

    picked_one = pick_items(items, count=1, rng=random.Random(1))
    assert len(picked_one) == 1
    assert picked_one[0] in items

    picked_two = pick_items(items, count=2, rng=random.Random(1))
    assert len(picked_two) == 2
    assert len(set(picked_two)) == 2

    # Duplicate input items are deduplicated so results never repeat
    picked_dedup = pick_items(["a", "a", "b"], count=2, rng=random.Random(1))
    assert sorted(picked_dedup) == ["a", "b"]

    with pytest.raises(ItemError):
        pick_items(["a", "a", "b"], count=3)
    with pytest.raises(ItemError):
        pick_items(items, count=4)
    with pytest.raises(ItemError):
        pick_items(items, count=0)


def test_format_items_output_truncation() -> None:
    assert format_items_output(["b", "a", "c"]) == "b a c"
    long_items = [f"item{i}" for i in range(500)]
    out = format_items_output(long_items, max_length=100)
    assert len(out) <= 100
    assert "... (他 " in out


def test_format_command_result() -> None:
    plain = [ExpandedItem("a", "a"), ExpandedItem("b", "b"), ExpandedItem("c", "c")]
    out = format_command_result(plain, [plain[1]])
    assert out == "選択肢: a, b, c\n結果: b"

    members = [
        ExpandedItem("Alice", "<@1>"),
        ExpandedItem("Bob", "<@2>"),
    ]
    member_out = format_command_result(members, [members[1]])
    assert member_out == "選択肢: Alice, Bob\n結果: <@2>"

    long_items = [ExpandedItem(f"item{i}", f"item{i}") for i in range(500)]
    bounded = format_command_result(long_items, long_items, max_length=200)
    assert len(bounded) <= 200
    assert bounded.startswith("選択肢: ")
    assert "\n結果: " in bounded
