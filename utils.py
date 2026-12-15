"""Small formatting / parsing helpers shared by the cogs."""

import asyncio
import math

import discord

from config import CURRENCY


def fmt(amount: int) -> str:
    """Format an amount of money, e.g. 🪙 1,250 coins."""
    return f"{CURRENCY} {amount:,} coins"


def fmt_duration(seconds: float) -> str:
    """Turn a number of seconds into something like '1h 5m' or '42s'."""
    seconds = max(1, math.ceil(seconds))
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    parts = []
    if hours:
        parts.append(f"{hours}h")
    if minutes:
        parts.append(f"{minutes}m")
    if secs and not hours:
        parts.append(f"{secs}s")
    return " ".join(parts)


def parse_amount(text: str, available: int) -> int | None:
    """Parse '500', '1,000', 'all', 'max' or 'half'. Returns None if invalid."""
    text = text.strip().lower().replace(",", "")
    if text in ("all", "max"):
        return available
    if text == "half":
        return available // 2
    if text.isdigit():
        return int(text)
    return None


def apply_earn_bonus(
    db,
    user_id: int,
    amount: int,
    rod: dict | None = None,
    gear: list[tuple[dict, float]] = (),
    include_earn_items: bool = True,
) -> tuple[int, str]:
    """Apply owned item bonuses (scaled by stack count) to a command reward.

    `rod` is the fishing rod used for a catch; its fish_bonus is added on top.
    `gear` is [(item, bonus), ...] for the best bait and lure, also added on top.
    `include_earn_items=False` skips the unique earn items (Laptop through
    Learjet) but still counts the Golden Trophy, the only non-unique one.
    """
    items = db.get_earn_bonus_items(user_id)
    if not include_earn_items:
        items = [item for item in items if not item.get("unique")]
    rod_bonus = rod["fish_bonus"] if rod else 0
    gear_bonus = sum(bonus for _, bonus in gear)
    if not (items or rod_bonus or gear_bonus) or amount <= 0:
        return amount, ""

    total = sum(item["earn_bonus"] * item["count"] for item in items) + rod_bonus + gear_bonus
    boosted = round(amount * (1 + total))

    parts = []
    for item in items:
        count = item["count"]
        item_bonus = round(item["earn_bonus"] * count * 100)
        label = f"{item['emoji']} x{count}" if count > 1 else item["emoji"]
        parts.append(f"{label} +{item_bonus}%")
    if rod_bonus:
        parts.append(f"{rod['emoji']} {rod['name']} +{round(rod_bonus * 100)}%")

    for item, bonus in gear:
        parts.append(f"{item['emoji']} {item['name']} +{round(bonus * 100)}%")

    return (
        boosted,
        f"\n✨ Earnings bonus: {', '.join(parts)} (+{round(total * 100)}%)",
    )


def cooldown_message(
    name: str, remaining: float, text_command: str | None = None
) -> str:
    """The reply for someone who is still on cooldown for /name.

    Pass `text_command` if the command can also be sent as a normal message.
    """
    commands = f"`/{name}`"
    if text_command:
        commands += f" or `{text_command}`"
    return f"⏳ You can use {commands} again in **{fmt_duration(remaining)}**."


async def check_cooldown(
    db, interaction: discord.Interaction, name: str, seconds: int
) -> bool:
    """If the user is on cooldown for /name, tell them and return True."""
    remaining = await asyncio.to_thread(
        db.cooldown_remaining, interaction.user.id, name, seconds
    )
    if remaining > 0:
        msg = cooldown_message(name, remaining)
        if interaction.response.is_done():
            await interaction.followup.send(msg, ephemeral=True)
        else:
            await interaction.response.send_message(msg, ephemeral=True)
        return True
    return False