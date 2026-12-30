import discord
from discord import app_commands
from discord.app_commands import Choice

from .. import roles, services
from ..services import Refused
from .common import Cog, confirm, reply

POSITIONS = [Choice(name=n, value=v) for n, v in
             (("Farm Worker", "worker"), ("Senior Operator", "senior"), ("Contractor", "contractor"))]
DIVISIONS = [Choice(name=roles.DIVISION_ROLES[v].split(" ", 1)[1], value=v)
             for v in services.DIVISIONS]


class Farms(Cog):
    group = app_commands.Group(name="farm", description="Farms and employees", guild_only=True)

    async def farm_choices(self, interaction, current: str):
        async with self.bot.sessions() as session:
            farms = await services.list_farms(session, interaction.guild_id)
        return [Choice(name=f"#{f.id} {f.name}", value=f.id) for f in farms
                if current.lower() in f"#{f.id} {f.name}".lower()][:25]

    def _who(self, interaction):
        return interaction.user.id, roles.is_admin(interaction.user)

    @group.command(description="Create a farm and name its manager (administrators)")
    async def create(self, interaction: discord.Interaction, name: str, manager: discord.Member):
        if manager.bot:
            raise Refused("A bot can't manage a farm.")
        await interaction.response.defer(ephemeral=True)
        actor, admin = self._who(interaction)
        async with self.bot.sessions.begin() as session:
            farm = await services.create_farm(
                session, interaction.guild_id, name, manager.id, actor, admin)
            farm_id, farm_name = farm.id, farm.name
        warning = await roles.change_roles(
            interaction.guild, manager.id, add={roles.POSITION_ROLES["manager"]})
        await reply(interaction, f"✅ Created farm #{farm_id} **{farm_name}**, "
                                 f"managed by {manager.mention}.{warning}")

    @group.command(description="List open farms")
    async def list(self, interaction: discord.Interaction):
        async with self.bot.sessions() as session:
            farms = await services.list_farms(session, interaction.guild_id)
        await reply(interaction, "\n".join(f"#{f.id} **{f.name}**" for f in farms)
                    or "No farms yet.")

    @group.command(description="Show a farm")
    @app_commands.autocomplete(farm=farm_choices)
    async def info(self, interaction: discord.Interaction, farm: int):
        async with self.bot.sessions() as session:
            record = await services.get_farm(session, interaction.guild_id, farm)
            jobs = await services.employees(session, record.id)
        manager = next((f"<@{j.user_id}>" for j in jobs if j.position == "manager"), "none")
        status = "Closed" if record.closed_at else "Active"
        await reply(interaction, f"**#{record.id} {record.name}**\nStatus: {status}\n"
                                 f"Manager: {manager}\nPeople: {len(jobs)}\n"
                                 f"Created: {discord.utils.format_dt(record.created_at, 'D')}")

    @group.command(description="List who works at a farm")
    @app_commands.autocomplete(farm=farm_choices)
    async def employees(self, interaction: discord.Interaction, farm: int):
        actor, admin = self._who(interaction)
        async with self.bot.sessions() as session:
            record = await services.get_farm(session, interaction.guild_id, farm)
            jobs = await services.employees(session, record.id)
        if not admin and actor not in {j.user_id for j in jobs}:
            raise Refused("Only this farm's people and administrators can see that.")
        lines = [f"<@{j.user_id}>: {j.position}{', ' + j.division if j.division else ''}, since "
                 f"{discord.utils.format_dt(j.started_at, 'd')}" for j in jobs]
        await reply(interaction, "\n".join(lines) or "Nobody works there.")

    @group.command(description="Hire a verified member")
    @app_commands.choices(position=POSITIONS, division=DIVISIONS)
    @app_commands.autocomplete(farm=farm_choices)
    async def hire(self, interaction: discord.Interaction, farm: int, member: discord.Member,
                   position: str = "worker", division: str | None = None):
        if member.bot:
            raise Refused("Bots can't be hired.")
        await interaction.response.defer(ephemeral=True)
        actor, admin = self._who(interaction)
        async with self.bot.sessions.begin() as session:
            await services.hire(session, interaction.guild_id, farm, member.id, actor, admin,
                                position, division)
            job = await services.current_employment(session, interaction.guild_id, member.id)
            add = roles.job_roles(job)
        warning = await roles.change_roles(interaction.guild, member.id, add=add)
        await reply(interaction, f"✅ Hired {member.mention}.{warning}")

    @group.command(description="Change someone's position or division")
    @app_commands.choices(position=POSITIONS, division=DIVISIONS)
    @app_commands.autocomplete(farm=farm_choices)
    async def promote(self, interaction: discord.Interaction, farm: int, member: discord.Member,
                      position: str, division: str | None = None):
        await interaction.response.defer(ephemeral=True)
        actor, admin = self._who(interaction)
        async with self.bot.sessions.begin() as session:
            old = await services.promote(session, interaction.guild_id, farm, member.id,
                                         actor, admin, position, division)
            before = roles.job_roles(old)
            after = roles.job_roles(await services.current_employment(
                session, interaction.guild_id, member.id))
        warning = await roles.change_roles(
            interaction.guild, member.id, add=after, remove=before)
        await reply(interaction, f"✅ Updated {member.mention}.{warning}")

    @group.command(description="End someone's job at a farm")
    @app_commands.autocomplete(farm=farm_choices)
    async def fire(self, interaction: discord.Interaction, farm: int, member: discord.Member):
        if not await confirm(interaction, f"End {member.mention}'s job at farm #{farm}?"):
            return
        actor, admin = self._who(interaction)
        async with self.bot.sessions.begin() as session:
            job = await services.fire(session, interaction.guild_id, farm, member.id,
                                      actor, admin)
            remove = roles.job_roles(job)
        warning = await roles.change_roles(interaction.guild, member.id, remove=remove)
        await reply(interaction, f"✅ {member.mention} no longer works there.{warning}")

    @group.command(description="Change a farm's manager (administrators)")
    @app_commands.autocomplete(farm=farm_choices)
    async def setmanager(self, interaction: discord.Interaction, farm: int,
                         member: discord.Member):
        if member.bot:
            raise Refused("A bot can't manage a farm.")
        if not await confirm(interaction, f"Make {member.mention} manager of farm #{farm}?"):
            return
        actor, admin = self._who(interaction)
        async with self.bot.sessions.begin() as session:
            before = roles.job_roles(await services.current_employment(
                session, interaction.guild_id, member.id))
            old_id = await services.set_manager(
                session, interaction.guild_id, farm, member.id, actor, admin)
            after = roles.job_roles(await services.current_employment(
                session, interaction.guild_id, member.id))
        warning = await roles.change_roles(
            interaction.guild, member.id, add=after, remove=before)
        if old_id:
            warning += await roles.change_roles(
                interaction.guild, old_id, remove={roles.POSITION_ROLES["manager"]})
        await reply(interaction, f"✅ {member.mention} now manages the farm.{warning}")

    @group.command(description="Close and archive a farm")
    @app_commands.autocomplete(farm=farm_choices)
    async def close(self, interaction: discord.Interaction, farm: int):
        if not await confirm(interaction, f"Close farm #{farm} and end every job there?"):
            return
        actor, admin = self._who(interaction)
        async with self.bot.sessions.begin() as session:
            jobs = await services.close_farm(session, interaction.guild_id, farm, actor, admin)
            removals = [(j.user_id, roles.job_roles(j)) for j in jobs]
        warning = ""
        for user_id, names in removals:
            warning += await roles.change_roles(interaction.guild, user_id, remove=names)
        await reply(interaction, f"✅ Farm closed. Its history is kept.{warning}")


async def setup(bot):
    await bot.add_cog(Farms(bot))
