"""Core money commands."""

import asyncio
import random
import re

import discord
from discord import app_commands
from discord.ext import commands

import config
from utils import (
    apply_earn_bonus,
    check_cooldown,
    cooldown_message,
    fmt,
    parse_amount,
)

# A whole message of "<><", optionally followed by one member mention
FISH_TEXT_PATTERN = re.compile(r"<><(?:\s+<@!?(\d+)>)?")
BOT_FISH_REFUSAL = "🎣 You can't fish for a bot!"

LEADERBOARD_PAGE_SIZE = 10


async def build_leaderboard_embed(db, server_name: str, page: int):
    """Build one leaderboard page. Returns (embed, total_pages)."""
    total = await asyncio.to_thread(db.leaderboard_count)
    total_pages = max(1, -(-total // LEADERBOARD_PAGE_SIZE))
    page = min(max(page, 0), total_pages - 1)
    rows = await asyncio.to_thread(
        db.leaderboard, LEADERBOARD_PAGE_SIZE, page * LEADERBOARD_PAGE_SIZE
    )
    embed = discord.Embed(
        title=f"💰 {server_name}Leaderboard", color=discord.Color.gold()
    )
    medals = ["🥇", "🥈", "🥉"]
    lines: list[str] = []
    for i, (user_id, net_worth, trophies) in enumerate(rows):
        rank = page * LEADERBOARD_PAGE_SIZE + i + 1
        prefix = medals[rank - 1] if rank <= len(medals) else f"`# {rank:>2}`"
        trophy_text = f" 🏆 x{trophies}" if trophies > 0 else ""
        # Mentions resolve in descriptions; users who left stay as <@id>.
        lines.append(
            f"{prefix} <@{user_id}> — **{fmt(net_worth)}**{trophy_text}"
        )
    embed = discord.Embed(
        title=f"💰 {server_name}Leaderboard",
        description="\n".join(lines) if lines else "No entries yet.",
        color=discord.Color.gold(),
    )
    embed.set_footer(text=f"Page {page + 1} of {total_pages}")
    return embed, total_pages


class LeaderboardView(discord.ui.View):
    def __init__(self, db, server_name: str, total_pages: int, timeout: float = 120):
        super().__init__(timeout=timeout)
        self.db = db
        self.server_name = server_name
        self.total_pages = total_pages
        self.page = 0
        self.message: discord.Message | None = None
        self._sync_buttons()

    def _sync_buttons(self):
        self.prev_button.disabled = self.page <= 0
        self.next_button.disabled = self.page >= self.total_pages - 1

    async def _show(self, interaction: discord.Interaction, page: int):
        self.page = page
        embed, self.total_pages = await build_leaderboard_embed(
            self.db, self.server_name, page
        )
        self._sync_buttons()
        await interaction.response.edit_message(
            embed=embed, view=self, allowed_mentions=discord.AllowedMentions.none()
        )

    @discord.ui.button(label="<", style=discord.ButtonStyle.secondary)
    async def prev_button(self, interaction: discord.Interaction, button):
        await self._show(interaction, self.page - 1)

    @discord.ui.button(label=">", style=discord.ButtonStyle.secondary)
    async def next_button(self, interaction: discord.Interaction, button):
        await self._show(interaction, self.page + 1)

    async def on_timeout(self):
        for child in self.children:
            child.disabled = True
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass


class Economy(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.db = bot.db

    @app_commands.command(description="Check the bot is alive.")
    async def ping(self, interaction: discord.Interaction):
        await interaction.response.send_message(
            f"🏓 Pong! {round(self.bot.latency * 1000)}ms"
        )

    # /balance - your own wallet, bank, net worth
    @app_commands.command(description="Check your balance.")
    async def balance(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        wallet, bank = await asyncio.to_thread(
            self.db.get_balance, interaction.user.id
        )
        total = wallet + bank
        if total > 1000:
            compliment = "💰 You're minted!"
        elif total < 100:
            compliment = "💸 You're skint mate!"
        else:
            compliment = "💵 Not bad, not bad."
        await interaction.followup.send(
            f"You have {fmt(wallet)} in your wallet 👛 and {fmt(bank)} in your bank 🏦, for a total of {fmt(total)}. {compliment}",
            ephemeral=True,
        )

    # /daily - DAILY_AMOUNT, 24h cooldown, plus bank interest (BANK_INTEREST_RATE)
    @app_commands.command(description="Claim your per diem.")
    async def daily(self, interaction: discord.Interaction):
        if await check_cooldown(self.db, interaction, "daily", config.DAILY_COOLDOWN):
            return

        await interaction.response.defer(thinking=True)
        _, bank = await asyncio.to_thread(
            self.db.get_balance, interaction.user.id
        )
        interest_amount = round(bank * config.BANK_INTEREST_RATE)
        daily_amount, bonus = await asyncio.to_thread(
            apply_earn_bonus, self.db, interaction.user.id, config.DAILY_AMOUNT
        )
        await asyncio.to_thread(
            self.db.add_wallet, interaction.user.id, daily_amount
        )
        if interest_amount > 0:
            await asyncio.to_thread(
                self.db.add_bank, interaction.user.id, interest_amount
            )
            await asyncio.to_thread(
                self.db.record_stat, interaction.user.id, "interest", interest_amount
            )
        await asyncio.to_thread(
            self.db.record_stat, interaction.user.id, "daily", daily_amount
        )
        await asyncio.to_thread(
            self.db.set_cooldown, interaction.user.id, "daily"
        )
        await interaction.followup.send(
            f"💰 You claimed your per diem {fmt(daily_amount)} and earned {fmt(interest_amount)} in interest!{bonus}"
        )

    # /work - random WORK_MIN..WORK_MAX + random job, 1h cooldown, item bonuses
    @app_commands.command(description="Work for money.")
    async def work(self, interaction: discord.Interaction):
        member = interaction.user
        if await check_cooldown(
            self.db, interaction, "work", config.WORK_COOLDOWN
        ):
            return

        await interaction.response.defer(thinking=True)
        amount, bonus = await asyncio.to_thread(
            apply_earn_bonus,
            self.db,
            member.id,
            random.randint(config.WORK_MIN, config.WORK_MAX),
        )
        await asyncio.to_thread(self.db.add_wallet, member.id, amount)
        await asyncio.to_thread(self.db.record_stat, member.id, "work", amount)
        await asyncio.to_thread(self.db.set_cooldown, member.id, "work")
        await interaction.followup.send(
            f"💼 {member.mention} worked hard and earned {fmt(amount)}!{bonus}"
        )

    # /pay <member> <amount>
    @app_commands.command(description="Give you pal some cash")
    async def pay(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
        amount: int,
    ):
        await interaction.response.defer(thinking=True)
        paid = await asyncio.to_thread(
            self.db.transfer, interaction.user.id, member.id, amount
        )
        if not paid:
            await interaction.followup.send("❌ You can't afford that!")
        else:
            await interaction.followup.send(
                f"💰 What a goat! {interaction.user.mention} paid {member.mention} {fmt(amount)}."
            )

    # /deposit <amount> - supports "all" / "half" via parse_amount
    @app_commands.command(description="Deposit money into your bank.")
    async def deposit(self, interaction: discord.Interaction, amount: str):
        await interaction.response.defer(ephemeral=True, thinking=True)
        wallet, _ = await asyncio.to_thread(
            self.db.get_balance, interaction.user.id
        )
        parsed_amount = parse_amount(amount, wallet)
        if parsed_amount is None or parsed_amount <= 0:
            await interaction.followup.send(
                "❌ Please enter a valid positive amount (or `all` / `half`).",
                ephemeral=True,
            )
            return

        deposited = await asyncio.to_thread(
            self.db.deposit, interaction.user.id, parsed_amount
        )
        if not deposited:
            await interaction.followup.send(
                "❌ You can't afford that!", ephemeral=True
            )
        else:
            await interaction.followup.send(
                f"🏦 Deposited {fmt(parsed_amount)} into your bank.", ephemeral=True
            )

    # /withdraw <amount>
    @app_commands.command(description="Withdraw money from your bank.")
    async def withdraw(self, interaction: discord.Interaction, amount: str):
        user_id = interaction.user.id
        cooldown_duration = 6  # 6 seconds

        if await check_cooldown(
            self.db, interaction, "withdraw", cooldown_duration
        ):
            return

        await interaction.response.defer(ephemeral=True, thinking=True)

        _, bank = await asyncio.to_thread(self.db.get_balance, user_id)
        parsed_amount = parse_amount(amount, bank)
        if parsed_amount is None or parsed_amount <= 0:
            await interaction.followup.send(
                "❌ Please enter a valid positive amount (or `all` / `half`).",
                ephemeral=True,
            )
            return

        withdrawn = await asyncio.to_thread(
            self.db.withdraw, user_id, parsed_amount
        )
        if not withdrawn:
            await interaction.followup.send(
                "❌ You can't afford that!", ephemeral=True
            )
        else:
            await asyncio.to_thread(
                self.db.set_cooldown, user_id, "withdraw"
            )
            await interaction.followup.send(
                f"🏦 Withdrew {fmt(parsed_amount)} from your bank.", ephemeral=True
            )

    # /leaderboard - richest members, 10 per page
    @app_commands.command(description="See the richest members, 10 per page.")
    async def leaderboard(self, interaction: discord.Interaction):
        await interaction.response.defer(thinking=True)
        server_name = f"{interaction.guild.name} " if interaction.guild else ""
        embed, total_pages = await build_leaderboard_embed(self.db, server_name, 0)
        if total_pages <= 1:
            await interaction.followup.send(
                embed=embed, allowed_mentions=discord.AllowedMentions.none()
            )
            return
        view = LeaderboardView(self.db, server_name, total_pages)
        view.message = await interaction.followup.send(
            embed=embed,
            view=view,
            allowed_mentions=discord.AllowedMentions.none(),
            wait=True,
        )

    # /fish
    @app_commands.command(
        description="Catch something to sell, optionally for another member (needs a fishing rod)."
    )
    @app_commands.describe(member="Who gets the money (defaults to you)")
    async def fish(
        self,
        interaction: discord.Interaction,
        member: discord.Member | None = None,
    ):
        user = interaction.user
        target = member or user
        # Refuse before deferring: after a public defer the refusal can't be private
        refusal = await self._claim_fishing(user, target)
        if refusal:
            await interaction.response.send_message(refusal, ephemeral=True)
            return

        await interaction.response.defer(thinking=True)

        await interaction.followup.send(await self._do_fish(user, target))

    # <>< [@member] - text version of /fish
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or message.guild is None:
            return
        match = FISH_TEXT_PATTERN.fullmatch(message.content.strip())
        if match is None:
            return

        target = message.author
        # Use the typed mention, not message.mentions, which includes reply pings
        if match[1]:
            member_id = int(match[1])
            target = message.guild.get_member(member_id)
            if target is None:
                # Without the members intent most members aren't cached
                try:
                    target = await message.guild.fetch_member(member_id)
                except discord.HTTPException:
                    await message.reply(
                        "🎣 I can't find that member!",
                        mention_author=False,
                        allowed_mentions=discord.AllowedMentions.none(),
                        delete_after=4.0,
                    )
                    await message.delete(delay=4.0)
                    return

        reply = await self._claim_fishing(message.author, target)
        if reply is not None:
            await message.reply(
                reply,
                mention_author=False,
                allowed_mentions=discord.AllowedMentions.none(),
                delete_after=4.0,
            )
            try:
                await message.delete(delay=4.0)
            except (discord.Forbidden, discord.NotFound):
                pass
            return

        result = await self._do_fish(message.author, target)
        await message.reply(
            result,
            mention_author=False,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    # >ft - show the /fish, /work and /daily cooldowns without starting any
    @commands.Cog.listener("on_message")
    async def cooldown_overview(self, message: discord.Message):
        if message.author.bot or message.guild is None:
            return
        if message.content.strip() != ">ft":
            return

        user_id = message.author.id
        fish_left, work_left, daily_left, trivia_left, mahjong_left = await asyncio.gather(
            asyncio.to_thread(self.db.cooldown_remaining, user_id, "fish", config.FISH_COOLDOWN),
            asyncio.to_thread(self.db.cooldown_remaining, user_id, "work", config.WORK_COOLDOWN),
            asyncio.to_thread(self.db.cooldown_remaining, user_id, "daily", config.DAILY_COOLDOWN),
            asyncio.to_thread(self.db.cooldown_remaining, user_id, "trivia", config.TRIVIA_COOLDOWN),
            asyncio.to_thread(self.db.cooldown_remaining, user_id, "mahjong", config.MAHJONG_COOLDOWN),
        )

        if await self._best_rod(user_id) is None:
            fish_line = f"🎣 You need a **fishing rod**! Buy one from `/shop`, starting at {fmt(config.SHOP_ITEMS['fishing_rod']['price'])}."
        elif fish_left > 0:
            fish_line = cooldown_message("fish", fish_left, text_command="<><")
        else:
            fish_line = "✨ Good news! You can fish right now!"

        work_line = (
            cooldown_message("work", work_left)
            if work_left > 0
            else "✨ Good news! You can work right now!"
        )
        daily_line = (
            cooldown_message("daily", daily_left)
            if daily_left > 0
            else "✨ Good news! You can use daily now!"
        )

        trivia_line = (
            cooldown_message("trivia", trivia_left)
            if trivia_left > 0
            else "✨ Good news! You can play trivia right now!"
        )
        mahjong_line = (
            cooldown_message("mahjong", mahjong_left)
            if mahjong_left > 0
            else "✨ Good news! You can play mahjong right now!"
        )

        embed = discord.Embed(
            color=discord.Color.gold(),
            description="\n".join(
                (fish_line, work_line, daily_line, trivia_line, mahjong_line)
            ),
        )
        await message.reply(
            embed=embed,
            mention_author=False,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    # >fs - lifetime fishing, work and daily stats
    @commands.Cog.listener("on_message")
    async def fish_stats(self, message: discord.Message):
        if message.author.bot or message.guild is None:
            return
        if message.content.strip() != ">fs":
            return

        data = await asyncio.to_thread(self.db.get_stats, message.author.id)
        stats, rarity = data["stats"], data["rarity"]
        fished, fish_total, biggest = stats.get("fish", (0, 0, 0))
        worked, work_total, _ = stats.get("work", (0, 0, 0))
        claimed, daily_total, _ = stats.get("daily", (0, 0, 0))
        _, interest_total, _ = stats.get("interest", (0, 0, 0))
        answered, _, _ = stats.get("trivia", (0, 0, 0))
        correct, trivia_total, _ = stats.get("trivia_correct", (0, 0, 0))
        played, _, _ = stats.get("mahjong", (0, 0, 0))
        mj_won, mj_total, _ = stats.get("mahjong_won", (0, 0, 0))
        bw_done, bw_total, _ = stats.get("bubblewrap", (0, 0, 0))
        mj_rate = mj_won / played * 100 if played else 0
        accuracy = correct / answered * 100 if answered else 0

        lines = [
            f"Times fished: **{fished:,}**",
            f"Total earned: {fmt(fish_total)}",
            f"Biggest catch: {fmt(biggest)}",
            f"Average catch: {fmt(fish_total // fished if fished else 0)}",
        ]
        for label, _ in config.FISH_RARITIES:
            count = rarity.get(label, 0)
            percent = count / fished * 100 if fished else 0
            lines.append(f"{label}: **{count:,}** ({percent:.1f}%)")

        embed = discord.Embed(
            color=discord.Color.gold(),
            title=f"{message.author.display_name}'s stats",
        )
        embed.add_field(name="🎣 Fishing", value="\n".join(lines), inline=False)
        embed.add_field(
            name="💼 Work",
            value=f"Times worked: **{worked:,}**\nTotal earned: {fmt(work_total)}",
            inline=False,
        )
        embed.add_field(
            name="💰 Daily",
            value=(
                f"Times claimed: **{claimed:,}**\n"
                f"Total earned: {fmt(daily_total)}\n"
                f"Interest earned: {fmt(interest_total)}"
            ),
            inline=False,
        )
        embed.add_field(
            name="🧠 Trivia",
            value=(
                f"Correct: **{correct:,}** / **{answered:,}** answered ({accuracy:.1f}%)\n"
                f"Total earned: {fmt(trivia_total)}"
            ),
            inline=False,
        )
        embed.add_field(
            name="🀄 Mahjong",
            value=(
                f"Won: **{mj_won:,}** / **{played:,}** played ({mj_rate:.1f}%)\n"
                f"Total earned: {fmt(mj_total)}"
            ),
            inline=False,
        )
        embed.add_field(
            name="🫧 Bubble Wrap",
            value=(
                f"Sheets completed: **{bw_done:,}**\n"
                f"Total earned: {fmt(bw_total)}"
            ),
            inline=False,
        )
        await message.reply(
            embed=embed,
            mention_author=False,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    async def _best_gear(self, user_id: int, key: str) -> str | None:
        """Return the owned item id with the highest `key` bonus, if any.

        `key` is "fish_bonus" (rods), "bait_bonus" or "lure_bonus".
        """
        inventory = await asyncio.to_thread(self.db.get_inventory, user_id)
        owned = [
            item_id
            for item_id, count in inventory
            if count > 0 and key in config.SHOP_ITEMS.get(item_id, {})
        ]
        return max(owned, key=lambda i: config.SHOP_ITEMS[i][key], default=None)

    async def _best_rod(self, user_id: int) -> str | None:
        """Return the item id of the best fishing rod `user_id` owns, if any."""
        return await self._best_gear(user_id, "fish_bonus")

    async def _claim_fishing(
        self, fisher: discord.Member, target: discord.Member
    ) -> str | None:
        """Check that `fisher` may fish for `target`, and start their cooldown.
        Return None if they may, or else the reason they may not.
        """
        if target.bot:
            return BOT_FISH_REFUSAL

        if await self._best_rod(fisher.id) is None:
            return f"🎣 You need a **fishing rod**! Buy one from `/shop`, starting at {fmt(config.SHOP_ITEMS['fishing_rod']['price'])}."

        remaining = await asyncio.to_thread(
            self.db.try_start_cooldown, fisher.id, "fish", config.FISH_COOLDOWN
        )
        if remaining > 0:
            return cooldown_message("fish", remaining, text_command="<><")
        return None

    async def _do_fish(
        self, fisher: discord.Member, target: discord.Member
    ) -> str:
        """Fish with `fisher`'s best rod, pay `target` and return the result.

        Only call this after _claim_fishing has returned None.
        """
        rod_id = await self._best_rod(fisher.id) or "fishing_rod"
        rod = config.SHOP_ITEMS[rod_id]
        gear = []
        for key in ("bait_bonus", "lure_bonus"):
            gear_id = await self._best_gear(fisher.id, key)
            if gear_id:
                item = config.SHOP_ITEMS[gear_id]
                gear.append((item, item[key]))
        name, value, _ = random.choices(
            config.FISH, weights=[f[2] for f in config.FISH]
        )[0]
        rarity = config.fish_rarity(value)  # from the base value, before bonuses
        if value:
            value, bonus = await asyncio.to_thread(
                apply_earn_bonus,
                self.db,
                fisher.id,
                value,
                rod,
                gear,
                include_earn_items=False,
            )
            await asyncio.to_thread(self.db.add_wallet, target.id, value)
            if target.id == fisher.id:
                message = f"🎣 {fisher.mention} reeled in a **{name}** and sold it for {fmt(value)}!{bonus}"
            else:
                message = f"🎣 {fisher.mention} reeled in a **{name}** for {target.mention} and sold it for {fmt(value)}!{bonus}"
        else:
            for_text = "" if target.id == fisher.id else f" for {target.mention}"
            message = (
                f"🎣 {fisher.mention} reeled in a **{name}**{for_text}... it's worth nothing."
            )

        await asyncio.to_thread(self.db.record_fish, fisher.id, rarity, value)

        if not rod.get("unbreakable") and random.random() < config.ROD_BREAK_CHANCE:
            await asyncio.to_thread(self.db.remove_item, fisher.id, rod_id)
            message += "\n💥 Your fishing rod snapped! Buy a new one in `/shop`."

        return message


async def setup(bot: commands.Bot):
    await bot.add_cog(Economy(bot))