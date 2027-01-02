# 🪙 Discord Economy Bot

A Discord economy bot built with Python, [discord.py](https://github.com/Rapptz/discord.py) slash commands. All the data is saved to a local SQLite database file, so there's nothing to install or set up. Earn coins from jobs, fishing and mini-games, watch your savings grow in the bank, and spend it all in the shop.

Built live in a 2 hour Discord bot [workshop stream](https://www.youtube.com/watch?v=yb_-y73Za5o&pp=0gcJCUEMAYcqIYzv).

## Features

- 💰 **Wallet and bank:** money in the bank earns interest every day
- 📅 **Earning:** daily rewards, hourly jobs and fishing, each with its own cooldown
- 🧠 **Mini-games:** trivia, bubble wrap and Shisen-Sho style mahjong with clickable buttons. You earn coins for playing.
- 🛒 **Shop and inventory:** items that actually do things (fishing rods unlock `/fish`, while a laptop and professional advantages boost `/work` and `/daily`, and the trophy boosts everything)
- 🏆 **Leaderboard** by net worth and trophy ownership
- ⚙️ **Everything tunable** from one `config.py` file

## Commands

### Economy

| Command | What it does |
|---------|--------------|
| `/balance` | Show your wallet, bank and net worth |
| `/daily` | Claim 100 coins once every 24 hours, plus 2% interest on your bank (charms boost the per diem, not the interest) |
| `/work` | Earn 50–200 coins once an hour (a 💻 Laptop and charms pay more) |
| `/fish [member]` | Catch something to sell, for yourself or another member who gets the money (needs a fishing rod; your best one is used automatically; the basic 🎣 Fishing Rod can break; rods, bait, lures and the Golden Trophy boost the sale value; the laptop and charms do not; bots can't be fished for) |
| `<>< [@member]` | Send as a normal message to fish the same way as `/fish [member]`, with the same cooldown; the bot answers with a reply |
| `>ft` | Send as a normal message to see the time left on `/fish`, `/work` and `/daily` at once; checking doesn't start or reset any cooldown |
| `>fs` | Send as a normal message to see your lifetime fishing, work and daily stats |
| `/pay <member> <amount>` | Send coins to someone |
| `/deposit <amount>` | Move coins into the bank to earn interest: a number, `half` or `all` |
| `/withdraw <amount>` | Move coins back to your wallet |
| `/leaderboard` | Richest players, 10 per page with `<` `>` buttons |

### Games

| Command | What it does |
|---------|--------------|
| `/trivia` | Answer a multiple-choice question with buttons to win 100 coins |
| `/bubblewrap` | Pop all 9 bubbles on a 3x3 sheet to win 100 coins |
| `/mahjong` | Clear a 5x4 board of Mahjong tiles by connecting matching pairs with a Shisen-Sho path (max 2 turns) to win 250 coins (2 minute cooldown) |

### Shop

| Command | What it does |
|---------|--------------|
| `/shop` | Browse items |
| `/buy <item> [quantity]` | Buy an item |
| `/sell <item> [quantity]` | Sell an item back to the shop |
| `/gift <member> <item> [quantity]` | Give an item you own to another player |
| `/inventory [member]` | See what someone owns |

| Item | Price | Effect |
|------|-------|--------|
| 🎣 Fishing Rod | 750 | Unlocks `/fish`, for yourself or another member; can break |
| 🪝 Carbon Fiber Rod | 25,000 | Unlocks `/fish`; fish sell for 25% more; never breaks |
| 🔱 Master Angler Rod | 50,000 | Unlocks `/fish`; fish sell for 50% more; never breaks |
| 🪱 Worm | 1,000 | Fish sell for 10% more; permanent |
| 🐟 Minnow | 2,500 | Fish sell for 25% more; permanent |
| 🦐 Shrimp | 5,000 | Fish sell for 50% more; permanent |
| 🦑 Glow Squid | 12,500 | Fish sell for 100% more; permanent |
| 🥓 Golden Roe | 25,000 | Fish sell for 250% more; permanent |
| 🪀 Rubber Jig | 1,000 | Fish sell for 10% more; permanent |
| 🌀 Spinner | 2,500 | Fish sell for 25% more; permanent |
| 🎯 Crankbait | 5,000 | Fish sell for 50% more; permanent |
| 🥄 Golden Spoon | 12,500 | Fish sell for 100% more; permanent |
| 🛸 Mythic Fly | 25,000 | Fish sell for 250% more; permanent |
| 💻 Laptop | 1,500 | Earnings pay 100% more |
| 👔 Professional Wardrobe | 2,500 | Earnings pay 30% more |
| 🚕 Driver | 5,000 | Earnings pay 40% more |
| 🤵‍♂️ Servants | 10,000 | Earnings pay 50% more |
| 🎓 College Degree | 20,000 | Earnings pay 60% more |
| 🩺 Advanced Degree | 50,000 | Earnings pay 75% more |
| 🏢 Condominium | 100,000 | Earnings pay 75% more |
| ✈️ Learjet | 200,000 | Earnings pay 75% more |
| 🏆 Golden Trophy | 500,000 | Earnings pay 25% more. |

### Earning bonuses

The 💻 Laptop and all charms (up through the ✈️ Learjet) increase `/work` and the `/daily` per diem only; they do not boost `/fish`. The 🏆 Golden Trophy boosts `/work`, `/daily` and `/fish`. Bonuses are additive. You can own more than one copy of any item, but each item's bonus applies only once; extra copies are for gifting or selling. Bank interest is not boosted.

Fishing rod bonuses apply only to `/fish` sale values and add to the earning bonuses. Only your best rod counts. Carbon Fiber and Master Angler Rods are limited to one each.

Bait (🪱 Worm to 🥓 Golden Roe) and lures (🪀 Rubber Jig to 🛸 Mythic Fly) are permanent, one-time purchases that also boost only `/fish` sale values. Only your best bait and your best lure count, and they stack with rods and trophies. They don't unlock `/fish`; you still need a rod.

### Admin

These are hidden from anyone without Administrator permission.

| Command | What it does |
|---------|--------------|
| `/addmoney <member> <amount>` | Give someone coins |
| `/resetuser <member>` | Wipe someone's coins, items and cooldowns |

## Getting started

You'll need **Python 3.10 or newer**.

### 1. Create the bot

1. Go to the [Discord Developer Portal](https://discord.com/developers/applications) and click **New Application**.
2. Open the **Bot** tab and click **Reset Token**. Copy the token and keep it secret.
3. On the same **Bot** tab, under **Privileged Gateway Intents**, turn on **Message Content Intent** and save. The `<><` command needs it, and the bot won't start without it.
4. Copy your **Application ID** from the **General Information** tab.
5. Invite the bot to your server with this link, swapping in your Application ID:

   ```
   https://discord.com/oauth2/authorize?client_id=YOUR_APPLICATION_ID&scope=bot+applications.commands&permissions=92160
   ```

   This gives it the **Send Messages**, **Embed Links** and **Read Message History** (for replying to `<><`) permissions, which is all it needs. If your bot was invited with an older link, give its role **Read Message History** in your server settings.

### 2. Install

```bash
git clone https://github.com/TalenMud/discord-economy-bot.git
cd discord-economy-bot
python -m venv .venv
```

Activate the virtual environment:

```bash
# Windows
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate
```

Then install the requirements:

```bash
pip install -r requirements.txt
```

### 3. Configure

Copy `.env.example` to `.env` and fill it in:

```env
DISCORD_TOKEN=your-bot-token
GUILD_ID=
```

| Key | Required | What it's for |
|-----|----------|---------------|
| `DISCORD_TOKEN` | Yes | Your bot's token from step 1 |
| `GUILD_ID` | No | A server ID to register commands in **only that server**, where they show up instantly. Handy while developing. Leave it blank so the bot works in every server it joins. |

### 4. Run

```bash
python bot.py
```

Player data is saved to `economy.db` (SQLite), which is created automatically on first start. If an older `economy.json` is sitting next to it, its data is imported once on the first start and the file is left untouched as a backup. Restarts never re-import it. You can inspect the data any time with the `sqlite3` command-line tool.

## Customizing

All the numbers live in [`config.py`](config.py): the currency emoji, starting balance, rewards, cooldowns, bank interest, fish, trivia questions and shop items. Add an item to `SHOP_ITEMS` and it appears in `/shop` and `/buy` automatically. Set `earn_bonus` on an item to make it boost command earnings, `fish_bonus` to make it a fishing rod (add `unbreakable: True` so it never snaps), `bait_bonus` or `lure_bonus` for permanent fishing bait and lures (owning extra copies never raises a bonus), and `max_owned: N` to limit how many copies a player can hold (no key means no limit). `SELL_RATE` sets what fraction of the shop price `/sell` pays back (default 50%, rounded down). Set `unsellable: True` on an item to block selling it (the 🏆 Golden Trophy is). Add a question to `TRIVIA_QUESTIONS` and it's in the game.

## Project structure

```
discord-economy-bot/
├── bot.py              # Starts the bot, loads cogs, registers slash commands
├── config.py           # All the tunable numbers
├── database.py         # Saves balances, cooldowns and items to economy.db (SQLite)
├── utils.py            # Formatting and cooldown helpers
├── validate_trivia.py  # Checks trivia.json for errors and duplicates
├── requirements.txt    # Environmental requirements list
├── LICENSE             # MIT license
├── PRIVACY.md          # Privacy statement
├── TERMS.md            # TOS
├── README.md           # This file
├── cogs/
|   ├── economy.py      # balance, daily, work, fish, pay, bank, leaderboard
|   ├── games.py        # trivia, bubble wrap, mahjong (buttons)
|   ├── shop.py         # shop, buy, sell, gift, inventory
|   └── admin.py        # addmoney, resetuser
└── data /
    └── trivia.json     # trivia questions and answers
```

## How it works

- **Cogs** keep each group of commands in its own file. `bot.py` loads them on startup.
- **All the data lives in SQLite** (`users`, `cooldowns` and `inventory` tables). Each change is a transaction, so multi-step actions like `/pay` and buying an item are saved together or not at all.
- **Saves can't corrupt the file.** Each save writes to a temp file first and then swaps it in, so a crash mid-save leaves the old file intact.
- **Money can't go negative.** Every spend checks the balance first and returns `False` if you can't afford it.
- **Cooldowns are saved too**, so restarting the bot doesn't reset everyone's `/daily`.
- **Trivia uses `discord.ui.View`**, Discord's buttons. Only the person who asked can answer, and the buttons lock after one click or 20 seconds.
- **Balances are global.** A player's coins follow them across every server the bot is in.

## Ideas to extend it

- Separate economies per server (key the data by server ID as well as user ID)
- Moving to SQLite once you have lots of players
- More trivia categories, or questions from an online trivia API
- A `/quest` system with daily goals
- Selling items back to the shop
- Gifting items to other players

## License

[MIT](LICENSE)
