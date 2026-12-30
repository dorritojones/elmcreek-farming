"""/help, built from the registered commands so descriptions never drift."""
import discord
from discord import app_commands

from .common import Cog

EVERYONE, STAFF, ADMINS = "everyone", "staff", "admins"
MANAGER, TEAM, PAYER, WORKER = "manager", "farm team", "paying manager", "working manager"

# Who can use each command. tests/test_help.py fails if a command is missing.
WHO = {
    "help": EVERYONE,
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
}

INTRO = ("**New here?** Run `/verify`, wait for approval, then a farm manager can hire you.\n"
         "Each command says who can use it. Administrators can also use the manager, "
         "team and staff commands. Staff means moderators and administrators.")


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
    @app_commands.command(name="help", description="Show the bot's commands")
    @app_commands.guild_only()
    async def show(self, interaction: discord.Interaction):
        await interaction.response.send_message(
            embed=build(self.bot.tree.get_commands()), ephemeral=True)


async def setup(bot):
    await bot.add_cog(Help(bot))
