import re
import subprocess
from pathlib import Path


def test_tracked_text_has_no_mojibake():
    root = Path(__file__).resolve().parents[1]
    paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=root).decode("utf-8").split("\0")
    pattern = re.compile(r"[\u00c3\u00c2][\u0080-\u00bf]|\u00e2\u20ac")
    errors = []
    for name in paths:
        path = root / name
        if path.suffix in {".py", ".md", ".sql", ".sh", ".yml"} and path.is_file():
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if pattern.search(line):
                    errors.append(f"{name}:{number}")
    assert not errors, errors
