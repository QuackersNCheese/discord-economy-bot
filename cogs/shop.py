"""The shop."""

import asyncio

import discord
from discord import app_commands
from discord.ext import commands

import config
from utils import fmt


def _choice_label(item: dict) -> str:
    prefix = f"{item['emoji']} {item['name']} ({fmt(item['price'])}) — "
    desc = item["description"]
    max_desc = 100 - len(prefix)
    if len(desc) > max_desc:
        desc = f"{desc[: max_desc - 3]}..."
    return f"{prefix}{desc}"


SHOP_CHOICES = [
    app_commands.Choice(name=_choice_label(item), value=item_id)
    for item_id, item in config.SHOP_ITEMS.items()
]


class Shop(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.db = bot.db

    @app_commands.command(description="Browse items in the shop.")
    async def shop(self, interaction: discord.Interaction):
        embed = discord.Embed(
            title="🛒 Shop",
            description="Buy something with `/buy <item> [quantity]`.",
            color=discord.Color.gold(),
        )
        for item in config.SHOP_ITEMS.values():
            embed.add_field(
                name=f"{item['emoji']} {item['name']} — {fmt(item['price'])}",
                value=item["description"],
                inline=False,
            )
        await interaction.response.send_message(embed=embed)

    @app_commands.command(description="See what you or someone else owns.")
    async def inventory(
        self, interaction: discord.Interaction, member: discord.Member = None
    ):
        await interaction.response.defer()
        member = member or interaction.user
        items = await asyncio.to_thread(self.db.get_inventory, member.id)
        if not items:
            await interaction.followup.send(
                f"📦 {member.mention} doesn't own anything yet."
            )
            return
        lines = []
        for item_id, count in items:
            item = config.SHOP_ITEMS.get(
                item_id, {"name": item_id, "emoji": "📦"}
            )
            lines.append(f"{item['emoji']} **{item['name']}** x{count}")
        await interaction.followup.send(
            f"📦 {member.mention} owns:\n" + "\n".join(lines)
        )

    @app_commands.command(description="Buy an item from the shop.")
    @app_commands.describe(
        item="The item to buy.", quantity="How many to buy."
    )
    @app_commands.choices(item=SHOP_CHOICES)
    async def buy(
        self,
        interaction: discord.Interaction,
        item: app_commands.Choice[str],
        quantity: int = 1,
    ):
        if quantity < 1:
            await interaction.response.send_message(
                "❌ Quantity must be at least 1.", ephemeral=True
            )
            return

        shop_item = config.SHOP_ITEMS[item.value]
        if shop_item.get("unique") and quantity > 1:
            await interaction.response.send_message(
                f"❌ You can only own one **{shop_item['name']}** — its bonus doesn't stack.",
                ephemeral=True,
            )
            return

        # Defer publicly so a successful purchase posts to the channel
        await interaction.response.defer()

        if shop_item.get("unique"):
            owned = await asyncio.to_thread(
                self.db.get_item_count, interaction.user.id, item.value
            )
            if owned > 0:
                await interaction.followup.send(
                    f"❌ You can only own one **{shop_item['name']}** — its bonus doesn't stack.",
                    ephemeral=True,
                )
                return

        total = shop_item["price"] * quantity
        purchased = await asyncio.to_thread(
            self.db.buy_item, interaction.user.id, item.value, quantity
        )
        if not purchased:
            await interaction.followup.send(
                "❌ You can't afford that!", ephemeral=True
            )
            return

        await interaction.followup.send(
            f"{shop_item['emoji']} Bought **{quantity}x {shop_item['name']}** for {fmt(total)}!"
        )

    async def _owned_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        items = await asyncio.to_thread(self.db.get_inventory, interaction.user.id)
        choices = []
        for item_id, count in items:
            shop_item = config.SHOP_ITEMS.get(item_id)
            if (
                shop_item is None
                or shop_item.get("unsellable")
                or current.lower() not in shop_item["name"].lower()
            ):
                continue
            price = self.db.sell_price(item_id)
            label = f"{shop_item['emoji']} {shop_item['name']} (x{count}) — sells for {fmt(price)} each"
            choices.append(app_commands.Choice(name=label[:100], value=item_id))
        return choices[:25]

    @app_commands.command(description="Sell an item back to the shop.")
    @app_commands.describe(
        item="The item to sell.", quantity="How many to sell."
    )
    @app_commands.autocomplete(item=_owned_autocomplete)
    async def sell(
        self,
        interaction: discord.Interaction,
        item: str,
        quantity: int = 1,
    ):
        if quantity < 1:
            await interaction.response.send_message(
                "❌ Quantity must be at least 1.", ephemeral=True
            )
            return

        shop_item = config.SHOP_ITEMS.get(item)
        if shop_item is None:
            await interaction.response.send_message(
                "❌ That isn't an item in the shop.", ephemeral=True
            )
            return

        if shop_item.get("unsellable"):
            await interaction.response.send_message(
                f"❌ **{shop_item['name']}** can't be sold.", ephemeral=True
            )
            return

        # Defer publicly so a successful sale posts to the channel
        await interaction.response.defer()

        total = await asyncio.to_thread(
            self.db.sell_item, interaction.user.id, item, quantity
        )
        if total is None:
            await interaction.followup.send(
                f"❌ You don't have {quantity}x **{shop_item['name']}** to sell.",
                ephemeral=True,
            )
            return

        await interaction.followup.send(
            f"{shop_item['emoji']} Sold **{quantity}x {shop_item['name']}** for {fmt(total)}!"
        )


    @app_commands.command(description="Give an item you own to another player.")
    @app_commands.describe(
        member="Who to give it to.",
        item="The item to give.",
        quantity="How many to give.",
    )
    @app_commands.choices(item=SHOP_CHOICES)
    async def gift(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
        item: app_commands.Choice[str],
        quantity: int = 1,
    ):
        if quantity < 1:
            await interaction.response.send_message(
                "❌ Quantity must be at least 1.", ephemeral=True
            )
            return
        if member.id == interaction.user.id:
            await interaction.response.send_message(
                "❌ You can't gift something to yourself.", ephemeral=True
            )
            return
        if member.bot:
            await interaction.response.send_message(
                "❌ Bots don't want your gifts.", ephemeral=True
            )
            return

        shop_item = config.SHOP_ITEMS[item.value]
        if shop_item.get("unique") and quantity > 1:
            await interaction.response.send_message(
                f"❌ Nobody can own more than one **{shop_item['name']}** — its bonus doesn't stack.",
                ephemeral=True,
            )
            return

        # Defer publicly so a successful gift posts to the channel
        await interaction.response.defer()

        gifted = await asyncio.to_thread(
            self.db.transfer_item,
            interaction.user.id,
            member.id,
            item.value,
            quantity,
        )
        if not gifted:
            # Work out why, only to give a clear message (the transfer itself already
            # checked everything atomically)
            owned = await asyncio.to_thread(
                self.db.get_item_count, interaction.user.id, item.value
            )
            if owned < quantity:
                reason = f"❌ You don't have {quantity}x {shop_item['name']}."
            else:
                reason = (
                    f"❌ {member.mention} already owns a **{shop_item['name']}** "
                    "— its bonus doesn't stack."
                )
            await interaction.followup.send(reason, ephemeral=True)
            return

        await interaction.followup.send(
            f"🎁 {interaction.user.mention} gifted {quantity}x "
            f"{shop_item['emoji']} {shop_item['name']} to {member.mention}!"
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(Shop(bot))