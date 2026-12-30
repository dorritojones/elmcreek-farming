import logging

import discord
from discord import app_commands
from discord.ext import tasks

from .. import config, roles, services
from ..services import Refused
from .common import Cog, reply, who

log = logging.getLogger("elmcreek")


class Promotions(Cog):
    group = app_commands.Group(name="promotion", description="Senior Operator promotions",
                               guild_only=True)

    async def cog_load(self):
        self.check.start()

    async def cog_unload(self):
        self.check.cancel()

    @tasks.loop(hours=1)
    async def check(self):
        for guild in self.bot.guilds:
            try:
                await self.scan(guild)
            except Exception:  # keep the loop alive
                log.exception("Promotion check failed for %s", guild.id)

    @check.before_loop
    async def before_check(self):
        await self.bot.wait_until_ready()

    async def scan(self, guild):
        """Create proposals and tell each farm's manager about new ones."""
        async with self.bot.sessions.begin() as session:
            created = await services.scan_promotions(session, guild.id,
                                                     *config.promotion_rules())
            notices = []
            for p in created:
                jobs = await services.employees(session, p.farm_id)
                notices += [(j.user_id, p) for j in jobs if j.position == "manager"]
        for manager_id, p in notices:
            try:
                user = self.bot.get_user(manager_id) or await self.bot.fetch_user(manager_id)
                await user.send(
                    f"<@{p.user_id}> qualifies for Senior Operator in {guild.name}. Use "
                    f"`/promotion approve` or `/promotion reject` there with ID {p.id}.",
                    allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException:
                log.warning("Could not message manager %s about promotion %s", manager_id, p.id)

    @group.command(name="status", description="Show progress towards Senior Operator")
    async def show(self, interaction: discord.Interaction,
                   member: discord.Member | None = None):
        await interaction.response.defer(ephemeral=True)
        actor, _ = who(interaction)
        target = member.id if member else actor
        async with self.bot.sessions() as session:
            p = await services.progress(session, interaction.guild_id, target)
            if target != actor and not roles.is_staff(interaction.user):
                job = await services.current_employment(session, interaction.guild_id, actor)
                if not (p and job and job.position == "manager"
                        and job.farm_id == p["job"].farm_id):
                    raise Refused("You can only see your own progress or your farm's.")
        if p is None:
            await reply(interaction, "No farm job.")
            return
        days, jobs = config.promotion_rules()
        await reply(interaction, f"<@{target}>: {p['job'].position}\n"
                                 f"Days at this farm: {p['days']} of {days}\n"
                                 f"Paid contracts: {p['jobs']} of {jobs}\n"
                                 f"Verified: {'yes' if p['verified'] else 'no'}\n"
                                 f"Restricted: {'yes' if p['restricted'] else 'no'}")

    @group.command(description="List proposals waiting for a decision")
    async def pending(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        await self.scan(interaction.guild)  # don't make people wait for the hourly check
        actor, admin = who(interaction)
        async with self.bot.sessions() as session:
            found = await services.pending_promotions(session, interaction.guild_id, actor, admin)
        await reply(interaction, "\n".join(
            f"#{p.id} <@{p.user_id}> at farm #{p.farm_id}: {p.days} days, {p.jobs} contracts"
            for p in found) or "Nothing to decide.")

    async def _decide(self, interaction, promotion_id, approve):
        await interaction.response.defer(ephemeral=True)
        actor, admin = who(interaction)
        async with self.bot.sessions.begin() as session:
            proposal, old = await services.decide_promotion(
                session, interaction.guild_id, promotion_id, approve, actor, admin,
                config.promotion_rules())
            job = await services.current_employment(session, interaction.guild_id,
                                                    proposal.user_id)
        warning = ""
        if approve:
            warning = await roles.change_roles(
                interaction.guild, proposal.user_id, add=roles.job_roles(job),
                remove=roles.job_roles(old))
        await reply(interaction, f"✅ Proposal #{promotion_id} {proposal.status}.{warning}")

    @group.command(description="Promote a proposed worker")
    async def approve(self, interaction: discord.Interaction, promotion_id: int):
        await self._decide(interaction, promotion_id, True)

    @group.command(description="Turn down a proposal")
    async def reject(self, interaction: discord.Interaction, promotion_id: int):
        await self._decide(interaction, promotion_id, False)

    @group.command(description="Block a member's promotion (staff)")
    async def restrict(self, interaction: discord.Interaction, member: discord.Member,
                       reason: str):
        await interaction.response.defer(ephemeral=True)
        async with self.bot.sessions.begin() as session:
            await services.restrict(session, interaction.guild_id, member.id, reason,
                                    interaction.user.id, roles.is_staff(interaction.user))
        await reply(interaction, f"✅ Restricted {member.mention}.")

    @group.command(description="Lift a restriction (staff)")
    async def unrestrict(self, interaction: discord.Interaction, member: discord.Member):
        await interaction.response.defer(ephemeral=True)
        async with self.bot.sessions.begin() as session:
            await services.unrestrict(session, interaction.guild_id, member.id,
                                      interaction.user.id, roles.is_staff(interaction.user))
        await reply(interaction, f"✅ Lifted the restriction on {member.mention}.")


async def setup(bot):
    await bot.add_cog(Promotions(bot))
