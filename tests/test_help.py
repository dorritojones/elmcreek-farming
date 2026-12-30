import asyncio

import discord
from discord.ext import commands

from elmcreek.cogs.help import WHO, build

COGS = ("verification", "farms", "bank", "equipment", "production", "contracts",
        "promotions", "help")


def test_help_lists_every_command_and_fits_discord():
    async def scenario():
        bot = commands.Bot(command_prefix="!", intents=discord.Intents.none())
        for name in COGS:
            await bot.load_extension(f"elmcreek.cogs.{name}")
        found = bot.tree.get_commands()
        names = {c.qualified_name for top in found
                 for c in getattr(top, "commands", [top])}
        embed = build(found)
        for name in COGS:
            await bot.unload_extension(f"elmcreek.cogs.{name}")
        # deploy_elmcreek is defined in bot.py, outside the cogs
        assert names == set(WHO) - {"deploy_elmcreek"}
        assert all(len(f.value) <= 1024 for f in embed.fields), [
            (f.name, len(f.value)) for f in embed.fields]
        assert len(embed) <= 6000 and len(embed.fields) <= 25

    asyncio.run(scenario())
