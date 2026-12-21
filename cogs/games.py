"""Mini-games that earn coins. No betting."""

import asyncio
import random

import discord
from discord import app_commands
from discord.ext import commands

import config
from utils import check_cooldown, fmt


def _question_embed(
    question: str, timeout: float, reward: int, color: discord.Color
) -> discord.Embed:
    return discord.Embed(
        description=(
            f"🧠 **Trivia:** {question}\n"
            f"You have {timeout:g}s to answer for {fmt(reward)}!"
        ),
        color=color,
    )


class TriviaButton(discord.ui.Button):
    def __init__(self, answer: str, is_correct: bool):
        # Discord enforces a strict 80-character max on button labels
        display_label = answer if len(answer) <= 80 else f"{answer[:77]}..."
        super().__init__(
            label=display_label,
            style=discord.ButtonStyle.secondary,
        )
        self.answer = answer
        self.is_correct = is_correct

    async def callback(self, interaction: discord.Interaction):
        view: TriviaView = self.view
        await view.handle_answer(interaction, self)


class TriviaView(discord.ui.View):
    def __init__(
        self,
        author_id: int,
        question: str,
        correct: str,
        options: list[str],
        db,
        reward: int,
        timeout: float,
    ):
        super().__init__(timeout=timeout)
        self.author_id = author_id
        self.question = question
        self.correct = correct
        self.db = db
        self.reward = reward
        self.answered = False
        self.message: discord.Message | None = None
        self.countdown_task: asyncio.Task | None = None

        for option in options:
            self.add_item(
                TriviaButton(answer=option, is_correct=(option == correct))
            )

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(
                "This isn't your trivia question! Run `/trivia` to start your own.",
                ephemeral=True,
            )
            return False
        return True

    def _cancel_countdown(self):
        if self.countdown_task is not None:
            self.countdown_task.cancel()
            self.countdown_task = None

    async def _set_bar_color(self, color: discord.Color):
        if self.answered or self.message is None:
            return
        try:
            await self.message.edit(
                embed=_question_embed(
                    self.question, self.timeout, self.reward, color
                )
            )
        except discord.HTTPException:
            pass

    async def countdown(self):
        """Turn the embed bar yellow, then red, as time runs low."""
        yellow_at = self.timeout - config.TRIVIA_WARN_YELLOW
        red_at = self.timeout - config.TRIVIA_WARN_RED

        await asyncio.sleep(max(yellow_at, 0))
        await self._set_bar_color(discord.Color.gold())

        await asyncio.sleep(max(red_at - yellow_at, 0))
        await self._set_bar_color(discord.Color.red())

    def _reveal(self, chosen_button: TriviaButton | None = None):
        for child in self.children:
            if isinstance(child, TriviaButton):
                child.disabled = True
                if child.is_correct:
                    child.style = discord.ButtonStyle.success
                elif chosen_button is not None and child is chosen_button:
                    child.style = discord.ButtonStyle.danger

    async def handle_answer(
        self, interaction: discord.Interaction, chosen_button: TriviaButton
    ):
        if self.answered:
            return
        self.answered = True
        self._cancel_countdown()
        self.stop()

        # Acknowledge the button click immediately to beat Discord's 3-second limit
        await interaction.response.defer()

        self._reveal(chosen_button)

        await asyncio.to_thread(
            self.db.record_stat,
            self.author_id,
            "trivia",
            self.reward if chosen_button.is_correct else 0,
        )
        if chosen_button.is_correct:
            await asyncio.to_thread(
                self.db.add_wallet, self.author_id, self.reward
            )
            await asyncio.to_thread(
                self.db.record_stat, self.author_id, "trivia_correct", self.reward
            )
            result_text = (
                f"**{self.question}**\n\n"
                f"✅ Correct! You earned {fmt(self.reward)}."
            )
        else:
            result_text = (
                f"**{self.question}**\n\n"
                f"❌ Wrong! You picked **{chosen_button.answer}**, "
                f"but the correct answer was **{self.correct}**."
            )

        await interaction.edit_original_response(
            content=result_text, embed=None, view=self
        )

    async def on_timeout(self):
        if self.answered:
            return
        self.answered = True
        self._cancel_countdown()
        self._reveal(chosen_button=None)
        await asyncio.to_thread(self.db.record_stat, self.author_id, "trivia", 0)

        if self.message:
            try:
                await self.message.edit(
                    content=(
                        f"**{self.question}**\n\n"
                        f"⏰ Time's up! The correct answer was **{self.correct}**."
                    ),
                    embed=None,
                    view=self,
                )
            except discord.HTTPException:
                pass


BUBBLE_COLUMNS = 3


def _render_bubblewrap(popped: int, done: bool = False, header: str | None = None):
    """Build (content, view) for a sheet from its popped bitmask."""
    rows = []
    for r in range(config.BUBBLEWRAP_SIZE // BUBBLE_COLUMNS):
        cells = []
        for c in range(BUBBLE_COLUMNS):
            i = r * BUBBLE_COLUMNS + c
            cells.append("💥" if popped >> i & 1 else "||🫧||")
        rows.append(" ".join(cells))
    lines = [header] if header else []
    lines.append("\n".join(rows))
    if done:
        lines.append(
            f"🎉 Full sheet! You earned {fmt(config.BUBBLEWRAP_REWARD)}."
        )
    return "\n".join(lines), BubbleView(popped)


class BubbleButton(discord.ui.Button):
    def __init__(self, index: int, popped: bool = False):
        super().__init__(
            label="pop" if popped else "\u200b",
            emoji=None if popped else "🫧",
            style=discord.ButtonStyle.secondary if popped else discord.ButtonStyle.primary,
            disabled=popped,
            custom_id=f"bubblewrap:{index}",
            row=index // BUBBLE_COLUMNS,
        )
        self.index = index

    async def callback(self, interaction: discord.Interaction):
        db = interaction.client.db
        result = await asyncio.to_thread(
            db.pop_bubble, interaction.message.id, interaction.user.id, self.index
        )
        if result is None:
            await interaction.response.send_message(
                "This isn't your bubble wrap! Run `/bubblewrap` to get your own.",
                ephemeral=True,
            )
            return
        popped, completed = result
        done = popped == (1 << config.BUBBLEWRAP_SIZE) - 1
        content, view = _render_bubblewrap(
            popped,
            done=done,
            header=None if done else "**pop**",
        )
        if done and not completed:
            content = content.split("\n🎉")[0] + "\n✅ This sheet was already paid out."
        await interaction.response.edit_message(content=content, view=view)


class BubbleView(discord.ui.View):
    """3x3 grid of buttons. Persistent (no timeout): state lives in the database."""

    def __init__(self, popped: int = 0):
        super().__init__(timeout=None)
        for i in range(config.BUBBLEWRAP_SIZE):
            self.add_item(BubbleButton(i, popped=bool(popped >> i & 1)))


class Games(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.db = bot.db
        self._user_pools: dict[int, list[tuple[str, str, list[str]]]] = {}

    async def cog_load(self):
        # Register the persistent view so buttons keep working after a restart.
        self.bot.add_view(BubbleView())

    def _next_question(self, user_id: int) -> tuple[str, str, list[str]]:
        pool = self._user_pools.get(user_id)
        if not pool:
            pool = list(config.TRIVIA_QUESTIONS)
            random.shuffle(pool)
            self._user_pools[user_id] = pool
        return pool.pop()

    @app_commands.command(
        description="Answer a multiple-choice question to win coins."
    )
    async def trivia(self, interaction: discord.Interaction):
        if await check_cooldown(
            self.db, interaction, "trivia", config.TRIVIA_COOLDOWN
        ):
            return

        # Defer immediately after cooldown check so question prep & DB writes can't time out
        await interaction.response.defer()

        question, correct, wrongs = self._next_question(interaction.user.id)
        options = [correct, *wrongs]
        random.shuffle(options)

        view = TriviaView(
            author_id=interaction.user.id,
            question=question,
            correct=correct,
            options=options,
            db=self.db,
            reward=config.TRIVIA_REWARD,
            timeout=config.TRIVIA_TIMEOUT,
        )

        view.message = await interaction.followup.send(
            embed=_question_embed(
                question,
                config.TRIVIA_TIMEOUT,
                config.TRIVIA_REWARD,
                discord.Color.blurple(),
            ),
            view=view,
            wait=True,
        )

        # Only start the cooldown once the question was actually delivered
        await asyncio.to_thread(
            self.db.set_cooldown, interaction.user.id, "trivia"
        )
        view.countdown_task = asyncio.create_task(view.countdown())

    @app_commands.command(
        description="Pop all 9 bubbles on a sheet of bubble wrap to win coins."
    )
    async def bubblewrap(self, interaction: discord.Interaction):
        content, view = _render_bubblewrap(0)
        await interaction.response.send_message(content, view=view)
        message = await interaction.original_response()
        await asyncio.to_thread(
            self.db.create_bubblewrap, message.id, interaction.user.id
        )


# TODO: /rps <rock|paper|scissors>     - beat the bot for RPS_REWARD


async def setup(bot: commands.Bot):
    await bot.add_cog(Games(bot))