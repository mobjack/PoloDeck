# PoloDeck Docker deployment

This is the customer-facing installation path. It pulls versioned Linux containers and does not install Node.js,
PostgreSQL, or application dependencies on the host.

**Current release support: macOS and Linux only.** Prerequisites: Docker Desktop on macOS, or Docker Engine plus the Compose plugin on Linux, and OpenSSL (`openssl` on PATH) for initial password generation.

Windows scripts may be included in both ZIP and tar.gz bundles for future development; inclusion is not a Windows support claim. Windows installation remains deferred pending a dedicated test environment and complete guide. See [Windows backlog](../docs/releases/windows-deferred.md).

```bash
# macOS / Linux
./deploy/install.sh install
```

The Bash installer creates `deploy/.env` with a cryptographically random, 19-character database password and mode `600` on first use, pulls the selected images, applies database migrations, and exposes the UI on
port 8080. The PostgreSQL port is not published to the host. Data lives in the named Docker volume
`polodeck_polodeck-postgres-data` and is preserved by the non-destructive `./deploy/install.sh down` command. Full uninstall is destructive and requires explicit confirmation.

The saved credential is used by both PostgreSQL and the API, never printed, and preserved across install, update, and rollback. Back up `deploy/.env` securely alongside database backups; do not delete it or replace the password while retaining the old database volume. If the installer detects that the volume exists but `.env` is missing, restore the matching backup before continuing. The installer refuses to create a new file when Docker cannot confirm that the expected volume is absent. All operational installer commands reject an exported `POSTGRES_PASSWORD` (even an empty one) to prevent Compose overriding the saved password. Run `unset POSTGRES_PASSWORD` before retrying.

Use a release number to pin, upgrade, or roll back:

```bash
./deploy/install.sh update 0.2.0
./deploy/install.sh rollback 0.1.0
./deploy/install.sh backup
```

For local portable .set backups, restoration onto a newly installed database, and full uninstall, see [Recovery and uninstall](RECOVERY.md). Recovery requires Python 3.9+ and optional age for passphrase protection.

The retained PowerShell helper and its mocked regression CI are experimental; do not use them as a supported installation path for this release.
