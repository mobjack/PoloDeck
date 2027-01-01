#!/usr/bin/env python3
"""Destructive end-to-end test ONLY for the disposable GitHub Actions stack."""
import os
from pathlib import Path
import subprocess
import tempfile
import time
import uuid

if os.getenv("GITHUB_ACTIONS") != "true" or os.getenv("CI") != "true":
    raise SystemExit("Refusing destructive CI test outside GitHub Actions.")

root = Path(__file__).resolve().parents[2]
os.chdir(root)
compose = ["docker", "compose", "-f", "setup/docker-compose.yml", "--project-directory", "setup"]
env_file = root / "setup/.env"
token = "recovery-sentinel-" + uuid.uuid4().hex[:12]


def run(args, *, data=None, want=0, capture=False):
    result = subprocess.run(args, input=data, text=True, stdout=subprocess.PIPE if capture else None,
                            stderr=subprocess.PIPE if capture else None)
    assert (result.returncode == 0) == (want == 0), f"Unexpected command result: {args[0]}"
    return result.stdout.strip() if capture else None


def sql(text):
    return run(compose + ["exec", "-T", "postgres", "psql", "-XAtq", "-v", "ON_ERROR_STOP=1",
                          "-U", "polodeck", "-d", "polodeck", "-c", text], capture=True)


def password():
    return next(line.split("=", 1)[1] for line in env_file.read_text().splitlines()
                if line.startswith("POSTGRES_PASSWORD="))


def health():
    for _ in range(30):
        if subprocess.run(["curl", "-fsS", "http://127.0.0.1:8080/health"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
            return
        time.sleep(2)
    raise AssertionError("PoloDeck did not become healthy")


with tempfile.TemporaryDirectory(prefix="polodeck-ci-recovery-") as tmp:
    dest = Path(tmp)
    run(compose + ["stop", "web-app", "polodeck-api"])
    sql("""INSERT INTO public."Game" (id,"homeTeamName","awayTeamName","totalPeriods","updatedAt")
        VALUES ('recovery-fixture','Blue','White',4,now())""")
    run(["setup/backup.sh", "--directory", tmp])
    archive = str(next(dest.glob("*.set")))
    sql("""UPDATE public."Game" SET "homeTeamName"='Changed' WHERE id='recovery-fixture'""")
    run(["setup/restore.sh", archive, "--directory", tmp], data="cancel\n")
    assert sql("""SELECT "homeTeamName" FROM public."Game" WHERE id='recovery-fixture'""") == "Changed"
    corrupt = dest / "corrupt.set"
    corrupt.write_bytes(b"not an archive")
    run(["setup/restore.sh", str(corrupt), "--directory", tmp], data="RESTORE\n", want=1)
    assert sql("""SELECT "homeTeamName" FROM public."Game" WHERE id='recovery-fixture'""") == "Changed"
    time.sleep(1.1)
    run(["setup/restore.sh", archive, "--directory", tmp], data="RESTORE\n")
    assert sql("""SELECT "homeTeamName" FROM public."Game" WHERE id='recovery-fixture'""") == "Blue"
    old = password()
    run(["setup/uninstall.sh", "--directory", tmp], data="n\ncancel\n")
    assert env_file.exists()
    assert sql("""SELECT "homeTeamName" FROM public."Game" WHERE id='recovery-fixture'""") == "Blue"
    # Unrelated objects must survive the uninstall.
    run(["docker", "volume", "create", token])
    run(["docker", "network", "create", token])
    try:
        run(["docker", "run", "-d", "--name", token, "--network", token,
             "-v", token + ":/sentinel", "postgres:16-alpine", "sleep", "300"])
        time.sleep(1.1)
        run(["setup/uninstall.sh", "--directory", tmp], data="y\nn\nUNINSTALL deckserver\n")
        assert not env_file.exists()
        run(["docker", "inspect", token], capture=True)
        run(["docker", "network", "inspect", token], capture=True)
        run(["docker", "volume", "inspect", token], capture=True)
        run(["setup/uninstall.sh", "--directory", tmp], data="n\nUNINSTALL deckserver\n")
        run(["setup/setup.sh", "config"])
        assert len(password()) == 19 and password() != old
        run(compose + ["up", "-d", "postgres"])
        run(compose + ["run", "--rm", "polodeck-api", "npx", "prisma", "migrate", "deploy"])
        time.sleep(1.1)
        run(["setup/restore.sh", archive, "--directory", tmp], data="RESTORE\n")
        assert sql("""SELECT "homeTeamName" FROM public."Game" WHERE id='recovery-fixture'""") == "Blue"
        run(compose + ["up", "-d"])
        health()
        run(["curl", "-fsS", "http://127.0.0.1:8080/api/games"], capture=True)
    finally:
        subprocess.run(["docker", "rm", "-f", token], stdout=subprocess.DEVNULL)
        subprocess.run(["docker", "network", "rm", token], stdout=subprocess.DEVNULL)
        subprocess.run(["docker", "volume", "rm", token], stdout=subprocess.DEVNULL)
print("Recovery CI round-trip passed.")
