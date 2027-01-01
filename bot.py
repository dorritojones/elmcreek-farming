import asyncio
import os
import logging
import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from elmcreek import config, naming, services

load_dotenv()
TOKEN = os.getenv("DISCORD_BOT_TOKEN")

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("elmcreek")

intents = discord.Intents.none()
intents.guilds = True
# Needed to give new members the Guest role. It must also be turned on in the
# Developer Portal, or Discord refuses the login.
intents.members = config.flag("ENABLE_MEMBERS_INTENT")

ROLE_DEFS = [
    ("👑 Server Owner", discord.Colour.gold(), []),
    ("🛡️ Administrator", discord.Colour.red(), [
        "manage_guild", "manage_roles", "manage_channels", "manage_messages",
        "kick_members", "ban_members", "moderate_members", "manage_events",
        "view_audit_log", "manage_nicknames"
    ]),
    ("🔨 Moderator", discord.Colour.orange(), [
        "manage_messages", "kick_members", "moderate_members", "view_audit_log"
    ]),
    ("🏡 Farm Manager", discord.Colour.blue(), []),
    ("📋 Division Manager", discord.Colour.purple(), []),
    ("🚜 Senior Operator", discord.Colour.green(), []),
    ("👨‍🌾 Farm Worker", discord.Colour.from_rgb(130, 190, 110), []),
    ("🚛 Contractor", discord.Colour.greyple(), []),
    ("👋 Guest", discord.Colour.light_grey(), []),
    ("🤖 Bots", discord.Colour.dark_grey(), []),

    ("🌾 Crop Operations", discord.Colour.from_rgb(95, 160, 80), []),
    ("🐄 Livestock Operations", discord.Colour.from_rgb(160, 120, 90), []),
    ("⛏️ Quarry Operations", discord.Colour.from_rgb(130, 130, 130), []),
    ("🌲 Sawmill Operations", discord.Colour.from_rgb(45, 120, 75), []),
    ("🚛 Transportation", discord.Colour.from_rgb(70, 130, 190), []),
    ("🔧 Equipment Maintenance", discord.Colour.from_rgb(190, 120, 55), []),

    ("🏡 Farm Alpha Crew", discord.Colour.from_rgb(80, 140, 210), []),
    ("🏡 Farm Bravo Crew", discord.Colour.from_rgb(80, 170, 130), []),
    ("🏡 Farm Charlie Crew", discord.Colour.from_rgb(180, 140, 70), []),
    ("🏡 Farm Delta Crew", discord.Colour.from_rgb(150, 100, 190), []),
]

def role_perms(names):
    values = {name: True for name in names}
    return discord.Permissions(**values)

def get_role(guild, name):
    return discord.utils.get(guild.roles, name=name)

async def ensure_role(guild, name, colour, permissions):
    role = get_role(guild, name)
    if role is None:
        role = await guild.create_role(
            name=name,
            colour=colour,
            permissions=role_perms(permissions),
            mentionable=False,
            reason="Elmcreek deployment bot setup"
        )
    return role

def ow(**kwargs):
    return discord.PermissionOverwrite(**kwargs)

def with_bot(guild, overwrites):
    # Keep the bot able to see and manage what it hides from @everyone.
    return {**overwrites, guild.me: ow(
        view_channel=True, read_message_history=True, send_messages=True,
        manage_messages=True, manage_channels=True,
        connect=True, speak=True, move_members=True
    )}

async def ensure_category(guild, name, overwrites):
    overwrites = with_bot(guild, overwrites)
    category = discord.utils.get(guild.categories, name=name)
    if category is None:
        category = await guild.create_category(
            name=name, overwrites=overwrites,
            reason="Elmcreek deployment bot setup"
        )
    else:
        # Refresh category permissions on rerun so the template remains consistent.
        await category.edit(overwrites=overwrites, reason="Elmcreek permission refresh")
    return category

async def ensure_text(guild, category, name, overwrites=None, topic=None):
    # discord.py rejects overwrites=None, so fall back to the category's.
    overwrites = with_bot(guild, category.overwrites if overwrites is None else overwrites)
    channel = discord.utils.get(guild.text_channels, name=name)
    if channel is None:
        await guild.create_text_channel(
            name=name, category=category, overwrites=overwrites,
            topic=topic, reason="Elmcreek deployment bot setup"
        )
    else:
        await channel.edit(
            category=category,
            overwrites=overwrites,
            topic=topic,
            reason="Elmcreek channel refresh"
        )

async def ensure_voice(guild, category, name, overwrites=None):
    # discord.py rejects overwrites=None, so fall back to the category's.
    overwrites = with_bot(guild, category.overwrites if overwrites is None else overwrites)
    channel = discord.utils.get(guild.voice_channels, name=name)
    if channel is None:
        await guild.create_voice_channel(
            name=name, category=category, overwrites=overwrites,
            reason="Elmcreek deployment bot setup"
        )
    else:
        await channel.edit(
            category=category,
            overwrites=overwrites,
            reason="Elmcreek voice refresh"
        )

async def deploy(guild, names):
    roles = {}
    for name, colour, perms in ROLE_DEFS:
        roles[name] = await ensure_role(guild, name, colour, perms)

    everyone = guild.default_role
    admin = roles["🛡️ Administrator"]
    mod = roles["🔨 Moderator"]
    farm_mgr = roles["🏡 Farm Manager"]
    div_mgr = roles["📋 Division Manager"]
    senior = roles["🚜 Senior Operator"]
    worker = roles["👨‍🌾 Farm Worker"]
    contractor = roles["🚛 Contractor"]
    guest = roles["👋 Guest"]

    # General access profiles.
    public_read = {
        everyone: ow(view_channel=True, read_message_history=True, send_messages=False),
        guest: ow(view_channel=True, read_message_history=True, send_messages=False),
        worker: ow(view_channel=True, read_message_history=True, send_messages=True),
        contractor: ow(view_channel=True, read_message_history=True, send_messages=True),
        senior: ow(view_channel=True, read_message_history=True, send_messages=True),
        mod: ow(view_channel=True, read_message_history=True, send_messages=True, manage_messages=True),
        admin: ow(view_channel=True, read_message_history=True, send_messages=True, manage_messages=True),
    }

    welcome_ow = dict(public_read)
    welcome_ow[everyone] = ow(view_channel=True, read_message_history=True, send_messages=False)
    welcome_ow[guest] = ow(view_channel=True, read_message_history=True, send_messages=True)
    welcome = await ensure_category(guild, "🌾 WELCOME CENTER", welcome_ow)
    welcome_channels = [
        ("👋│welcome", names.welcome_topic),
        ("📜│server-rules", "Community rules. Read before participating."),
        ("📢│announcements", "Official community announcements."),
        ("🚜│introduce-yourself", "Introduce yourself and your farming interests."),
        ("🗺️│elmcreek-map-info", "Elmcreek map information and planning."),
        ("📋│server-information", "Server information and community guidance."),
    ]
    for name, topic in welcome_channels:
        channel_ow = None
        if name == "📢│announcements":
            channel_ow = dict(welcome_ow)
            channel_ow[everyone] = ow(view_channel=True, read_message_history=True, send_messages=False)
            channel_ow[guest] = ow(view_channel=True, read_message_history=True, send_messages=False)
            channel_ow[worker] = ow(view_channel=True, read_message_history=True, send_messages=False)
            channel_ow[contractor] = ow(view_channel=True, read_message_history=True, send_messages=False)
            channel_ow[senior] = ow(view_channel=True, read_message_history=True, send_messages=False)
            channel_ow[mod] = ow(view_channel=True, read_message_history=True, send_messages=True)
            channel_ow[admin] = ow(view_channel=True, read_message_history=True, send_messages=True)
        elif name == "📜│server-rules":
            channel_ow = dict(welcome_ow)
        await ensure_text(guild, welcome, name, channel_ow, topic)

    # Farm management: worker read access, management write access.
    management_ow = {
        everyone: ow(view_channel=False),
        guest: ow(view_channel=False),
        worker: ow(view_channel=True, read_message_history=True, send_messages=False),
        contractor: ow(view_channel=False),
        senior: ow(view_channel=True, read_message_history=True, send_messages=True),
        farm_mgr: ow(view_channel=True, read_message_history=True, send_messages=True, manage_messages=True),
        div_mgr: ow(view_channel=True, read_message_history=True, send_messages=True),
        mod: ow(view_channel=True, read_message_history=True, send_messages=True, manage_messages=True),
        admin: ow(view_channel=True, read_message_history=True, send_messages=True, manage_messages=True),
    }
    management = await ensure_category(guild, "🚜 FARM MANAGEMENT", management_ow)
    for name in [
        "🏡│farm-registration", "📋│farm-assignments", "👨‍🌾│farm-managers",
        "🚜│farm-requests", "💰│farm-finances", "📦│farm-inventory"
    ]:
        channel_ow = None
        if name == "💰│farm-finances":
            channel_ow = {
                everyone: ow(view_channel=False), guest: ow(view_channel=False),
                worker: ow(view_channel=False), contractor: ow(view_channel=False),
                senior: ow(view_channel=False), div_mgr: ow(view_channel=False),
                farm_mgr: ow(view_channel=True, read_message_history=True, send_messages=True),
                mod: ow(view_channel=False),
                admin: ow(view_channel=True, read_message_history=True, send_messages=True),
            }
        elif name == "📋│farm-assignments":
            channel_ow = dict(management_ow)
            channel_ow[worker] = ow(view_channel=True, read_message_history=True, send_messages=False)
        await ensure_text(guild, management, name, channel_ow)

    # Open operational categories, with division roles included.
    divisions = [
        ("🌱 FIELD OPERATIONS", [
            "🌾│planting", "🚜│plowing", "🌱│cultivating", "🌿│fertilizing",
            "🌽│harvesting", "🚜│field-preparation", "🌻│crop-rotation"
        ], "🌾 Crop Operations"),
        ("🐄 LIVESTOCK FARMING", [
            "🐄│cattle-farm", "🐖│pig-farm", "🐑│sheep-farm", "🐔│chicken-farm",
            "🐎│horse-farm", "🌾│animal-feed", "🥛│milk-production"
        ], "🐄 Livestock Operations"),
        (names.quarry_category, [
            "⛏️│quarry-management", "🚜│rock-excavation", "🚛│stone-transport",
            "🪨│rock-crushing", "📦│stone-production", "💰│quarry-sales"
        ], "⛏️ Quarry Operations"),
        (names.sawmill_category, [
            "🌲│logging-operations", "🪓│tree-cutting", "🚛│log-transport",
            "🏭│sawmill-production", "🪵│lumber-sales", "🌳│tree-planting"
        ], "🌲 Sawmill Operations"),
        ("🚛 TRANSPORTATION & EQUIPMENT", [
            "🚛│truck-drivers", "🚜│tractor-operators", "🏗️│heavy-equipment",
            "🔧│vehicle-repairs", "⛽│fuel-station", "🚚│deliveries"
        ], "🚛 Transportation"),
    ]

    for category_name, channel_names, division_role_name in divisions:
        division_role = roles[division_role_name]
        div_ow = {
            everyone: ow(view_channel=False),
            guest: ow(view_channel=False),
            worker: ow(view_channel=True, read_message_history=True, send_messages=True),
            contractor: ow(view_channel=True, read_message_history=True, send_messages=True),
            senior: ow(view_channel=True, read_message_history=True, send_messages=True),
            division_role: ow(view_channel=True, read_message_history=True, send_messages=True),
            farm_mgr: ow(view_channel=True, read_message_history=True, send_messages=True),
            div_mgr: ow(view_channel=True, read_message_history=True, send_messages=True, manage_messages=True),
            mod: ow(view_channel=True, read_message_history=True, send_messages=True, manage_messages=True),
            admin: ow(view_channel=True, read_message_history=True, send_messages=True, manage_messages=True),
        }
        category = await ensure_category(guild, category_name, div_ow)
        for name in channel_names:
            channel_ow = None
            if name in ("⛏️│quarry-management", "🏭│sawmill-production"):
                channel_ow = dict(div_ow)
                channel_ow[worker] = ow(view_channel=True, read_message_history=True, send_messages=False)
                channel_ow[contractor] = ow(view_channel=True, read_message_history=True, send_messages=False)
            await ensure_text(guild, category, name, channel_ow)

    # Community spaces.
    community_ow = {
        everyone: ow(view_channel=True, read_message_history=True, send_messages=True),
        guest: ow(view_channel=True, read_message_history=True, send_messages=False),
        worker: ow(view_channel=True, read_message_history=True, send_messages=True),
        contractor: ow(view_channel=True, read_message_history=True, send_messages=True),
        senior: ow(view_channel=True, read_message_history=True, send_messages=True),
        mod: ow(view_channel=True, read_message_history=True, send_messages=True, manage_messages=True),
        admin: ow(view_channel=True, read_message_history=True, send_messages=True, manage_messages=True),
    }
    community = await ensure_category(guild, "💬 COMMUNITY", community_ow)
    for name in [
        "💬│general-chat", "📸│farm-screenshots", "🎥│farm-videos", "😂│farm-memes",
        "🤝│looking-for-workers", "📅│community-events"
    ]:
        await ensure_text(guild, community, name)

    # Private farm channels: farm manager/admin plus the matching crew role.
    farms = await ensure_category(guild, "🏡 PRIVATE FARM OPERATIONS", {
        everyone: ow(view_channel=False),
        guest: ow(view_channel=False),
        worker: ow(view_channel=False),
        contractor: ow(view_channel=False),
        senior: ow(view_channel=False),
        farm_mgr: ow(view_channel=True, read_message_history=True, send_messages=True),
        mod: ow(view_channel=True, read_message_history=True, send_messages=True, manage_messages=True),
        admin: ow(view_channel=True, read_message_history=True, send_messages=True, manage_messages=True),
    })
    farm_channels = [
        ("🔒│farm-alpha", "🏡 Farm Alpha Crew"),
        ("🔒│farm-bravo", "🏡 Farm Bravo Crew"),
        ("🔒│farm-charlie", "🏡 Farm Charlie Crew"),
        ("🔒│farm-delta", "🏡 Farm Delta Crew"),
    ]
    for channel_name, crew_role_name in farm_channels:
        crew_role = roles[crew_role_name]
        farm_ow = {
            everyone: ow(view_channel=False),
            guest: ow(view_channel=False),
            worker: ow(view_channel=False),
            contractor: ow(view_channel=False),
            senior: ow(view_channel=False),
            crew_role: ow(view_channel=True, read_message_history=True, send_messages=True),
            farm_mgr: ow(view_channel=True, read_message_history=True, send_messages=True),
            mod: ow(view_channel=True, read_message_history=True, send_messages=True, manage_messages=True),
            admin: ow(view_channel=True, read_message_history=True, send_messages=True, manage_messages=True),
        }
        await ensure_text(guild, farms, channel_name, farm_ow)

    # Voice rooms.
    voice_ow = {
        everyone: ow(view_channel=False, connect=False),
        guest: ow(view_channel=False, connect=False),
        worker: ow(view_channel=True, connect=True, speak=True),
        contractor: ow(view_channel=True, connect=True, speak=True),
        senior: ow(view_channel=True, connect=True, speak=True),
        farm_mgr: ow(view_channel=True, connect=True, speak=True, move_members=True),
        div_mgr: ow(view_channel=True, connect=True, speak=True, move_members=True),
        mod: ow(view_channel=True, connect=True, speak=True, move_members=True),
        admin: ow(view_channel=True, connect=True, speak=True, move_members=True),
    }
    voice = await ensure_category(guild, "🔊 VOICE CHANNELS", voice_ow)
    for name in [
        names.main_voice, "🚜│Field-Operations", "🐄│Livestock-Crew",
        "⛏️│Quarry-Crew", "🌲│Sawmill-Crew", "🚛│Transportation-Crew", "💤│AFK"
    ]:
        await ensure_voice(guild, voice, name)

    # Assign Guest to existing members only if they have no community role.
    guest_role = roles["👋 Guest"]
    community_roles = {
        roles["🛡️ Administrator"], roles["🔨 Moderator"], roles["🏡 Farm Manager"],
        roles["📋 Division Manager"], roles["🚜 Senior Operator"], roles["👨‍🌾 Farm Worker"],
        roles["🚛 Contractor"], guest_role
    }
    for member in guild.members:
        if member.bot or member == guild.owner:
            continue
        if not any(r in community_roles for r in member.roles):
            try:
                await member.add_roles(guest_role, reason="Elmcreek onboarding default")
            except discord.Forbidden:
                log.warning("Could not assign Guest to %s", member)

class ElmcreekBot(commands.Bot):
    async def setup_hook(self):
        await self.load_extension("elmcreek.cogs.help")
        url = config.database_url()
        if url:
            self.engine = create_async_engine(url, pool_pre_ping=True)
            self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
            await self.load_extension("elmcreek.cogs.verification")
            await self.load_extension("elmcreek.cogs.farms")
            await self.load_extension("elmcreek.cogs.bank")
            await self.load_extension("elmcreek.cogs.equipment")
            await self.load_extension("elmcreek.cogs.production")
            await self.load_extension("elmcreek.cogs.contracts")
            await self.load_extension("elmcreek.cogs.promotions")
            await self.load_extension("elmcreek.cogs.server")
        else:
            log.warning("No database configured: only /deploy-elmcreek is available.")
        await self.tree.sync()

bot = ElmcreekBot(command_prefix="!", intents=intents)

@bot.event
async def on_ready():
    log.info("Logged in as %s", bot.user)

# The permissions in the invite link. A clean deployment checks them before
# deleting anything, so a missing one can't leave the server empty.
REQUIRED_PERMISSIONS = discord.Permissions(1108524215478)
running = set()  # guild ids with a deployment in progress

def deletable(guild):
    # Community servers don't allow these two to be deleted.
    keep = {c.id for c in (guild.rules_channel, guild.public_updates_channel) if c}
    channels = [c for c in guild.channels if c.id not in keep]
    # Categories last.
    return sorted(channels, key=lambda c: isinstance(c, discord.CategoryChannel))

async def delete_existing(guild):
    deleted, failed = [], []
    for channel in deletable(guild):
        try:
            await channel.delete(reason="Elmcreek clean deployment")
            deleted.append(channel.id)
        except discord.NotFound:
            deleted.append(channel.id)
        except discord.HTTPException:
            log.exception("Could not delete channel %s", channel.name)
            failed.append(channel.name)
    # deploy() matches channels by name, so wait for the cache to drop these.
    for _ in range(60):
        if not any(guild.get_channel(i) for i in deleted):
            return failed
        await asyncio.sleep(0.5)
    raise RuntimeError("Deleted channels are still cached. Run the command again.")

async def report(interaction, content):
    try:
        await interaction.edit_original_response(content=content, view=None)
    except discord.HTTPException:
        # The channel the command was run in may have been deleted.
        try:
            await interaction.user.send(content)
        except discord.HTTPException:
            log.warning("Could not report to %s: %s", interaction.user, content)

async def saved_names(client, guild_id):
    if not hasattr(client, "sessions"):  # no database
        return naming.Names()
    async with client.sessions() as session:
        found = await services.get_settings(session, guild_id)
    if found is None:
        return naming.Names()
    return naming.Names(found.farm_name or naming.DEFAULT_FARM,
                        found.quarry_name or naming.DEFAULT_QUARRY)

async def apply_names(interaction, names):
    """Rename what an earlier deployment made, so a new name doesn't add duplicates."""
    guild, client = interaction.guild, interaction.client
    old = await saved_names(client, guild.id)
    for channels, attribute in ((guild.categories, "quarry_category"),
                                (guild.categories, "sawmill_category"),
                                (guild.voice_channels, "main_voice")):
        before, after = getattr(old, attribute), getattr(names, attribute)
        channel = discord.utils.get(channels, name=before)
        if before != after and channel and not discord.utils.get(channels, name=after):
            await channel.edit(name=after, reason="Elmcreek rename")
    if hasattr(client, "sessions"):
        async with client.sessions.begin() as session:
            await services.set_names(session, guild.id, names.farm, names.quarry,
                                     interaction.user.id)

async def run_deployment(interaction, clean, names):
    guild = interaction.guild
    if guild.id in running:
        await report(interaction, "A deployment is already running in this server.")
        return
    running.add(guild.id)
    try:
        await report(interaction, f"🚜 {names.farm} deployment started. This can take a few minutes…")
        failed = await delete_existing(guild) if clean else []
        await apply_names(interaction, names)
        await deploy(guild, names)
        await interaction.client.get_cog("Help").publish(guild)
        message = f"✅ **{names.farm} deployment complete!** Assign members to their farm/division roles and test access with a non-admin account."
        if failed:
            message += "\n⚠️ Could not delete: " + ", ".join(failed)[:1500]
        await report(interaction, message)
    except discord.Forbidden:
        # Log the refused call and the bot's permissions so the cause is visible.
        me = guild.me
        log.exception(
            "Deployment forbidden. Bot top role: %s. Bot permissions: %s",
            me.top_role.name,
            ", ".join(name for name, allowed in me.guild_permissions if allowed),
        )
        await report(interaction, "❌ I’m missing permissions. Check the bot console logs for the refused step, then run `/deploy-elmcreek` again.")
    except Exception:
        log.exception("Deployment failed")
        await report(interaction, "❌ Deployment stopped because of an error. Check the bot console logs, fix the issue, then run `/deploy-elmcreek` again.")
    finally:
        running.discard(guild.id)

class PromptView(discord.ui.View):
    def __init__(self, origin, names):
        super().__init__(timeout=120)
        self.origin = origin
        self.names = names

    async def interaction_check(self, interaction):
        return interaction.user.id == self.origin.user.id

    async def on_timeout(self):
        await report(self.origin, "Timed out. Nothing was changed.")

    async def cancel(self, interaction):
        self.stop()
        await interaction.response.edit_message(content="Cancelled. Nothing was changed.", view=None)

class ChoiceView(PromptView):
    @discord.ui.button(label="Keep existing and deploy", style=discord.ButtonStyle.primary)
    async def keep(self, interaction, button):
        self.stop()
        await interaction.response.defer()
        await run_deployment(self.origin, False, self.names)

    @discord.ui.button(label="Delete existing first", style=discord.ButtonStyle.danger)
    async def clean(self, interaction, button):
        guild = interaction.guild
        if not (interaction.user.id == guild.owner_id or interaction.user.guild_permissions.administrator):
            await interaction.response.send_message("Only the server owner or an administrator can delete channels.", ephemeral=True)
            return
        missing = [name for name, needed in REQUIRED_PERMISSIONS
                   if needed and not getattr(guild.me.guild_permissions, name)]
        if missing:
            await interaction.response.send_message("Nothing was deleted. I first need: " + ", ".join(missing), ephemeral=True)
            return
        self.stop()
        await interaction.response.edit_message(
            content=f"⚠️ **This permanently deletes {len(deletable(guild))} channels and categories, including all their messages.** It cannot be undone. Continue?",
            view=ConfirmView(self.origin, self.names))

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def stop_button(self, interaction, button):
        await self.cancel(interaction)

class ConfirmView(PromptView):
    @discord.ui.button(label="Yes, delete and deploy", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction, button):
        self.stop()
        await interaction.response.defer()
        await run_deployment(self.origin, True, self.names)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def stop_button(self, interaction, button):
        await self.cancel(interaction)

async def start_deployment(interaction, names):
    """Ask what to do with existing channels, or deploy straight away."""
    existing = deletable(interaction.guild)
    if not existing:
        await interaction.response.defer(ephemeral=True, thinking=True)
        await run_deployment(interaction, False, names)
        return
    listed = ", ".join(c.name for c in existing)
    if len(listed) > 1500:
        listed = listed[:1500] + "…"
    await interaction.response.send_message(
        f"This server already has {len(existing)} channels and categories:\n{listed}\n\n"
        "Do you want to delete them for a clean community deployment? Roles are not deleted.",
        view=ChoiceView(interaction, names), ephemeral=True)

class NamesModal(discord.ui.Modal, title="Name your community"):
    def __init__(self, current):
        super().__init__(timeout=600)
        self.farm = discord.ui.TextInput(
            label="Farm name", default=current.farm, min_length=2, max_length=30)
        self.quarry = discord.ui.TextInput(
            label="Quarry name", default=current.quarry, min_length=2, max_length=30)
        self.add_item(self.farm)
        self.add_item(self.quarry)

    async def on_submit(self, interaction):
        try:
            names = naming.Names(naming.clean(self.farm.value, "farm"),
                                 naming.clean(self.quarry.value, "quarry"))
        except services.Refused as error:
            await interaction.response.send_message(
                f"❌ {error}. Nothing was changed. Run `/deploy-elmcreek` again.", ephemeral=True)
            return
        await start_deployment(interaction, names)

@bot.tree.command(name="deploy-elmcreek", description="Create or refresh the farming community layout.")
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_guild=True)
async def deploy_elmcreek(interaction: discord.Interaction):
    # The pop-up has to be the first response, so it comes before anything else.
    await interaction.response.send_modal(
        NamesModal(await saved_names(interaction.client, interaction.guild_id)))

@deploy_elmcreek.error
async def deploy_error(interaction: discord.Interaction, error):
    if isinstance(error, app_commands.MissingPermissions):
        message = "You need the **Manage Server** permission to run this command."
    else:
        message = "The command could not run. Check the bot permissions and console logs."
        log.error("Slash command error: %r", error)
    if interaction.response.is_done():
        await interaction.followup.send(message, ephemeral=True)
    else:
        await interaction.response.send_message(message, ephemeral=True)

if not TOKEN:
    raise RuntimeError("Set DISCORD_BOT_TOKEN in your .env file.")
bot.run(TOKEN)
