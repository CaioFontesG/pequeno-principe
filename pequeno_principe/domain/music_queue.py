from dataclasses import dataclass, field
from enum import StrEnum
from random import Random


class LoopMode(StrEnum):
    OFF = "desligado"
    TRACK = "faixa"
    QUEUE = "fila"


@dataclass(frozen=True, slots=True)
class Track:
    title: str
    url: str
    requester_id: int
    extractor: str = ""
    id: str = ""
    duration: float | None = None
    artist: str = ""
    thumbnail: str = ""
    radio_seed_title: str = ""


class ResolvedTracks(list[Track]):
    def __init__(self, tracks=(), *, skipped: int = 0):
        super().__init__(tracks)
        self.skipped = skipped


@dataclass(slots=True)
class MusicQueue:
    current: Track | None = None
    upcoming: list[Track] = field(default_factory=list)
    history: list[Track] = field(default_factory=list)
    loop: LoopMode = LoopMode.OFF

    def advance(self, *, skipped: bool = False) -> Track | None:
        if self.current is not None:
            if self.loop == LoopMode.TRACK and not skipped:
                return self.current
            self.history.append(self.current)
            del self.history[:-50]
            if self.loop == LoopMode.QUEUE:
                self.upcoming.append(self.current)
        self.current = self.upcoming.pop(0) if self.upcoming else None
        return self.current

    def previous(self) -> Track | None:
        if not self.history:
            return self.current
        if self.current is not None:
            self.upcoming.insert(0, self.current)
        self.current = self.history.pop()
        return self.current

    def move(self, source: int, destination: int) -> None:
        if not (0 <= source < len(self.upcoming) and 0 <= destination < len(self.upcoming)):
            raise IndexError("posição fora da fila")
        self.upcoming.insert(destination, self.upcoming.pop(source))

    def shuffle(self, random: Random) -> None:
        random.shuffle(self.upcoming)

    def remove(self, position: int) -> Track:
        if not 0 <= position < len(self.upcoming):
            raise IndexError("posição fora da fila")
        return self.upcoming.pop(position)

    def clear(self) -> list[Track]:
        removed, self.upcoming = self.upcoming, []
        return removed


@dataclass(slots=True)
class Progress:
    position: float = 0
    started_at: float | None = None
    duration: float | None = None

    def at(self, now: float) -> float:
        value = self.position + (
            max(0, now - self.started_at) if self.started_at is not None else 0
        )
        return min(value, self.duration) if self.duration is not None else value

    def pause(self, now: float) -> None:
        self.position = self.at(now)
        self.started_at = None

    def resume(self, now: float) -> None:
        if self.started_at is None:
            self.started_at = now

    def seek(self, position: float, now: float) -> None:
        if position < 0 or (self.duration is not None and position > self.duration):
            raise ValueError("posição inválida")
        self.position = position
        if self.started_at is not None:
            self.started_at = now


def parse_position(value: str) -> int:
    parts = value.strip().split(":")
    if not 1 <= len(parts) <= 3 or any(not p.isascii() or not p.isdigit() for p in parts):
        raise ValueError("Use segundos ou o formato 1:30 ou 1:02:03.")
    numbers = [int(p) for p in parts]
    if len(numbers) > 1 and any(n >= 60 for n in numbers[1:]):
        raise ValueError("Minutos e segundos devem ser menores que 60.")
    result = 0
    for number in numbers:
        result = result * 60 + number
    return result
