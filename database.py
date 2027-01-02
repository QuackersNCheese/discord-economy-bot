"""Stores everything in a SQLite database (built-in sqlite3, no extra dependency).

Tables:
  users(user_id, wallet, bank)
  cooldowns(user_id, name, last_used)
  inventory(user_id, item, count)   -- rows come back in the order items were obtained
  meta(key, value)                  -- remembers that economy.json was already imported
  bubblewrap(message_id, user_id, popped, paid)  -- /bubblewrap sheets (popped = 9-bit mask)
  mahjong(message_id, user_id, board, removed, selected, state, paid)  -- /mahjong games

Every public method runs in one transaction, so multi-step changes (transfer, buy_item)
are saved together or not at all. Methods are called through asyncio.to_thread, so the
connection is shared across threads and guarded by a lock.

On first start, an existing economy.json is imported once. The file is never modified.
"""

import json
import logging
import os
import sqlite3
import threading
import time
from contextlib import contextmanager

from config import BUBBLEWRAP_REWARD, BUBBLEWRAP_SIZE, MAHJONG_REWARD, SELL_RATE, SHOP_ITEMS, STARTING_BALANCE

log = logging.getLogger("economy")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    wallet  INTEGER NOT NULL CHECK (wallet >= 0),
    bank    INTEGER NOT NULL DEFAULT 0 CHECK (bank >= 0)
);
CREATE TABLE IF NOT EXISTS cooldowns (
    user_id   INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    name      TEXT    NOT NULL,
    last_used REAL    NOT NULL,
    PRIMARY KEY (user_id, name)
);
CREATE TABLE IF NOT EXISTS inventory (
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    item    TEXT    NOT NULL,
    count   INTEGER NOT NULL CHECK (count > 0),
    PRIMARY KEY (user_id, item)
);
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bubblewrap (
    message_id INTEGER PRIMARY KEY,   -- the message the grid was sent in
    user_id    INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    popped     INTEGER NOT NULL DEFAULT 0,  -- 9-bit mask, bit i = square i popped
    paid       INTEGER NOT NULL DEFAULT 0 CHECK (paid IN (0, 1))
);
CREATE TABLE IF NOT EXISTS mahjong (
    message_id INTEGER PRIMARY KEY,   -- the message the board was sent in
    user_id    INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    board      TEXT    NOT NULL,      -- MAHJONG_SIZE digits, the pair type (0-9) of each cell
    removed    INTEGER NOT NULL DEFAULT 0,   -- bit mask, bit i = cell i cleared
    selected   INTEGER NOT NULL DEFAULT -1,  -- selected cell, or -1
    state      INTEGER NOT NULL DEFAULT 0,   -- 0 playing, 1 won, 2 quit, 3 stuck
    paid       INTEGER NOT NULL DEFAULT 0 CHECK (paid IN (0, 1))
);
CREATE TABLE IF NOT EXISTS stats (
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    name    TEXT    NOT NULL,   -- "fish", "work", "daily", "interest", "trivia" (count = answered) or "trivia_correct",
                                -- "mahjong" (count = games started) or "mahjong_won",
                                -- "bubblewrap" (count = sheets paid)
    count   INTEGER NOT NULL DEFAULT 0,
    total   INTEGER NOT NULL DEFAULT 0,
    biggest INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, name)
);
CREATE TABLE IF NOT EXISTS fish_rarity (
    user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    rarity  TEXT    NOT NULL,
    count   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, rarity)
);
"""

MIGRATION_KEY = "json_migrated"


class Database:
    def __init__(self, path: str, legacy_json: str | None = None):
        self.path = path
        self.legacy_json = legacy_json
        self._lock = threading.RLock()
        self._depth = 0
        # isolation_level=None: we issue BEGIN/COMMIT ourselves (see _tx).
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.execute("PRAGMA synchronous = FULL")

    # ---------- setup ----------

    def load(self) -> None:
        """Create the tables, then import economy.json once if there is one."""
        with self._lock:
            self._conn.executescript(SCHEMA)
            if self.legacy_json:
                self._migrate_json(self.legacy_json)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def _tx(self):
        """Run a block in one transaction: commit on success, roll back on any error.

        Nested use joins the outer transaction.
        """
        with self._lock:
            if self._depth:
                self._depth += 1
                try:
                    yield self._conn
                finally:
                    self._depth -= 1
                return
            self._conn.execute("BEGIN IMMEDIATE")
            self._depth = 1
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            else:
                self._conn.execute("COMMIT")
            finally:
                self._depth = 0

    # ---------- one-time JSON migration ----------

    def _migrate_json(self, json_path: str) -> None:
        if not os.path.exists(json_path):
            return  # new install: start with an empty database
        done = self._conn.execute(
            "SELECT 1 FROM meta WHERE key = ?", (MIGRATION_KEY,)
        ).fetchone()
        if done:
            return

        # Read and validate everything before touching the database.
        with open(json_path, encoding="utf-8") as f:
            users = json.load(f).get("users", {})
        rows = []
        for user_id_str, record in users.items():
            rows.append((
                int(user_id_str),
                int(record.get("wallet", STARTING_BALANCE)),
                int(record.get("bank", 0)),
                {name: float(ts) for name, ts in record.get("cooldowns", {}).items()},
                {item: int(n) for item, n in record.get("inventory", {}).items() if int(n) > 0},
            ))

        # One transaction: either every user is imported (and marked done) or nothing is.
        with self._tx() as conn:
            for user_id, wallet, bank, cooldowns, inventory in rows:
                conn.execute(
                    "INSERT INTO users (user_id, wallet, bank) VALUES (?, ?, ?)",
                    (user_id, wallet, bank),
                )
                conn.executemany(
                    "INSERT INTO cooldowns (user_id, name, last_used) VALUES (?, ?, ?)",
                    [(user_id, name, ts) for name, ts in cooldowns.items()],
                )
                conn.executemany(
                    "INSERT INTO inventory (user_id, item, count) VALUES (?, ?, ?)",
                    [(user_id, item, n) for item, n in inventory.items()],
                )
            conn.execute(
                "INSERT INTO meta (key, value) VALUES (?, ?)",
                (MIGRATION_KEY, str(time.time())),
            )
        log.info("Imported %d users from %s into %s", len(rows), json_path, self.path)

    # ---------- helpers ----------

    def _ensure_user(self, user_id: int) -> None:
        """Create the user with STARTING_BALANCE if they don't exist yet."""
        self._conn.execute(
            "INSERT OR IGNORE INTO users (user_id, wallet, bank) VALUES (?, ?, 0)",
            (user_id, STARTING_BALANCE),
        )

    def _wallet_bank(self, user_id: int) -> tuple[int, int]:
        self._ensure_user(user_id)
        row = self._conn.execute(
            "SELECT wallet, bank FROM users WHERE user_id = ?", (user_id,)
        ).fetchone()
        return row[0], row[1]

    # ---------- money ----------

    def get_balance(self, user_id: int) -> tuple[int, int]:
        """Return (wallet, bank)."""
        with self._tx():
            return self._wallet_bank(user_id)

    def add_wallet(self, user_id: int, amount: int) -> None:
        with self._tx() as conn:
            self._ensure_user(user_id)
            conn.execute(  # MAX(0, ...): no negative balances
                "UPDATE users SET wallet = MAX(0, wallet + ?) WHERE user_id = ?",
                (amount, user_id),
            )

    def add_bank(self, user_id: int, amount: int) -> None:
        with self._tx() as conn:
            self._ensure_user(user_id)
            conn.execute(
                "UPDATE users SET bank = MAX(0, bank + ?) WHERE user_id = ?",
                (amount, user_id),
            )

    def remove_wallet(self, user_id: int, amount: int) -> bool:
        """Take money from a wallet. Return False (change nothing) if they can't afford it."""
        with self._tx() as conn:
            wallet, _ = self._wallet_bank(user_id)
            if wallet < amount:
                return False
            conn.execute(
                "UPDATE users SET wallet = wallet - ? WHERE user_id = ?", (amount, user_id)
            )
            return True

    def transfer(self, sender_id: int, receiver_id: int, amount: int) -> bool:
        """Move money between wallets. Return False if the sender can't afford it."""
        if amount <= 0 or sender_id == receiver_id:
            return False
        with self._tx():  # debit and credit commit together or not at all
            if not self.remove_wallet(sender_id, amount):
                return False
            self.add_wallet(receiver_id, amount)
            return True

    def deposit(self, user_id: int, amount: int) -> bool:
        with self._tx() as conn:
            wallet, _ = self._wallet_bank(user_id)
            if wallet < amount:
                return False
            conn.execute(
                "UPDATE users SET wallet = wallet - ?, bank = bank + ? WHERE user_id = ?",
                (amount, amount, user_id),
            )
            return True

    def withdraw(self, user_id: int, amount: int) -> bool:
        with self._tx() as conn:
            _, bank = self._wallet_bank(user_id)
            if bank < amount:
                return False
            conn.execute(
                "UPDATE users SET bank = bank - ?, wallet = wallet + ? WHERE user_id = ?",
                (amount, amount, user_id),
            )
            return True

    def leaderboard(self, limit: int = 10, offset: int = 0) -> list[tuple[int, int, int]]:
        """Return [(user_id, net_worth, trophies), ...] ranked by net worth + a huge bonus per trophy."""
        # Rank by net_worth + (trophies * 100,000,000), keeping actual net_worth intact for display.
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT u.user_id,
                       u.wallet + u.bank AS net_worth,
                       COALESCE(i.count, 0) AS trophies
                FROM users u
                LEFT JOIN inventory i ON i.user_id = u.user_id AND i.item = 'trophy'
                ORDER BY net_worth + trophies * 100000000 DESC, u.user_id
                LIMIT ? OFFSET ?
                """,
                (limit, offset),
            ).fetchall()
        return [(r[0], r[1], r[2]) for r in rows]

    def leaderboard_count(self) -> int:
        """Number of players on the leaderboard."""
        with self._lock:
            return self._conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]

    # ---------- cooldowns ----------

    def cooldown_remaining(self, user_id: int, name: str, seconds: int) -> float:
        """Seconds left before `name` can be used again (0 if ready)."""
        with self._tx() as conn:
            self._ensure_user(user_id)
            row = conn.execute(
                "SELECT last_used FROM cooldowns WHERE user_id = ? AND name = ?",
                (user_id, name),
            ).fetchone()
        last_used = row[0] if row else 0
        return max(0, (last_used + seconds) - time.time())

    def set_cooldown(self, user_id: int, name: str) -> None:
        with self._tx() as conn:
            self._ensure_user(user_id)
            conn.execute(
                "INSERT INTO cooldowns (user_id, name, last_used) VALUES (?, ?, ?) "
                "ON CONFLICT (user_id, name) DO UPDATE SET last_used = excluded.last_used",
                (user_id, name, time.time()),
            )

    def clear_cooldown(self, user_id: int, name: str) -> None:
        with self._tx() as conn:
            conn.execute(
                "DELETE FROM cooldowns WHERE user_id = ? AND name = ?",
                (user_id, name),
            )

    def try_start_cooldown(self, user_id: int, name: str, seconds: int) -> float:
        """Start the cooldown if `name` is ready. Return 0 if started, else seconds left.

        Checks and sets in one transaction, so two uses at once can't both pass.
        """
        with self._tx():
            remaining = self.cooldown_remaining(user_id, name, seconds)
            if remaining <= 0:
                self.set_cooldown(user_id, name)
            return remaining

    # ---------- inventory ----------

    def add_item(self, user_id: int, item_id: str, quantity: int = 1) -> None:
        with self._tx() as conn:
            self._ensure_user(user_id)
            conn.execute(
                "INSERT INTO inventory (user_id, item, count) VALUES (?, ?, ?) "
                "ON CONFLICT (user_id, item) DO UPDATE SET count = count + excluded.count",
                (user_id, item_id, quantity),
            )

    def buy_item(self, user_id: int, item_id: str, quantity: int = 1) -> str | None:
        """Buy an item from the shop.

        Return None on success, "limit" if it would go over the item's max_owned,
        or "funds" if invalid or unaffordable.
        """
        if quantity < 1:
            return "funds"
        item = SHOP_ITEMS.get(item_id)
        if item is None:
            return "funds"
        with self._tx():  # paying and receiving the item commit together or not at all
            max_owned = item.get("max_owned")
            if max_owned is not None and self.get_item_count(user_id, item_id) + quantity > max_owned:
                return "limit"
            if not self.remove_wallet(user_id, item["price"] * quantity):
                return "funds"
            self.add_item(user_id, item_id, quantity)
            return None

    def sell_price(self, item_id: str) -> int:
        """Coins paid for one unit of an item (0 if it isn't a shop item)."""
        item = SHOP_ITEMS.get(item_id)
        if item is None or item.get("unsellable"):
            return 0
        return int(item["price"] * SELL_RATE)

    def sell_item(self, user_id: int, item_id: str, quantity: int = 1) -> int | None:
        """Sell items back to the shop. Return the coins earned, or None if invalid
        (bad quantity, unknown item, or not enough owned)."""
        item = SHOP_ITEMS.get(item_id)
        if quantity < 1 or item is None or item.get("unsellable"):
            return None
        total = self.sell_price(item_id) * quantity
        with self._tx():  # removing the items and paying out commit together or not at all
            if not self.remove_item(user_id, item_id, quantity):
                return None
            self.add_wallet(user_id, total)
            return total

    def remove_item(self, user_id: int, item_id: str, quantity: int = 1) -> bool:
        """Take items out of an inventory. Return False if they don't have enough."""
        with self._tx() as conn:
            self._ensure_user(user_id)
            row = conn.execute(
                "SELECT count FROM inventory WHERE user_id = ? AND item = ?",
                (user_id, item_id),
            ).fetchone()
            count = row[0] if row else 0
            if count < quantity:
                return False
            if count == quantity:
                conn.execute(
                    "DELETE FROM inventory WHERE user_id = ? AND item = ?", (user_id, item_id)
                )
            else:
                conn.execute(
                    "UPDATE inventory SET count = ? WHERE user_id = ? AND item = ?",
                    (count - quantity, user_id, item_id),
                )
            return True

    def transfer_item(
        self, sender_id: int, receiver_id: int, item_id: str, quantity: int = 1
    ) -> bool:
        """Give items from one player to another.

        Return False (and change nothing) if the quantity is below 1, the players are the
        same, the sender doesn't own enough, or the item is unique and the receiver
        already has one (or more than one is being sent).
        """
        if quantity < 1 or sender_id == receiver_id:
            return False
        unique = SHOP_ITEMS.get(item_id, {}).get("unique")
        if unique and quantity > 1:
            return False
        with self._tx():  # taking and giving commit together or not at all
            # Checked inside the transaction so two simultaneous gifts can't both pass
            if unique and self.get_item_count(receiver_id, item_id) > 0:
                return False
            if not self.remove_item(sender_id, item_id, quantity):
                return False
            self.add_item(receiver_id, item_id, quantity)
            return True

    def get_item_count(self, user_id: int, item_id: str) -> int:
        with self._tx() as conn:
            self._ensure_user(user_id)
            row = conn.execute(
                "SELECT count FROM inventory WHERE user_id = ? AND item = ?",
                (user_id, item_id),
            ).fetchone()
            return row[0] if row else 0

    def get_inventory(self, user_id: int) -> list[tuple[str, int]]:
        """Return [(item_id, count), ...] in the order items were obtained."""
        with self._tx() as conn:
            self._ensure_user(user_id)
            rows = conn.execute(
                "SELECT item, count FROM inventory WHERE user_id = ? ORDER BY rowid",
                (user_id,),
            ).fetchall()
            return [(r[0], r[1]) for r in rows]

    def get_earn_bonus_items(self, user_id: int) -> list[dict]:
        """Return owned items that boost earnings, (each item once, however many copies are owned)."""
        result = []
        for item_id, count in self.get_inventory(user_id):
            item = SHOP_ITEMS.get(item_id)
            if count > 0 and item and item.get("earn_bonus"):
                result.append(item)
        return result

    # ---------- bubble wrap ----------

    def create_bubblewrap(self, message_id: int, user_id: int) -> None:
        """Record a new, unpopped sheet that was sent in `message_id`."""
        with self._tx() as conn:
            self._ensure_user(user_id)
            conn.execute(
                "INSERT OR IGNORE INTO bubblewrap (message_id, user_id) VALUES (?, ?)",
                (message_id, user_id),
            )

    def get_bubblewrap(self, message_id: int) -> tuple[int, int] | None:
        """Return (owner_id, popped_mask) for a sheet, or None if unknown."""
        with self._lock:
            row = self._conn.execute(
                "SELECT user_id, popped FROM bubblewrap WHERE message_id = ?", (message_id,)
            ).fetchone()
        return (row[0], row[1]) if row else None

    def pop_bubble(self, message_id: int, user_id: int, index: int) -> tuple[int, bool] | None:
        """Pop square `index` and pay out if that finishes the sheet.

        Return None if the sheet is unknown or belongs to someone else, otherwise
        (popped_mask, just_completed). Popping an already-popped square changes nothing.
        The bit check and the paid = 0 guard make each square pop once and the reward
        pay once, even with simultaneous clicks or a restart.
        """
        if not 0 <= index < BUBBLEWRAP_SIZE:
            return None
        full = (1 << BUBBLEWRAP_SIZE) - 1
        with self._tx() as conn:
            row = conn.execute(
                "SELECT user_id FROM bubblewrap WHERE message_id = ?", (message_id,)
            ).fetchone()
            if row is None or row[0] != user_id:
                return None
            conn.execute(
                "UPDATE bubblewrap SET popped = popped | (1 << ?) "
                "WHERE message_id = ? AND (popped & (1 << ?)) = 0",
                (index, message_id, index),
            )
            popped, paid = conn.execute(
                "SELECT popped, paid FROM bubblewrap WHERE message_id = ?", (message_id,)
            ).fetchone()
            completed = False
            if popped == full and not paid:
                cur = conn.execute(
                    "UPDATE bubblewrap SET paid = 1 WHERE message_id = ? AND paid = 0",
                    (message_id,),
                )
                if cur.rowcount:
                    self.add_wallet(user_id, BUBBLEWRAP_REWARD)
                    self.record_stat(user_id, "bubblewrap", BUBBLEWRAP_REWARD)
                    completed = True
            return popped, completed

    # ---------- mahjong ----------

    def create_mahjong(self, message_id: int, user_id: int, board: str) -> None:
        """Record a new game that was sent in `message_id`."""
        with self._tx() as conn:
            self._ensure_user(user_id)
            cur = conn.execute(
                "INSERT OR IGNORE INTO mahjong (message_id, user_id, board) VALUES (?, ?, ?)",
                (message_id, user_id, board),
            )
            if cur.rowcount:
                self.record_stat(user_id, "mahjong", 0)

    def get_mahjong(self, message_id: int) -> tuple[int, str, int, int, int] | None:
        """Return (owner_id, board, removed, selected, state) for a game, or None."""
        with self._lock:
            row = self._conn.execute(
                "SELECT user_id, board, removed, selected, state FROM mahjong "
                "WHERE message_id = ?",
                (message_id,),
            ).fetchone()
        return tuple(row) if row else None

    def update_mahjong(self, message_id: int, user_id: int, fn):
        """Apply `fn(board, removed, selected, state)` to a game and save the result.

        `fn` returns the new (board, removed, selected, state), or None to change nothing.
        Return None if the game is unknown or belongs to someone else, otherwise
        ((board, removed, selected, state), just_paid). The reward is paid when the new
        state is 1 (won); the paid = 0 guard makes it pay once, even with simultaneous
        clicks or a restart of the bot.
        """
        with self._tx() as conn:
            row = conn.execute(
                "SELECT user_id, board, removed, selected, state, paid FROM mahjong "
                "WHERE message_id = ?",
                (message_id,),
            ).fetchone()
            if row is None or row[0] != user_id:
                return None
            old = tuple(row[1:5])
            new = fn(*old)
            if new is None:
                return old, False
            new = tuple(new)
            conn.execute(
                "UPDATE mahjong SET board = ?, removed = ?, selected = ?, state = ? "
                "WHERE message_id = ?",
                (*new, message_id),
            )
            just_paid = False
            if new[3] == 1 and not row[5]:
                cur = conn.execute(
                    "UPDATE mahjong SET paid = 1 WHERE message_id = ? AND paid = 0",
                    (message_id,),
                )
                if cur.rowcount:
                    self.add_wallet(user_id, MAHJONG_REWARD)
                    self.record_stat(user_id, "mahjong_won", MAHJONG_REWARD)
                    just_paid = True
            return new, just_paid

    # ---------- lifetime stats ----------

    def record_stat(self, user_id: int, name: str, amount: int) -> None:
        """Count one use of `name` that paid `amount`."""
        with self._tx() as conn:
            self._ensure_user(user_id)
            conn.execute(
                "INSERT INTO stats (user_id, name, count, total, biggest) "
                "VALUES (?, ?, 1, ?, ?) "
                "ON CONFLICT(user_id, name) DO UPDATE SET "
                "count = count + 1, total = total + excluded.total, "
                "biggest = MAX(biggest, excluded.biggest)",
                (user_id, name, amount, amount),
            )

    def record_fish(self, user_id: int, rarity: str, amount: int) -> None:
        """Count one catch of the given rarity that paid `amount`."""
        with self._tx() as conn:
            self.record_stat(user_id, "fish", amount)
            conn.execute(
                "INSERT INTO fish_rarity (user_id, rarity, count) VALUES (?, ?, 1) "
                "ON CONFLICT(user_id, rarity) DO UPDATE SET count = count + 1",
                (user_id, rarity),
            )

    def get_stats(self, user_id: int) -> dict:
        """Return {"stats": {name: (count, total, biggest)}, "rarity": {rarity: count}}."""
        with self._lock:
            stats = {
                name: (count, total, biggest)
                for name, count, total, biggest in self._conn.execute(
                    "SELECT name, count, total, biggest FROM stats WHERE user_id = ?",
                    (user_id,),
                )
            }
            rarity = dict(
                self._conn.execute(
                    "SELECT rarity, count FROM fish_rarity WHERE user_id = ?",
                    (user_id,),
                )
            )
        return {"stats": stats, "rarity": rarity}

    def reset_user(self, user_id: int) -> None:
        """Wipe someone's dollars, items and cooldowns, back to a fresh account."""
        with self._tx() as conn:
            conn.execute("DELETE FROM users WHERE user_id = ?", (user_id,))  # cascades
            self._ensure_user(user_id)
