import asyncio

import pytest
from aiohttp import web

from elmcreek import gameserver, services
from elmcreek.services import Refused

from test_services import ADMIN, ANN, G, pytestmark, run  # noqa: F401

FEED = b"""<?xml version="1.0" encoding="utf-8"?>
<Server game="Farming Simulator 25" version="1.2.3" name="Elm Creek" mapName="Elm Creek">
 <Slots capacity="16" numUsed="1">
  <Player isUsed="true" uptime="42">Sam</Player><Player isUsed="false"/>
 </Slots>
</Server>"""
LINK = "http://game.example:8080/feed/dedicated-server-stats.xml?code=abc"


def test_parse():
    status = gameserver.parse(FEED)
    assert status["name"] == "Elm Creek" and status["players"] == [("Sam", 42)]
    assert gameserver.parse(b"<Server/>")["name"] == ""
    for bad in (b"<html/>", b"nonsense", b'<!DOCTYPE x [<!ENTITY a "b">]><Server/>'):
        with pytest.raises(Refused):
            gameserver.parse(bad)


def test_only_stats_links_are_accepted():
    assert gameserver.check_url(f" {LINK} ") == LINK
    for bad in ("ftp://h/feed/dedicated-server-stats.xml?code=a", "http://h/admin?code=a",
                "http://h/feed/dedicated-server-stats.xml",
                "http://u:p@h/feed/dedicated-server-stats.xml?code=a",
                "http://h:99999/feed/dedicated-server-stats.xml?code=a"):
        with pytest.raises(Refused):
            gameserver.check_url(bad)


def test_fetch(monkeypatch):
    async def scenario():
        async def feed(request):
            if request.query["code"] == "move":
                raise web.HTTPFound("http://example.invalid/")
            return web.Response(body=FEED)

        app = web.Application()
        app.router.add_get(gameserver.FEED_PATH, feed)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        url = f"http://127.0.0.1:{runner.addresses[0][1]}{gameserver.FEED_PATH}?code="
        try:
            with pytest.raises(Refused, match="isn't allowed"):
                await gameserver.fetch(url + "abc")

            async def allow(host):
                pass

            monkeypatch.setattr(gameserver, "_check_address", allow)
            assert (await gameserver.fetch(url + "abc"))["map"] == "Elm Creek"
            with pytest.raises(Refused, match="302"):
                await gameserver.fetch(url + "move")
        finally:
            await runner.cleanup()

    asyncio.run(scenario())


def test_settings():
    async def scenario(do, sessions):
        async def set_mode(dedicated, url=None, admin=True):
            return await do(services.set_server_mode, G, dedicated, url, ADMIN, admin)

        assert await do(services.get_settings, G) is None
        with pytest.raises(Refused):
            await set_mode(True, LINK, admin=False)
        with pytest.raises(Refused):  # no link yet
            await set_mode(True)
        await set_mode(True, LINK)
        assert (await set_mode(True)).stats_url == LINK  # kept
        assert (await set_mode(False)).stats_url is None
        assert (await do(services.get_settings, G)).dedicated is False

    run(scenario)
