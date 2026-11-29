"""Admin-only commands."""

import asyncio

import discord
from discord import app_commands
from discord.ext import commands

from utils import fmt


class Admin(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.db = bot.db

    @app_commands.command(description="Give coins to a member (Admin only).")
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def addmoney(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
        amount: app_commands.Range[int, 1],
    ):
        await interaction.response.defer(ephemeral=True)
        await asyncio.to_thread(self.db.add_wallet, member.id, amount)
        await interaction.followup.send(
            f"✅ Added {fmt(amount)} to {member.mention}'s wallet.",
            ephemeral=True,
        )

    @app_commands.command(
        description="Reset a member's economy data (Admin only)."
    )
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    async def resetuser(
        self, interaction: discord.Interaction, member: discord.Member
    ):
        await interaction.response.defer(ephemeral=True)
        await asyncio.to_thread(self.db.reset_user, member.id)
        await interaction.followup.send(
            f"🗑️ Reset all economy data for {member.mention}.",
            ephemeral=True,
        )

    async def cog_app_command_error(
        self,
        interaction: discord.Interaction,
        error: app_commands.AppCommandError,
    ):
        if isinstance(
            error,
            (app_commands.MissingPermissions, app_commands.NoPrivateMessage),
        ):
            msg = "❌ You need the **Administrator** server permission to use this command."
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)
            return
        raise error


async def setup(bot: commands.Bot):
    await bot.add_cog(Admin(bot))