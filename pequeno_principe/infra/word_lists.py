from pathlib import Path


def load_words():
    words = tuple((Path(__file__).parent / "word_list.txt").read_text(encoding="utf-8").split())
    return {"forca": words, "termo": tuple(word for word in words if len(word) == 5)}
