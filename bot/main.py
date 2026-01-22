from __future__ import annotations

import logging

import discord
from discord.ext import commands

from bot.config import Settings, load_settings

LOG = logging.getLogger("ai-db-normalizer")


class NormalizerBot(commands.Bot):
    settings: Settings

    def __init__(self, *, settings: Settings, **kwargs):
        super().__init__(**kwargs)
        self.settings = settings

    async def setup_hook(self) -> None:
        await self.load_extension("bot.cogs.chat")


def _configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def main() -> None:
    _configure_logging()
    settings = load_settings()

    intents = discord.Intents.default()
    intents.message_content = True
    intents.guilds = True

    bot = NormalizerBot(command_prefix="/", intents=intents, settings=settings)

    @bot.event
    async def on_ready() -> None:
        LOG.info("Bot ready as %s", bot.user)
        try:
            synced = await bot.tree.sync()
            LOG.info("Synced %s command(s)", len(synced))
        except Exception:
            LOG.exception("Failed to sync commands")

    bot.run(settings.discord_token)


if __name__ == "__main__":
    main()
