import pytest

from elmcreek import naming, services
from elmcreek.services import Refused

from test_services import ADMIN, G, pytestmark as needs_database, run


def test_defaults_match_the_original_layout():
    names = naming.Names()
    assert names.quarry_category == "⛏️ ELM CREEK ROCK QUARRY"
    assert names.sawmill_category == "🌲 ELM CREEK SAWMILL"
    assert names.main_voice == "🎙️│Elmcreek-Main-Farm"


def test_typed_names():
    assert naming.clean("  Stone  Ridge Quarry ", "quarry") == "Stone Ridge"
    assert naming.Names("Maple Hill", "Granite").main_voice == "🎙️│Maple-Hill-Main-Farm"
    for bad in ("x", "@everyone", "a" * 31, "<#1>"):
        with pytest.raises(Refused):
            naming.clean(bad, "farm")


@needs_database
def test_names_are_saved_without_touching_the_server_mode():
    async def scenario(do, sessions):
        link = "http://h/feed/dedicated-server-stats.xml?code=a"
        await do(services.set_names, G, "Maple", "Granite", ADMIN)
        await do(services.set_server_mode, G, True, link, ADMIN, True)
        await do(services.set_names, G, "Oak", "Granite", ADMIN)
        found = await do(services.get_settings, G)
        assert (found.farm_name, found.dedicated, found.stats_url) == ("Oak", True, link)

    run(scenario)
