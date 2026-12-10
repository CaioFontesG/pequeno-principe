import logging

from pequeno_principe.domain.guild_settings import ChannelKind

logger = logging.getLogger(__name__)


def can_post(channel, member):
    if channel is None or member is None:
        return False
    permissions = channel.permissions_for(member)
    return permissions.view_channel and permissions.send_messages


async def resolve_posting_channel(guild, settings_service, kind: ChannelKind):
    settings = await settings_service.get(guild.id)
    channel_id = getattr(settings, kind.column)
    channel = guild.get_channel(channel_id) if channel_id else None
    if not can_post(channel, guild.me):
        channel = guild.system_channel
    if not can_post(channel, guild.me):
        channel = None
    if channel is None:
        logger.warning("Servidor %s sem canal para %s", guild.id, kind)
    return channel
