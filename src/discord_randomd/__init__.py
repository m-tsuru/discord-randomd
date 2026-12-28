from __future__ import annotations

import argparse
import logging
import os
import sys

from discord_randomd.bot import RandomBot


def _parse_guild_id(raw: str | None) -> int | None:
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError as exc:
        raise SystemExit(
            f"Error: DISCORD_GUILD_ID / --guild-id must be an integer, got: {raw!r}"
        ) from exc


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="discord-randomd",
        description="Discord Bot providing /dice, /shuffle, and /pick commands.",
    )
    parser.add_argument(
        "--guild-id",
        default=os.environ.get("DISCORD_GUILD_ID"),
        help="Optional guild ID for instant slash-command sync (env: DISCORD_GUILD_ID).",
    )
    parser.add_argument(
        "--log-level",
        default=os.environ.get("LOG_LEVEL", "INFO"),
        help="Logging level (default: INFO, env: LOG_LEVEL).",
    )
    args = parser.parse_args(argv)

    token = os.environ.get("DISCORD_TOKEN")
    if not token:
        print(
            "Error: DISCORD_TOKEN environment variable is required.",
            file=sys.stderr,
        )
        raise SystemExit(1)

    guild_id = _parse_guild_id(args.guild_id)

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    bot = RandomBot(guild_id=guild_id)
    bot.run(token, log_handler=None)
