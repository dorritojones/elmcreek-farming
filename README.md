# Elmcreek Deployment Bot

A Discord bot that builds the FS25 Elmcreek Farming Community layout in an existing, empty Discord server.

## What it creates

- Community, management, moderation, farm, and division roles
- Welcome, management, field operations, livestock, quarry, sawmill, transportation, community, private farm, and voice categories
- Text and voice channels from the Elmcreek server blueprint
- Baseline category and channel permission overwrites
- Four starter private farm channels (Alpha, Bravo, Charlie, Delta)
- Guest role assignment for existing non-owner members who do not already have a community role

If the server already has channels, the command asks whether to keep them or delete them first. Deleting needs the server owner or an administrator, asks for a second confirmation, and permanently removes messages. Roles are never deleted.

The `/deploy-elmcreek` command is safe to rerun: it reuses matching role/channel names and refreshes the category and configured channel permissions.

## Requirements

- Python 3.10+
- A Discord application and bot created in the Discord Developer Portal
- An existing Discord server where you have permission to add the bot

## 1. Create the bot application

1. Open https://discord.com/developers/applications
2. Select **New Application** and give it a name, such as `Elmcreek Deployment Bot`.
3. Open **Bot** and select **Reset Token** or **View Token**. Copy the token privately.
4. Under **OAuth2 > URL Generator**, select scopes:
   - `bot`
   - `applications.commands`
5. Under Bot Permissions, select:
   - Manage Roles
   - Manage Channels
   - View Channels
   - Send Messages
   - Read Message History
   - Manage Messages
   - Move Members
6. Generate the URL and invite the bot to your existing server.

Do not enable Administrator for the bot unless you deliberately choose to. The permissions above are sufficient for this template.

## 2. Set the bot role position

In the server's **Server Settings > Roles**, move the bot's own role above the roles it will create/manage. Discord bots cannot manage roles at or above their highest role. Keep the bot role below your human owner/admin roles.

The bot does not need the Message Content or Members privileged gateway intents for this deployment command.

## 3. Install and configure

From this folder:

```bash
python -m venv .venv
```

Activate the environment:

Windows PowerShell:
```powershell
.venv\\Scripts\\Activate.ps1
```

macOS/Linux:
```bash
source .venv/bin/activate
```

Install dependencies:
```bash
pip install -r requirements.txt
```

Copy `.env.example` to `.env` and add your bot token:

```env
DISCORD_BOT_TOKEN=put_your_bot_token_here
```

Never share the token or commit `.env` to source control.

## 4. Run the bot

```bash
python bot.py
```

After the bot logs in and syncs its slash command, go to your server and run:

```text
/deploy-elmcreek
```

The user running the command must have **Manage Server** permission.

## Permission notes

- The `Administrator` role created by the bot has broad server permissions. Assign it only to trusted administrators.
- The `Moderator` role can manage messages, kick members, timeout members, and view the audit log.
- The `Farm Manager` role can see private farm channels and farm management channels.
- Each starter private farm channel is visible to its matching crew role, Farm Managers, moderators, and administrators.
- Division roles are access labels. Add members to the relevant division role to grant access to that division's category.
- Discord permissions are cumulative. A member with a broad role may retain access even if another role is denied access. Review all assigned roles when testing privacy.
- The bot creates roles but does not automatically decide who should be a manager or worker. Assign those roles manually after deployment.
- The bot does not create a Discord server, install third-party bots, or configure external FS25 game servers.

## Important deployment behavior

This is a starter deployment tool, not a full moderation or economy bot. It does not track in-game money, inventory, machinery, employee hours, or production. Those can be added as separate modules.

The script matches channels and roles by exact name. If you rename an item after deployment, a later run may create a second item with the original template name. Back up or review your server before rerunning after substantial manual customization.

## Farm management (needs PostgreSQL)

Run `/deploy-elmcreek` first so the roles exist.

| Command | Who |
|---|---|
| `/verify` | Anyone: asks to be verified |
| `/verification panel`, `pending`, `approve`, `deny` | Moderators and administrators |
| `/farm create`, `setmanager` | Administrators |
| `/farm hire`, `promote`, `fire`, `close` | That farm's manager, or administrators |
| `/farm employees` | That farm's people, or administrators |
| `/help` | Everyone; lists every command and who can use it |
| `/helpchannel` | Manage Server; creates or updates `#elm-creek-bot-help`, one message per command. `/deploy-elmcreek` does this too |
| `/farm list`, `info` | Everyone in the server |
| `/bank deposit` | Administrators (it creates new money) |
| `/bank balance`, `withdraw`, `transfer`, `history`, `statement` | That farm's manager, or administrators |
| `/equipment register`, `transfer`, `assign`, `retire` | The owning farm's manager, or administrators |
| `/equipment list` | That farm's people, or administrators |
| `/contract create`, `pay` | The paying farm's manager, or administrators |
| `/contract accept`, `complete` | The working farm's manager, or administrators |
| `/contract cancel` | The paying farm's manager while open; administrators until paid |
| `/contract list` | Everyone in the server |
| `/server setup`, `settings` | Administrators |
| `/server status` | Everyone in the server |
| `/promotion status` | Yourself; farm managers and staff for others |
| `/promotion pending`, `approve`, `reject` | The farm's manager, or administrators |
| `/promotion restrict`, `unrestrict` | Moderators and administrators |
| `/contract status`, `history` | The farms involved, or administrators |
| `/quarry report`, `/sawmill report` | That farm's manager, its staff in that division, or administrators |
| `/quarry stock`, `production` (and the same for `/sawmill`) | That farm's people, or administrators |
| `/quarry remove`, `/sawmill remove` | That farm's manager, or administrators |

Money is in-game only, in whole dollars. Equipment transfers move ownership, not
money. A farm can't be closed while it holds money or equipment.

New members get Guest automatically only with `ENABLE_MEMBERS_INTENT=true` and
**Server Members Intent** turned on in the Developer Portal.

The template's Farm Manager role is server-wide, so every manager can see every
private farm channel. Records and commands are separated by farm.

## Dedicated server

Each Discord server chooses with `/server setup`. With `No dedicated server`
(the default) everything else works as before. With `Dedicated server`, give the
stats link from the game server's web panel
(`.../feed/dedicated-server-stats.xml?code=...`). The bot must be able to reach
that address. The link is stored in the database and in its backups, and the bot
never shows it.

## Farm and quarry names

`/deploy-elmcreek` first opens a pop-up with the farm and quarry names. The farm
name is used for the sawmill category, the main farm voice channel and the
welcome channel; the quarry name for the quarry category. Running it again with
new names renames those channels. The names are saved per Discord server.

## Promotions

Every hour the bot proposes Farm Workers for Senior Operator and messages their
manager. A worker qualifies when they are verified, have no restriction, have 14
days at the farm and have done 10 paid contracts for it. The manager decides.
Change the numbers with `PROMOTION_MIN_DAYS` and `PROMOTION_MIN_JOBS` in
`deploy/k8s/30-deployment.yaml`. `/farm promote` still works and skips these rules.

Tests: `TEST_DATABASE_URL=postgresql+asyncpg://... pytest` against an empty
database (it drops and recreates the tables).
