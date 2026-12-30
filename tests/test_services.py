"""Runs against a real PostgreSQL. Set TEST_DATABASE_URL to an empty database."""
import asyncio
import os

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from elmcreek import services
from elmcreek.models import AuditLog, Base, Employment
from elmcreek.services import Refused

URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")
G, ADMIN, ANN, BOB, CAT = 1, 100, 201, 202, 203


def run(scenario):
    async def main():
        engine = create_async_engine(URL)
        async with engine.begin() as c:
            await c.run_sync(Base.metadata.drop_all)
            await c.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)

        async def do(function, *args):
            async with sessions.begin() as session:
                return await function(session, *args)

        for user in (ANN, BOB, CAT):
            await do(services.decide_verification, G, user, ADMIN, True)
        try:
            await scenario(do, sessions)
        finally:
            await engine.dispose()

    asyncio.run(main())


async def make_farm(do, name="Alpha", manager=ANN):
    return await do(services.create_farm, G, name, manager, ADMIN, True)


def test_verification_flow():
    async def scenario(do, sessions):
        await do(services.request_verification, G, 300)
        with pytest.raises(Refused):
            await do(services.request_verification, G, 300)
        with pytest.raises(Refused):
            await do(services.decide_verification, G, 300, 300, True)  # self-approval
        await do(services.decide_verification, G, 300, ADMIN, False)
        await do(services.request_verification, G, 300)  # may ask again
        assert [r.user_id for r in await do(services.pending_verifications, G)] == [300]

    run(scenario)


def test_only_admins_create_and_names_are_unique():
    async def scenario(do, sessions):
        with pytest.raises(Refused):
            await do(services.create_farm, G, "Alpha", ANN, ANN, False)
        with pytest.raises(Refused):
            await do(services.create_farm, G, "Alpha", 999, ADMIN, True)  # unverified
        await make_farm(do)
        with pytest.raises(Refused):
            await make_farm(do, " alpha ", BOB)

    run(scenario)


def test_farm_isolation_and_one_job_each():
    async def scenario(do, sessions):
        a = await make_farm(do)
        b = await make_farm(do, "Bravo", BOB)
        with pytest.raises(Refused):  # Bob can't hire into Ann's farm
            await do(services.hire, G, a.id, CAT, BOB, False, "worker", None)
        await do(services.hire, G, a.id, CAT, ANN, False, "worker", "crop")
        with pytest.raises(Refused):  # already employed
            await do(services.hire, G, b.id, CAT, BOB, False, "worker", None)
        with pytest.raises(Refused):
            await do(services.fire, G, a.id, CAT, BOB, False)
        with pytest.raises(Refused):  # another guild can't see the farm
            await do(services.get_farm, 2, a.id)

    run(scenario)


def test_promotion_keeps_history_and_manager_is_protected():
    async def scenario(do, sessions):
        farm = await make_farm(do)
        await do(services.hire, G, farm.id, CAT, ANN, False, "worker", "quarry")
        await do(services.promote, G, farm.id, CAT, ANN, False, "senior", None)
        with pytest.raises(Refused):
            await do(services.fire, G, farm.id, ANN, ADMIN, True)
        await do(services.fire, G, farm.id, CAT, ANN, False)
        async with sessions() as s:
            rows = list(await s.scalars(select(Employment).where(
                Employment.user_id == CAT).order_by(Employment.id)))
            actions = list(await s.scalars(select(AuditLog.action)))
        assert [(r.position, r.division) for r in rows] == [("worker", "quarry"), ("senior", "quarry")]
        assert all(r.ended_at for r in rows)
        assert {"employee.hire", "employee.promote", "employee.fire"} <= set(actions)

    run(scenario)


def test_change_manager_and_close():
    async def scenario(do, sessions):
        farm = await make_farm(do)
        await do(services.hire, G, farm.id, BOB, ANN, False, "worker", None)
        with pytest.raises(Refused):
            await do(services.set_manager, G, farm.id, BOB, ANN, False)
        assert await do(services.set_manager, G, farm.id, BOB, ADMIN, True) == ANN
        jobs = {j.user_id: j.position for j in await do(services.employees, farm.id)}
        assert jobs == {ANN: "worker", BOB: "manager"}
        assert len(await do(services.close_farm, G, farm.id, BOB, False)) == 2
        assert await do(services.list_farms, G) == []
        await make_farm(do)  # the name and the manager are free again

    run(scenario)


def test_concurrent_hires_cannot_double_employ():
    async def scenario(do, sessions):
        a = await make_farm(do)
        b = await make_farm(do, "Bravo", BOB)
        results = await asyncio.gather(
            do(services.hire, G, a.id, CAT, ADMIN, True, "worker", None),
            do(services.hire, G, b.id, CAT, ADMIN, True, "worker", None),
            return_exceptions=True)
        assert sorted(type(r).__name__ for r in results) == ["NoneType", "Refused"]

    run(scenario)
