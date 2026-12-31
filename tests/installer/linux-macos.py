#!/usr/bin/env python3
"""Regression tests for setup.sh's bind prompt; no containers are started."""
import errno
import os
from pathlib import Path
import pty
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
ENV = dict(os.environ, POLODECK_SETUP_SKIP_START="1")
ENV.pop("POLODECK_BIND_ADDRESS", None)


def run(setup, command, answer=None, override=None, expected=0):
    env = dict(ENV)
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


def expected_env(template, address):
    return template.replace(
        "POLODECK_BIND_ADDRESS=0.0.0.0", f"POLODECK_BIND_ADDRESS={address}"
    )


def validate_compose(setup):
    subprocess.run(
        [
            "docker", "compose", "-f", str(setup / "docker-compose.yml"),
            "--project-directory", str(setup), "config", "--quiet",
        ],
        cwd=setup, env=ENV, check=True, timeout=30,
    )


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

        for command, answer, selected in [
            ("install", "y", "0.0.0.0"),
            ("install", "n", "127.0.0.1"),
            ("config", "", "127.0.0.1"),
            ("config", "YES", "0.0.0.0"),
        ]:
            env_file.unlink(missing_ok=True)
            output = run(setup, command, answer)
            assert MENU.splitlines()[0] in output, output
            assert env_file.read_text() == expected_env(template, selected)
            validate_compose(setup)
            first = env_file.read_bytes()
            run(setup, command, answer)
            assert env_file.read_bytes() == first

        env_file.unlink()
        run(setup, "install")
        assert env_file.read_text() == expected_env(template, "127.0.0.1")
        validate_compose(setup)
        run(setup, "install", override="0.0.0.0")
        assert env_file.read_text() == expected_env(template, "0.0.0.0")
        validate_compose(setup)
        run(setup, "config", answer="y", override="127.0.0.1")
        assert env_file.read_text() == expected_env(template, "127.0.0.1")
        validate_compose(setup)

        # The old script appended the menu again on every failed run.
        # Preserve unrelated settings while removing only exact legacy blocks.
        custom = template.replace("POSTGRES_DB=polodeck", "POSTGRES_DB=custom_db")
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

    print("Linux/macOS installer regression tests passed (Compose config only, no services started).")


if __name__ == "__main__":
    main()
