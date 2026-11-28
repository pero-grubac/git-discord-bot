import asyncio

import discord
from discord import app_commands

from config import LABEL_KEYWORDS


async def repo_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    names = await asyncio.to_thread(interaction.client.storage.repo_names)
    return [
        app_commands.Choice(name=name, value=name)
        for name in names
        if current.lower() in name.lower()
    ][:25]


async def label_autocomplete(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    return [
        app_commands.Choice(name=label, value=label)
        for label in LABEL_KEYWORDS
        if current.lower() in label.lower()
    ]
