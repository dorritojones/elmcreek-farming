from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands

from .. import services
from ..models import now
from .common import Cog, farm_choices, reply, who

Quantity = app_commands.Range[int, 1, services.MAX_QUANTITY]


class Site(Cog, commands.GroupCog):
    """Commands shared by /quarry and /sawmill; the group name is the site."""

    async def _record(self, interaction, farm, material, quantity, note):
        await interaction.response.defer(ephemeral=True)
        actor, admin = who(interaction)
        async with self.bot.sessions.begin() as session:
            name, total = await services.record_production(
                session, interaction.guild_id, self.__cog_group_name__, farm, material,
                quantity, note, actor, admin, interaction.id)
        await reply(interaction, f"✅ Farm #{farm} now has **{total:,}** of {name}.")

    @app_commands.command(description="Report what was produced")
    @app_commands.autocomplete(farm=farm_choices)
    async def report(self, interaction: discord.Interaction, farm: int, material: str,
                     quantity: Quantity, note: str | None = None):
        await self._record(interaction, farm, material, quantity, note)

    @app_commands.command(description="Take material out of stock (sold, used or a correction)")
    @app_commands.autocomplete(farm=farm_choices)
    async def remove(self, interaction: discord.Interaction, farm: int, material: str,
                     quantity: Quantity, note: str):
        await self._record(interaction, farm, material, -quantity, note)

    @app_commands.command(description="Show what is in stock")
    @app_commands.autocomplete(farm=farm_choices)
    async def stock(self, interaction: discord.Interaction, farm: int):
        await interaction.response.defer(ephemeral=True)
        actor, admin = who(interaction)
        async with self.bot.sessions.begin() as session:
            held = await services.stock(session, interaction.guild_id,
                                        self.__cog_group_name__, farm, actor, admin)
        await reply(interaction, "\n".join(f"{m}: **{q:,}**" for m, q in held.items())
                    or "Nothing in stock.")

    @app_commands.command(description="Show production totals by member")
    @app_commands.autocomplete(farm=farm_choices)
    async def production(self, interaction: discord.Interaction, farm: int,
                         days: app_commands.Range[int, 1, 365] = 7):
        await interaction.response.defer(ephemeral=True)
        actor, admin = who(interaction)
        async with self.bot.sessions.begin() as session:
            rows = await services.production(
                session, interaction.guild_id, self.__cog_group_name__, farm, actor, admin,
                now() - timedelta(days=days))
        lines = [f"{m}: **{q:,}** by <@{user}>" for m, user, q in rows]
        await reply(interaction, "\n".join(lines) or f"Nothing produced in the last {days} days.")


@app_commands.guild_only()
class Quarry(Site, group_name="quarry", group_description="Quarry production"):
    pass


@app_commands.guild_only()
class Sawmill(Site, group_name="sawmill", group_description="Sawmill production"):
    pass


async def setup(bot):
    await bot.add_cog(Quarry(bot))
    await bot.add_cog(Sawmill(bot))
