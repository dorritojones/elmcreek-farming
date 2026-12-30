import io
from datetime import timedelta

import discord
from discord import app_commands

from .. import services
from ..models import now
from .common import Cog, confirm, farm_choices, reply, who

Amount = app_commands.Range[int, 1, services.MAX_AMOUNT]
Reason = app_commands.Range[str, 1, 200]


def line(t, farm_id):
    """One transaction from this farm's point of view."""
    sign = "+" if t.to_farm_id == farm_id else "-"
    other = t.from_farm_id if t.to_farm_id == farm_id else t.to_farm_id
    party = f" (farm #{other})" if other else ""
    return f"#{t.id} {t.at:%Y-%m-%d %H:%M} UTC  {sign}${t.amount:,}  {t.kind}{party}: {t.reason}"


class Bank(Cog):
    group = app_commands.Group(name="bank", description="Farm bank accounts (in-game money)",
                               guild_only=True)

    async def _move(self, interaction, function, *args):
        """Run a money change. The interaction ID stops it being applied twice."""
        actor, admin = who(interaction)
        async with self.bot.sessions.begin() as session:
            t = await function(session, interaction.guild_id, *args, actor, admin, interaction.id)
        await reply(interaction, f"✅ Transaction #{t.id}: {t.kind} of ${t.amount:,}.")

    @group.command(description="Show a farm's balance")
    @app_commands.autocomplete(farm=farm_choices)
    async def balance(self, interaction: discord.Interaction, farm: int):
        await interaction.response.defer(ephemeral=True)
        actor, admin = who(interaction)
        async with self.bot.sessions.begin() as session:
            amount = await services.balance(session, interaction.guild_id, farm, actor, admin)
        await reply(interaction, f"Farm #{farm} has **${amount:,}**.")

    @group.command(description="Add money to a farm (administrators)")
    @app_commands.autocomplete(farm=farm_choices)
    async def deposit(self, interaction: discord.Interaction, farm: int, amount: Amount,
                      reason: Reason):
        await interaction.response.defer(ephemeral=True)
        await self._move(interaction, services.deposit, farm, amount, reason)

    @group.command(description="Take money out of a farm's account")
    @app_commands.autocomplete(farm=farm_choices)
    async def withdraw(self, interaction: discord.Interaction, farm: int, amount: Amount,
                       reason: Reason):
        if await confirm(interaction, f"Withdraw ${amount:,} from farm #{farm}?"):
            await self._move(interaction, services.withdraw, farm, amount, reason)

    @group.command(description="Pay another farm")
    @app_commands.autocomplete(from_farm=farm_choices, to_farm=farm_choices)
    async def transfer(self, interaction: discord.Interaction, from_farm: int, to_farm: int,
                       amount: Amount, reason: Reason):
        question = f"Pay ${amount:,} from farm #{from_farm} to farm #{to_farm}?"
        if await confirm(interaction, question):
            await self._move(interaction, services.transfer, from_farm, to_farm, amount, reason)

    @group.command(description="Show the last 10 transactions")
    @app_commands.autocomplete(farm=farm_choices)
    async def history(self, interaction: discord.Interaction, farm: int):
        await interaction.response.defer(ephemeral=True)
        actor, admin = who(interaction)
        async with self.bot.sessions.begin() as session:
            rows = await services.history(session, interaction.guild_id, farm, actor, admin)
        await reply(interaction, "\n".join(line(t, farm) for t in rows) or "No transactions.")

    @group.command(description="Download a statement")
    @app_commands.autocomplete(farm=farm_choices)
    async def statement(self, interaction: discord.Interaction, farm: int,
                        days: app_commands.Range[int, 1, 365] = 30):
        await interaction.response.defer(ephemeral=True)
        actor, admin = who(interaction)
        async with self.bot.sessions.begin() as session:
            opening, rows, closing = await services.statement(
                session, interaction.guild_id, farm, actor, admin,
                now() - timedelta(days=days))
        text = "\n".join([f"Farm #{farm}, last {days} days", f"Opening balance: ${opening:,}",
                          *(line(t, farm) for t in rows), f"Closing balance: ${closing:,}"])
        await interaction.followup.send(
            file=discord.File(io.BytesIO(text.encode()), f"farm-{farm}-statement.txt"),
            ephemeral=True)


async def setup(bot):
    await bot.add_cog(Bank(bot))
