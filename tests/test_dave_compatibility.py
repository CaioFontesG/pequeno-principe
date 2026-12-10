import inspect
from importlib.metadata import version

import davey
import discord.gateway
import discord.voice_state
from packaging.version import Version


def test_dave_transition_api_compatibility():
    if Version(version("davey")) >= Version("0.2"):
        source = inspect.getsource(discord.gateway) + inspect.getsource(discord.voice_state)
        assert ".prepare_transition(" in source and ".execute_transition(" in source


def test_dave_session_api_used_by_discord():
    for name in (
        "ready",
        "reinit",
        "reset",
        "set_passthrough_mode",
        "get_serialized_key_package",
        "set_external_sender",
        "process_proposals",
        "process_commit",
        "process_welcome",
        "voice_privacy_code",
        "encrypt_opus",
    ):
        assert hasattr(davey.DaveSession, name), name
    assert davey.DAVE_PROTOCOL_VERSION
    assert davey.CommitWelcome and davey.ProposalsOperationType.append
