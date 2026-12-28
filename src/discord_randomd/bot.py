from __future__ import annotations

import logging

import discord
from discord import app_commands

from discord_randomd.ai import AIError, SakuraAIClient, format_ask_messages
from discord_randomd.dice import DiceError, roll_dice
from discord_randomd.items import (
    ItemError,
    ResolvedMember,
    deduplicate_items,
    expand_items,
    format_command_result,
    pick_items,
    shuffle_items,
)

logger = logging.getLogger(__name__)


class GuildRoleResolver:
    """Resolve Discord guild roles into their member mentions."""

    def __init__(self, guild: discord.Guild) -> None:
        self._guild = guild

    async def _ensure_chunked(self) -> None:
        if not self._guild.chunked:
            await self._guild.chunk()

    @staticmethod
    def _to_resolved(member: discord.Member) -> ResolvedMember:
        return ResolvedMember(
            id=member.id,
            display_name=member.display_name,
            mention=member.mention,
        )

    @classmethod
    def _filter_members(
        cls, members: list[discord.Member], *, include_bots: bool
    ) -> list[ResolvedMember]:
        return [
            cls._to_resolved(m)
            for m in members
            if include_bots or not m.bot
        ]

    async def resolve_role_id(
        self, role_id: int, *, include_bots: bool
    ) -> tuple[str, list[ResolvedMember]] | None:
        await self._ensure_chunked()
        role = self._guild.get_role(role_id)
        if role is None:
            return None
        return role.name, self._filter_members(
            list(role.members), include_bots=include_bots
        )

    async def resolve_role_name(
        self, role_name: str, *, include_bots: bool
    ) -> tuple[str, list[ResolvedMember]] | None:
        await self._ensure_chunked()
        role = discord.utils.get(self._guild.roles, name=role_name)
        if role is None:
            return None
        return role.name, self._filter_members(
            list(role.members), include_bots=include_bots
        )

    async def resolve_everyone(
        self, *, include_bots: bool
    ) -> list[ResolvedMember]:
        await self._ensure_chunked()
        return self._filter_members(
            list(self._guild.members), include_bots=include_bots
        )

    async def resolve_member_id(self, user_id: int) -> ResolvedMember | None:
        await self._ensure_chunked()
        member = self._guild.get_member(user_id)
        if member is None:
            return None
        return self._to_resolved(member)


def register_commands(
    tree: app_commands.CommandTree,
    *,
    ai_client: SakuraAIClient | None = None,
) -> None:
    """Register /dice, /shuffle, /pick, and /ask slash commands on the given CommandTree."""

    @tree.command(name="dice", description="ダイスを振ります (例: 1d100, 2d6+3)")
    @app_commands.describe(expression="ダイス記法 (例: 1d100, 2d6+3, d20)")
    async def dice_command(
        interaction: discord.Interaction,
        expression: str,
    ) -> None:
        try:
            result = roll_dice(expression)
        except DiceError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return

        await interaction.response.send_message(
            result.format(),
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @tree.command(
        name="shuffle",
        description="項目やロールのメンバーをシャッフルします (例: a b c / @ロール)",
    )
    @app_commands.describe(
        items="スペース区切りの項目またはロールメンション (例: a b c / @ロール)",
        include_bots="ロール展開時に Bot を含めるか (デフォルト: False)",
    )
    async def shuffle_command(
        interaction: discord.Interaction,
        items: str,
        include_bots: bool = False,
    ) -> None:
        resolver = (
            GuildRoleResolver(interaction.guild)
            if interaction.guild is not None
            else None
        )
        try:
            expanded = await expand_items(
                items, resolver=resolver, include_bots=include_bots
            )
            shuffled = shuffle_items(expanded)
        except ItemError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return

        await interaction.response.send_message(
            format_command_result(expanded, shuffled),
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @tree.command(
        name="pick",
        description="項目やロールのメンバーから重複なしでランダムに選びます (例: a b c / @ロール)",
    )
    @app_commands.describe(
        items="スペース区切りの項目またはロールメンション (例: a b c / @ロール)",
        count="選ぶ個数 (省略時は 1)",
        include_bots="ロール展開時に Bot を含めるか (デフォルト: False)",
    )
    async def pick_command(
        interaction: discord.Interaction,
        items: str,
        count: app_commands.Range[int, 1, None] = 1,
        include_bots: bool = False,
    ) -> None:
        resolver = (
            GuildRoleResolver(interaction.guild)
            if interaction.guild is not None
            else None
        )
        try:
            expanded = deduplicate_items(
                await expand_items(
                    items, resolver=resolver, include_bots=include_bots
                )
            )
            picked = pick_items(expanded, count=count)
        except ItemError as exc:
            await interaction.response.send_message(str(exc), ephemeral=True)
            return

        await interaction.response.send_message(
            format_command_result(expanded, picked, result_sep=", "),
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @tree.command(
        name="ask",
        description="さくらの AI Engine に質問します",
    )
    @app_commands.describe(
        prompt="質問内容",
        model="使用するモデル名 (省略時はデフォルトモデル)",
    )
    async def ask_command(
        interaction: discord.Interaction,
        prompt: str,
        model: str | None = None,
    ) -> None:
        if ai_client is None:
            await interaction.response.send_message(
                "`SAKURA_AI_TOKEN` が設定されていないため、`/ask` コマンドは利用できません。",
                ephemeral=True,
            )
            return

        if not prompt.strip():
            await interaction.response.send_message(
                "質問内容を入力してください。",
                ephemeral=True,
            )
            return

        await interaction.response.defer(thinking=True)
        try:
            used_model, answer = await ai_client.ask(prompt, model=model)
        except AIError as exc:
            await interaction.followup.send(
                str(exc),
                allowed_mentions=discord.AllowedMentions.none(),
            )
            return

        for chunk in format_ask_messages(prompt, answer, model=used_model):
            await interaction.followup.send(
                chunk,
                allowed_mentions=discord.AllowedMentions.none(),
            )


class RandomBot(discord.Client):
    """Discord bot providing /dice, /shuffle, /pick, and /ask slash commands."""

    def __init__(
        self,
        *,
        guild_id: int | None = None,
        ai_client: SakuraAIClient | None = None,
    ) -> None:
        intents = discord.Intents.default()
        intents.members = True
        super().__init__(intents=intents)
        self.guild_id = guild_id
        self.ai_client = ai_client
        self.tree = app_commands.CommandTree(self)
        register_commands(self.tree, ai_client=ai_client)

    async def close(self) -> None:
        if self.ai_client is not None:
            await self.ai_client.close()
        await super().close()

    async def setup_hook(self) -> None:
        if self.guild_id is not None:
            guild = discord.Object(id=self.guild_id)
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
            logger.info(
                "Synced %d command(s) to guild %d: %s",
                len(synced),
                self.guild_id,
                ", ".join(f"/{cmd.name}" for cmd in synced),
            )
        else:
            synced = await self.tree.sync()
            logger.info(
                "Synced %d global command(s): %s",
                len(synced),
                ", ".join(f"/{cmd.name}" for cmd in synced),
            )

    async def on_ready(self) -> None:
        assert self.user is not None
        logger.info("Logged in as %s (ID: %d)", self.user, self.user.id)
