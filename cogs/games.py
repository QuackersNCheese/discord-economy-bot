"""Mini-games that earn coins. No betting."""

import asyncio
import itertools
import random

import discord
from discord import app_commands
from discord.ext import commands

import config
from utils import check_cooldown, cooldown_message, fmt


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


# ---------- mahjong solitaire ----------
# A game is (board, removed, selected, state):
#   board    str of 16 digits, the pair type (0-7) of each cell, row by row
#   removed  16-bit mask, bit i = cell i has been cleared
#   selected index of the selected cell, or -1
#   state    MJ_PLAYING, MJ_WON, MJ_QUIT or MJ_STUCK
MJ_PLAYING, MJ_WON, MJ_QUIT, MJ_STUCK = 0, 1, 2, 3
MJ_FULL = (1 << config.MAHJONG_SIZE) - 1


def mahjong_can_connect(removed: int, a: int, b: int) -> bool:
    """Shisen-Sho rule: can cells `a` and `b` be joined by a path with at most
    `MAHJONG_MAX_TURNS` turns that only crosses cleared cells (or the space
    outside the board edge)?"""
    cols = config.MAHJONG_COLUMNS
    rows = config.MAHJONG_SIZE // cols
    ar, ac = divmod(a, cols)
    br, bc = divmod(b, cols)

    def open_(r, c):
        if (r, c) == (br, bc):
            return True
        if not (0 <= r < rows and 0 <= c < cols):
            return -1 <= r <= rows and -1 <= c <= cols  # one ring outside the board
        return bool(removed >> (r * cols + c) & 1)

    seen = set()
    stack = [(ar, ac, d, 0) for d in range(4)]
    dirs = ((0, 1), (0, -1), (1, 0), (-1, 0))
    while stack:
        r, c, d, turns = stack.pop()
        if (r, c, d, turns) in seen:
            continue
        seen.add((r, c, d, turns))
        for nd, (dr, dc) in enumerate(dirs):
            nt = turns + (nd != d and (r, c) != (ar, ac))
            if nt > config.MAHJONG_MAX_TURNS:
                continue
            nr, nc = r + dr, c + dc
            if not open_(nr, nc):
                continue
            if (nr, nc) == (br, bc):
                return True
            stack.append((nr, nc, nd, nt))
    return False


def mahjong_pairs(board: str, removed: int) -> list[tuple[int, int]]:
    """All pairs of matching, uncleared tiles that can be connected."""
    left = [i for i in range(config.MAHJONG_SIZE) if not removed >> i & 1]
    return [
        (a, b)
        for a, b in itertools.combinations(left, 2)
        if board[a] == board[b] and mahjong_can_connect(removed, a, b)
    ]


def mahjong_is_stuck(board: str, removed: int) -> bool:
    return removed != MJ_FULL and not mahjong_pairs(board, removed)


def mahjong_pick_hint(board: str, removed: int) -> tuple[int, int] | None:
    """The removable pair that opens the most new connections, or None if there is none."""

    def connections(pair):
        after = removed | 1 << pair[0] | 1 << pair[1]
        return len(mahjong_pairs(board, after))

    pairs = mahjong_pairs(board, removed)
    return max(pairs, key=connections) if pairs else None


def mahjong_click(board, removed, selected, state, i):
    """Apply a click on cell `i`. Return the new game, or None if the click does nothing."""
    if state != MJ_PLAYING or not 0 <= i < config.MAHJONG_SIZE:
        return None
    if removed >> i & 1:
        return None
    if selected == -1:
        return board, removed, i, state
    if selected == i:
        return board, removed, -1, state
    if board[selected] != board[i]:
        return board, removed, -1, state  # mismatch: deselect both
    if not mahjong_can_connect(removed, selected, i):
        return board, removed, -1, state  # no path: deselect both
    removed |= 1 << selected | 1 << i
    if removed == MJ_FULL:
        state = MJ_WON
    elif mahjong_is_stuck(board, removed):
        state = MJ_STUCK
    return board, removed, -1, state


def mahjong_quit(board, removed, selected, state):
    if state not in (MJ_PLAYING, MJ_STUCK):
        return None
    return board, removed, -1, MJ_QUIT


def mahjong_restart(new_board: str):
    """Return a fn for `update_mahjong` that swaps in `new_board` (no reward)."""

    def fn(board, removed, selected, state):
        if state not in (MJ_PLAYING, MJ_STUCK):
            return None
        return new_board, 0, -1, MJ_PLAYING

    return fn


def generate_board(rng=random) -> str:
    """Build a solvable board by placing pairs in reverse removal order.

    Each pair goes into two empty cells that can be connected once everything placed
    so far (which is removed later) plus the pair itself is on the board. Playing the
    placements backwards is therefore a winning line.
    """
    size = config.MAHJONG_SIZE
    while True:
        cells = [""] * size
        placed = 0
        types = list(range(size // 2))
        rng.shuffle(types)
        for t in types:
            empties = [i for i in range(size) if not placed >> i & 1]
            options = []
            for a, b in itertools.combinations(empties, 2):
                cleared = MJ_FULL & ~(placed | 1 << a | 1 << b)
                if mahjong_can_connect(cleared, a, b):
                    options.append((a, b))
            if not options:
                break  # dead end, start over
            a, b = rng.choice(options)
            cells[a] = cells[b] = str(t)
            placed |= 1 << a | 1 << b
        else:
            return "".join(cells)


def _render_mahjong(board, removed, selected, state, hint=(), paid_now=True, matched=()):
    """Build (content, view) for a game."""
    if state == MJ_WON:
        text = (
            f"🎉 Board cleared! You earned {fmt(config.MAHJONG_REWARD)}."
            if paid_now
            else "✅ This game was already paid out."
        )
    elif state == MJ_QUIT:
        text = "👋 Game over. No reward."
    elif state == MJ_STUCK:
        text = "😵 No connectable matching tiles left. Press **Restart** for a new board."
    else:
        text = (
            "🀄 **Mahjong**: clear all 8 pairs. Pick two matching tiles joined by a path "
            f"of at most {config.MAHJONG_MAX_TURNS} turns to win {fmt(config.MAHJONG_REWARD)}."
        )
    return text, MahjongView(board, removed, selected, state, hint, matched)


class MahjongTileButton(discord.ui.Button):
    def __init__(
        self, index, board, removed, selected, state, hint, matched=(), movable=None
    ):
        # `movable`: cells that have a connectable matching partner (None = don't check)
        gone = bool(removed >> index & 1)
        playing = state == MJ_PLAYING
        blocked = False
        if index in matched:
            style, label = discord.ButtonStyle.success, config.MAHJONG_TILES[int(board[index])]
            gone = True  # disabled while the match is shown
        elif gone:
            style, label = discord.ButtonStyle.secondary, "\u200b"
        else:
            label = config.MAHJONG_TILES[int(board[index])]
            if index == selected:
                style = discord.ButtonStyle.success
            elif index in hint:
                style = discord.ButtonStyle.danger
            elif movable is not None and index not in movable:
                style = discord.ButtonStyle.secondary  # no partner it can reach
                blocked = True
            else:
                style = discord.ButtonStyle.primary
        super().__init__(
            label=label,
            style=style,
            disabled=gone or blocked or not playing,
            custom_id=f"mahjong:{index}",
            row=index // config.MAHJONG_COLUMNS,
        )
        self.index = index

    async def callback(self, interaction: discord.Interaction):
        prev = []

        def click(*g):
            prev.append(g[2])
            return mahjong_click(*g, self.index)

        await _mahjong_update(interaction, click, clicked=(self.index, prev))


class MahjongControlButton(discord.ui.Button):
    def __init__(self, action, label, emoji, style, disabled):
        super().__init__(
            label=label,
            emoji=emoji,
            style=style,
            disabled=disabled,
            custom_id=f"mahjong:{action}",
            row=4,
        )
        self.action = action

    async def callback(self, interaction: discord.Interaction):
        if self.action == "restart":
            new_board = await asyncio.to_thread(generate_board)
            await _mahjong_update(interaction, mahjong_restart(new_board))
        elif self.action == "quit":
            await _mahjong_update(interaction, mahjong_quit)
        else:  # hint: changes nothing in the database, just highlights a pair
            await _mahjong_update(interaction, lambda *g: None, hint=True)


class MahjongView(discord.ui.View):
    """4x4 grid of tiles plus a row of controls. Persistent: state lives in the database."""

    def __init__(self, board=None, removed=0, selected=-1, state=MJ_PLAYING, hint=(), matched=()):
        super().__init__(timeout=None)
        board = board or "0" * config.MAHJONG_SIZE
        movable = None
        if state == MJ_PLAYING:
            movable = {i for pair in mahjong_pairs(board, removed) for i in pair}
        for i in range(config.MAHJONG_SIZE):
            self.add_item(
                MahjongTileButton(i, board, removed, selected, state, hint, matched, movable)
            )
        over = state in (MJ_WON, MJ_QUIT)
        self.add_item(
            MahjongControlButton(
                "hint", "Hint", "💡", discord.ButtonStyle.secondary, state != MJ_PLAYING
            )
        )
        self.add_item(
            MahjongControlButton(
                "restart", "Restart", "🔄", discord.ButtonStyle.secondary, over
            )
        )
        self.add_item(
            MahjongControlButton("quit", "Quit", "🚪", discord.ButtonStyle.danger, over)
        )


async def _mahjong_update(
    interaction: discord.Interaction, fn, hint: bool = False, clicked=None
):
    """Run `fn` on the game stored for this message and redraw it."""
    db = interaction.client.db
    result = await asyncio.to_thread(
        db.update_mahjong, interaction.message.id, interaction.user.id, fn
    )
    if result is None:
        await interaction.response.send_message(
            "This isn't your mahjong game! Run `/mahjong` to get your own.",
            ephemeral=True,
        )
        return
    (board, removed, selected, state), paid_now = result
    pair = mahjong_pick_hint(board, removed) if hint and state == MJ_PLAYING else None
    if hint and pair is None:
        await interaction.response.send_message(
            "No removable pair right now.", ephemeral=True
        )
        return
    content, view = _render_mahjong(
        board, removed, selected, state, hint=pair or (), paid_now=paid_now
    )
    # A correct second pick: flash both tiles green before they disappear.
    if clicked and clicked[1] and clicked[1][-1] != -1 and removed >> clicked[0] & 1:
        a, b = clicked[0], clicked[1][-1]
        before = removed & ~(1 << a | 1 << b)
        flash_text, flash_view = _render_mahjong(
            board, before, -1, MJ_PLAYING, matched=(a, b)
        )
        await interaction.response.edit_message(content=flash_text, view=flash_view)
        await asyncio.sleep(config.MAHJONG_MATCH_DELAY)
        await interaction.edit_original_response(content=content, view=view)
        return
    await interaction.response.edit_message(content=content, view=view)


class Games(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.db = bot.db
        self._user_pools: dict[int, list[tuple[str, str, list[str]]]] = {}

    async def cog_load(self):
        # Register the persistent view so buttons keep working after a restart.
        self.bot.add_view(BubbleView())
        self.bot.add_view(MahjongView())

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

    @app_commands.command(
        description="Clear a 4x4 board of Mahjong tiles by matching pairs to win coins."
    )
    async def mahjong(self, interaction: discord.Interaction):
        # Check and start the cooldown in one step so two quick uses can't both pass
        remaining = await asyncio.to_thread(
            self.db.try_start_cooldown,
            interaction.user.id,
            "mahjong",
            config.MAHJONG_COOLDOWN,
        )
        if remaining > 0:
            await interaction.response.send_message(
                cooldown_message("mahjong", remaining), ephemeral=True
            )
            return
        try:
            # Generation can take a few hundred ms; keep it off the event loop
            board = await asyncio.to_thread(generate_board)
            content, view = _render_mahjong(board, 0, -1, MJ_PLAYING)
            await interaction.response.send_message(content, view=view)
            message = await interaction.original_response()
            await asyncio.to_thread(
                self.db.create_mahjong, message.id, interaction.user.id, board
            )
        except Exception:
            # The board never reached them, so don't charge the cooldown
            await asyncio.to_thread(
                self.db.clear_cooldown, interaction.user.id, "mahjong"
            )
            raise


# TODO: /rps <rock|paper|scissors>     - beat the bot for RPS_REWARD


async def setup(bot: commands.Bot):
    await bot.add_cog(Games(bot))