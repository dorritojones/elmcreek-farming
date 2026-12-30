import asyncio
from itertools import count

import pytest

from elmcreek import services
from elmcreek.models import now
from elmcreek.services import Refused

from test_services import ADMIN, ANN, BOB, CAT, G, make_farm, pytestmark, run  # noqa: F401

request = count(1)


def test_reports_stock_and_permissions():
    async def scenario(do, sessions):
        farm = (await make_farm(do)).id
        await do(services.hire, G, farm, CAT, ANN, False, "worker", "sawmill")

        def record(site, quantity, actor, material="Gravel"):
            return do(services.record_production, G, site, farm, material, quantity, None,
                      actor, False, next(request))

        with pytest.raises(Refused):  # not on the farm
            await record("quarry", 10, BOB)
        with pytest.raises(Refused):  # wrong division
            await record("quarry", 10, CAT)
        await record("sawmill", 10, CAT, "planks")
        await record("quarry", 100, ANN)
        assert await record("quarry", 50, ANN, "  gravel ") == ("gravel", 150)
        with pytest.raises(Refused):  # only the manager removes stock
            await record("sawmill", -1, CAT, "planks")
        with pytest.raises(Refused):
            await record("quarry", -151, ANN)
        results = await asyncio.gather(*[record("quarry", -100, ANN) for _ in range(4)],
                                       return_exceptions=True)
        assert sum(not isinstance(r, Exception) for r in results) == 1
        assert await do(services.stock, G, "quarry", farm, CAT, False) == {"gravel": 50}
        assert await do(services.stock, G, "sawmill", farm, ADMIN, True) == {"planks": 10}
        since = now().replace(year=2000)
        assert await do(services.production, G, "quarry", farm, ANN, False, since) == [
            ("gravel", ANN, 150)]
        with pytest.raises(Refused):
            await do(services.stock, G, "quarry", farm, BOB, False)

    run(scenario)


def test_repeated_report_counts_once():
    async def scenario(do, sessions):
        farm = (await make_farm(do)).id
        args = (G, "quarry", farm, "stone", 5, None, ANN, False, 99)
        await do(services.record_production, *args)
        with pytest.raises(Refused):
            await do(services.record_production, *args)
        assert await do(services.stock, G, "quarry", farm, ANN, False) == {"stone": 5}

    run(scenario)
