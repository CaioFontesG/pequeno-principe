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


@pytest.mark.skipif(not SH, reason="POSIX shell unavailable")
@pytest.mark.parametrize("image", ["pequeno-principe:abc123", ""])
def test_restart_uses_current_image_or_reports_missing_container(
    tmp_path: Path, shell_env: dict[str, str], image: str
) -> None:
    docker = tmp_path / "docker"
    docker.write_text(
        "#!/bin/sh\n"
        'echo "$* IMAGE_TAG=${IMAGE_TAG-unset}" >> "$DOCKER_LOG"\n'
        'case "$*" in\n'
        '  "compose ps -q bot") [ -z "$TEST_IMAGE" ] || echo container;;\n'
        '  *Config.Image*) echo "$TEST_IMAGE";;\n'
        "  *State.Status*) echo 'running healthy';;\n"
        "esac\n",
        encoding="utf-8",
    )
    docker.chmod(0o755)
    env = {
        **shell_env,
        "PATH": str(tmp_path) + os.pathsep + shell_env["PATH"],
        "TEST_IMAGE": image,
        "DOCKER_LOG": str(tmp_path / "docker.log"),
    }
    result = subprocess.run(
        [SH, str(SCRIPT), str(tmp_path), "yes"],
        input=b"DISCORD_TOKEN=value\n",
        env=env,
        capture_output=True,
        check=True,
    )
    log = (tmp_path / "docker.log").read_text()
    if image:
        assert "compose up -d --no-build --no-deps --force-recreate bot IMAGE_TAG=abc123" in log
    else:
        assert "compose up" not in log
        assert b"Reinicie o bot depois" in result.stderr
    assert (tmp_path / ".env").read_text().strip() == 'DISCORD_TOKEN="value"'


@pytest.mark.skipif(os.name != "nt", reason="Windows command-line parsing required")
@pytest.mark.skipif(not SH, reason="POSIX shell unavailable")
def test_windows_ssh_argument_and_stdin_end_to_end(
    tmp_path: Path, shell_env: dict[str, str]
) -> None:
    # This executable models OpenSSH: join the remote arguments and pass them to sh -c.
    source = tmp_path / "fake.cs"
    source.write_text(
        r"""
using System;
using System.Diagnostics;
using System.Text;
class FakeSsh {
    static string Quote(string s) {
        var b = new StringBuilder("\""); int slashes = 0;
        foreach (char c in s) {
            if (c == '\\') { slashes++; continue; }
            if (c == '"') { b.Append('\\', slashes * 2 + 1); b.Append(c); }
            else { b.Append('\\', slashes); b.Append(c); }
            slashes = 0;
        }
        b.Append('\\', slashes * 2); return b.Append('"').ToString();
    }
    static int Main(string[] args) {
        var p = new Process(); p.StartInfo.FileName = Environment.GetEnvironmentVariable("TEST_SH");
        p.StartInfo.Arguments = "-c " + Quote(String.Join(" ", args, 1, args.Length - 1));
        p.StartInfo.UseShellExecute = false; p.Start(); p.WaitForExit(); return p.ExitCode;
    }
}""",
        encoding="utf-8",
    )
    exe = tmp_path / "fake-ssh.exe"
    subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            "Add-Type -Path $env:TEST_SOURCE -OutputAssembly $env:TEST_EXE "
            "-OutputType ConsoleApplication",
        ],
        env={**shell_env, "TEST_SOURCE": str(source), "TEST_EXE": str(exe)},
        check=True,
    )
    remote = subprocess.check_output(
        [SH, "-c", 'cd "$1" && pwd -P', "_", str(tmp_path)], text=True
    ).strip()
    value = "$ \\ \" ' # & spaces"
    wrapper = tmp_path / "run.ps1"
    wrapper.write_text(
        "function global:Read-Host { param($Prompt, [switch]$AsSecureString) "
        "ConvertTo-SecureString $env:TEST_VALUE -AsPlainText -Force }\n"
        "& $env:TEST_SCRIPT -SshHost fake -RemoteDir $env:TEST_REMOTE "
        "-Keys DISCORD_TOKEN -IncludeDiscordToken -NoRestart -SshExecutable $env:TEST_EXE\n",
        encoding="utf-8",
    )
    env = {
        **shell_env,
        "TEST_SH": SH,
        "TEST_EXE": str(exe),
        "TEST_VALUE": value,
        "TEST_REMOTE": remote,
        "TEST_SCRIPT": str(SCRIPT.parents[1] / "set-secrets.ps1"),
    }
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(wrapper)],
        env=env,
        check=True,
    )
    assert (tmp_path / ".env").read_text().strip() == ('DISCORD_TOKEN="$$ \\\\ \\" \' # & spaces"')
