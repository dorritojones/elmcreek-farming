"""Business rules. No Discord objects here, so this is testable on its own.

Every function runs inside the caller's transaction and raises Refused with a
message that is safe to show to the member.
"""
from datetime import timedelta

from sqlalchemy import func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from .models import (AuditLog, Contract, Employment, GuildSettings, Promotion, Restriction, Equipment, EquipmentOwnership, Farm,
                     FarmAccount, ProductionReport, Transaction, Verification, now)

POSITIONS = ("worker", "senior", "contractor")
DIVISIONS = ("crop", "livestock", "quarry", "sawmill", "transport", "maintenance")
CONDITIONS = ("new", "good", "fair", "poor", "broken")
MAX_AMOUNT = 1_000_000_000_000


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
    await session.execute(update(Equipment).where(
        Equipment.farm_id == farm.id, Equipment.operator_id == user_id
    ).values(operator_id=None))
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
    account = await _account(session, farm.id)
    if account.balance:
        raise Refused("Withdraw or transfer the farm's money first.")
    if await list_equipment(session, farm.id):
        raise Refused("Transfer or retire the farm's equipment first.")
    if await _has_unfinished_contracts(session, farm.id):
        raise Refused("Finish or cancel the farm's contracts first.")
    jobs = await employees(session, farm.id)
    for job in jobs:
        _end(job, actor_id)
    farm.closed_at, farm.closed_by = now(), actor_id
    audit(session, guild_id, actor_id, "farm.close", farm_id=farm.id)
    return jobs


# --- banking ----------------------------------------------------------------

async def _account(session, farm_id):
    """Return the farm's account, locked until the transaction ends."""
    await session.execute(insert(FarmAccount).values(
        farm_id=farm_id, balance=0).on_conflict_do_nothing())
    return await session.scalar(select(FarmAccount).where(
        FarmAccount.farm_id == farm_id).with_for_update())


def _check_money(amount, reason):
    if not 0 < amount <= MAX_AMOUNT:
        raise Refused("The amount must be a positive whole number.")
    reason = " ".join(reason.split())
    if not 1 <= len(reason) <= 200:
        raise Refused("Give a reason of up to 200 characters.")
    return reason


async def _lock_farms(session, guild_id, *farm_ids):
    """Lock in ID order, so two opposite transfers can't deadlock."""
    return {i: await get_farm(session, guild_id, i, lock=True) for i in sorted(farm_ids)}


async def _record(session, **values):
    transaction = Transaction(**values)
    session.add(transaction)
    await _flush(session, "That payment was already made.")
    audit(session, transaction.guild_id, transaction.actor_id, f"bank.{transaction.kind}",
          farm_id=transaction.from_farm_id or transaction.to_farm_id,
          detail=f"#{transaction.id} {transaction.amount}")
    return transaction


async def deposit(session, guild_id, farm_id, amount, reason, actor_id, is_admin, request_id):
    """Puts new money into the economy, so administrators only."""
    if not is_admin:
        raise Refused("Only an administrator can deposit money.")
    reason = _check_money(amount, reason)
    farm = await _managed_farm(session, guild_id, farm_id, actor_id, is_admin)
    account = await _account(session, farm.id)
    account.balance += amount
    return await _record(session, guild_id=guild_id, kind="deposit", to_farm_id=farm.id,
                         amount=amount, reason=reason, actor_id=actor_id,
                         request_id=request_id)


def _take(account, amount):
    if account.balance < amount:
        raise Refused(f"Not enough money. The balance is ${account.balance:,}.")
    account.balance -= amount


async def withdraw(session, guild_id, farm_id, amount, reason, actor_id, is_admin, request_id):
    reason = _check_money(amount, reason)
    farm = await _managed_farm(session, guild_id, farm_id, actor_id, is_admin)
    _take(await _account(session, farm.id), amount)
    return await _record(session, guild_id=guild_id, kind="withdraw", from_farm_id=farm.id,
                         amount=amount, reason=reason, actor_id=actor_id,
                         request_id=request_id)


async def transfer(session, guild_id, from_id, to_id, amount, reason, actor_id, is_admin,
                   request_id):
    reason = _check_money(amount, reason)
    if from_id == to_id:
        raise Refused("Pick a different farm to pay.")
    farms = await _lock_farms(session, guild_id, from_id, to_id)
    await _managed_farm(session, guild_id, from_id, actor_id, is_admin)
    if farms[to_id].closed_at:
        raise Refused("The receiving farm is closed.")
    accounts = {i: await _account(session, i) for i in sorted((from_id, to_id))}
    _take(accounts[from_id], amount)
    accounts[to_id].balance += amount
    return await _record(session, guild_id=guild_id, kind="transfer", from_farm_id=from_id,
                         to_farm_id=to_id, amount=amount, reason=reason, actor_id=actor_id,
                         request_id=request_id)


async def balance(session, guild_id, farm_id, actor_id, is_admin):
    farm = await _managed_farm(session, guild_id, farm_id, actor_id, is_admin)
    return (await _account(session, farm.id)).balance


def _involves(farm_id):
    return or_(Transaction.from_farm_id == farm_id, Transaction.to_farm_id == farm_id)


async def history(session, guild_id, farm_id, actor_id, is_admin, limit=10):
    farm = await _managed_farm(session, guild_id, farm_id, actor_id, is_admin)
    return list(await session.scalars(select(Transaction).where(_involves(farm.id))
                                      .order_by(Transaction.id.desc()).limit(limit)))


async def statement(session, guild_id, farm_id, actor_id, is_admin, since):
    """Return (opening, transactions since the date, closing)."""
    farm = await _managed_farm(session, guild_id, farm_id, actor_id, is_admin)
    closing = (await _account(session, farm.id)).balance
    rows = list(await session.scalars(select(Transaction).where(
        _involves(farm.id), Transaction.at >= since).order_by(Transaction.id)))
    change = sum(r.amount if r.to_farm_id == farm.id else -r.amount for r in rows)
    return closing - change, rows, closing


# --- equipment --------------------------------------------------------------

async def list_equipment(session, farm_id):
    return list(await session.scalars(select(Equipment).where(
        Equipment.farm_id == farm_id, Equipment.retired_at.is_(None)
    ).order_by(Equipment.id)))


async def farm_equipment(session, guild_id, farm_id, actor_id, is_admin):
    farm = await get_farm(session, guild_id, farm_id)
    job = await current_employment(session, guild_id, actor_id)
    if not is_admin and (not job or job.farm_id != farm.id):
        raise Refused("Only this farm's people and administrators can see that.")
    return await list_equipment(session, farm.id)


async def _owned(session, guild_id, equipment_id, actor_id, is_admin, *also_lock):
    """Lock an item and the farms involved, and check the actor may change it."""
    query = select(Equipment).where(Equipment.id == equipment_id, Equipment.guild_id == guild_id)
    item = await session.scalar(query)
    if item is None:
        raise Refused("No equipment with that ID.")
    owner = item.farm_id
    farms = await _lock_farms(session, guild_id, *{owner, *also_lock})
    item = await session.scalar(query.with_for_update().execution_options(populate_existing=True))
    if item.farm_id != owner:
        raise Refused("That equipment just changed owner. Try again.")
    if item.retired_at:
        raise Refused("That equipment is retired.")
    await _managed_farm(session, guild_id, owner, actor_id, is_admin)
    return item, farms


async def register_equipment(session, guild_id, farm_id, name, kind, value, condition,
                             actor_id, is_admin):
    name, kind = " ".join(name.split()), " ".join(kind.split())
    if not 2 <= len(name) <= 60 or not 2 <= len(kind) <= 30:
        raise Refused("Names need 2 to 60 characters and types 2 to 30.")
    if not 0 <= value <= MAX_AMOUNT or condition not in CONDITIONS:
        raise Refused("Check the value and condition.")
    farm = await _managed_farm(session, guild_id, farm_id, actor_id, is_admin)
    item = Equipment(guild_id=guild_id, farm_id=farm.id, name=name, kind=kind,
                     purchase_value=value, condition=condition, registered_by=actor_id)
    session.add(item)
    await session.flush()
    session.add(EquipmentOwnership(equipment_id=item.id, farm_id=farm.id, started_by=actor_id))
    audit(session, guild_id, actor_id, "equipment.register", farm_id=farm.id,
          detail=f"#{item.id} {name}")
    return item


async def transfer_equipment(session, guild_id, equipment_id, to_id, actor_id, is_admin):
    """Changes the owner only. Pay for it with a bank transfer."""
    item, farms = await _owned(session, guild_id, equipment_id, actor_id, is_admin, to_id)
    if item.farm_id == to_id:
        raise Refused("That farm already owns it.")
    if farms[to_id].closed_at:
        raise Refused("The receiving farm is closed.")
    old = await session.scalar(select(EquipmentOwnership).where(
        EquipmentOwnership.equipment_id == item.id, EquipmentOwnership.ended_at.is_(None)))
    _end(old, actor_id)
    await session.flush()
    session.add(EquipmentOwnership(equipment_id=item.id, farm_id=to_id, started_by=actor_id))
    audit(session, guild_id, actor_id, "equipment.transfer", farm_id=item.farm_id,
          detail=f"#{item.id} to farm #{to_id}")
    item.farm_id, item.operator_id = to_id, None
    return item


async def assign_equipment(session, guild_id, equipment_id, user_id, actor_id, is_admin):
    """Pass user_id=None to unassign."""
    item, _ = await _owned(session, guild_id, equipment_id, actor_id, is_admin)
    if user_id is not None:
        job = await current_employment(session, guild_id, user_id)
        if not job or job.farm_id != item.farm_id:
            raise Refused("That member doesn't work at the farm that owns it.")
    item.operator_id = user_id
    audit(session, guild_id, actor_id, "equipment.assign", user_id, item.farm_id, f"#{item.id}")
    return item


async def retire_equipment(session, guild_id, equipment_id, actor_id, is_admin):
    item, _ = await _owned(session, guild_id, equipment_id, actor_id, is_admin)
    item.retired_at, item.retired_by, item.operator_id = now(), actor_id, None
    old = await session.scalar(select(EquipmentOwnership).where(
        EquipmentOwnership.equipment_id == item.id, EquipmentOwnership.ended_at.is_(None)))
    _end(old, actor_id)
    audit(session, guild_id, actor_id, "equipment.retire", farm_id=item.farm_id,
          detail=f"#{item.id}")
    return item


# --- quarry and sawmill -----------------------------------------------------

SITES = ("quarry", "sawmill")
MAX_QUANTITY = 1_000_000_000


async def _site_farm(session, guild_id, farm_id, actor_id, is_admin, division=None):
    """Return the locked farm if the actor works there. With a division, they
    must also be its manager or assigned to that division."""
    farm = await get_farm(session, guild_id, farm_id, lock=True)
    if is_admin:
        return farm
    job = await current_employment(session, guild_id, actor_id)
    if not job or job.farm_id != farm.id:
        raise Refused("Only this farm's people and administrators can do that.")
    if division and job.position != "manager" and job.division != division:
        raise Refused(f"Only the farm manager and {division} division staff can report that.")
    return farm


async def stock(session, guild_id, site, farm_id, actor_id, is_admin):
    """Return {material: quantity} for what the farm has at this site."""
    await _site_farm(session, guild_id, farm_id, actor_id, is_admin)
    return await _stock(session, site, farm_id)


async def _stock(session, site, farm_id):
    total = func.sum(ProductionReport.quantity)
    rows = await session.execute(
        select(ProductionReport.material, total)
        .where(ProductionReport.farm_id == farm_id, ProductionReport.site == site)
        .group_by(ProductionReport.material).having(total > 0)
        .order_by(ProductionReport.material))
    return {material: int(quantity) for material, quantity in rows}


async def record_production(session, guild_id, site, farm_id, material, quantity, note,
                            actor_id, is_admin, request_id):
    """Add to stock, or take from it with a negative quantity."""
    material = " ".join(material.split()).lower()
    note = " ".join((note or "").split()) or None
    if not 2 <= len(material) <= 40 or (note and len(note) > 200):
        raise Refused("Material names need 2 to 40 characters and notes at most 200.")
    if site not in SITES or not 0 < abs(quantity) <= MAX_QUANTITY:
        raise Refused("Check the quantity.")
    farm = await _site_farm(session, guild_id, farm_id, actor_id, is_admin, site)
    if farm.closed_at:
        raise Refused("That farm is closed.")
    have = (await _stock(session, site, farm.id)).get(material, 0)
    if quantity < 0:
        await _managed_farm(session, guild_id, farm.id, actor_id, is_admin)
        if have + quantity < 0:
            raise Refused(f"Not enough stock. There is {have:,} of {material}.")
    session.add(ProductionReport(guild_id=guild_id, farm_id=farm.id, site=site,
                                 material=material, quantity=quantity, note=note,
                                 actor_id=actor_id, request_id=request_id))
    await _flush(session, "That report was already recorded.")
    audit(session, guild_id, actor_id, f"{site}.{'report' if quantity > 0 else 'remove'}",
          farm_id=farm.id, detail=f"{quantity} {material}")
    return material, have + quantity


async def production(session, guild_id, site, farm_id, actor_id, is_admin, since):
    """Return (material, member, total produced) since the date."""
    await _site_farm(session, guild_id, farm_id, actor_id, is_admin)
    rows = await session.execute(
        select(ProductionReport.material, ProductionReport.actor_id,
               func.sum(ProductionReport.quantity))
        .where(ProductionReport.farm_id == farm_id, ProductionReport.site == site,
               ProductionReport.quantity > 0, ProductionReport.at >= since)
        .group_by(ProductionReport.material, ProductionReport.actor_id)
        .order_by(ProductionReport.material, ProductionReport.actor_id))
    return [(material, member, int(total)) for material, member, total in rows]


# --- contracts --------------------------------------------------------------

UNFINISHED = ("open", "accepted", "completed")


async def _has_unfinished_contracts(session, farm_id):
    """An offer nobody has accepted only holds up the farm that made it."""
    return await session.scalar(select(Contract.id).where(or_(
        (Contract.client_farm_id == farm_id) & Contract.status.in_(UNFINISHED),
        (Contract.contractor_farm_id == farm_id) & Contract.status.in_(("accepted", "completed")),
    )).limit(1)) is not None


async def create_contract(session, guild_id, client_id, title, amount, details, contractor_id,
                          actor_id, is_admin):
    title = " ".join(title.split())
    details = " ".join((details or "").split()) or None
    if not 2 <= len(title) <= 80 or (details and len(details) > 500):
        raise Refused("Titles need 2 to 80 characters and details at most 500.")
    if not 0 < amount <= MAX_AMOUNT:
        raise Refused("The amount must be a positive whole number.")
    if client_id == contractor_id:
        raise Refused("A farm can't hire itself.")
    farms = await _lock_farms(session, guild_id, *{client_id, contractor_id} - {None})
    await _managed_farm(session, guild_id, client_id, actor_id, is_admin)
    if contractor_id is not None and farms[contractor_id].closed_at:
        raise Refused("That farm is closed.")
    contract = Contract(guild_id=guild_id, client_farm_id=client_id, title=title, amount=amount,
                        details=details, contractor_farm_id=contractor_id, created_by=actor_id)
    session.add(contract)
    await session.flush()
    audit(session, guild_id, actor_id, "contract.create", farm_id=client_id,
          detail=f"#{contract.id} {amount}")
    return contract


def _contract_query(guild_id, contract_id):
    return select(Contract).where(Contract.id == contract_id, Contract.guild_id == guild_id)


async def _locked_contract(session, guild_id, contract_id, *also_lock):
    """Lock the farms first, then the contract, so changes happen one at a time."""
    query = _contract_query(guild_id, contract_id)
    contract = await session.scalar(query)
    if contract is None:
        raise Refused("No contract with that ID.")
    ids = {contract.client_farm_id, contract.contractor_farm_id, *also_lock} - {None}
    await _lock_farms(session, guild_id, *ids)
    return await session.scalar(query.with_for_update().execution_options(populate_existing=True))


def _require_status(contract, *allowed):
    if contract.status not in allowed:
        raise Refused(f"That contract is {contract.status}.")


async def accept_contract(session, guild_id, contract_id, farm_id, actor_id, is_admin):
    contract = await _locked_contract(session, guild_id, contract_id, farm_id)
    _require_status(contract, "open")
    await _managed_farm(session, guild_id, farm_id, actor_id, is_admin)
    if farm_id == contract.client_farm_id:
        raise Refused("A farm can't accept its own contract.")
    if contract.contractor_farm_id not in (None, farm_id):
        raise Refused("That contract was offered to another farm.")
    contract.contractor_farm_id, contract.status = farm_id, "accepted"
    contract.accepted_at, contract.accepted_by = now(), actor_id
    audit(session, guild_id, actor_id, "contract.accept", farm_id=farm_id,
          detail=f"#{contract.id}")
    return contract


async def complete_contract(session, guild_id, contract_id, worker_id, actor_id, is_admin):
    """The contractor's manager says it is done and who did it."""
    contract = await _locked_contract(session, guild_id, contract_id)
    _require_status(contract, "accepted")
    await _managed_farm(session, guild_id, contract.contractor_farm_id, actor_id, is_admin)
    job = await current_employment(session, guild_id, worker_id)
    if not job or job.farm_id != contract.contractor_farm_id:
        raise Refused("That member doesn't work at the farm doing this contract.")
    contract.status, contract.worker_id = "completed", worker_id
    contract.completed_at, contract.completed_by = now(), actor_id
    audit(session, guild_id, actor_id, "contract.complete", worker_id,
          contract.contractor_farm_id, f"#{contract.id}")
    return contract


async def pay_contract(session, guild_id, contract_id, actor_id, is_admin, request_id):
    """The client pays, which also accepts the work."""
    contract = await _locked_contract(session, guild_id, contract_id)
    _require_status(contract, "completed")
    payment = await transfer(session, guild_id, contract.client_farm_id,
                             contract.contractor_farm_id, contract.amount,
                             f"Contract #{contract.id}: {contract.title}", actor_id, is_admin,
                             request_id)
    contract.status, contract.transaction_id = "paid", payment.id
    contract.closed_at, contract.closed_by = now(), actor_id
    return contract


async def cancel_contract(session, guild_id, contract_id, actor_id, is_admin):
    contract = await _locked_contract(session, guild_id, contract_id)
    _require_status(contract, *UNFINISHED)
    if not is_admin:
        _require_status(contract, "open")  # once accepted, only an administrator
        await _managed_farm(session, guild_id, contract.client_farm_id, actor_id, is_admin)
    contract.status, contract.closed_at, contract.closed_by = "cancelled", now(), actor_id
    audit(session, guild_id, actor_id, "contract.cancel", farm_id=contract.client_farm_id,
          detail=f"#{contract.id}")
    return contract


async def get_contract(session, guild_id, contract_id, actor_id, is_admin):
    contract = await session.scalar(_contract_query(guild_id, contract_id))
    if contract is None:
        raise Refused("No contract with that ID.")
    job = await current_employment(session, guild_id, actor_id)
    involved = job and job.farm_id in (contract.client_farm_id, contract.contractor_farm_id)
    if contract.status != "open" and not is_admin and not involved:
        raise Refused("Only the two farms and administrators can see that contract.")
    return contract


async def open_contracts(session, guild_id):
    return list(await session.scalars(select(Contract).where(
        Contract.guild_id == guild_id, Contract.status == "open"
    ).order_by(Contract.id.desc()).limit(20)))


async def contract_history(session, guild_id, farm_id, actor_id, is_admin):
    farm = await get_farm(session, guild_id, farm_id)
    job = await current_employment(session, guild_id, actor_id)
    if not is_admin and (not job or job.farm_id != farm.id):
        raise Refused("Only this farm's people and administrators can see that.")
    return list(await session.scalars(select(Contract).where(or_(
        Contract.client_farm_id == farm.id, Contract.contractor_farm_id == farm.id
    )).order_by(Contract.id.desc()).limit(15)))


# --- promotions -------------------------------------------------------------

async def _restriction(session, guild_id, user_id):
    return await session.scalar(select(Restriction).where(
        Restriction.guild_id == guild_id, Restriction.user_id == user_id,
        Restriction.lifted_at.is_(None)))


async def restrict(session, guild_id, user_id, reason, actor_id, is_staff):
    if not is_staff:
        raise Refused("Only moderators and administrators can do that.")
    if user_id == actor_id:
        raise Refused("You can't restrict yourself.")
    reason = " ".join(reason.split())
    if not 1 <= len(reason) <= 200:
        raise Refused("Give a reason of up to 200 characters.")
    session.add(Restriction(guild_id=guild_id, user_id=user_id, reason=reason,
                            created_by=actor_id))
    await _flush(session, "That member is already restricted.")
    audit(session, guild_id, actor_id, "member.restrict", user_id, detail=reason)


async def unrestrict(session, guild_id, user_id, actor_id, is_staff):
    if not is_staff or user_id == actor_id:
        raise Refused("Another moderator or administrator has to do that.")
    record = await _restriction(session, guild_id, user_id)
    if record is None:
        raise Refused("That member isn't restricted.")
    record.lifted_at, record.lifted_by = now(), actor_id
    audit(session, guild_id, actor_id, "member.unrestrict", user_id)


async def progress(session, guild_id, user_id):
    """What a member has towards promotion, or None if they have no job."""
    job = await current_employment(session, guild_id, user_id)
    if job is None:
        return None
    rows = await session.scalars(select(Employment).where(
        Employment.farm_id == job.farm_id, Employment.user_id == user_id))
    worked = sum(((r.ended_at or now()) - r.started_at for r in rows), timedelta())
    jobs = await session.scalar(select(func.count()).select_from(Contract).where(
        Contract.guild_id == guild_id, Contract.contractor_farm_id == job.farm_id,
        Contract.worker_id == user_id, Contract.status == "paid"))
    record = await get_verification(session, guild_id, user_id)
    return {"job": job, "days": worked.days, "jobs": jobs,
            "verified": record is not None and record.status == "approved",
            "restricted": await _restriction(session, guild_id, user_id) is not None}


def _eligible(p, min_days, min_jobs):
    return bool(p and p["job"].position == "worker" and p["verified"] and not p["restricted"]
                and p["days"] >= min_days and p["jobs"] >= min_jobs)


async def scan_promotions(session, guild_id, min_days, min_jobs):
    """Expire proposals that no longer qualify, then add new ones. Returns the new ones.

    A rejected member isn't proposed again for another min_days.
    """
    pending = await session.scalars(select(Promotion).where(
        Promotion.guild_id == guild_id, Promotion.status == "pending").with_for_update())
    for old in pending:
        p = await progress(session, guild_id, old.user_id)
        if not _eligible(p, min_days, min_jobs) or p["job"].farm_id != old.farm_id:
            old.status, old.decided_at = "expired", now()
    await session.flush()
    workers = list(await session.scalars(select(Employment).where(
        Employment.guild_id == guild_id, Employment.ended_at.is_(None),
        Employment.position == "worker")))
    created = []
    for worker in workers:
        p = await progress(session, guild_id, worker.user_id)
        if not _eligible(p, min_days, min_jobs):
            continue
        rejected = await session.scalar(select(Promotion.id).where(
            Promotion.guild_id == guild_id, Promotion.user_id == worker.user_id,
            Promotion.farm_id == worker.farm_id, Promotion.status == "rejected",
            Promotion.decided_at > now() - timedelta(days=min_days)).limit(1))
        if rejected:
            continue
        new_id = await session.scalar(insert(Promotion).values(
            guild_id=guild_id, farm_id=worker.farm_id, user_id=worker.user_id,
            status="pending", days=p["days"], jobs=p["jobs"], created_at=now()
        ).on_conflict_do_nothing(
            index_elements=["guild_id", "user_id"], index_where=text("status = 'pending'")
        ).returning(Promotion.id))
        if new_id:
            created.append(await session.get(Promotion, new_id))
    return created


async def pending_promotions(session, guild_id, actor_id, is_admin):
    query = select(Promotion).where(
        Promotion.guild_id == guild_id, Promotion.status == "pending")
    if not is_admin:
        job = await current_employment(session, guild_id, actor_id)
        if not job or job.position != "manager":
            raise Refused("Only farm managers and administrators can see proposals.")
        query = query.where(Promotion.farm_id == job.farm_id)
    return list(await session.scalars(query.order_by(Promotion.id).limit(20)))


async def decide_promotion(session, guild_id, promotion_id, approve, actor_id, is_admin, rules):
    """Return (proposal, the job before promotion or None)."""
    query = select(Promotion).where(
        Promotion.id == promotion_id, Promotion.guild_id == guild_id)
    proposal = await session.scalar(query)
    if proposal is None:
        raise Refused("No promotion proposal with that ID.")
    await _managed_farm(session, guild_id, proposal.farm_id, actor_id, is_admin)
    proposal = await session.scalar(query.with_for_update().execution_options(
        populate_existing=True))
    if proposal.status != "pending":
        raise Refused(f"That proposal is already {proposal.status}.")
    if proposal.user_id == actor_id:
        raise Refused("You can't decide your own promotion.")
    old = None
    if approve:
        p = await progress(session, guild_id, proposal.user_id)
        if not _eligible(p, *rules) or p["job"].farm_id != proposal.farm_id:
            raise Refused("They no longer qualify. Reject the proposal.")
        old = await promote(session, guild_id, proposal.farm_id, proposal.user_id, actor_id,
                            is_admin, "senior", None)
    proposal.status = "approved" if approve else "rejected"
    proposal.decided_at, proposal.decided_by = now(), actor_id
    audit(session, guild_id, actor_id, f"promotion.{proposal.status}", proposal.user_id,
          proposal.farm_id, f"#{proposal.id}")
    return proposal, old


# --- server settings --------------------------------------------------------

async def get_settings(session, guild_id):
    return await session.get(GuildSettings, guild_id)


async def set_server_mode(session, guild_id, dedicated, stats_url, actor_id, is_admin):
    """A new link replaces the saved one. Turning dedicated off forgets it."""
    if not is_admin:
        raise Refused("Only an administrator can change the server settings.")
    await session.execute(insert(GuildSettings).values(
        guild_id=guild_id, dedicated=False, updated_at=now(), updated_by=actor_id
    ).on_conflict_do_nothing())
    settings = await session.get(GuildSettings, guild_id, with_for_update=True,
                                 populate_existing=True)
    settings.stats_url = (stats_url or settings.stats_url) if dedicated else None
    if dedicated and not settings.stats_url:
        raise Refused("Give the server's stats link in `stats_url`.")
    settings.dedicated, settings.updated_at, settings.updated_by = dedicated, now(), actor_id
    audit(session, guild_id, actor_id, "server.setup",
          detail="dedicated" if dedicated else "none")
    return settings


async def set_names(session, guild_id, farm_name, quarry_name, actor_id):
    """Remember the names the server layout was deployed with."""
    values = {"farm_name": farm_name, "quarry_name": quarry_name,
              "updated_at": now(), "updated_by": actor_id}
    await session.execute(insert(GuildSettings).values(
        guild_id=guild_id, dedicated=False, **values
    ).on_conflict_do_update(index_elements=["guild_id"], set_=values))
    audit(session, guild_id, actor_id, "server.names", detail=f"{farm_name} / {quarry_name}")
