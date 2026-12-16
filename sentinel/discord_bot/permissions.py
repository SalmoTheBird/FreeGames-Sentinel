import discord
from discord import app_commands


BOT_PERMISSIONS = discord.Permissions(
    view_channel=True,
    send_messages=True,
    embed_links=True,
    read_message_history=True,
)
NO_MENTIONS = discord.AllowedMentions.none()


def has_manage_guild(interaction: discord.Interaction) -> bool:
    return interaction.guild_id is not None and (
        interaction.permissions.manage_guild or interaction.permissions.administrator
    )


def admin_only(callback):
    callback = app_commands.default_permissions(manage_guild=True)(callback)
    return app_commands.check(has_manage_guild)(callback)


def role_mentions(role: discord.Role | None) -> discord.AllowedMentions:
    if role is None or role.is_default() or not role.mentionable:
        return NO_MENTIONS
    return discord.AllowedMentions(
        everyone=False, users=False, roles=[role], replied_user=False
    )


def channel_permissions(channel: discord.TextChannel) -> list[str]:
    member = channel.guild.me
    if member is None:
        return ["View Channel"]
    actual = channel.permissions_for(member)
    return [
        title
        for required, title in (
            ("view_channel", "View Channel"),
            ("send_messages", "Send Messages"),
            ("embed_links", "Embed Links"),
            ("read_message_history", "Read Message History"),
        )
        if not getattr(actual, required)
    ]
