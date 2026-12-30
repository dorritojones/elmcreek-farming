"""Keeps Discord roles in step with the database."""
import logging

import discord

log = logging.getLogger("elmcreek")

ADMIN = "🛡️ Administrator"
MODERATOR = "🔨 Moderator"
FARM_WORKER = "👨‍🌾 Farm Worker"
GUEST = "👋 Guest"
POSITION_ROLES = {
    "manager": "🏡 Farm Manager",
    "senior": "🚜 Senior Operator",
    "contractor": "🚛 Contractor",
}
DIVISION_ROLES = {
    "crop": "🌾 Crop Operations",
    "livestock": "🐄 Livestock Operations",
    "quarry": "⛏️ Quarry Operations",
    "sawmill": "🌲 Sawmill Operations",
    "transport": "🚛 Transportation",
    "maintenance": "🔧 Equipment Maintenance",
}


def job_roles(job):
    """Role names a job grants."""
    if job is None:
        return set()
    return {n for n in (POSITION_ROLES.get(job.position), DIVISION_ROLES.get(job.division)) if n}


def has_role(member, *names):
    return any(role.name in names for role in member.roles)


def is_admin(member):
    return member.guild_permissions.manage_guild or has_role(member, ADMIN)


def is_staff(member):
    return is_admin(member) or has_role(member, MODERATOR)


async def change_roles(guild, user_id, add=(), remove=()):
    """Apply role changes. Returns a warning to show, or an empty string.

    The database change is already committed, so failures are reported rather
    than raised.
    """
    remove = set(remove) - set(add)
    if not add and not remove:
        return ""
    try:
        member = guild.get_member(user_id) or await guild.fetch_member(user_id)
    except discord.NotFound:
        return ""  # they left the server
    failed = []
    for names, apply in ((add, member.add_roles), (remove, member.remove_roles)):
        for name in names:
            role = discord.utils.get(guild.roles, name=name)
            try:
                if role is None:
                    raise LookupError("role does not exist")
                await apply(role, reason="Elmcreek records")
            except (LookupError, discord.HTTPException):
                log.exception("Could not change role %s for %s", name, user_id)
                failed.append(name)
    if failed:
        return "\n⚠️ Saved, but I couldn't update these roles: " + ", ".join(failed)
    return ""
