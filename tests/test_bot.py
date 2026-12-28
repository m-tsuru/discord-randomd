from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord

from discord_randomd.bot import RandomBot


def _make_interaction(guild: object | None = None) -> SimpleNamespace:
    response = SimpleNamespace(send_message=AsyncMock())
    return SimpleNamespace(guild=guild, response=response)


def _make_guild() -> SimpleNamespace:
    alice = SimpleNamespace(id=1, mention="<@1>", bot=False)
    bob = SimpleNamespace(id=2, mention="<@2>", bot=False)
    bot_member = SimpleNamespace(id=3, mention="<@3>", bot=True)
    role = SimpleNamespace(id=999, name="Players", members=[alice, bob, bot_member])

    guild = SimpleNamespace(
        chunked=False,
        chunk=AsyncMock(),
        roles=[role],
        members=[alice, bob, bot_member],
        get_role=lambda rid: role if rid == 999 else None,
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
    assert sorted(msg.split()) == ["a", "b", "c"]
    assert (
        interaction.response.send_message.await_args.kwargs["allowed_mentions"].to_dict()
        == discord.AllowedMentions.none().to_dict()
    )

    # Role mention expansion
    guild = _make_guild()
    role_interaction = _make_interaction(guild=guild)
    await shuffle_cmd.callback(role_interaction, "<@&999>")
    guild.chunk.assert_awaited_once()
    role_msg = role_interaction.response.send_message.await_args.args[0]
    assert sorted(role_msg.split()) == ["<@1>", "<@2>"]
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
    picked = interaction.response.send_message.await_args.args[0]
    assert picked in {"a", "b", "c"}

    # Role mention expansion
    guild = _make_guild()
    role_interaction = _make_interaction(guild=guild)
    await pick_cmd.callback(role_interaction, "<@&999>")
    picked_member = role_interaction.response.send_message.await_args.args[0]
    assert picked_member in {"<@1>", "<@2>"}
    assert (
        role_interaction.response.send_message.await_args.kwargs["allowed_mentions"].to_dict()
        == discord.AllowedMentions.none().to_dict()
    )
