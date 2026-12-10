from pathlib import Path


def test_dockerignore_excludes_sensitive_and_generated_files():
    patterns = set(Path('.dockerignore').read_text(encoding='utf-8').splitlines())
    assert {
        '.git', '.env', '.env.*', '.venv', '.pytest_cache', '.ruff_cache',
        '__pycache__', '*.pyc', 'data', 'music_cache', 'cookies*', '*.db',
        '*.sqlite*',
    } <= patterns
