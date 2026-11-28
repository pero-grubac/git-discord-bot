import discord
from discord import app_commands
from discord.ext import commands

from ui import embeds


class Help(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="help", description="Show what the bot can do")
    async def help(self, interaction: discord.Interaction):
        # Commands live on the server (see GitHubBot.setup_hook), not globally
        guild = discord.Object(id=self.bot.settings.server_id)
        commands_ = [(c.name, c.description) for c in self.bot.tree.get_commands(guild=guild)]
        await interaction.response.send_message(embed=embeds.help_card(commands_), ephemeral=True)


async def setup(bot):
    await bot.add_cog(Help(bot))
