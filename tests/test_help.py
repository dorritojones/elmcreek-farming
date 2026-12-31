import asyncio
import re
from types import SimpleNamespace as N

import discord
from discord.ext import commands

from elmcreek.cogs.help import EXAMPLES, WHO, build, messages, publish

COGS = ("verification", "farms", "bank", "equipment", "production", "contracts",
        "promotions", "server", "help")


class Me:
    def __init__(self, id):
        self.id = id


def test_help_lists_every_command_and_fits_discord():
    async def scenario():
        bot = commands.Bot(command_prefix="!", intents=discord.Intents.none())
        bot.wait_until_ready = asyncio.Event().wait  # never logs in, so never ready
        for name in COGS:
            await bot.load_extension(f"elmcreek.cogs.{name}")
        found = bot.tree.get_commands()
        names = {c.qualified_name for top in found
                 for c in getattr(top, "commands", [top])}
        embed = build(found)
        check_messages(found, names)
        await check_publish(found)
        for name in COGS:
            await bot.unload_extension(f"elmcreek.cogs.{name}")
        # deploy_elmcreek is defined in bot.py, outside the cogs
        assert names == set(WHO) - {"deploy_elmcreek"}
        assert all(len(f.value) <= 1024 for f in embed.fields), [
            (f.name, len(f.value)) for f in embed.fields]
        assert len(embed) <= 6000 and len(embed.fields) <= 25

    asyncio.run(scenario())


def check_messages(found, names):
    assert names == set(EXAMPLES) - {"deploy_elmcreek"}
    for top in found:
        for command in getattr(top, "commands", [top]):
            used = set(re.findall(r"(?:^| )(\w+):", EXAMPLES[command.qualified_name]))
            params = {p.display_name: p.required for p in command.parameters}
            assert used <= set(params), command.qualified_name
            assert {n for n, required in params.items() if required} <= used, \
                command.qualified_name
    assert len(messages(found)) == len(names) + 1
    assert all(len(m) <= 2000 for m in messages(found))


async def check_publish(found):
    """Running it again changes nothing; stale and extra messages are fixed."""
    posted, calls = [], []

    class Message:
        def __init__(self, content, author=1):
            self.content, self.author = content, N(id=author)

        async def edit(self, content, **_):
            calls.append("edit")
            self.content = content

        async def delete(self):
            calls.append("delete")
            posted.remove(self)

    class Channel:
        name = "elm-creek-bot-help"

        async def edit(self, name=None, **_):
            self.name = name or self.name

        async def send(self, content, **_):
            calls.append("send")
            posted.append(Message(content))

        async def history(self, **_):
            for m in list(posted):
                yield m

    async def create(name, **_):
        guild.text_channels.append(Channel())
        return guild.text_channels[0]

    guild = N(text_channels=[], categories=[], default_role=Me(0), me=Me(1),
              create_text_channel=create)
    await publish(guild, found)
    assert [m.content for m in posted] == messages(found)
    calls.clear()
    await publish(guild, found)
    assert calls == []
    posted[1].content = "old"
    posted.extend([Message("retired"), Message("someone else", author=2)])
    await publish(guild, found)
    assert calls == ["edit", "delete"] and posted[-1].content == "someone else"
    # A channel from the earlier name is renamed, not duplicated.
    guild.text_channels[0].name = "help"
    calls.clear()
    await publish(guild, found)
    assert [c.name for c in guild.text_channels] == ["elm-creek-bot-help"] and calls == []
