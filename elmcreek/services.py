"""Business rules. No Discord objects here, so this is testable on its own.

Every function runs inside the caller's transaction and raises Refused with a
message that is safe to show to the member.
"""
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from .models import AuditLog, Employment, Farm, Verification, now

POSITIONS = ("worker", "senior", "contractor")
DIVISIONS = ("crop", "livestock", "quarry", "sawmill", "transport", "maintenance")


class Refused(Exception):
    pass


def audit(session, guild_id, actor_id, action, target_id=None, farm_id=None, detail=None):
    session.add(AuditLog(guild_id=guild_id, actor_id=actor_id, action=action,
                         target_id=target_id, farm_id=farm_id, detail=detail))


async def _flush(session, message):
    try:
        await session.flush()
    except IntegrityError:
        # A unique index caught a clash, including one from a concurrent command.
        raise Refused(message) from None


# --- verification -----------------------------------------------------------

async def get_verification(session, guild_id, user_id):
    return await session.scalar(select(Verification).where(
        Verification.guild_id == guild_id, Verification.user_id == user_id))


async def request_verification(session, guild_id, user_id):
    record = await get_verification(session, guild_id, user_id)
    if record is None:
        session.add(Verification(guild_id=guild_id, user_id=user_id))
    elif record.status == "approved":
        raise Refused("You are already verified.")
    elif record.status == "pending":
        raise Refused("Your request is already waiting for review.")
    else:
        record.status, record.requested_at = "pending", now()
        record.decided_at = record.decided_by = None
    await _flush(session, "Your request is already waiting for review.")
    audit(session, guild_id, user_id, "verification.request", target_id=user_id)


async def decide_verification(session, guild_id, user_id, actor_id, approve):
    """Approving also covers members who never sent a request."""
    if user_id == actor_id:
        raise Refused("Someone else has to review your own verification.")
    record = await get_verification(session, guild_id, user_id)
    if record is None:
        if not approve:
            raise Refused("That member has no pending request.")
        record = Verification(guild_id=guild_id, user_id=user_id)
        session.add(record)
    elif not approve and record.status != "pending":
        raise Refused("That member has no pending request.")
    record.status = "approved" if approve else "denied"
    record.decided_at, record.decided_by = now(), actor_id
    await _flush(session, "That request was just changed. Try again.")
    audit(session, guild_id, actor_id, f"verification.{record.status}", target_id=user_id)


async def pending_verifications(session, guild_id):
    return list(await session.scalars(select(Verification).where(
        Verification.guild_id == guild_id, Verification.status == "pending"
    ).order_by(Verification.requested_at).limit(25)))


async def require_verified(session, guild_id, user_id):
    record = await get_verification(session, guild_id, user_id)
    if record is None or record.status != "approved":
        raise Refused("That member isn't verified yet.")


# --- farms and employment ---------------------------------------------------

async def get_farm(session, guild_id, farm_id, *, lock=False):
    query = select(Farm).where(Farm.id == farm_id, Farm.guild_id == guild_id)
    if lock:
        query = query.with_for_update()
    farm = await session.scalar(query)
    if farm is None:
        raise Refused("No farm with that ID.")
    return farm


async def list_farms(session, guild_id):
    return list(await session.scalars(select(Farm).where(
        Farm.guild_id == guild_id, Farm.closed_at.is_(None)).order_by(Farm.id)))


async def current_employment(session, guild_id, user_id):
    return await session.scalar(select(Employment).where(
        Employment.guild_id == guild_id, Employment.user_id == user_id,
        Employment.ended_at.is_(None)))


async def employees(session, farm_id):
    return list(await session.scalars(select(Employment).where(
        Employment.farm_id == farm_id, Employment.ended_at.is_(None)
    ).order_by(Employment.started_at)))


async def _managed_farm(session, guild_id, farm_id, actor_id, is_admin):
    """Lock an open farm and check the actor manages it or is an administrator."""
    farm = await get_farm(session, guild_id, farm_id, lock=True)
    if farm.closed_at:
        raise Refused("That farm is closed.")
    if not is_admin:
        job = await current_employment(session, guild_id, actor_id)
        if not job or job.farm_id != farm.id or job.position != "manager":
            raise Refused("Only this farm's manager or an administrator can do that.")
    return farm


async def _start(session, farm, user_id, actor_id, position, division=None):
    session.add(Employment(farm_id=farm.id, guild_id=farm.guild_id, user_id=user_id,
                           position=position, division=division, started_by=actor_id))
    await _flush(session, "That member already works at a farm. End that job first.")


def _end(job, actor_id):
    job.ended_at, job.ended_by = now(), actor_id


async def create_farm(session, guild_id, name, manager_id, actor_id, is_admin):
    if not is_admin:
        raise Refused("Only an administrator can create farms.")
    name = " ".join(name.split())
    if not 2 <= len(name) <= 50:
        raise Refused("Farm names need 2 to 50 characters.")
    await require_verified(session, guild_id, manager_id)
    taken = await session.scalar(select(Farm.id).where(
        Farm.guild_id == guild_id, func.lower(Farm.name) == name.lower(),
        Farm.closed_at.is_(None)))
    if taken:
        raise Refused("An open farm already has that name.")
    farm = Farm(guild_id=guild_id, name=name, created_by=actor_id)
    session.add(farm)
    await _flush(session, "An open farm already has that name.")
    await _start(session, farm, manager_id, actor_id, "manager")
    audit(session, guild_id, actor_id, "farm.create", manager_id, farm.id, name)
    return farm


async def set_manager(session, guild_id, farm_id, user_id, actor_id, is_admin):
    if not is_admin:
        raise Refused("Only an administrator can change a farm's manager.")
    farm = await _managed_farm(session, guild_id, farm_id, actor_id, is_admin)
    await require_verified(session, guild_id, user_id)
    job = await current_employment(session, guild_id, user_id)
    if job and job.farm_id != farm.id:
        raise Refused("That member works at another farm.")
    if job and job.position == "manager":
        raise Refused("They already manage this farm.")
    old = next((e for e in await employees(session, farm.id) if e.position == "manager"), None)
    if old:
        _end(old, actor_id)
    if job:
        _end(job, actor_id)
    await session.flush()  # end the old rows before the unique indexes see new ones
    if old:
        await _start(session, farm, old.user_id, actor_id, "worker", old.division)
    await _start(session, farm, user_id, actor_id, "manager", job.division if job else None)
    audit(session, guild_id, actor_id, "farm.setmanager", user_id, farm.id)
    return old.user_id if old else None


async def hire(session, guild_id, farm_id, user_id, actor_id, is_admin, position, division):
    if position not in POSITIONS or (division and division not in DIVISIONS):
        raise Refused("Unknown position or division.")
    farm = await _managed_farm(session, guild_id, farm_id, actor_id, is_admin)
    await require_verified(session, guild_id, user_id)
    await _start(session, farm, user_id, actor_id, position, division)
    audit(session, guild_id, actor_id, "employee.hire", user_id, farm.id,
          f"{position} {division or ''}".strip())


async def _job_at(session, farm, user_id):
    job = await current_employment(session, farm.guild_id, user_id)
    if not job or job.farm_id != farm.id:
        raise Refused("That member doesn't work at this farm.")
    if job.position == "manager":
        raise Refused("That member manages the farm. Set a new manager first.")
    return job


async def fire(session, guild_id, farm_id, user_id, actor_id, is_admin):
    farm = await _managed_farm(session, guild_id, farm_id, actor_id, is_admin)
    job = await _job_at(session, farm, user_id)
    _end(job, actor_id)
    audit(session, guild_id, actor_id, "employee.fire", user_id, farm.id)
    return job


async def promote(session, guild_id, farm_id, user_id, actor_id, is_admin, position, division):
    """Change position or division. The old row is kept as history."""
    if position not in POSITIONS or (division and division not in DIVISIONS):
        raise Refused("Unknown position or division.")
    farm = await _managed_farm(session, guild_id, farm_id, actor_id, is_admin)
    old = await _job_at(session, farm, user_id)
    division = division or old.division
    if (old.position, old.division) == (position, division):
        raise Refused("That is already their position and division.")
    _end(old, actor_id)
    await session.flush()
    await _start(session, farm, user_id, actor_id, position, division)
    audit(session, guild_id, actor_id, "employee.promote", user_id, farm.id,
          f"{old.position} -> {position} {division or ''}".strip())
    return old


async def close_farm(session, guild_id, farm_id, actor_id, is_admin):
    """Archive a farm and end all its jobs. Returns the ended jobs."""
    farm = await _managed_farm(session, guild_id, farm_id, actor_id, is_admin)
    jobs = await employees(session, farm.id)
    for job in jobs:
        _end(job, actor_id)
    farm.closed_at, farm.closed_by = now(), actor_id
    audit(session, guild_id, actor_id, "farm.close", farm_id=farm.id)
    return jobs
