import discord
from discord import app_commands
from discord.app_commands import Choice

from .. import services
from .common import Cog, confirm, farm_choices, reply, who

CONDITIONS = [Choice(name=c.title(), value=c) for c in services.CONDITIONS]


class Equipment(Cog):
    group = app_commands.Group(name="equipment", description="Farm equipment", guild_only=True)

    async def _change(self, interaction, function, *args):
        actor, admin = who(interaction)
        async with self.bot.sessions.begin() as session:
            return await function(session, interaction.guild_id, *args, actor, admin)

    @group.command(description="Register equipment for a farm")
    @app_commands.choices(condition=CONDITIONS)
    @app_commands.autocomplete(farm=farm_choices)
    async def register(self, interaction: discord.Interaction, farm: int, name: str, kind: str,
                       value: app_commands.Range[int, 0, services.MAX_AMOUNT],
                       condition: str = "good"):
        await interaction.response.defer(ephemeral=True)
        item = await self._change(interaction, services.register_equipment,
                                  farm, name, kind, value, condition)
        await reply(interaction, f"✅ Registered equipment #{item.id} **{item.name}**.")

    @group.command(name="list", description="List a farm's equipment")
    @app_commands.autocomplete(farm=farm_choices)
    async def show(self, interaction: discord.Interaction, farm: int):
        await interaction.response.defer(ephemeral=True)
        items = await self._change(interaction, services.farm_equipment, farm)
        lines = [f"#{i.id} **{i.name}** ({i.kind}), {i.condition}, ${i.purchase_value:,}"
                 + (f", operator <@{i.operator_id}>" if i.operator_id else "") for i in items]
        await reply(interaction, "\n".join(lines) or "No equipment.")

    @group.command(description="Move equipment to another farm")
    @app_commands.autocomplete(to_farm=farm_choices)
    async def transfer(self, interaction: discord.Interaction, equipment_id: int, to_farm: int):
        question = f"Move equipment #{equipment_id} to farm #{to_farm}? No money is paid."
        if await confirm(interaction, question):
            await self._change(interaction, services.transfer_equipment, equipment_id, to_farm)
            await reply(interaction, "✅ Transferred.")

    @group.command(description="Assign an operator, or leave it empty to unassign")
    async def assign(self, interaction: discord.Interaction, equipment_id: int,
                     operator: discord.Member | None = None):
        await interaction.response.defer(ephemeral=True)
        await self._change(interaction, services.assign_equipment, equipment_id,
                           operator.id if operator else None)
        await reply(interaction, f"✅ {'Assigned to ' + operator.mention if operator else 'Unassigned'}.")

    @group.command(description="Retire equipment")
    async def retire(self, interaction: discord.Interaction, equipment_id: int):
        if await confirm(interaction, f"Retire equipment #{equipment_id}?"):
            await self._change(interaction, services.retire_equipment, equipment_id)
            await reply(interaction, "✅ Retired. Its history is kept.")


async def setup(bot):
    await bot.add_cog(Equipment(bot))
