import asyncio
from itertools import count

import pytest

from elmcreek import services
from elmcreek.services import Refused

from test_services import ADMIN, ANN, BOB, CAT, G, make_farm, pytestmark, run  # noqa: F401

request = count(1)


async def two_farms(do):
    a, b = (await make_farm(do)).id, (await make_farm(do, "Bravo", BOB)).id
    await do(services.hire, G, b, CAT, BOB, False, "worker", None)
    return a, b


def test_full_contract_pays_once():
    async def scenario(do, sessions):
        a, b = await two_farms(do)
        c = (await do(services.create_contract, G, a, "Harvest field 4", 100, None, None,
                      ANN, False)).id
        with pytest.raises(Refused):  # own farm
            await do(services.accept_contract, G, c, a, ANN, False)
        with pytest.raises(Refused):  # not finished
            await do(services.pay_contract, G, c, ANN, False, next(request))
        await do(services.accept_contract, G, c, b, BOB, False)
        with pytest.raises(Refused):  # accepted: only an administrator cancels
            await do(services.cancel_contract, G, c, ANN, False)
        with pytest.raises(Refused):  # the client can't complete it
            await do(services.complete_contract, G, c, CAT, ANN, False)
        with pytest.raises(Refused):  # worker must belong to the contractor
            await do(services.complete_contract, G, c, ANN, BOB, False)
        await do(services.complete_contract, G, c, CAT, BOB, False)
        with pytest.raises(Refused):  # no money yet; stays completed
            await do(services.pay_contract, G, c, ANN, False, next(request))
        await do(services.deposit, G, a, 250, "grant", ADMIN, True, next(request))
        with pytest.raises(Refused):  # the contractor can't pay itself
            await do(services.pay_contract, G, c, BOB, False, next(request))
        results = await asyncio.gather(*[
            do(services.pay_contract, G, c, ANN, False, next(request)) for _ in range(4)
        ], return_exceptions=True)
        assert sum(not isinstance(r, Exception) for r in results) == 1
        assert await do(services.balance, G, a, ADMIN, True) == 150
        assert await do(services.balance, G, b, ADMIN, True) == 100
        done = await do(services.get_contract, G, c, ANN, False)
        assert done.status == "paid" and done.transaction_id and done.worker_id == CAT

    run(scenario)


def test_offers_cancelling_and_closing():
    async def scenario(do, sessions):
        a, b = await two_farms(do)
        await do(services.decide_verification, G, 99, ADMIN, True)
        other = (await make_farm(do, "Charlie", 99)).id
        with pytest.raises(Refused):
            await do(services.create_contract, G, a, "Self", 5, None, a, ANN, False)
        with pytest.raises(Refused):  # not Bob's farm
            await do(services.create_contract, G, a, "Spend", 5, None, None, BOB, False)
        c = (await do(services.create_contract, G, a, "Bale hay", 5, "north", b, ANN, False)).id
        with pytest.raises(Refused):  # offered to Bravo only
            await do(services.accept_contract, G, c, other, 99, False)
        with pytest.raises(Refused):
            await do(services.close_farm, G, a, ADMIN, True)
        assert [x.id for x in await do(services.open_contracts, G)] == [c]
        await do(services.cancel_contract, G, c, ANN, False)
        with pytest.raises(Refused):
            await do(services.accept_contract, G, c, b, BOB, False)
        await do(services.close_farm, G, a, ADMIN, True)

    run(scenario)
