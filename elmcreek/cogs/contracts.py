import discord
from discord import app_commands

from .. import services
from .common import Cog, confirm, farm_choices, reply, who


def line(c):
    doing = f", farm #{c.contractor_farm_id}" if c.contractor_farm_id else ", any farm"
    return f"#{c.id} **{c.title}**: ${c.amount:,}, {c.status} (farm #{c.client_farm_id} pays{doing})"


class Contracts(Cog):
    group = app_commands.Group(name="contract", description="Jobs between farms", guild_only=True)

    async def _call(self, interaction, function, *args):
        actor, admin = who(interaction)
        async with self.bot.sessions.begin() as session:
            return await function(session, interaction.guild_id, *args, actor, admin)

    @group.command(description="Offer a job your farm will pay for")
    @app_commands.autocomplete(farm=farm_choices, offer_to=farm_choices)
    async def create(self, interaction: discord.Interaction, farm: int, title: str,
                     amount: app_commands.Range[int, 1, services.MAX_AMOUNT],
                     details: str | None = None, offer_to: int | None = None):
        await interaction.response.defer(ephemeral=True)
        c = await self._call(interaction, services.create_contract,
                             farm, title, amount, details, offer_to)
        await reply(interaction, f"✅ Created contract #{c.id}.")

    @group.command(name="list", description="Show contracts waiting to be accepted")
    async def show(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        async with self.bot.sessions() as session:
            found = await services.open_contracts(session, interaction.guild_id)
        await reply(interaction, "\n".join(map(line, found)) or "No open contracts.")

    @group.command(description="Accept a contract for your farm")
    @app_commands.autocomplete(farm=farm_choices)
    async def accept(self, interaction: discord.Interaction, contract_id: int, farm: int):
        await interaction.response.defer(ephemeral=True)
        await self._call(interaction, services.accept_contract, contract_id, farm)
        await reply(interaction, f"✅ Farm #{farm} accepted contract #{contract_id}.")

    @group.command(description="Show one contract")
    async def status(self, interaction: discord.Interaction, contract_id: int):
        await interaction.response.defer(ephemeral=True)
        c = await self._call(interaction, services.get_contract, contract_id)
        text = line(c) + (f"\n{c.details}" if c.details else "")
        if c.worker_id:
            text += f"\nDone by <@{c.worker_id}>"
        await reply(interaction, text)

    @group.command(description="Mark a contract done and say who did the work")
    async def complete(self, interaction: discord.Interaction, contract_id: int,
                       worker: discord.Member):
        await interaction.response.defer(ephemeral=True)
        await self._call(interaction, services.complete_contract, contract_id, worker.id)
        await reply(interaction, "✅ Marked complete. The paying farm can now pay it.")

    @group.command(description="Pay for a completed contract")
    async def pay(self, interaction: discord.Interaction, contract_id: int):
        c = await self._call(interaction, services.get_contract, contract_id)
        if await confirm(interaction, f"Pay ${c.amount:,} for contract #{c.id} {c.title}?"):
            actor, admin = who(interaction)
            async with self.bot.sessions.begin() as session:
                await services.pay_contract(session, interaction.guild_id, contract_id, actor,
                                            admin, interaction.id)
            await reply(interaction, "✅ Paid.")

    @group.command(description="Cancel an unpaid contract")
    async def cancel(self, interaction: discord.Interaction, contract_id: int):
        if await confirm(interaction, f"Cancel contract #{contract_id}?"):
            await self._call(interaction, services.cancel_contract, contract_id)
            await reply(interaction, "✅ Cancelled.")

    @group.command(description="Show a farm's recent contracts")
    @app_commands.autocomplete(farm=farm_choices)
    async def history(self, interaction: discord.Interaction, farm: int):
        await interaction.response.defer(ephemeral=True)
        found = await self._call(interaction, services.contract_history, farm)
        await reply(interaction, "\n".join(map(line, found)) or "No contracts.")


async def setup(bot):
    await bot.add_cog(Contracts(bot))
