# SocialCreditBot

A Discord bot that tracks social credit scores in your server. Users have a daily allowance of credits they can award or revoke from other members.

---

## Setup

### 1. Create a Discord bot

1. Go to [discord.com/developers/applications](https://discord.com/developers/applications)
2. **New Application** → give it a name
3. Go to **Bot** → click **Reset Token** and copy it
4. Under **Privileged Gateway Intents**, enable **Server Members Intent** and **Message Content Intent**
5. Go to **OAuth2 → URL Generator**, check `bot` + `applications.commands`
6. Under Bot Permissions check: `Manage Roles`, `Send Messages`, `Use Slash Commands`
7. Open the generated URL and invite the bot to your server

### 2. Create a MongoDB database

Use [MongoDB Atlas](https://www.mongodb.com/atlas) (free tier is fine):

1. Create a cluster → **Connect** → **Drivers** → copy the connection string
2. Replace `<password>` in the URI with your DB user's password
3. Use a separate database name per environment (`socialcredit_dev`, `socialcredit_prod`)

### 3. Configure environment variables

Copy `.env.dev` and fill it in:

```
DISCORD_TOKEN=your-bot-token-here
MONGO_URI=mongodb+srv://user:pass@cluster.mongodb.net/?retryWrites=true&w=majority
DATABASE_NAME=socialcredit_dev
APP_ENV=development
RESET_TZ=America/Los_Angeles
DEV_GUILD_ID=your-server-id-here

# Optional
DAILY_ALLOWANCE_DEFAULT=10
MAX_PER_ACTION_DEFAULT=5
MIN_SCORE_DEFAULT=0
MANAGER_ROLE_IDS=role_id_1,role_id_2
```

> **DEV_GUILD_ID** — set this to your test server's ID. It makes slash commands sync instantly (instead of waiting up to an hour for global sync).

---

## Running locally

### Option A — Direct Python (simplest)

```bash
# Install dependencies
pip install -r requirements.txt

# Create a .env file at the project root with your vars (see above)
# then run:
python -m src.bot
```

### Option B — Docker

```bash
# Fill in .env.dev first, then:
docker compose up bot-dev

# Rebuild after code changes:
docker compose up bot-dev --build
```

---

## Command Reference

### Credit commands

| Command | Description | Who can use |
|---|---|---|
| `/credit give <user> <amount> [reason]` | Award social credit to a member | Everyone |
| `/credit take <user> <amount> [reason]` | Revoke social credit from a member | Everyone |
| `/credit score [user]` | View a member's current score | Everyone |
| `/credit profile [user]` | View a member's full profile (score, rank, role, daily allowance) | Everyone |
| `/credit daily` | Check your remaining daily allowance and next reset time | Everyone |
| `/credit leaderboard [scope] [days] [season_id]` | Interactive leaderboard (all-time / active / season) | Everyone |

### Threshold role commands

> Requires Manage Server permission or a configured manager role.

| Command | Description |
|---|---|
| `/credit thresholds add <min_score> <role>` | Assign a Discord role to members who reach a score |
| `/credit thresholds remove <role>` | Remove a threshold role |
| `/credit thresholds list` | List all configured threshold roles |

### Season commands

> Requires Manage Server permission or a configured manager role.

| Command | Description |
|---|---|
| `/credit season end [next_season_id]` | Snapshot the current season and start a new one |

### Manager role commands

> Requires Manage Server permission or a configured manager role.

| Command | Description |
|---|---|
| `/credit manager add <role>` | Grant a Discord role bot admin permissions |
| `/credit manager remove <role>` | Remove a role from bot managers |
| `/credit manager list` | List configured manager roles |

### Misc

| Command | Description |
|---|---|
| `/ping` | Check if the bot is alive |

---

## Environment variables

| Variable | Required | Default | Description |
|---|---|---|---|
| `DISCORD_TOKEN` | Yes | — | Bot token from Discord Developer Portal |
| `MONGO_URI` | Yes | — | MongoDB connection string |
| `DATABASE_NAME` | Yes | — | Database name (use different per environment) |
| `APP_ENV` | Yes | — | `development`, `staging`, or `production` |
| `RESET_TZ` | Yes | — | Timezone for daily allowance reset (e.g. `America/Los_Angeles`) |
| `DEV_GUILD_ID` | No | — | Server ID for instant slash command sync in dev |
| `DAILY_ALLOWANCE_DEFAULT` | No | `10` | Credits per user per day |
| `MAX_PER_ACTION_DEFAULT` | No | `5` | Max credits in a single give/take |
| `MIN_SCORE_DEFAULT` | No | `0` | Score floor (scores can't go below this) |
| `MANAGER_ROLE_IDS` | No | — | Comma-separated role IDs with global bot admin access |
