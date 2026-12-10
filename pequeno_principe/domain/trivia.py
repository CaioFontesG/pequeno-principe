from dataclasses import dataclass, field


@dataclass(frozen=True)
class Question:
    id: int
    guild_id: int | None
    creator_id: int | None
    text: str
    answers: tuple[str, str, str, str]


@dataclass
class TriviaGame:
    question: Question
    answers: dict[int, int] = field(default_factory=dict)
    finished: bool = False

    def start(self):
        pass

    def play(self, user_id: int, move: int) -> bool:
        if self.finished or user_id in self.answers or len(self.answers) >= 1000:
            return False
        if move not in range(4):
            return False
        self.answers[user_id] = move
        return True

    def state(self):
        return self.answers.copy()

    def finish(self):
        self.finished = True
        return [user for user, answer in self.answers.items() if answer == 0]
