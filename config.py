"""All the tunable numbers for the economy live here."""
import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

CURRENCY = "🪙"
STARTING_BALANCE = 100

# Earning
DAILY_AMOUNT = 100
DAILY_COOLDOWN = 24 * 60 * 60  # seconds

WORK_MIN = 50
WORK_MAX = 200
WORK_COOLDOWN = 60 * 60
JOBS = [
    "flipped burgers",
    "walked some dogs",
    "fixed a printer (somehow)",
    "streamed for 6 hours",
    "debugged someone's Python",
    "delivered pizzas",
    "mowed a lawn",
    "moderated a Discord server",
]

# Fishing (needs a fishing rod from the shop)
FISH_COOLDOWN = 5 * 60
ROD_BREAK_CHANCE = 0.05
# (name, value, weight) - higher weight = more common
FISH = [
    ("🥾 Old Boot", 0, 15),
    ("🐟 Cod", 40, 40),
    ("🐠 Tropical Fish", 90, 25),
    ("🐡 Pufferfish", 150, 12),
    ("🦈 Shark", 600, 5),
    ("🐢 Turtle", 250, 8),
    ("🦆 Duck", 120, 10),
    ("🐲 Iguana", 100, 10),
    ("🐸 Frog", 60, 18),
    ("🦐 Freshwater Shrimp", 80, 15),
    ("🦞 Crayfish", 120, 12),
    ("🐍 Water Snake", 200, 8),
    ("🦫 Beaver", 350, 5),
    ("🦦 Otter", 450, 4),
    ("🦢 Swan", 550, 3),
    ("🐊 Alligator", 1_200, 1),
    ("🪱 Leech", 0, 8),
    ("🎏 Koi", 400, 4),
    ("🐿️ Squirrel", 90, 10),
    ("🦎 Lizard", 70, 14),
    ("🦀 Crab", 50, 20),
    ("🪼 Jellyfish", 30, 22),
    ("🐙 Octopus", 300, 6),
    ("🦩 Flamingo", 500, 3),
    ("🦭 Seal", 800, 2),
    ("💎 Sunken Treasure", 2000, 1),
]

# Fish rarity tiers by base value (before bonuses): (label, upper bound, exclusive)
FISH_RARITIES = [
    ("Trash", 1),
    ("Common", 100),
    ("Uncommon", 300),
    ("Rare", 1000),
    ("Legendary", float("inf")),
]


def fish_rarity(base_value: int) -> str:
    """Return the rarity tier name for a fish's base value."""
    if base_value <= 0:
        return FISH_RARITIES[0][0]
    for label, limit in FISH_RARITIES[1:]:
        if base_value < limit:
            return label
    return FISH_RARITIES[-1][0]


# Bank: interest is paid into your bank each time you claim /daily
BANK_INTEREST_RATE = 0.02  # 2%
BANK_INTEREST_CAP = 1_000

# Trivia: answer with buttons, no betting
TRIVIA_REWARD = 200

# Bubble wrap: a 3x3 sheet of buttons, popping all 9 pays once
BUBBLEWRAP_REWARD = 10
BUBBLEWRAP_SIZE = 9

# Mahjong solitaire: a 5x4 board of 10 matching pairs, clearing it pays once
MAHJONG_REWARD = 250
MAHJONG_COOLDOWN = 2 * 60
MAHJONG_MATCH_DELAY = 0.3  # seconds the matched pair stays green
MAHJONG_COLUMNS = 5  # 5 columns x 4 rows; the controls take the 5th row of buttons
MAHJONG_SIZE = 20
MAHJONG_MAX_TURNS = 2  # Shisen-Sho: a path may turn at most this many times
MAHJONG_TILES = ["🀄", "🌸", "🎋", "🐉", "🪷", "🏮", "🌙", "🪭", "🍀", "🎴"]  # one per pair
TRIVIA_COOLDOWN = 2 * 60
TRIVIA_TIMEOUT = 20  # seconds to answer
TRIVIA_WARN_YELLOW = 8  # seconds left when the embed bar turns yellow
TRIVIA_WARN_RED = 3  # seconds left when the embed bar turns red


def _load_trivia_questions() -> list[tuple[str, str, list[str]]]:
    trivia_path = BASE_DIR / "data" / "trivia.json"
    raw = json.loads(trivia_path.read_text(encoding="utf-8"))
    return [(item["question"], item["correct"], item["wrong"]) for item in raw]


TRIVIA_QUESTIONS = _load_trivia_questions()

# Rock paper scissors against the bot, no betting
RPS_REWARD = 30
RPS_COOLDOWN = 30

# Shop
SELL_RATE = 0.5  # /sell pays this fraction of the shop price, rounded down
# Optional per item: "max_owned": N caps how many copies a player can hold (no key = no limit).
# Owning several copies never raises a bonus: each item's bonus applies once.
SHOP_ITEMS = {
    "fishing_rod": {
        "name": "Fishing Rod",
        "emoji": "🎣",
        "price": 750,
        "description": "Lets you use /fish, for yourself or another member. Might break.",
        "fish_bonus": 0,
    },
    "carbon_fiber_rod": {
        "name": "Carbon Fiber Rod",
        "emoji": "🪝",
        "price": 25_000,
        "description": "Fish sell for 25% more. Never breaks.",
        "fish_bonus": 0.25,
        "unbreakable": True,
    },
    "master_angler_rod": {
        "name": "Master Angler Rod",
        "emoji": "🔱",
        "price": 50_000,
        "description": "Fish sell for 50% more. Never breaks.",
        "fish_bonus": 0.50,
        "unbreakable": True,
    },
    "worm": {
        "name": "Worm",
        "emoji": "🪱",
        "price": 1_000,
        "description": "Fish sell for 10% more. Permanent; only your best bait counts.",
        "bait_bonus": 0.1,
    },
    "minnow": {
        "name": "Minnow",
        "emoji": "🐟",
        "price": 2_500,
        "description": "Fish sell for 25% more. Permanent; only your best bait counts.",
        "bait_bonus": 0.25,
    },
    "shrimp": {
        "name": "Shrimp",
        "emoji": "🦐",
        "price": 5_000,
        "description": "Fish sell for 50% more. Permanent; only your best bait counts.",
        "bait_bonus": 0.5,
    },
    "glow_squid": {
        "name": "Glow Squid",
        "emoji": "🦑",
        "price": 12_500,
        "description": "Fish sell for 100% more. Permanent; only your best bait counts.",
        "bait_bonus": 1.0,
    },
    "golden_roe": {
        "name": "Golden Roe",
        "emoji": "🥓",
        "price": 25_000,
        "description": "Fish sell for 250% more. Permanent; only your best bait counts.",
        "bait_bonus": 2.5,
    },
    "rubber_jig": {
        "name": "Rubber Jig",
        "emoji": "🪀",
        "price": 1_000,
        "description": "Fish sell for 10% more. Permanent; only your best lure counts.",
        "lure_bonus": 0.1,
    },
    "spinner": {
        "name": "Spinner",
        "emoji": "🌀",
        "price": 2_500,
        "description": "Fish sell for 25% more. Permanent; only your best lure counts.",
        "lure_bonus": 0.25,
    },
    "crankbait": {
        "name": "Crankbait",
        "emoji": "🎯",
        "price": 5_000,
        "description": "Fish sell for 50% more. Permanent; only your best lure counts.",
        "lure_bonus": 0.5,
    },
    "golden_spoon": {
        "name": "Golden Spoon",
        "emoji": "🥄",
        "price": 12_500,
        "description": "Fish sell for 100% more. Permanent; only your best lure counts.",
        "lure_bonus": 1.0,
    },
    "mythic_fly": {
        "name": "Mythic Fly",
        "emoji": "🛸",
        "price": 25_000,
        "description": "Fish sell for 250% more. Permanent; only your best lure counts.",
        "lure_bonus": 2.5,
    },
    "laptop": {
        "name": "Laptop",
        "emoji": "💻",
        "price": 1_500,
        "description": "Earnings pay 100% more. Stacks with other bonuses.",
        "earn_bonus": 1.0,
        "unique": True,
    },
    "ruby_charm": {
        "name": "Professional Wardrobe",
        "emoji": "👔",
        "price": 2_500,
        "description": "Earnings pay 30% more. Stacks with other bonuses.",
        "earn_bonus": 0.3,
        "unique": True,
    },
    "sapphire_charm": {
        "name": "Driver",
        "emoji": "🚕",
        "price": 5_000,
        "description": "Earnings pay 40% more. Stacks with other bonuses.",
        "earn_bonus": 0.4,
        "unique": True,
    },
    "emerald_charm": {
        "name": "Servants",
        "emoji": "🤵‍♂️",
        "price": 10_000,
        "description": "Earnings pay 50% more. Stacks with other bonuses.",
        "earn_bonus": 0.5,
        "unique": True,
    },
    "amethyst_charm": {
        "name": "College Degree",
        "emoji": "🎓",
        "price": 25_000,
        "description": "Earnings pay 60% more. Stacks with other bonuses.",
        "earn_bonus": 0.6,
        "unique": True,
    },
    "diamond_charm": {
        "name": "Advanced Degree",
        "emoji": "🩺",
        "price": 50_000,
        "description": "Earnings pay 75% more. Stacks with other bonuses.",
        "earn_bonus": 0.75,
        "unique": True,
    },
    "condo": {
        "name": "Condominium",
        "emoji": "🏢",
        "price": 100_000,
        "description": "Earnings pay 75% more. Stacks with other bonuses.",
        "earn_bonus": 0.75,
        "unique": True,
    },
    "learjet": {
        "name": "Learjet",
        "emoji": "✈️",
        "price": 200_000,
        "description": "Earnings pay 75% more. Stacks with other bonuses.",
        "earn_bonus": 0.75,
        "unique": True,
    },
    "trophy": {
        "name": "Golden Trophy",
        "emoji": "🏆",
        "price": 500_000,
        "description": "Earnings pay 25% more.",
        "earn_bonus": 0.25,
        "boosts_fish": True,  # also boosts /fish
        "unsellable": True,  # /sell refuses it
    },
}
