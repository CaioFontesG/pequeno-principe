import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/remote/set-secrets.sh"
SH = shutil.which("sh")


@pytest.fixture
def shell_env(tmp_path: Path) -> dict[str, str]:
    if os.name == "nt":
        shim = tmp_path / "flock"
        shim.write_text("#!/bin/sh\nexit 0\n", encoding="ascii")
        return {**os.environ, "PATH": str(tmp_path) + os.pathsep + os.environ["PATH"]}
    return dict(os.environ)


@pytest.mark.skipif(not SH, reason="POSIX shell unavailable")
def test_merge_preserves_lines_and_special_values(
    tmp_path: Path, shell_env: dict[str, str]
) -> None:
    env = tmp_path / ".env"
    env.write_bytes(b"# comentario\r\nOTHER=keep\r\nRIOT_TFT_API_KEY=old\r\n")
    payload = b"RIOT_TFT_API_KEY=$ \\ \" ' # & spaces\nOPENXBL_API_KEY=new\n"

    def run() -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(
            [SH, str(SCRIPT), str(tmp_path), "no"],
            input=payload,
            env=shell_env,
            capture_output=True,
            check=True,
        )

    result = run()
    first = env.read_bytes()
    assert first == (
        b'# comentario\nOTHER=keep\nRIOT_TFT_API_KEY="$$ \\\\ \\" \' # & spaces"\n'
        b'OPENXBL_API_KEY="new"\n'
    )
    assert b"RIOT_TFT_API_KEY: atualizada" in result.stderr
    assert b"OPENXBL_API_KEY: adicionada" in result.stderr
    run()
    assert env.read_bytes() == first
    if os.name != "nt":
        assert env.stat().st_mode & 0o777 == 0o600


@pytest.mark.skipif(not SH, reason="POSIX shell unavailable")
def test_merge_creates_file_and_rejects_invalid_input(
    tmp_path: Path, shell_env: dict[str, str]
) -> None:
    args = [SH, str(SCRIPT), str(tmp_path), "no"]
    subprocess.run(args, input=b"RIOT_LOL_API_KEY=value\n", env=shell_env, check=True)
    env = tmp_path / ".env"
    before = env.read_bytes()
    result = subprocess.run(args, input=b"RIOT_LOL_API_KEY=bad\nextra\n", env=shell_env)
    assert result.returncode != 0
    assert env.read_bytes() == before
