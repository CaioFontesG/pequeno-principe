import pytest

from pequeno_principe.infra.game_http import retry_after


@pytest.mark.parametrize(
    ("headers", "default", "expected"),
    [
        ({"Retry-After": "2.5"}, 1.0, 2.5),
        ({"Retry-After": "-4"}, 1.0, 0.0),
        ({}, 1.0, 1.0),
        ({}, 600, 600.0),
        ({"Retry-After": "invalid"}, 600, 600),
        ({"Retry-After": None}, 1.0, 1.0),
    ],
)
def test_retry_after(headers, default, expected):
    assert retry_after(headers, default) == expected


def test_retry_after_preserves_riot_type_error():
    with pytest.raises(TypeError):
        retry_after({"Retry-After": None}, 1.0, errors=(ValueError,))
