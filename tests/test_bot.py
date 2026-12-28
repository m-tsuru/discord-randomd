from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord

from discord_randomd.ai import AIError
from discord_randomd.bot import RandomBot


def _make_interaction(guild: object | None = None) -> SimpleNamespace:
    response = SimpleNamespace(send_message=AsyncMock(), defer=AsyncMock())
    followup = SimpleNamespace(send=AsyncMock())
    return SimpleNamespace(guild=guild, response=response, followup=followup)


def _make_guild() -> SimpleNamespace:
    alice = SimpleNamespace(id=1, display_name="Alice", mention="<@1>", bot=False)
    bob = SimpleNamespace(id=2, display_name="Bob", mention="<@2>", bot=False)
    bot_member = SimpleNamespace(id=3, display_name="Bot", mention="<@3>", bot=True)
    members_by_id = {1: alice, 2: bob, 3: bot_member}
    role = SimpleNamespace(id=999, name="Players", members=[alice, bob, bot_member])

    guild = SimpleNamespace(
        chunked=False,
        chunk=AsyncMock(),
        roles=[role],
        members=[alice, bob, bot_member],
        get_role=lambda rid: role if rid == 999 else None,
        get_member=lambda uid: members_by_id.get(uid),
    )
    return guild


def _get_command(bot: RandomBot, name: str):
    cmd = bot.tree.get_command(name)
    assert cmd is not None
    return cmd


async def test_dice_slash_command_success_and_error() -> None:
    bot = RandomBot()
    dice_cmd = _get_command(bot, "dice")

    interaction = _make_interaction()
    await dice_cmd.callback(interaction, "1d100")
    interaction.response.send_message.assert_awaited_once()
    msg = interaction.response.send_message.await_args.args[0]
    kwargs = interaction.response.send_message.await_args.kwargs
    assert msg.startswith("🎲 `1d100` → **")
    assert kwargs["allowed_mentions"].to_dict() == discord.AllowedMentions.none().to_dict()

    bad_interaction = _make_interaction()
    await dice_cmd.callback(bad_interaction, "invalid")
    bad_interaction.response.send_message.assert_awaited_once()
    assert bad_interaction.response.send_message.await_args.kwargs["ephemeral"] is True


async def test_shuffle_slash_command_text_and_role() -> None:
    bot = RandomBot()
    shuffle_cmd = _get_command(bot, "shuffle")

    # Plain items
    interaction = _make_interaction()
    await shuffle_cmd.callback(interaction, "a b c")
    msg = interaction.response.send_message.await_args.args[0]
    choices_line, result_line = msg.splitlines()
    assert choices_line == "選択肢: a, b, c"
    assert result_line.startswith("結果: ")
    assert sorted(result_line.removeprefix("結果: ").split()) == ["a", "b", "c"]
    assert (
        interaction.response.send_message.await_args.kwargs["allowed_mentions"].to_dict()
        == discord.AllowedMentions.none().to_dict()
    )

    # Role mention expansion: choices use plain display names, result uses mentions
    guild = _make_guild()
    role_interaction = _make_interaction(guild=guild)
    await shuffle_cmd.callback(role_interaction, "<@&999>")
    guild.chunk.assert_awaited_once()
    role_msg = role_interaction.response.send_message.await_args.args[0]
    role_choices_line, role_result_line = role_msg.splitlines()
    assert role_choices_line == "選択肢: Alice, Bob"
    assert sorted(role_result_line.removeprefix("結果: ").split()) == ["<@1>", "<@2>"]
    assert (
        role_interaction.response.send_message.await_args.kwargs["allowed_mentions"].to_dict()
        == discord.AllowedMentions.none().to_dict()
    )


async def test_pick_slash_command_text_and_role() -> None:
    bot = RandomBot()
    pick_cmd = _get_command(bot, "pick")

    # Plain items
    interaction = _make_interaction()
    await pick_cmd.callback(interaction, "a b c")
    msg = interaction.response.send_message.await_args.args[0]
    choices_line, result_line = msg.splitlines()
    assert choices_line == "選択肢: a, b, c"
    assert result_line.removeprefix("結果: ") in {"a", "b", "c"}

    # Role mention expansion: choices use plain display names, result uses mention
    guild = _make_guild()
    role_interaction = _make_interaction(guild=guild)
    await pick_cmd.callback(role_interaction, "<@&999>")
    role_msg = role_interaction.response.send_message.await_args.args[0]
    role_choices_line, role_result_line = role_msg.splitlines()
    assert role_choices_line == "選択肢: Alice, Bob"
    assert role_result_line.removeprefix("結果: ") in {"<@1>", "<@2>"}
    assert (
        role_interaction.response.send_message.await_args.kwargs["allowed_mentions"].to_dict()
        == discord.AllowedMentions.none().to_dict()
    )

    # Direct user mentions: choices use plain display names, result uses mention
    user_interaction = _make_interaction(guild=guild)
    await pick_cmd.callback(user_interaction, "<@1> <@2>")
    user_msg = user_interaction.response.send_message.await_args.args[0]
    user_choices_line, user_result_line = user_msg.splitlines()
    assert user_choices_line == "選択肢: Alice, Bob"
    assert user_result_line.removeprefix("結果: ") in {"<@1>", "<@2>"}

    # Pick multiple without duplicates (even when input contains duplicates)
    multi_interaction = _make_interaction()
    await pick_cmd.callback(multi_interaction, "a a b c", count=2)
    multi_msg = multi_interaction.response.send_message.await_args.args[0]
    multi_choices_line, multi_result_line = multi_msg.splitlines()
    assert multi_choices_line == "選択肢: a, b, c"
    picked_two = multi_result_line.removeprefix("結果: ").split(", ")
    assert len(picked_two) == 2
    assert len(set(picked_two)) == 2
    assert set(picked_two).issubset({"a", "b", "c"})

    # Count exceeding unique item count returns ephemeral error
    over_interaction = _make_interaction()
    await pick_cmd.callback(over_interaction, "a a b", count=3)
    assert over_interaction.response.send_message.await_args.kwargs["ephemeral"] is True


async def test_ask_slash_command_unconfigured() -> None:
    bot = RandomBot(ai_client=None)
    ask_cmd = _get_command(bot, "ask")

    interaction = _make_interaction()
    await ask_cmd.callback(interaction, "こんにちは")
    interaction.response.send_message.assert_awaited_once()
    assert "SAKURA_AI_TOKEN" in interaction.response.send_message.await_args.args[0]
    assert interaction.response.send_message.await_args.kwargs["ephemeral"] is True


async def test_ask_slash_command_success_and_error() -> None:
    fake_ai = SimpleNamespace(
        ask=AsyncMock(return_value=("gpt-oss-120b", "テスト回答です。")),
        close=AsyncMock(),
    )
    bot = RandomBot(ai_client=fake_ai)  # type: ignore[arg-type]
    ask_cmd = _get_command(bot, "ask")

    interaction = _make_interaction()
    await ask_cmd.callback(interaction, "質問です", model="custom-model")
    interaction.response.defer.assert_awaited_once_with(thinking=True)
    fake_ai.ask.assert_awaited_once_with("質問です", model="custom-model")
    interaction.followup.send.assert_awaited_once()
    msg = interaction.followup.send.await_args.args[0]
    assert msg == "> 質問です\n\nテスト回答です。\n-# model: gpt-oss-120b"
    assert (
        interaction.followup.send.await_args.kwargs["allowed_mentions"].to_dict()
        == discord.AllowedMentions.none().to_dict()
    )

    # Long answer splits across multiple followup messages
    long_ai = SimpleNamespace(
        ask=AsyncMock(return_value=("gpt-oss-120b", "a" * 2500)),
        close=AsyncMock(),
    )
    long_bot = RandomBot(ai_client=long_ai)  # type: ignore[arg-type]
    long_cmd = _get_command(long_bot, "ask")
    long_interaction = _make_interaction()
    await long_cmd.callback(long_interaction, "長い回答")
    assert long_interaction.followup.send.await_count >= 2
    for call in long_interaction.followup.send.await_args_list:
        assert len(call.args[0]) <= 2000

    # AIError sends error message via followup
    err_ai = SimpleNamespace(
        ask=AsyncMock(side_effect=AIError("レート制限に達しました。")),
        close=AsyncMock(),
    )
    err_bot = RandomBot(ai_client=err_ai)  # type: ignore[arg-type]
    err_cmd = _get_command(err_bot, "ask")
    err_interaction = _make_interaction()
    await err_cmd.callback(err_interaction, "失敗する質問")
    err_interaction.followup.send.assert_awaited_once()
    assert "レート制限" in err_interaction.followup.send.await_args.args[0]
