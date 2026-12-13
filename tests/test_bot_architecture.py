import ast
from pathlib import Path


def test_bot_does_not_access_repository_attributes():
    bot_dir = Path(__file__).resolve().parents[1] / "pequeno_principe" / "bot"
    violations = []
    for path in bot_dir.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        violations.extend(
            f"{path.relative_to(bot_dir)}:{node.lineno}"
            for node in ast.walk(tree)
            if isinstance(node, ast.Attribute) and node.attr == "repository"
        )
    assert not violations, f"Acesso a repository em bot/: {', '.join(violations)}"
