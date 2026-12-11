from pathlib import Path


def test_powershell_scripts_are_ascii() -> None:
    root = Path(__file__).resolve().parents[1]
    for script in (root / "scripts").rglob("*.ps1"):
        assert script.read_bytes().isascii(), script
