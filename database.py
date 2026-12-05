"""Stores everything in one Python dict, saved to a JSON file.

The file looks like this:
{
  "users": {
    "123456789": {
      "wallet": 100,
      "bank": 0,
      "cooldowns": {"daily": 1730000000.0},
      "inventory": {"laptop": 1}
    }
  }
}

JSON keys are always strings, so user IDs are stored as str(user_id).
"""

import json
import os
import threading
import time

from config import SHOP_ITEMS, STARTING_BALANCE


class Database:
    def __init__(self, path: str):
        self.path = path
        self.data = {"users": {}}
        self._lock = threading.RLock()

    def load(self) -> None:
        with self._lock:
            if os.path.exists(self.path):
                with open(self.path, encoding="utf-8") as f:
                    self.data = json.load(f)

    def save(self) -> None:
        # Write to a temp file, then swap it in, so a crash mid-save can't corrupt the real file.
        with self._lock:
            temp_path = self.path + ".tmp"
            with open(temp_path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2)
            os.replace(temp_path, self.path)

    def _user(self, user_id: int) -> dict:
        """Get a user's record, creating it with STARTING_BALANCE if needed.

        Keys: wallet, bank, cooldowns (dict), inventory (dict).
        """
        user_id_str = str(user_id)
        if user_id_str not in self.data["users"]:
            self.data["users"][user_id_str] = {
                "wallet": STARTING_BALANCE,
                "bank": 0,
                "cooldowns": {},
                "inventory": {},
            }
        return self.data["users"][user_id_str]

    # ---------- money ----------

    def get_balance(self, user_id: int) -> tuple[int, int]:
        """Return (wallet, bank)."""
        with self._lock:
            user = self._user(user_id)
            return user["wallet"], user["bank"]

    def add_wallet(self, user_id: int, amount: int) -> None:
        with self._lock:
            user = self._user(user_id)
            user["wallet"] = max(0, user["wallet"] + amount)  # no negative balances
            self.save()

    def add_bank(self, user_id: int, amount: int) -> None:
        with self._lock:
            user = self._user(user_id)
            user["bank"] = max(0, user["bank"] + amount)  # no negative balances
            self.save()

    def remove_wallet(self, user_id: int, amount: int) -> bool:
        """Take money from a wallet. Return False (change nothing) if they can't afford it."""
        with self._lock:
            user = self._user(user_id)
            if user["wallet"] < amount:
                return False
            user["wallet"] -= amount
            self.save()
            return True

    def transfer(self, sender_id: int, receiver_id: int, amount: int) -> bool:
        """Move money between wallets. Return False if the sender can't afford it."""
        if amount <= 0 or sender_id == receiver_id:
            return False
        with self._lock:
            if not self.remove_wallet(sender_id, amount):
                return False
            self.add_wallet(receiver_id, amount)
            return True

    def deposit(self, user_id: int, amount: int) -> bool:
        with self._lock:
            user = self._user(user_id)
            if user["wallet"] < amount:
                return False
            user["wallet"] -= amount
            user["bank"] += amount
            self.save()
            return True

    def withdraw(self, user_id: int, amount: int) -> bool:
        with self._lock:
            user = self._user(user_id)
            if user["bank"] < amount:
                return False
            user["bank"] -= amount
            user["wallet"] += amount
            self.save()
            return True

    def leaderboard(self, limit: int = 10) -> list[tuple[int, int, int]]:
        """Return [(user_id, net_worth, trophies), ...] ranked by net worth + 100k per trophy."""
        with self._lock:
            users = self.data["users"]
            board = [
                (
                    int(user_id_str),
                    record["wallet"] + record["bank"],
                    record.get("inventory", {}).get("trophy", 0),
                )
                for user_id_str, record in users.items()
            ]
        # Rank by net_worth + (trophies * 100,000), keeping actual net_worth intact for display
        board.sort(key=lambda x: x[1] + (x[2] * 100_000_000), reverse=True)
        return board[:limit]

    # ---------- cooldowns ----------

    def cooldown_remaining(self, user_id: int, name: str, seconds: int) -> float:
        """Seconds left before `name` can be used again (0 if ready)."""
        with self._lock:
            user = self._user(user_id)
            last_used = user["cooldowns"].get(name, 0)
        remaining = (last_used + seconds) - time.time()
        return max(0, remaining)

    def set_cooldown(self, user_id: int, name: str) -> None:
        with self._lock:
            user = self._user(user_id)
            user["cooldowns"][name] = time.time()
            self.save()

    def try_start_cooldown(self, user_id: int, name: str, seconds: int) -> float:
        """Start the cooldown if `name` is ready. Return 0 if started, else seconds left.

        Checks and sets under one lock hold, so two uses at once can't both pass.
        """
        with self._lock:
            remaining = self.cooldown_remaining(user_id, name, seconds)
            if remaining <= 0:
                self.set_cooldown(user_id, name)
            return remaining

    # ---------- inventory ----------

    def add_item(self, user_id: int, item_id: str, quantity: int = 1) -> None:
        with self._lock:
            user = self._user(user_id)
            user["inventory"][item_id] = user["inventory"].get(item_id, 0) + quantity
            self.save()

    def buy_item(self, user_id: int, item_id: str, quantity: int = 1) -> bool:
        """Buy an item from the shop. Return False if invalid or unaffordable."""
        if quantity < 1:
            return False
        item = SHOP_ITEMS.get(item_id)
        if item is None:
            return False
        with self._lock:
            if not self.remove_wallet(user_id, item["price"] * quantity):
                return False
            self.add_item(user_id, item_id, quantity)
            return True

    def remove_item(self, user_id: int, item_id: str, quantity: int = 1) -> bool:
        """Take items out of an inventory. Return False if they don't have enough."""
        with self._lock:
            user = self._user(user_id)
            count = user["inventory"].get(item_id, 0)
            if count < quantity:
                return False
            if count == quantity:
                del user["inventory"][item_id]
            else:
                user["inventory"][item_id] = count - quantity
            self.save()
            return True

    def get_item_count(self, user_id: int, item_id: str) -> int:
        with self._lock:
            return self._user(user_id)["inventory"].get(item_id, 0)

    def get_inventory(self, user_id: int) -> list[tuple[str, int]]:
        """Return [(item_id, count), ...] in the order items were obtained."""
        with self._lock:
            return list(self._user(user_id)["inventory"].items())

    def get_earn_bonus_items(self, user_id: int) -> list[dict]:
        """Return owned items that boost earnings, with effective stack count."""
        with self._lock:
            user = self._user(user_id)
            result = []
            for item_id, count in user["inventory"].items():
                item = SHOP_ITEMS.get(item_id)
                if count > 0 and item and item.get("earn_bonus"):
                    effective_count = 1 if item.get("unique") else count
                    result.append({**item, "count": effective_count})
            return result

    def reset_user(self, user_id: int) -> None:
        """Wipe someone's dollars, items and cooldowns, back to a fresh account."""
        with self._lock:
            self.data["users"].pop(str(user_id), None)
            self._user(user_id)
            self.save()