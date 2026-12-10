import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

import main


@pytest.mark.parametrize("level", [logging.DEBUG, logging.INFO, logging.WARNING])
def test_main_respects_log_level(monkeypatch, level):
    logger = logging.getLogger("pequeno_principe")
    previous = logger.level
    monkeypatch.setattr(main.Settings, "from_env", lambda: SimpleNamespace(log_level=level))
    monkeypatch.setattr(main, "run", AsyncMock(return_value=0))
    try:
        assert main.main() == 0
        assert logger.level == level
    finally:
        logger.setLevel(previous)
