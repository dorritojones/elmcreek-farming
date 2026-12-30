from datetime import timedelta
from itertools import count

import pytest
from sqlalchemy import update

from elmcreek import services
from elmcreek.models import Employment, now
from elmcreek.services import Refused

from test_services import ADMIN, ANN, BOB, CAT, G, make_farm, pytestmark, run  # noqa: F401

request = count(1)
RULES = (14, 2)


def test_proposal_rules_and_approval():
    async def scenario(do, sessions):
        a, b = (await make_farm(do)).id, (await make_farm(do, "Bravo", BOB)).id
        await do(services.hire, G, b, CAT, BOB, False, "worker", "crop")
        await do(services.deposit, G, a, 100, "grant", ADMIN, True, next(request))

        async def job(pay=True):
            c = (await do(services.create_contract, G, a, "Plough", 1, None, b, ANN, False)).id
            await do(services.accept_contract, G, c, b, BOB, False)
            await do(services.complete_contract, G, c, CAT, BOB, False)
            if pay:
                await do(services.pay_contract, G, c, ANN, False, next(request))

        async def scan():
            return await do(services.scan_promotions, G, *RULES)

        await job()
        await job(pay=False)  # unpaid work doesn't count
        async with sessions.begin() as s:
            await s.execute(update(Employment).where(Employment.user_id == CAT)
                            .values(started_at=now() - timedelta(days=20)))
        assert await scan() == []  # one job short
        await job()
        await do(services.restrict, G, CAT, "late", ADMIN, True)
        assert await scan() == []
        with pytest.raises(Refused):
            await do(services.unrestrict, G, CAT, CAT, True)
        await do(services.unrestrict, G, CAT, ADMIN, True)
        [first] = await scan()
        assert (first.days, first.jobs) == (20, 2) and await scan() == []
        with pytest.raises(Refused):  # not their manager
            await do(services.decide_promotion, G, first.id, True, ANN, False, RULES)
        with pytest.raises(Refused):
            await do(services.pending_promotions, G, CAT, False)
        await do(services.decide_promotion, G, first.id, False, BOB, False, RULES)
        assert await scan() == []  # waits after a rejection
        [second] = await do(services.scan_promotions, G, 0, 2)
        await do(services.restrict, G, CAT, "again", ADMIN, True)
        with pytest.raises(Refused):
            await do(services.decide_promotion, G, second.id, True, BOB, False, RULES)
        await do(services.unrestrict, G, CAT, ADMIN, True)
        await do(services.decide_promotion, G, second.id, True, BOB, False, RULES)
        now_job = await do(services.current_employment, G, CAT)
        assert (now_job.position, now_job.division) == ("senior", "crop")
        with pytest.raises(Refused):  # decided once
            await do(services.decide_promotion, G, second.id, True, BOB, False, RULES)

    run(scenario)
