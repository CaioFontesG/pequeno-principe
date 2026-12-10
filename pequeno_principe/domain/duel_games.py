from dataclasses import dataclass


@dataclass(frozen=True)
class Board:
    cells: tuple[int, ...] = (0,) * 9

    def play(self, position: int, player: int) -> Board:
        if (
            player not in (1, 2)
            or position not in range(9)
            or self.cells[position]
            or self.result() is not None
        ):
            raise ValueError("Essa jogada não vale.")
        if player != 1 + (sum(cell != 0 for cell in self.cells) % 2):
            raise ValueError("Ainda não é sua vez!")
        cells = list(self.cells)
        cells[position] = player
        return Board(tuple(cells))

    def result(self) -> int | None:
        for a, b, c in (
            (0, 1, 2),
            (3, 4, 5),
            (6, 7, 8),
            (0, 3, 6),
            (1, 4, 7),
            (2, 5, 8),
            (0, 4, 8),
            (2, 4, 6),
        ):
            if self.cells[a] and self.cells[a] == self.cells[b] == self.cells[c]:
                return self.cells[a]
        return 0 if all(self.cells) else None
