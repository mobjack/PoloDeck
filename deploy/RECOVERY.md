# Local PoloDeck backup, restore and uninstall (macOS/Linux)

These are local administrator commands, not remote HTTP endpoints. Docker access is privileged. No cloud service is used. **Do not run them on a live pool deck.** The API currently has no administrator authentication; web backup/restore is intentionally unavailable pending HQ&P authorization of an authentication prerequisite.

## Prerequisites and backup destination

Docker Desktop/Engine with Compose, Bash and Python 3.9 or newer are required for recovery. Optional passphrase protection requires the [age](https://github.com/FiloSottile/age) CLI on PATH (for example, install age using your operating system's trusted package manager). An interactive controlling terminal is required for age passphrase prompts. No password or passphrase is accepted as a command argument or environment variable. Enter a nonempty passphrase at the terminal and retain it securely; lost passphrases cannot be recovered.

For a source checkout, run the corresponding `setup/backup.sh`, `setup/restore.sh` and `setup/uninstall.sh`. For a packaged deployment, use `deploy/backup.sh`, `deploy/restore.sh` and `deploy/uninstall.sh`, or the existing install helper's backup/uninstall commands. The packaged release includes the common Python implementation in deploy/.

```bash
./deploy/backup.sh
./deploy/backup.sh --encrypt
./deploy/backup.sh --directory "$HOME/PrivateRecovery"
```

Default destination: `$HOME/PoloDeck-backups`, separate from the checkout or packaged installation. The destination must be owner-only, mode 700, and files are created with mode 600. An unencrypted backup contains private application data; protect it like the live database. The backup can contain games, rosters, events, devices, clock settings, and other application records. A backup is a transaction-consistent PostgreSQL logical snapshot, not a copy of the live database volume. Data committed after the snapshot is not included. Keep backups outside the installation and copy verified archives to separate storage.

### Format v1

The single file `polodeck-YYYYMMDDTHHMMSSZ.set` is a gzip-compressed USTAR archive with precisely two regular files in this order:

1. `manifest.json`: UTF-8 JSON with format `polodeck.set`, version 1, UTC creation time, PostgreSQL major 16, dump format `pg_dump-custom-public`, protection (`none` or `age-scrypt`), payload byte length, and lowercase SHA-256 of stored payload.
2. `database.dump` (unencrypted custom-format pg_dump of the public schema), or `database.dump.age` (the same dump encrypted using age's passphrase format, authenticated with age's native encryption and scrypt key derivation). The encryption covers the database payload, not the non-sensitive manifest. The manifest checksum is corruption detection, not a signature or source-authentication mechanism.

The dump includes the public schema, its records and Prisma migration history. It does not include PostgreSQL roles/passwords, `.env`, host secrets, Docker volumes, system configuration, or files outside the database. Ownership and permissions are not restored from the old installation. Restores require PostgreSQL 16 and identical completed Prisma migration names/checksums in the target installation; install the matching PoloDeck version first. Cross-version migration during restore is not currently supported.

Archive validation refuses unexpected entries, links, traversal, duplicate/oversized manifests, wrong payload names, unsupported versions, corruption, and payloads over 2 GiB. Encrypted records are streamed through age without a plaintext staging file. Both modes verify archive readability and decode the database dump before publishing a private file atomically without overwriting an existing filename. Keep enough free space for the archive, temporary payload and, for restoration, the staging database and protective backup. Disk failures stop the operation. After forced termination (e.g. power failure/SIGKILL), inspect and remove only abandoned private `.polodeck-*` directories once you are certain no recovery process is running. Remove an abandoned `.recovery.lock` only after confirming no installer/recovery command is active.

## Restore into an existing or freshly installed database

1. Install the matching PoloDeck release. For a replacement system, let setup generate a new database credential and run migrations. Do not copy the old installation's .env to a fresh database.
2. Finish all games and stop only the application services, leaving PostgreSQL running:

   ```bash
   docker compose -f deploy/compose.yml stop web-app polodeck-api
   # Source checkout instead:
   # docker compose -f setup/docker-compose.yml stop web-app polodeck-api
   ```

3. Use only a trusted archive created by your own PoloDeck installation. Never restore third-party, downloaded, or unknown-origin database archives: PostgreSQL dumps may contain executable database definitions and may consume substantial disk/CPU resources even when the outer archive is valid.
4. Run:

   ```bash
   ./deploy/restore.sh "$HOME/PoloDeck-backups/polodeck-20270101T120000Z.set"
   # Optional: --encrypt-safety for an unencrypted input
   ```

   An encrypted input requires a passphrase to validate and another prompt to perform restoration; the independent protective backup is also encrypted. Review the replacement warning and type RESTORE exactly to proceed. A cancelled or failed validation does not modify the target database. Restore refuses active games, active API/web containers and other active database connections. Do not use direct Docker or database commands concurrently; the installer/recovery lock coordinates supported maintenance scripts only.

5. The script verifies the safety backup, restores into a new staging database as a restricted temporary database login, validates migration history and counts of application tables, transfers ownership to the current installation user, and exchanges database names in one PostgreSQL transaction. The previous database is deliberately retained as `pd_previous_<id>`. It prints the retained database name. If swap outcome is uncertain, leave services stopped and inspect the named databases before taking further action.
6. Start the application via `./deploy/install.sh start` (or `./setup/setup.sh start`) and verify health, game list, representative records/rosters/events, and device assignments. The prior database and verified safety backup remain available. Health confirmation is currently an operator step, not an automated condition of the CLI's success.

If validation after restart fails, stop the app again and restore the verified safety archive (the same workflow) or have a PostgreSQL administrator perform a controlled transactional database-name rollback using the retained previous database; never drop the active database to attempt rollback. After successful acceptance, a PostgreSQL administrator may remove the precisely identified retained database after verifying the safety archive and original/new record counts. It consumes space until then. The full uninstaller removes the entire PoloDeck-owned volume, including retained databases. Uncertain/interrupted restores require inspection of the printed staging/previous names before starting the app.

## Full uninstall (irreversible)

```bash
./deploy/uninstall.sh
# Source checkout: ./setup/uninstall.sh
```

The script inventories expected Compose labels, services, volume and network; refuses unknown or foreign resources; and warns about the irreversible scope. For a backup, finish games and stop application services with PostgreSQL running as above. Choose whether to make a .set backup and whether to protect it. A requested backup must succeed before removal. Type the displayed UNINSTALL project-name phrase exactly. Cancelling preserves installation data (an already completed requested backup is retained).

Full uninstall removes the selected installation's running or stopped containers, project network, owned database volume and generated .env, preserving Docker, images, the source/package files, external backups and unrelated resources. It does not use Docker prune. It can be repeated if resources are already gone, and it retains .env on incomplete Docker cleanup. Partial installations with no .env can be removed with explicit confirmation and no backup; if you need a backup, recover the matching configuration and start PostgreSQL first. If ownership cannot be established, do not manually remove a similarly named volume without determining its owner. Do not run competing Compose commands during uninstall.

**Changed behavior:** the old packaged `install.sh uninstall` command previously retained the database volume. It now invokes the full interactive uninstaller. Use `./deploy/install.sh down` for the old non-destructive behavior.

## Engineering validation and release status

This is a draft engineering candidate. UI authorization, independent Q&R, Linux and protected-passphrase end-to-end validation, adversarial SQL/resource-exhaustion tests, and interrupted/failed swap recovery testing remain outstanding. The archive validation tests and disposable CI round-trip do not establish safety for arbitrary PostgreSQL dumps. Do not promote to production pending acceptance.
