import time

import discord
from discord import app_commands
from discord.app_commands import Choice

from .. import gameserver, roles, services
from ..services import Refused
from .common import Cog, reply

MODES = [Choice(name="Dedicated server", value="dedicated"),
         Choice(name="No dedicated server", value="none")]
CACHE_SECONDS = 30


def describe(status):
    esc = discord.utils.escape_markdown
    if not status["name"]:
        return "🔴 The game server is stopped."
    lines = [f"🟢 **{esc(status['name'])}**",
             f"Map: {esc(status['map'])}",
             f"Game version: {esc(status['version'])}",
             f"Players: {len(status['players'])}/{esc(status['capacity'])}"]
    lines += [f"• {esc(name)}" + (f" ({minutes} min)" if minutes is not None else "")
              for name, minutes in status["players"]]
    return "\n".join(lines)


def _require_admin(interaction):
    if not roles.is_admin(interaction.user):
        raise Refused("Only an administrator can change the server settings.")


class Server(Cog):
    group = app_commands.Group(name="server", description="Game server", guild_only=True)

    def __init__(self, bot):
        super().__init__(bot)
        self.cache = {}  # guild ID -> (time, text), so members can't hammer the game server

    @group.command(description="Choose dedicated server or none (administrators)")
    @app_commands.choices(mode=MODES)
    async def setup(self, interaction: discord.Interaction, mode: str,
                    stats_url: str | None = None):
        _require_admin(interaction)
        await interaction.response.defer(ephemeral=True)
        dedicated = mode == "dedicated"
        url = gameserver.check_url(stats_url) if dedicated and stats_url else None
        async with self.bot.sessions.begin() as session:
            settings = await services.set_server_mode(
                session, interaction.guild_id, dedicated, url, interaction.user.id,
                roles.is_admin(interaction.user))
            url = settings.stats_url
        self.cache.pop(interaction.guild_id, None)
        if not dedicated:
            await reply(interaction, "✅ Set to no dedicated server. Any saved link was removed.")
            return
        try:
            await gameserver.fetch(url)
            result = "I reached the server."
        except Refused as error:
            result = f"⚠️ Saved, but the test failed: {error}"
        await reply(interaction, f"✅ Set to dedicated server. {result}")

    @group.command(description="Show the server settings (administrators)")
    async def settings(self, interaction: discord.Interaction):
        _require_admin(interaction)
        async with self.bot.sessions() as session:
            found = await services.get_settings(session, interaction.guild_id)
        dedicated = bool(found and found.dedicated)
        await reply(interaction, "Mode: dedicated server\nStats link: saved (hidden)"
                    if dedicated else "Mode: no dedicated server")

    @group.command(description="Show who is playing on the dedicated server")
    async def status(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        async with self.bot.sessions() as session:
            found = await services.get_settings(session, interaction.guild_id)
        if not found or not found.dedicated:
            await reply(interaction, "This community isn't set up with a dedicated server.")
            return
        cached = self.cache.get(interaction.guild_id)
        if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
            text = cached[1]
        else:
            text = describe(await gameserver.fetch(found.stats_url))
            self.cache[interaction.guild_id] = (time.monotonic(), text)
        await reply(interaction, text)


async def setup(bot):
    await bot.add_cog(Server(bot))
