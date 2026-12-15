from collections.abc import Collection, Iterable, Mapping, Sequence

from pequeno_principe.domain.achievements import LinkedPlayer
from pequeno_principe.ports.polling import BudgetGauge


class FixedIntervalSchedule:
    def __init__(self, interval_seconds: float):
        if interval_seconds <= 0:
            raise ValueError("interval_seconds must be positive")
        self.interval = interval_seconds
        self._checked: dict[str, float] = {}

    def presence_due(self, now: float) -> bool:
        return True

    def observe_presence(self, presence: Mapping[str, str | None] | None, now: float) -> None:
        pass

    def due(self, players: Sequence[LinkedPlayer], now: float) -> list[LinkedPlayer]:
        candidates = [
            player
            for player in players
            if player.player_id not in self._checked
            or now - self._checked[player.player_id] >= self.interval
        ]
        return sorted(
            candidates,
            key=lambda p: (
                p.player_id in self._checked,
                self._checked.get(p.player_id, 0),
                p.player_id,
                p.guild_id,
                p.user_id,
            ),
        )

    def attempted(self, player_ids: Iterable[str], now: float) -> None:
        for player_id in player_ids:
            self._checked[player_id] = now

    def forget_except(self, player_ids: Collection[str]) -> None:
        keep = set(player_ids)
        self._checked = {key: value for key, value in self._checked.items() if key in keep}


class AdaptiveBudgetSchedule(FixedIntervalSchedule):
    """Return only the first sorted link for each selected player ID."""

    def __init__(
        self,
        remaining: BudgetGauge,
        *,
        online_interval=300,
        offline_interval=1800,
        presence_interval=300,
        reserve=20,
        cost_per_collect=2,
    ):
        super().__init__(online_interval)
        if offline_interval <= 0 or presence_interval <= 0 or reserve < 0 or cost_per_collect <= 0:
            raise ValueError("Invalid polling schedule")
        self.remaining = remaining
        self.offline_interval = offline_interval
        self.presence_interval = presence_interval
        self.reserve = reserve
        self.cost_per_collect = cost_per_collect
        self._presence_at: float | None = None
        self._online: set[str] = set()
        self._left: set[str] = set()

    def presence_due(self, now: float) -> bool:
        return (
            self._presence_at is None or now - self._presence_at >= self.presence_interval
        ) and (self.remaining() > self.reserve)

    def observe_presence(self, presence: Mapping[str, str | None] | None, now: float) -> None:
        online = {key for key, title in (presence or {}).items() if title}
        self._left.update(self._online - online)
        self._left.difference_update(online)
        self._online = online
        self._presence_at = now

    def due(self, players: Sequence[LinkedPlayer], now: float) -> list[LinkedPlayer]:
        online = (
            self._online
            if self._presence_at is not None
            and (now - self._presence_at <= 2 * self.presence_interval)
            else set()
        )
        candidates = []
        for player in players:
            player_id = player.player_id
            last = self._checked.get(player_id)
            if last is None:
                priority = 0
            elif player_id in self._left or player_id in online and now - last >= self.interval:
                priority = 1
            elif player_id not in online and now - last >= self.offline_interval:
                priority = 2
            else:
                continue
            candidates.append(
                (
                    priority,
                    last if last is not None else 0,
                    player_id,
                    player.guild_id,
                    player.user_id,
                    player,
                )
            )
        candidates.sort(key=lambda item: item[:5])
        limit = max(0, (self.remaining() - self.reserve) // self.cost_per_collect)
        result = []
        seen = set()
        for *_, player in candidates:
            if len(result) >= limit:
                break
            if player.player_id not in seen:
                seen.add(player.player_id)
                result.append(player)
        return result

    def attempted(self, player_ids: Iterable[str], now: float) -> None:
        ids = set(player_ids)
        super().attempted(ids, now)
        self._left.difference_update(ids)

    def forget_except(self, player_ids: Collection[str]) -> None:
        keep = set(player_ids)
        super().forget_except(keep)
        self._online.intersection_update(keep)
        self._left.intersection_update(keep)
