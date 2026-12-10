import unicodedata
from collections import Counter


def normalize(text: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", text.casefold()) if not unicodedata.combining(c)
    )


def score(secret: str, guess: str) -> tuple[int, ...]:
    secret, guess = normalize(secret), normalize(guess)
    result = [0] * 5
    remaining = Counter()
    for index, letter in enumerate(secret):
        if guess[index] == letter:
            result[index] = 2
        else:
            remaining[letter] += 1
    for index, letter in enumerate(guess):
        if result[index] != 2 and remaining[letter]:
            result[index] = 1
            remaining[letter] -= 1
    return tuple(result)


class WordGame:
    def __init__(self, kind, word, owner):
        self.kind, self.word, self.owner = kind, word, owner
        self.finished = False
        self.guesses = []
        self.letters = set()
        self.errors = 0
        self.winner = None

    def start(self):
        pass

    def finish(self):
        self.finished = True
        return self.winner

    def state(self):
        return self.guesses

    def play(self, user_id, move):
        guess = normalize(move.strip())
        if self.finished or not guess or not guess.isascii() or not guess.isalpha():
            raise ValueError("Use apenas letras em seu palpite.")
        if self.kind == "termo":
            if len(guess) != 5:
                raise ValueError("O palpite precisa ter cinco letras.")
            self.guesses.append((guess, score(self.word, guess)))
            self.winner = user_id if guess == normalize(self.word) else None
            self.finished = bool(self.winner) or len(self.guesses) == 6
        else:
            if len(guess) == 1:
                if guess in self.letters:
                    raise ValueError("Essa letra já foi chutada!")
                self.letters.add(guess)
                self.errors += guess not in normalize(self.word)
                won = all(c in self.letters for c in normalize(self.word))
            else:
                if len(guess) != len(normalize(self.word)):
                    raise ValueError("O palpite precisa ter o tamanho da palavra.")
                won = guess == normalize(self.word)
                self.errors += not won
            self.winner = user_id if won else None
            self.finished = won or self.errors >= 6
        return True
