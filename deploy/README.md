# PoloDeck Docker deployment

This is the customer-facing installation path. It pulls versioned Linux containers and does not install Node.js,
PostgreSQL, or application dependencies on the host.

**Current release support: macOS and Linux only.** Prerequisite: Docker Desktop on macOS, or Docker Engine plus the Compose plugin on Linux.

Windows scripts may be included in both ZIP and tar.gz bundles for future development; inclusion is not a Windows support claim. Windows installation remains deferred pending a dedicated test environment and complete guide. See [Windows backlog](../docs/releases/windows-deferred.md).

```bash
# macOS / Linux
./deploy/install.sh install
```

The installers generate `deploy/.env`, pull the selected images, apply database migrations, and expose the UI on
port 8080. The PostgreSQL port is not published to the host. Data lives in the named Docker volume
`polodeck_polodeck-postgres-data` and is preserved by the normal uninstall command.

Use a release number to pin, upgrade, or roll back:

```bash
./deploy/install.sh update 0.2.0
./deploy/install.sh rollback 0.1.0
./deploy/install.sh backup
```

The retained PowerShell helper and its mocked regression CI are experimental; do not use them as a supported installation path for this release.
