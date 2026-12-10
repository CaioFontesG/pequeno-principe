from random import Random

import pytest

from pequeno_principe.domain.music_queue import LoopMode, MusicQueue, Track


def test_queue_loop_skip_and_history():
    first, second = Track("a", "a", 1), Track("b", "b", 2)
    queue = MusicQueue(upcoming=[first, second])
    assert queue.advance() == first
    queue.loop = LoopMode.TRACK
    assert queue.advance() == first
    assert queue.advance(skipped=True) == second
    assert queue.previous() == first
    queue.loop = LoopMode.QUEUE
    assert queue.advance() == second
    assert queue.upcoming == [first]


def test_move_and_shuffle_preserve_tracks():
    tracks = [Track(str(i), str(i), i) for i in range(5)]
    queue = MusicQueue(upcoming=tracks.copy())
    queue.move(0, 3)
    assert queue.upcoming[3] == tracks[0]
    with pytest.raises(IndexError):
        queue.move(-1, 0)
    queue.shuffle(Random(2))
    assert set(queue.upcoming) == set(tracks)
