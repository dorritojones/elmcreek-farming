import discord
from discord import app_commands
from discord.ext import commands

from .. import roles, services
from ..services import Refused
from .common import Cog, log, reply


async def submit(interaction):
    async with interaction.client.sessions.begin() as session:
        await services.request_verification(session, interaction.guild_id, interaction.user.id)
    await reply(interaction, "✅ Request sent. A moderator or administrator will review it.")


class VerifyPanel(discord.ui.View):
    """A persistent button: it keeps working after the bot restarts."""

    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Request verification", style=discord.ButtonStyle.success,
                       custom_id="elmcreek:verify")
    async def verify(self, interaction, button):
        try:
            await submit(interaction)
        except Refused as error:
            await reply(interaction, f"❌ {error}")


def staff_only(interaction):
    if not roles.is_staff(interaction.user):
        raise Refused("Only moderators and administrators can review verification.")


class Verification(Cog):
    group = app_commands.Group(name="verification", description="Review verification requests",
                               guild_only=True)

    @app_commands.command(description="Ask to be verified as a farm worker")
    @app_commands.guild_only()
    async def verify(self, interaction: discord.Interaction):
        await submit(interaction)

    async def _decide(self, interaction, member, approve):
        staff_only(interaction)
        if member.bot:
            raise Refused("Bots can't be verified.")
        await interaction.response.defer(ephemeral=True)
        async with self.bot.sessions.begin() as session:
            await services.decide_verification(
                session, interaction.guild_id, member.id, interaction.user.id, approve)
        warning = ""
        if approve:
            warning = await roles.change_roles(
                interaction.guild, member.id, add={roles.FARM_WORKER}, remove={roles.GUEST})
        verb = "Verified" if approve else "Denied"
        await reply(interaction, f"✅ {verb} {member.mention}.{warning}")

    @group.command(description="Approve a member")
    async def approve(self, interaction: discord.Interaction, member: discord.Member):
        await self._decide(interaction, member, True)

    @group.command(description="Deny a pending request")
    async def deny(self, interaction: discord.Interaction, member: discord.Member):
        await self._decide(interaction, member, False)

    @group.command(description="List requests waiting for review")
    async def pending(self, interaction: discord.Interaction):
        staff_only(interaction)
        async with self.bot.sessions() as session:
            records = await services.pending_verifications(session, interaction.guild_id)
        lines = [f"<@{r.user_id}> requested {discord.utils.format_dt(r.requested_at, 'R')}"
                 for r in records]
        await reply(interaction, "\n".join(lines) or "No pending requests.")

    @group.command(description="Post the verification button in this channel")
    async def panel(self, interaction: discord.Interaction):
        staff_only(interaction)
        await interaction.channel.send(
            "**Join the farm crew.** Press the button to ask for verification.",
            view=VerifyPanel())
        await reply(interaction, "✅ Posted.")

    @commands.Cog.listener()
    async def on_member_join(self, member):
        # Only fires when ENABLE_MEMBERS_INTENT is on.
        if not member.bot:
            warning = await roles.change_roles(member.guild, member.id, add={roles.GUEST})
            if warning:
                log.warning("Guest role for %s: %s", member.id, warning)


async def setup(bot):
    bot.add_view(VerifyPanel())
    await bot.add_cog(Verification(bot))
