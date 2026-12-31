"""/help and the help channel, built from the registered commands."""
import asyncio

import discord
from discord import app_commands

from .common import Cog

EVERYONE, STAFF, ADMINS = "everyone", "staff", "admins"
MANAGER, TEAM, PAYER, WORKER = "manager", "farm team", "paying manager", "working manager"

# Who can use each command. tests/test_help.py fails if a command is missing.
WHO = {
    "help": EVERYONE,
    "helpchannel": "Manage Server",
    "deploy_elmcreek": "Manage Server",
    "verify": EVERYONE,
    "verification approve": STAFF, "verification deny": STAFF,
    "verification pending": STAFF, "verification panel": STAFF,
    "farm create": ADMINS, "farm setmanager": ADMINS, "farm close": MANAGER,
    "farm list": EVERYONE, "farm info": EVERYONE, "farm employees": TEAM,
    "farm hire": MANAGER, "farm promote": MANAGER, "farm fire": MANAGER,
    "bank balance": MANAGER, "bank deposit": ADMINS, "bank withdraw": MANAGER,
    "bank transfer": MANAGER, "bank history": MANAGER, "bank statement": MANAGER,
    "equipment register": MANAGER, "equipment list": TEAM, "equipment transfer": MANAGER,
    "equipment assign": MANAGER, "equipment retire": MANAGER,
    **{f"{site} {name}": who for site in ("quarry", "sawmill") for name, who in (
        ("report", "manager and division staff"), ("remove", MANAGER),
        ("stock", TEAM), ("production", TEAM))},
    "contract create": PAYER, "contract list": EVERYONE, "contract accept": WORKER,
    "contract complete": WORKER, "contract pay": PAYER,
    "contract cancel": "paying manager while open, then admins",
    "contract status": "both farms; everyone while open", "contract history": TEAM,
    "promotion status": "yourself; manager and staff for others",
    "promotion pending": MANAGER, "promotion approve": MANAGER, "promotion reject": MANAGER,
    "promotion restrict": STAFF, "promotion unrestrict": STAFF,
    "server setup": ADMINS, "server settings": ADMINS, "server status": EVERYONE,
}

INTRO = ("**New here?** Run `/verify`, wait for approval, then a farm manager can hire you.\n"
         "Each command says who can use it. Administrators can also use the manager, "
         "team and staff commands. Staff means moderators and administrators.")


# Discord shows text channel names in lower case, with hyphens for spaces.
CHANNEL = "elm-creek-bot-help"
OLD_CHANNEL = "help"
TITLE = "# Elmcreek commands"
ORDER = ("general", "verification", "farm", "bank", "equipment", "quarry", "sawmill",
         "contract", "promotion", "server")

# What to type after each command. tests/test_help.py checks names against the commands.
EXAMPLES = {
    "help": "", "helpchannel": "", "deploy_elmcreek": "", "verify": "",
    "verification approve": "member:@Sam", "verification deny": "member:@Sam",
    "verification pending": "", "verification panel": "",
    "farm create": "name:North Field Farm manager:@Alex", "farm list": "",
    "farm info": "farm:1", "farm employees": "farm:1",
    "farm hire": "farm:1 member:@Sam position:Farm Worker division:Quarry Operations",
    "farm promote": "farm:1 member:@Sam position:Senior Operator",
    "farm fire": "farm:1 member:@Sam", "farm setmanager": "farm:1 member:@Alex",
    "farm close": "farm:1",
    "bank balance": "farm:1", "bank deposit": "farm:1 amount:5000 reason:Starting grant",
    "bank withdraw": "farm:1 amount:250 reason:Fuel",
    "bank transfer": "from_farm:1 to_farm:2 amount:400 reason:Hay bales",
    "bank history": "farm:1", "bank statement": "farm:1 days:30",
    "equipment register": "farm:1 name:Fendt 942 kind:Tractor value:250000 condition:Good",
    "equipment list": "farm:1", "equipment transfer": "equipment_id:3 to_farm:2",
    "equipment assign": "equipment_id:3 operator:@Sam", "equipment retire": "equipment_id:3",
    "quarry report": "farm:1 material:gravel quantity:5000 note:Morning shift",
    "quarry remove": "farm:1 material:gravel quantity:1000 note:Sold to the co-op",
    "quarry stock": "farm:1", "quarry production": "farm:1 days:7",
    "sawmill report": "farm:1 material:planks quantity:800",
    "sawmill remove": "farm:1 material:planks quantity:100 note:Used for a new shed",
    "sawmill stock": "farm:1", "sawmill production": "farm:1 days:7",
    "contract create": "farm:1 title:Harvest field 4 amount:1500 details:Wheat offer_to:2",
    "contract list": "", "contract accept": "contract_id:7 farm:2",
    "contract status": "contract_id:7", "contract complete": "contract_id:7 worker:@Sam",
    "contract pay": "contract_id:7", "contract cancel": "contract_id:7",
    "contract history": "farm:1",
    "promotion status": "member:@Sam", "promotion pending": "",
    "promotion approve": "promotion_id:2", "promotion reject": "promotion_id:2",
    "promotion restrict": "member:@Sam reason:Missed two shifts",
    "promotion unrestrict": "member:@Sam",
    "server setup": ("mode:Dedicated server stats_url:"
                     "http://203.0.113.5:8080/feed/dedicated-server-stats.xml?code=YOURCODE"),
    "server settings": "", "server status": "",
}


def grouped(commands):
    """Return [(section name, commands)] in reading order."""
    sections = {"general": []}
    for command in commands:
        if isinstance(command, app_commands.Group):
            sections[command.name] = sorted(command.commands, key=lambda c: c.name)
        else:
            sections["general"].append(command)
    sections["general"].sort(key=lambda c: c.name)
    known = [n for n in ORDER if n in sections]
    return [(n, sections[n]) for n in known + sorted(set(sections) - set(ORDER))]


def message(command):
    name = command.qualified_name
    usage = " ".join([f"/{name}"] + [
        p.display_name if p.required else f"[{p.display_name}]" for p in command.parameters])
    example = f"/{name} {EXAMPLES[name]}".strip()
    return (f"### /{name}\n{command.description}\n**Who can use it:** {WHO[name]}\n"
            f"**Usage:** `{usage}`\n**Example:** `{example}`")


def messages(commands):
    intro = (TITLE + "\n" + INTRO + "\nIn the usage lines, `[brackets]` mean "
             "optional. In `farm` fields, pick the farm from the list; examples use its number.")
    return [intro] + [message(c) for _, items in grouped(commands) for c in items]


async def renamed_channel(guild):
    """Find the #help channel an earlier version made, so it isn't left behind."""
    channel = discord.utils.get(guild.text_channels, name=OLD_CHANNEL)
    if channel:
        async for m in channel.history(limit=1, oldest_first=True):
            if m.author.id == guild.me.id and m.content.startswith(TITLE):
                return channel
    return None


async def publish(guild, commands):
    """Create or update the help channel. Edits its own earlier messages instead of reposting."""
    overwrites = {
        guild.default_role: discord.PermissionOverwrite(
            view_channel=True, read_message_history=True, send_messages=False),
        guild.me: discord.PermissionOverwrite(
            view_channel=True, read_message_history=True, send_messages=True),
    }
    channel = (discord.utils.get(guild.text_channels, name=CHANNEL)
               or await renamed_channel(guild))
    settings = {"overwrites": overwrites, "topic": "Every bot command, with examples."}
    if channel is None:
        welcome = discord.utils.find(lambda c: "WELCOME" in c.name, guild.categories)
        channel = await guild.create_text_channel(CHANNEL, category=welcome, **settings)
    else:
        await channel.edit(name=CHANNEL, **settings)
    old = [m async for m in channel.history(limit=None, oldest_first=True)
           if m.author.id == guild.me.id]
    wanted = messages(commands)
    silent = discord.AllowedMentions.none()
    for index, content in enumerate(wanted):
        if index >= len(old):
            await channel.send(content, allowed_mentions=silent)
        elif old[index].content != content:
            await old[index].edit(content=content, allowed_mentions=silent)
    for extra in old[len(wanted):]:
        await extra.delete()
    return channel


def build(commands):
    """Return the help embed for a list of top-level app commands."""
    embed = discord.Embed(title="Elmcreek commands", description=INTRO)
    general, groups = [], []
    for command in commands:
        if isinstance(command, app_commands.Group):
            groups.append((command.name, sorted(command.commands, key=lambda c: c.name)))
        else:
            general.append(command)

    def lines(items):
        return "\n".join(f"`/{c.qualified_name}` {c.description} *({WHO[c.qualified_name]})*"
                         for c in items)

    embed.add_field(name="General", value=lines(sorted(general, key=lambda c: c.name)),
                    inline=False)
    for name, items in sorted(groups):
        embed.add_field(name=name.title(), value=lines(items), inline=False)
    return embed


class Help(Cog):
    def __init__(self, bot):
        super().__init__(bot)
        self.lock = asyncio.Lock()  # two updates at once would post everything twice

    async def publish(self, guild):
        async with self.lock:
            return await publish(guild, self.bot.tree.get_commands())

    @app_commands.command(name="helpchannel", description="Create or update the Elm Creek Bot Help channel")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_guild=True)
    async def helpchannel(self, interaction: discord.Interaction):
        if not interaction.user.guild_permissions.manage_guild:
            await interaction.response.send_message(
                "❌ You need the **Manage Server** permission.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            channel = await self.publish(interaction.guild)
        except discord.Forbidden:
            await interaction.followup.send(
                "❌ I'm missing permissions to set up the help channel.", ephemeral=True)
            return
        await interaction.followup.send(f"✅ Updated {channel.mention}.", ephemeral=True)

    @app_commands.command(name="help", description="Show the bot's commands")
    @app_commands.guild_only()
    async def show(self, interaction: discord.Interaction):
        await interaction.response.send_message(
            embed=build(self.bot.tree.get_commands()), ephemeral=True)


async def setup(bot):
    await bot.add_cog(Help(bot))
