def is_allowed(user_id: int, owner_ids: frozenset[int], guild_owner_id: int | None) -> bool:
    """Configured owners may use the bot; without any, only the server's owner may."""
    if owner_ids:
        return user_id in owner_ids
    return guild_owner_id is not None and user_id == guild_owner_id
