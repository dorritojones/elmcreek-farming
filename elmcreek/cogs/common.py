import logging

import discord
from discord import app_commands
from discord.ext import commands

from .. import roles, services
from ..services import Refused

log = logging.getLogger("elmcreek")


async def reply(interaction, message):
    kwargs = {"ephemeral": True, "allowed_mentions": discord.AllowedMentions.none()}
    if interaction.response.is_done():
        await interaction.followup.send(message[:2000], **kwargs)
    else:
        await interaction.response.send_message(message[:2000], **kwargs)


class Cog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def cog_app_command_error(self, interaction, error):
        cause = getattr(error, "original", error)
        if isinstance(cause, Refused):
            await reply(interaction, f"❌ {cause}")
            return
        if isinstance(error, app_commands.CheckFailure):
            await reply(interaction, "❌ You can't use that command here.")
            return
        log.error("Command failed", exc_info=cause)
        await reply(interaction, "❌ Something went wrong. Check the bot logs.")


def who(interaction):
    return interaction.user.id, roles.is_admin(interaction.user)


async def farm_choices(interaction, current: str):
    async with interaction.client.sessions() as session:
        farms = await services.list_farms(session, interaction.guild_id)
    return [app_commands.Choice(name=f"#{f.id} {f.name}", value=f.id) for f in farms
            if current.lower() in f"#{f.id} {f.name}".lower()][:25]


class Confirm(discord.ui.View):
    """Yes/No prompt for the member who ran the command."""

    def __init__(self, user_id):
        super().__init__(timeout=60)
        self.user_id = user_id
        self.confirmed = False

    async def interaction_check(self, interaction):
        return interaction.user.id == self.user_id

    @discord.ui.button(label="Confirm", style=discord.ButtonStyle.danger)
    async def yes(self, interaction, button):
        self.confirmed = True
        self.stop()
        await interaction.response.defer()

    @discord.ui.button(label="Cancel")
    async def no(self, interaction, button):
        self.stop()
        await interaction.response.defer()


async def confirm(interaction, question):
    view = Confirm(interaction.user.id)
    await interaction.response.send_message(question, view=view, ephemeral=True)
    await view.wait()
    await interaction.edit_original_response(
        content=question + ("\n✅ Confirmed." if view.confirmed else "\nCancelled."), view=None)
    return view.confirmed
