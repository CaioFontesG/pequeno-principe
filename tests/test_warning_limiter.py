from unittest.mock import Mock

from pequeno_principe.warning_limiter import WarningLimiter


def test_warning_is_limited_to_one_per_hour():
    clock = Mock(side_effect=[0, 1, 3599, 3600, 3601, 7200])
    logger = Mock()
    limiter = WarningLimiter(logger, clock=clock)
    for _ in range(6):
        limiter.warn("aviso")
    assert logger.warning.call_count == 3
