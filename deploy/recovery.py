#!/usr/bin/env python3
"""Local-only PoloDeck recovery tooling (Python 3.9+, Docker Compose)."""
import argparse
import datetime as dt
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile
import uuid
from contextlib import contextmanager

FORMAT = "polodeck.set"
VERSION = 1
MAX_PAYLOAD = 2 * 1024**3
MAX_MANIFEST = 16 * 1024
CHUNK = 1024 * 1024


class RecoveryError(Exception):
    pass


def fail(message):
    raise RecoveryError(message)


def run(args, **kwargs):
    # SQL diagnostics can contain record values. Never relay them.
    try:
        return subprocess.run(args, check=True, stderr=subprocess.DEVNULL, **kwargs)
    except (OSError, subprocess.CalledProcessError):
        fail("Command failed: " + ("Docker/PostgreSQL" if args[0] == "docker" else args[0]))


def capture(args):
    return run(args, stdout=subprocess.PIPE, stdin=subprocess.DEVNULL, text=True).stdout.strip()


def copy_bounded(src, dst, limit=MAX_PAYLOAD):
    digest = hashlib.sha256()
    size = 0
    while True:
        block = src.read(CHUNK)
        if not block:
            return size, digest.hexdigest()
        size += len(block)
        if size > limit:
            fail("Backup exceeds the supported size limit.")
        digest.update(block)
        dst.write(block)


def private_directory(path, installation):
    installation = installation.resolve()
    path = path.expanduser().resolve()
    if path == installation or installation in path.parents:
        fail("Choose a backup directory outside the installation/checkout.")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.stat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        fail("Backup directory must be owned by you and private (chmod 700).")
    return path


class Stack:
    def __init__(self, directory, require_env=True):
        self.directory = directory.resolve()
        self.env = self.directory / ".env"
        self.compose_file = self.directory / ("compose.yml" if directory.name == "deploy" else "docker-compose.yml")
        self.installation = self.directory.parent
        self.compose = ["docker", "compose", "--project-directory", str(self.directory),
                        "-f", str(self.compose_file), "--env-file", str(self.env)]
        if any(key in os.environ for key in ("POSTGRES_USER", "POSTGRES_DB", "POSTGRES_PASSWORD",
                                              "COMPOSE_FILE", "COMPOSE_ENV_FILES")):
            fail("Unset exported PostgreSQL/Compose configuration overrides before recovery.")
        if self.env.is_symlink():
            fail("Refusing a symlinked installation .env.")
        if not self.env.is_file():
            if require_env:
                fail("Missing .env; use the matching installed PoloDeck configuration.")
            run(["docker", "info"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
            self.project = os.environ.get("COMPOSE_PROJECT_NAME",
                                          "polodeck" if directory.name == "deploy" else "deckserver")
            if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", self.project):
                fail("Invalid Compose project name.")
            return
        run(self.compose + ["config", "--quiet"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        # Never print resolved Compose configuration (contains credentials).
        cfg = json.loads(capture(self.compose + ["config", "--format", "json"]))
        self.project = cfg["name"]
        self.cfg = cfg

    def postgres_id(self):
        cid = capture(self.compose + ["ps", "-q", "postgres"])
        if not re.fullmatch(r"[0-9a-f]{12,64}", cid):
            fail("Exactly one running PoloDeck PostgreSQL container is required.")
        labels = json.loads(capture(["docker", "inspect", "--format",
                                     "{{json .Config.Labels}}", cid]))
        if (labels.get("com.docker.compose.project") != self.project
                or labels.get("com.docker.compose.service") != "postgres"
                or Path(labels.get("com.docker.compose.project.working_dir", "/")).resolve() != self.directory):
            fail("PostgreSQL container ownership does not match this installation.")
        return cid

    def pg(self, script, *args):
        return ["docker", "exec", "-i", self.postgres_id(), "sh", "-c", script, "sh", *args]

    def server_major(self):
        version = capture(self.pg('exec psql -XAtq -w -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SHOW server_version_num"'))
        if not version.isdigit() or int(version) // 10000 != 16:
            fail("Format v1 supports PostgreSQL 16 only.")
        return 16

    def psql(self, database, sql):
        return capture(self.pg('exec psql -XAtq -w -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$1" -c "$2"',
                               database, sql))

    def identity(self):
        values = capture(self.pg('printf "%s\\n%s\\n" "$POSTGRES_USER" "$POSTGRES_DB"')).splitlines()
        if len(values) != 2 or any(not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,40}", v) for v in values):
            fail("Recovery requires simple PostgreSQL user and database names.")
        if values[1] in ("postgres", "template0", "template1"):
            fail("Refusing to target a PostgreSQL system database.")
        return values

    def require_offline(self):
        # Do not stop a live application on behalf of the operator.
        ids = capture(self.compose + ["ps", "-a", "-q", "polodeck-api", "web-app"]).splitlines()
        for item in inspect_objects("container", ids):
            if item["State"]["Status"] not in ("exited", "created"):
                fail("Stop the PoloDeck API and web app after ending all games, then retry.")
        _, db = self.identity()
        if self.psql("postgres", f"SELECT count(*) FROM pg_stat_activity WHERE datname='{db}'") != "0":
            fail("Other database connections exist; close them before restore.")
        if self.psql(db, 'SELECT count(*) FROM public."Game" WHERE status=\'IN_PROGRESS\'') != "0":
            fail("An in-progress game exists; finish it before recovery.")

    def migration_fingerprint(self, db):
        # v1 is intentionally same-migration-level only. Do not downgrade
        # databases or apply new migrations as part of destructive recovery.
        return self.psql(db, """SELECT migration_name || ':' || checksum
            FROM public._prisma_migrations WHERE finished_at IS NOT NULL
            AND rolled_back_at IS NULL ORDER BY migration_name""")

    def validate_application(self, db):
        migrations = self.migration_fingerprint(db)
        if not migrations:
            fail("No completed PoloDeck migrations found.")
        if self.psql(db, """SELECT count(*) FROM public._prisma_migrations
                WHERE finished_at IS NULL AND rolled_back_at IS NULL""") != "0":
            fail("Database contains an incomplete migration.")
        tables = ("GameDay", "Game", "Score", "GameClock", "ShotClock", "GameEvent",
                  "Player", "PlayerExclusion", "TeamTimeoutState", "Device")
        counts = [self.psql(db, f'SELECT count(*) FROM public."{table}"') for table in tables]
        if any(not count.isdigit() for count in counts):
            fail("Unable to validate PoloDeck application tables.")
        if self.psql(db, 'SELECT count(*) FROM public."Game" WHERE status=\'IN_PROGRESS\'') != "0":
            fail("The archive contains an in-progress game; use an offline game backup.")
        return migrations, counts

    def dump(self):
        return self.pg('exec pg_dump -w -U "$POSTGRES_USER" -d "$POSTGRES_DB" --schema=public '
                       '--format=custom --no-owner --no-privileges --no-tablespaces')

    def verify_dump(self, path, encrypted):
        self.consume_dump(path, encrypted, self.pg('exec pg_restore --exit-on-error --file=/dev/null'))

    @staticmethod
    def consume_dump(path, encrypted, command):
        if not encrypted:
            with path.open("rb") as payload:
                run(command, stdin=payload, stdout=subprocess.DEVNULL)
            return
        # age opens the controlling terminal itself; passphrases never enter
        # this process, argv, env, or an on-disk plaintext staging file.
        age = subprocess.Popen(["age", "--decrypt", str(path)], stdout=subprocess.PIPE)
        try:
            with age.stdout:
                run(command, stdin=age.stdout, stdout=subprocess.DEVNULL)
            if age.wait():
                fail("Encrypted payload authentication failed.")
        finally:
            if age.poll() is None:
                age.kill()
                age.wait()


def require_age():
    if not shutil.which("age"):
        fail("Passphrase protection requires age on PATH. Install age; no plaintext fallback.")
    # age prompts on the controlling terminal, not stdin (which carries data).
    try:
        with open("/dev/tty", "rb"):
            pass
    except OSError:
        fail("Passphrase protection requires an interactive terminal.")


def write_payload(stack, path, encrypted):
    dump = subprocess.Popen(stack.dump(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    age = None
    try:
        src = dump.stdout
        if encrypted:
            age = subprocess.Popen(["age", "--passphrase"], stdin=src, stdout=subprocess.PIPE)
            src.close()
            src = age.stdout
        with src, path.open("xb") as target:
            size, checksum = copy_bounded(src, target)
            target.flush()
            os.fsync(target.fileno())
        if age is not None and age.wait():
            fail("Encryption failed; no plaintext backup was written.")
        if dump.wait() or not size:
            fail("PostgreSQL backup did not complete.")
        return size, checksum
    finally:
        for proc in (age, dump):
            if proc is not None and proc.poll() is None:
                proc.kill()
                proc.wait()


def parse_manifest(raw):
    def unique(pairs):
        values = {}
        for key, value in pairs:
            if key in values:
                fail("Duplicate manifest key.")
            values[key] = value
        return values
    m = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(m, dict) or set(m) != {
        "format", "version", "created_utc", "postgres_major", "dump_format",
        "protection", "payload_bytes", "payload_sha256"
    }:
        fail("Invalid archive manifest.")
    if (m["format"] != FORMAT or type(m["version"]) is not int or m["version"] != VERSION
            or type(m["postgres_major"]) is not int or m["postgres_major"] != 16
            or m["dump_format"] != "pg_dump-custom-public"
            or m["protection"] not in ("none", "age-scrypt")
            or type(m["payload_bytes"]) is not int or not 0 < m["payload_bytes"] <= MAX_PAYLOAD
            or not isinstance(m["payload_sha256"], str)
            or not re.fullmatch(r"[0-9a-f]{64}", m["payload_sha256"])
            or not isinstance(m["created_utc"], str)
            or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", m["created_utc"])):
        fail("Unsupported or invalid archive manifest.")
    return m


def read_archive(archive, payload):
    """Extract exactly two ordinary files by streaming; never extract paths."""
    if not archive.is_file() or archive.stat().st_size > MAX_PAYLOAD + 1024**2:
        fail("Missing or oversized .set file.")
    def exact(src, count):
        data = src.read(count)
        if len(data) != count:
            fail("Truncated archive.")
        return data

    def header(src):
        block = exact(src, 512)
        entry = tarfile.TarInfo.frombuf(block, "utf-8", "strict")
        if entry.type not in (tarfile.REGTYPE, tarfile.AREGTYPE) or entry.size < 0:
            fail("Unexpected archive entry.")
        return entry

    def padding(src, size):
        if any(exact(src, (-size) % 512)):
            fail("Invalid archive padding.")

    with gzip.open(archive, "rb") as compressed:
        entry = header(compressed)
        if entry.name != "manifest.json" or not 0 < entry.size <= MAX_MANIFEST:
            fail("Invalid archive manifest entry.")
        m = parse_manifest(exact(compressed, entry.size))
        padding(compressed, entry.size)
        entry = header(compressed)
        expected = "database.dump.age" if m["protection"] == "age-scrypt" else "database.dump"
        if entry.name != expected or entry.size != m["payload_bytes"]:
            fail("Invalid archive payload entry.")
        digest = hashlib.sha256()
        remaining = entry.size
        with payload.open("xb") as dst:
            while remaining:
                block = exact(compressed, min(remaining, CHUNK))
                dst.write(block)
                digest.update(block)
                remaining -= len(block)
        if digest.hexdigest() != m["payload_sha256"]:
            fail("Archive payload checksum mismatch.")
        padding(compressed, entry.size)
        if any(exact(compressed, 1024)):
            fail("Unexpected archive entry or missing end marker.")
        # Force gzip CRC/trailer validation and bound extra zero padding.
        trailing = compressed.read(10241)
        if len(trailing) > 10240 or any(trailing) or compressed.read(1):
            fail("Unexpected trailing archive data.")
    return m


def add_entry(tar, name, size, src):
    info = tarfile.TarInfo(name)
    info.size = size
    info.mode = 0o600
    tar.addfile(info, src)


def backup(stack, destination, encrypted):
    if encrypted:
        require_age()
    else:
        print("Warning: unencrypted .set files contain private application data.", file=sys.stderr)
    destination = private_directory(destination, stack.installation)
    major = stack.server_major()
    now = dt.datetime.now(dt.timezone.utc)
    filename = "polodeck-" + now.strftime("%Y%m%dT%H%M%SZ") + ".set"
    result = destination / filename
    with tempfile.TemporaryDirectory(prefix=".polodeck-", dir=destination) as tmp:
        tmp = Path(tmp)
        payload = tmp / "payload"
        size, checksum = write_payload(stack, payload, encrypted)
        manifest = {
            "format": FORMAT, "version": VERSION, "created_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "postgres_major": major, "dump_format": "pg_dump-custom-public",
            "protection": "age-scrypt" if encrypted else "none",
            "payload_bytes": size, "payload_sha256": checksum,
        }
        pending = tmp / "backup.set"
        raw = json.dumps(manifest, sort_keys=True).encode("utf-8")
        import io
        with tarfile.open(pending, "w:gz", format=tarfile.USTAR_FORMAT) as tar:
            add_entry(tar, "manifest.json", len(raw), io.BytesIO(raw))
            with payload.open("rb") as src:
                add_entry(tar, "database.dump.age" if encrypted else "database.dump", size, src)
        payload.unlink()
        with pending.open("rb") as stream:
            os.fsync(stream.fileno())
        # Reopen the actual archive, check integrity, and decode the full dump.
        read_archive(pending, payload)
        if encrypted:
            print("Re-enter the passphrase to verify the encrypted backup.", file=sys.stderr)
        stack.verify_dump(payload, encrypted)
        # Hard link publishes atomically without overwriting an existing backup.
        try:
            os.link(pending, result)
        except FileExistsError:
            fail("Backup filename already exists; wait one second and retry.")
    print("Verified backup written to " + str(result))
    return result


def restore(stack, archive, destination, encrypt_safety):
    # Input is always staged and validated before modifying the target DB.
    # This is an administrator-only CLI for trusted PoloDeck exports, not
    # a parser or sandbox for arbitrary third-party SQL programs.
    stack.require_offline()
    stack.server_major()
    user, db = stack.identity()
    expected_migrations, _ = stack.validate_application(db)
    destination = private_directory(destination, stack.installation)
    token = uuid.uuid4().hex[:16]
    staged = "pd_stage_" + token
    old = "pd_previous_" + token
    role = "pd_restore_" + token
    created_role = created_db = swapped = False
    with tempfile.TemporaryDirectory(prefix=".polodeck-restore-", dir=destination) as tmp:
        payload = Path(tmp) / "payload"
        manifest = read_archive(archive, payload)
        encrypted = manifest["protection"] == "age-scrypt"
        if encrypted or encrypt_safety:
            require_age()
        if encrypted:
            print("Enter the archive passphrase to authenticate and validate it.", file=sys.stderr)
        stack.verify_dump(payload, encrypted)
        print("RESTORE replaces ALL application records in the current PoloDeck database.")
        print("The API and web app must remain stopped until recovery finishes.")
        if input("Type RESTORE to continue: ") != "RESTORE":
            print("Cancelled; original database unchanged.")
            return
        # A protected input should not cause an unexpected plaintext safety
        # backup. Require encryption for that case, too.
        safety = backup(stack, destination, encrypt_safety or encrypted)
        try:
            stack.psql("postgres", f'CREATE ROLE "{role}" LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION')
            created_role = True
            stack.psql("postgres", f'CREATE DATABASE "{staged}" OWNER "{role}" TEMPLATE template0')
            created_db = True
            stack.psql(staged, "DROP SCHEMA public")
            # Restore via a restricted login, not the installation superuser.
            cmd = stack.pg('exec pg_restore -w --exit-on-error --single-transaction '
                           '--no-owner --no-privileges --no-tablespaces -U "$1" -d "$2"', role, staged)
            if encrypted:
                print("Enter the archive passphrase again to restore.", file=sys.stderr)
            stack.consume_dump(payload, encrypted, cmd)
            migrations, counts = stack.validate_application(staged)
            if migrations != expected_migrations:
                fail("Archive and installed database migration levels differ.")
            # Transfer staged object ownership to the freshly installed user.
            stack.psql(staged, f'REASSIGN OWNED BY "{role}" TO "{user}"')
            stack.psql("postgres", f'ALTER DATABASE "{staged}" OWNER TO "{user}"')
            stack.psql("postgres", f'DROP ROLE "{role}"')
            created_role = False
            stack.require_offline()
            # One database-name transaction: either both renames commit or
            # neither does. No forced disconnect or DROP of the old database.
            try:
                stack.psql("postgres", f'BEGIN; ALTER DATABASE "{db}" RENAME TO "{old}"; '
                           f'ALTER DATABASE "{staged}" RENAME TO "{db}"; COMMIT;')
            except BaseException:
                created_db = False
                print(f"Database rename outcome uncertain. Keep services stopped; inspect {db}, {staged}, {old}.",
                      file=sys.stderr)
                raise
            swapped = True
            created_db = False
            # Same physical staging database; confirm application tables and
            # migration identity after the rename before releasing maintenance.
            if stack.validate_application(db) != (migrations, counts):
                fail("Post-restore record validation failed.")
        except BaseException:
            if swapped:
                try:
                    stack.psql("postgres", f'BEGIN; ALTER DATABASE "{db}" RENAME TO "{staged}"; '
                               f'ALTER DATABASE "{old}" RENAME TO "{db}"; COMMIT;')
                    swapped = False
                    created_db = True
                except RecoveryError:
                    print(f"Manual recovery needed: original database retained as {old}; "
                          "keep services stopped.", file=sys.stderr)
            raise
        finally:
            # Never drop the previous database; only our staging name is eligible for cleanup.
            # Only this invocation's unique staging DB is eligible for cleanup.
            if created_db:
                try:
                    stack.psql("postgres", f'DROP DATABASE IF EXISTS "{staged}"')
                except RecoveryError:
                    print(f"Staging cleanup required for {staged}.", file=sys.stderr)
            if created_role:
                try:
                    stack.psql("postgres", f'DROP ROLE IF EXISTS "{role}"')
                except RecoveryError:
                    print(f"Staging role cleanup required for {role}.", file=sys.stderr)
        # Retain the original DB for operator-controlled rollback until health
        # and representative records can independently be checked.
        print(f"Restore validated. Original database retained as {old}.")
        print(f"Protective backup: {safety}")
        print("Start PoloDeck using the installer, verify health and representative records, then follow recovery documentation.")



def inspect_objects(kind, names):
    if not names:
        return []
    command = ["docker", "inspect"] if kind == "container" else ["docker", kind, "inspect"]
    return json.loads(capture(command + names))


def owned_resources(stack):
    # Never use prune or remove an object just because its name looks familiar.
    project_label = "com.docker.compose.project"
    label = f"label={project_label}={stack.project}"
    container_ids = capture(["docker", "ps", "-aq", "--filter", label]).splitlines()
    containers = inspect_objects("container", container_ids)
    owned_ids = {c["Id"] for c in containers}
    for container in containers:
        labels = container["Config"]["Labels"] or {}
        if (labels.get(project_label) != stack.project
                or labels.get("com.docker.compose.service") not in ("postgres", "polodeck-api", "web-app")
                or Path(labels.get("com.docker.compose.project.working_dir", "/")).resolve() != stack.directory):
            fail("A container with the project label belongs to another installation or unknown service.")
    names = {}
    for kind, logical in (("volume", "polodeck-postgres-data"),
                          ("network", "default" if stack.directory.name == "deploy" else "polodeck")):
        actual = f"{stack.project}_{logical}"
        all_names = capture(["docker", kind, "ls", "--format", "{{.Name}}"]).splitlines()
        labeled = capture(["docker", kind, "ls", "--filter", label, "--format", "{{.Name}}"]).splitlines()
        if set(labeled) - {actual}:
            fail("Unknown project-labeled " + kind + "; inspect resources manually.")
        if actual not in all_names:
            names[kind] = []
            continue
        item = inspect_objects(kind, [actual])[0]
        labels = item.get("Labels") or {}
        if labels.get(project_label) != stack.project or labels.get("com.docker.compose." + kind) != logical:
            fail("Expected " + kind + " exists without matching Compose ownership labels.")
        # Includes stopped containers; refuse deletion of resources shared
        # with any external container.
        attached = capture(["docker", "ps", "-aq", "--filter", f"{kind}={actual}"]).splitlines()
        for other in inspect_objects("container", attached):
            if other["Id"] not in owned_ids:
                fail("A project resource is attached to an unrelated container.")
        if kind == "network" and set((item.get("Containers") or {}).keys()) - owned_ids:
            fail("The project network has unrelated endpoints.")
        names[kind] = [actual]
    return sorted(owned_ids), names["network"], names["volume"]


def uninstall(stack, destination):
    resources = owned_resources(stack)
    print(f"PoloDeck project: {stack.project} ({stack.directory})")
    print("Full uninstall removes project containers, network, database volume and generated .env.")
    print("This permanently deletes all game data, including retained recovery databases.")
    print("Source files, external backups, Docker and other projects are preserved.")
    answer = input("Create a verified .set backup first? [Y/n/cancel] ").strip().lower()
    if answer in ("", "y", "yes"):
        encryption = input("Protect the backup with a passphrase? [y/N/cancel] ").strip().lower()
        if encryption not in ("", "n", "no", "y", "yes"):
            print("Cancelled; no installation data removed.")
            return
        # No destructive action when the requested backup cannot complete.
        stack.require_offline()
        backup(stack, destination, encryption in ("y", "yes"))
        stack.require_offline()
    elif answer not in ("n", "no"):
        print("Cancelled; no installation data removed.")
        return
    if input(f"Type UNINSTALL {stack.project} to permanently remove this installation: ") != f"UNINSTALL {stack.project}":
        print("Cancelled; no installation data removed.")
        return
    if owned_resources(stack) != resources:
        fail("Project resources changed during confirmation; retry to review the new state.")
    containers, networks, volumes = resources
    # Stop gracefully; never force-delete another resource to resolve errors.
    if containers:
        run(["docker", "stop", *containers], stdout=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        run(["docker", "rm", *containers], stdout=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    for name in networks:
        run(["docker", "network", "rm", name], stdout=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    for name in volumes:
        run(["docker", "volume", "rm", name], stdout=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    if owned_resources(stack) != ([], [], []):
        fail("Some project resources remain; configuration preserved. Retry after inspection.")
    # Keep matching .env until Docker removal is confirmed. Do not follow
    # symlinks or remove templates, checkout or user files.
    if stack.env.is_symlink():
        fail("Generated .env is a symlink; remove it manually if appropriate.")
    stack.env.unlink(missing_ok=True)
    print("Uninstall complete. External backups were preserved.")



@contextmanager
def maintenance_lock(directory):
    lock = directory / ".recovery.lock"
    try:
        lock.mkdir(mode=0o700)
    except FileExistsError:
        fail("Another recovery operation is active (or left a lock after interruption).")
    try:
        yield
    finally:
        lock.rmdir()


def main():
    os.umask(0o077)
    def interrupted(_signum, _frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupted)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--installation", type=Path, required=True)
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("backup", help="Create and verify a portable .set archive")
    b.add_argument("--directory", type=Path, default=Path.home() / "PoloDeck-backups")
    b.add_argument("--encrypt", action="store_true")
    r = sub.add_parser("restore", help="Restore a trusted .set into an initialized, offline installation")
    r.add_argument("archive", type=Path)
    r.add_argument("--directory", type=Path, default=Path.home() / "PoloDeck-backups")
    r.add_argument("--encrypt-safety", action="store_true")
    u = sub.add_parser("uninstall", help="Permanently remove an installation after confirmation")
    u.add_argument("--directory", type=Path, default=Path.home() / "PoloDeck-backups")
    args = parser.parse_args()
    with maintenance_lock(args.installation.resolve()):
        stack = Stack(args.installation, require_env=args.command != "uninstall")
        if args.command == "backup":
            backup(stack, args.directory, args.encrypt)
        elif args.command == "restore":
            restore(stack, args.archive, args.directory, args.encrypt_safety)
        elif args.command == "uninstall":
            uninstall(stack, args.directory)


if __name__ == "__main__":
    try:
        main()
    except (RecoveryError, OSError, ValueError, TypeError, KeyError, tarfile.TarError, UnicodeError, EOFError, KeyboardInterrupt) as exc:
        print("Recovery stopped: " + (str(exc) if isinstance(exc, RecoveryError) else type(exc).__name__),
              file=sys.stderr)
        sys.exit(1)
