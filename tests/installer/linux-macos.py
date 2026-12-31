#!/usr/bin/env python3
"""Regression tests for Bash installers; no containers are started."""
import errno
import json
import os
from pathlib import Path
import pty
import re
import stat
import select
import shutil
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
MENU = (
    "Bind address for API (:3000) and web-app (:8080) on this machine.\n"
    "  127.0.0.1 — localhost only (default)\n"
    "  0.0.0.0   — all interfaces (operator devices / ESP32-S3 displays on your pool LAN)\n"
    "\n"
)
PROMPT = b"Use LAN binding (0.0.0.0)? [y/N]"
ENV = dict(os.environ, POLODECK_SETUP_SKIP_START="1", COMPOSE_PROJECT_NAME="polodeck-installer-regression")
ENV.pop("POLODECK_BIND_ADDRESS", None)
ENV.pop("POSTGRES_PASSWORD", None)


def run(setup, command, answer=None, override=None, expected=0, extra_env=None):
    env = dict(ENV, **(extra_env or {}))
    if override is not None:
        env["POLODECK_BIND_ADDRESS"] = override
    args = ["bash", str(setup / "setup.sh"), command]
    if answer is None:
        result = subprocess.run(
            args, env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=15
        )
        assert result.returncode == expected, result.stdout + result.stderr
        return result.stdout + result.stderr

    # A real terminal exercises the same -t checks and read -p behavior as
    # an interactive install, rather than inadvertently testing CI mode.
    master, slave = pty.openpty()
    proc = subprocess.Popen(args, env=env, stdin=slave, stdout=slave, stderr=slave)
    os.close(slave)
    output = b""
    sent = False
    deadline = time.monotonic() + 15
    try:
        while time.monotonic() < deadline:
            readable, _, _ = select.select([master], [], [], 0.1)
            if not readable:
                if proc.poll() is not None:
                    break
                continue
            try:
                chunk = os.read(master, 4096)
            except OSError as exc:
                if exc.errno == errno.EIO:
                    break  # Linux PTYs report EIO when the slave closes.
                raise
            if not chunk:
                break
            output += chunk
            if PROMPT in output and not sent:
                os.write(master, answer.encode() + b"\n")
                sent = True
        proc.wait(timeout=max(1, deadline - time.monotonic()))
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        os.close(master)
    assert proc.returncode == expected, output.decode(errors="replace")
    assert sent == (override is None), output.decode(errors="replace")
    return output.decode(errors="replace")


def expected_env(template, address, password=None):
    if password is not None:
        template = template.replace("POSTGRES_PASSWORD=\n", f"POSTGRES_PASSWORD={password}\n")
    return template.replace(
        "POLODECK_BIND_ADDRESS=0.0.0.0", f"POLODECK_BIND_ADDRESS={address}"
    )


def generated_password(env_file, output=""):
    values = re.findall(r"^POSTGRES_PASSWORD=(.*)$", env_file.read_text(), re.M)
    assert len(values) == 1 and re.fullmatch(r"[A-Za-z0-9_-]{19}", values[0]), "Invalid generated password"
    assert stat.S_IMODE(env_file.stat().st_mode) == 0o600, "Environment file must be mode 600"
    assert values[0] not in output, "Password leaked to installer output"
    return values[0]


def validate_compose(directory, filename="docker-compose.yml", password=None):
    result = subprocess.run(
        [
            "docker", "compose", "-f", str(directory / filename),
            "--project-directory", str(directory), "--env-file", str(directory / ".env"),
            "config", "--format", "json",
        ],
        cwd=directory, env=ENV, check=True, timeout=30, capture_output=True, text=True,
    )
    services = json.loads(result.stdout)["services"]
    pg = services["postgres"]["environment"]
    api = services["polodeck-api"]["environment"]
    if password is not None:
        assert pg["POSTGRES_PASSWORD"] == password, "Postgres password differs from generated password"
        assert api["DATABASE_URL"] == f"postgresql://{pg['POSTGRES_USER']}:{password}@postgres:5432/{pg['POSTGRES_DB']}?schema=public", "API URL differs from generated password"


def executable(path, contents):
    path.write_text("#!/bin/sh\n" + contents + "\n")
    path.chmod(0o755)


def test_deploy(temp):
    deploy = Path(temp) / "deploy"
    deploy.mkdir()
    for path in ["install.sh", ".env.example", "compose.yml"]:
        shutil.copyfile(ROOT / "deploy" / path, deploy / path)
    mocks = Path(temp) / "deploy-mocks"
    mocks.mkdir()
    executable(mocks / "docker", 'case "$1 $2" in "volume ls") [ "${MOCK_VOLUME_QUERY_FAIL:-0}" = 0 ] || exit 1; printf "%s\\n" "${MOCK_VOLUME_LIST:-}";; esac\nexit 0')
    executable(mocks / "curl", "exit 0")
    env = dict(ENV, PATH=f"{mocks}:{ENV['PATH']}")
    env_file = deploy / ".env"

    def invoke(*args, expected=0, extra_env=None):
        result = subprocess.run(["bash", str(deploy / "install.sh"), *args], env=dict(env, **(extra_env or {})), capture_output=True, text=True, timeout=15)
        assert result.returncode == expected, result.stdout + result.stderr
        return result.stdout + result.stderr

    previous = set()
    for _ in range(3):
        output = invoke("install")
        password = generated_password(env_file, output)
        assert password not in previous, "Fresh deploy environments generated the same password"
        previous.add(password)
        validate_compose(deploy, "compose.yml", password)
        original = env_file.read_bytes()
        invoke("install")
        assert env_file.read_bytes() == original, "Reinstall changed environment"
        invoke("update", "v0.2.0")
        assert env_file.read_bytes() == original.replace(b"POLODECK_VERSION=latest", b"POLODECK_VERSION=0.2.0")
        assert generated_password(env_file) == password
        env_file.unlink()
    assert "restore" in invoke("install", expected=1, extra_env={"MOCK_VOLUME_LIST": ENV["COMPOSE_PROJECT_NAME"] + "_polodeck-postgres-data"})
    assert not env_file.exists()
    assert "cannot verify PostgreSQL data volume" in invoke("install", expected=1, extra_env={"MOCK_VOLUME_QUERY_FAIL": "1"})
    assert not env_file.exists()
    executable(mocks / "openssl", "exit 1")
    assert "generation failed" in invoke("install", expected=1)
    assert not env_file.exists()
    executable(mocks / "openssl", "printf 'invalid'")
    assert "generation failed" in invoke("install", expected=1)
    assert not env_file.exists()
    # Legacy deployed passwords survive even with a failing entropy generator.
    legacy = (deploy / ".env.example").read_text().replace("generated-by-installer", "a" * 48)
    env_file.write_text(legacy)
    invoke("install")
    assert env_file.read_text() == legacy
    # No lifecycle command can let the host password override the saved one.
    for override in ("external", ""):
        for args in [("install",), ("start",), ("update", "v0.3.0"), ("rollback", "v0.1.0"), ("stop",), ("status",), ("logs",), ("backup",), ("uninstall",)]:
            output = invoke(*args, expected=1, extra_env={"POSTGRES_PASSWORD": override})
            assert "unset POSTGRES_PASSWORD" in output
            assert env_file.read_text() == legacy


def main():
    with tempfile.TemporaryDirectory(prefix="polodeck-installer-test-") as temp:
        setup = Path(temp) / "setup"
        setup.mkdir()
        # Compose resolves build contexts relative to setup/.
        for path in ["setup.sh", ".env.example", "docker-compose.yml"]:
            shutil.copyfile(ROOT / "setup" / path, setup / path)
        (setup.parent / "api").mkdir()
        (setup.parent / "web-app").mkdir()
        env_file = setup / ".env"
        template = (setup / ".env.example").read_text()

        previous = set()
        for command, answer, selected in [
            ("install", "y", "0.0.0.0"),
            ("install", "n", "127.0.0.1"),
            ("config", "", "127.0.0.1"),
            ("config", "YES", "0.0.0.0"),
        ]:
            env_file.unlink(missing_ok=True)
            output = run(setup, command, answer)
            assert MENU.splitlines()[0] in output, output
            password = generated_password(env_file, output)
            assert password not in previous, "Fresh setup environments generated the same password"
            previous.add(password)
            assert env_file.read_text() == expected_env(template, selected, password)
            validate_compose(setup, password=password)
            first = env_file.read_bytes()
            run(setup, command, answer)
            assert env_file.read_bytes() == first

        env_file.unlink()
        output = run(setup, "install")
        password = generated_password(env_file, output)
        assert password not in previous
        assert env_file.read_text() == expected_env(template, "127.0.0.1", password)
        validate_compose(setup, password=password)
        run(setup, "install", override="0.0.0.0")
        assert env_file.read_text() == expected_env(template, "0.0.0.0", password)
        validate_compose(setup)
        run(setup, "config", answer="y", override="127.0.0.1")
        assert env_file.read_text() == expected_env(template, "127.0.0.1", password)
        validate_compose(setup)

        # The old script appended the menu again on every failed run.
        # Preserve unrelated settings while removing only exact legacy blocks.
        custom = template.replace("POSTGRES_DB=polodeck", "POSTGRES_DB=custom_db").replace("POSTGRES_PASSWORD=\n", "POSTGRES_PASSWORD=polodeck\n")
        custom += 'UNRELATED_SETTING="keep exactly"\n'
        corrupted = custom.replace(
            "POLODECK_BIND_ADDRESS=0.0.0.0\n",
            "POLODECK_BIND_ADDRESS=\n" + MENU + "0.0.0.0\n" + MENU + "127.0.0.1\n",
        )
        env_file.write_text(corrupted)
        run(setup, "install", "y")
        assert env_file.read_text() == custom
        validate_compose(setup)
        run(setup, "install", "y")
        assert env_file.read_text() == custom

        # A partially edited legacy block might contain user settings.
        # Refuse to rewrite that input, and leave the original intact.
        ambiguous = custom.replace(
            "POLODECK_BIND_ADDRESS=0.0.0.0\n",
            "POLODECK_BIND_ADDRESS=\n" + MENU.splitlines()[0] + "\nCUSTOM=keep\n",
        )
        env_file.write_text(ambiguous)
        output = run(setup, "config", override="0.0.0.0", expected=1)
        assert "original file unchanged" in output
        assert env_file.read_text() == ambiguous

        env_file.write_text(custom)
        output = run(setup, "config", override="0.0.0.0\nUNRELATED_SETTING=bad", expected=1)
        assert "must be a single-line value" in output
        assert env_file.read_text() == custom

        # Fresh configuration must fail safely when random generation fails or
        # the old DB volume still needs its original .env. Never leave a weak file.
        env_file.unlink()
        mocks = Path(temp) / "setup-mocks"
        mocks.mkdir()
        executable(mocks / "docker", 'case "$1 $2" in "volume ls") [ "${MOCK_VOLUME_QUERY_FAIL:-0}" = 0 ] || exit 1; printf "%s\\n" "${MOCK_VOLUME_LIST:-}";; esac\nexit 0')
        mock_env = {"PATH": f"{mocks}:{ENV['PATH']}"}
        assert "restore" in run(setup, "config", expected=1, extra_env=dict(mock_env, MOCK_VOLUME_LIST=ENV["COMPOSE_PROJECT_NAME"] + "_polodeck-postgres-data"))
        assert not env_file.exists()
        assert "cannot verify PostgreSQL data volume" in run(setup, "config", expected=1, extra_env=dict(mock_env, MOCK_VOLUME_QUERY_FAIL="1"))
        assert not env_file.exists()
        assert "unset POSTGRES_PASSWORD" in run(setup, "config", expected=1, extra_env=dict(mock_env, POSTGRES_PASSWORD="external"))
        assert not env_file.exists()
        executable(mocks / "openssl", "exit 1")
        assert "generation failed" in run(setup, "config", expected=1, extra_env=mock_env)
        assert not env_file.exists()
        executable(mocks / "openssl", "printf 'invalid'")
        assert "generation failed" in run(setup, "config", expected=1, extra_env=mock_env)
        assert not env_file.exists()
        env_file.write_text(custom)
        run(setup, "config", override="0.0.0.0", extra_env=mock_env)
        assert env_file.read_text() == custom
        # Existing environments can be configured without regenerating the secret,
        # but cannot allow host environment values to take precedence over the file.
        run(setup, "config", override="0.0.0.0", extra_env=dict(mock_env, MOCK_VOLUME_QUERY_FAIL="1"))
        assert env_file.read_text() == custom
        for override in ("external", ""):
            for command in ("config", "install", "start", "restart", "update", "up", "stop", "down", "migrate", "build", "logs", "restart-api"):
                output = run(setup, command, expected=1, extra_env=dict(mock_env, POSTGRES_PASSWORD=override))
                assert "unset POSTGRES_PASSWORD" in output
                assert env_file.read_text() == custom
        test_deploy(temp)

    print("Linux/macOS installer regression tests passed (Compose config + mocked deploy only; no services started).")


if __name__ == "__main__":
    main()
