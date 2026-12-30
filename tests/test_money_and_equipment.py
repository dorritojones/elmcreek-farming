import asyncio
from itertools import count

import pytest
from sqlalchemy import select

from elmcreek import services
from elmcreek.models import EquipmentOwnership, Transaction, now
from elmcreek.services import Refused

from test_services import ADMIN, ANN, BOB, CAT, G, make_farm, pytestmark, run  # noqa: F401

request = count(1)


async def two_farms(do):
    return (await make_farm(do)).id, (await make_farm(do, "Bravo", BOB)).id


async def money(do, farm):
    return await do(services.balance, G, farm, ADMIN, True)


def test_permissions_and_no_overdraft():
    async def scenario(do, sessions):
        a, b = await two_farms(do)
        with pytest.raises(Refused):  # managers can't create money
            await do(services.deposit, G, a, 100, "x", ANN, False, next(request))
        await do(services.deposit, G, a, 100, "grant", ADMIN, True, next(request))
        with pytest.raises(Refused):  # Bob can't spend Ann's money
            await do(services.transfer, G, a, b, 10, "x", BOB, False, next(request))
        with pytest.raises(Refused):
            await do(services.withdraw, G, a, 101, "x", ANN, False, next(request))
        for bad in (0, -5):
            with pytest.raises(Refused):
                await do(services.withdraw, G, a, bad, "x", ANN, False, next(request))
        await do(services.transfer, G, a, b, 40, "hay", ANN, False, next(request))
        assert (await money(do, a), await money(do, b)) == (60, 40)
        opening, rows, closing = await do(services.statement, G, a, ANN, False,
                                          now().replace(year=2000))
        assert (opening, len(rows), closing) == (0, 2, 60)

    run(scenario)


def test_repeated_request_pays_once():
    async def scenario(do, sessions):
        a, b = await two_farms(do)
        await do(services.deposit, G, a, 100, "grant", ADMIN, True, 1000)
        await do(services.transfer, G, a, b, 30, "hay", ANN, False, 1001)
        with pytest.raises(Refused):
            await do(services.transfer, G, a, b, 30, "hay", ANN, False, 1001)
        assert (await money(do, a), await money(do, b)) == (70, 30)

    run(scenario)


def test_concurrent_payments_stay_correct():
    async def scenario(do, sessions):
        a, b = await two_farms(do)
        await do(services.deposit, G, a, 100, "grant", ADMIN, True, next(request))
        await do(services.deposit, G, b, 100, "grant", ADMIN, True, next(request))
        spends = await asyncio.gather(*[
            do(services.withdraw, G, a, 60, "x", ANN, False, next(request)) for _ in range(5)
        ], return_exceptions=True)
        assert sum(isinstance(r, Transaction) for r in spends) == 1
        both_ways = [do(services.transfer, G, x, y, 1, "x", ADMIN, True, next(request))
                     for x, y in ((a, b), (b, a)) * 10]
        await asyncio.gather(*both_ways)  # no deadlock
        assert (await money(do, a), await money(do, b)) == (40, 100)

    run(scenario)


def test_equipment_lifecycle_and_close_rules():
    async def scenario(do, sessions):
        a, b = await two_farms(do)
        await do(services.hire, G, a, CAT, ANN, False, "worker", None)
        item = await do(services.register_equipment, G, a, "Fendt 942", "Tractor", 500, "good",
                        ANN, False)
        with pytest.raises(Refused):
            await do(services.assign_equipment, G, item.id, BOB, ANN, False)
        await do(services.assign_equipment, G, item.id, CAT, ANN, False)
        await do(services.fire, G, a, CAT, ANN, False)
        assert (await do(services.farm_equipment, G, a, ANN, False))[0].operator_id is None
        with pytest.raises(Refused):
            await do(services.transfer_equipment, G, item.id, b, BOB, False)
        with pytest.raises(Refused):  # must deal with equipment first
            await do(services.close_farm, G, a, ADMIN, True)
        await do(services.transfer_equipment, G, item.id, b, ANN, False)
        await do(services.close_farm, G, a, ADMIN, True)
        await do(services.retire_equipment, G, item.id, BOB, False)
        async with sessions() as s:
            rows = list(await s.scalars(select(EquipmentOwnership).order_by(EquipmentOwnership.id)))
        assert [r.farm_id for r in rows] == [a, b] and all(r.ended_at for r in rows)
        await do(services.deposit, G, b, 5, "x", ADMIN, True, next(request))
        with pytest.raises(Refused):  # must empty the account first
            await do(services.close_farm, G, b, ADMIN, True)

    run(scenario)
