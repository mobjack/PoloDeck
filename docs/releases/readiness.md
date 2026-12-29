# Release preparation — approval pending

Source stage: `286372a31d14e239db4e82dfe4072e0a06fc4d37`.
Prior production branch: `22599800a0d8d80bc660f2535a5d4ee1b7bb2079`.
This report does not authorize publication, deployment or a final version.

## Proposed scope and draft notes

**HQ/user scope decision: this release supports macOS and Linux only. Windows is deferred, not currently supported.** Windows code/regression CI is retained for future work; a dedicated test environment and complete Windows guide are backlog items. [Decision and backlog](https://app.notion.com/p/445041d1a9e981b1bc1bdce678fdc1bb). The long-term cross-platform charter objective is unchanged.

All 20 stage-only commits (55 changed files) are inventoried in stage-change-inventory.txt. Proposed scope: promote the full tested stage tree; HQ must approve it.

- Configure timeout rules per game day, including regulation/overtime pools and durations.
- Offer a 20-second shot-clock reset for eligible game-day rules.
- Display exclusions/penalties and player goals immediately on scoring rows.
- Prevent new entries for rolled players; record yellow/red cards and provide a command cheat sheet.
- Add game-day/game deletion controls.
- Clarify future ESP32 device support; this is not a hardware release. The full diff includes esp32/README.md documentation only, inherited from stage.
- Remediate production and development dependency findings; audit full build dependency trees.

Three forward migrations add timeout rules, shot-clock reset configuration and CARD_ISSUED. Existing fixture days retain CUSTOM, 2 full / 1 short timeout and disabled twenty-second reset.

Version proposal: `0.2.0`, assuming HQ confirms the previous delivered baseline is 0.1.x. New operator features and schema additions justify a pre-1.0 minor release. No existing local tags were found; prior published version/provenance is unverified. HQ must confirm version uniqueness against remote tags, GHCR and release history before approving a version. Do not use this proposal as an instruction to create a tag.

## Validation and recovery

Evidence is in evidence/; detailed transient logs and fixture dumps are under `/private/tmp/polodeck-release-evidence` on the preparing machine. These local paths are not durable release artifacts.

Both API/web Dockerfiles built with buildx --platform linux/amd64 and linux/arm64 --load, never --push. Architecture identities are recorded. Build gates run full audits at low severity, 17 API + 32 web tests, web lint and builds. The API lint command is a placeholder, not substantive lint validation.

Rehearsal used disposable PostgreSQL 16 databases and synthetic prior-schema data: a game day, game, score 2–1, player cap 1A, goal event and assigned device. Prior Prisma deployed prior migration history; a pg_dump was restored into a separate database with ON_ERROR_STOP. Selected data fingerprints matched before/after restore and after current migrations. This is representative fixture coverage, not a production-sized/customer-data trial or exhaustive field comparison.

CARD_ISSUED was then inserted. Prior Prisma failed reading it with “Value 'CARD_ISSUED' not found in enum 'GameEventType'”. Restoring the pre-upgrade backup into a fresh database restored selected data fingerprints and old-client event reads. Do not approve image-only rollback against the upgraded database. The old production Docker build fails current audit; the historical test harness omitted only its audit step in a disposable copy. That image is not a deployable or approved release artifact; verified artifacts from the actual prior deployment remain necessary for operational rollback (registry digests or independently tested local image archives).

### Operational recovery procedure for Q&R review

1. Identify and retain exact prior API/web image digests, configuration and secret storage; verify availability before upgrade. Stop application writers and device submissions for a maintenance window.
2. Run pg_dump of the prior database; record checksum, migration history and image digests. Independently restore it into an isolated database and verify representative records and prior-code behavior before proceeding.
3. Preserve the backup off-host. Apply forward migrations and new images; verify health, API, operator behavior and data integrity before reopening writes.
4. On rollback, stop writers again. Preserve an additional post-upgrade dump for investigation. Restore the verified PRE-upgrade dump into a NEW empty database/volume using psql -v ON_ERROR_STOP=1 (or pg_restore --exit-on-error for a custom-format dump). Never restore blindly over an occupied schema.
5. Point pinned prior images at that restored database/configuration; validate old-client reads, scores, devices and health before reopening access. Keep the upgraded database isolated for reconciliation. Any writes after the original backup are absent from the restored database and require explicit HQ/customer recovery-point acceptance and manual reconciliation.

The installer rollback command only selects old images and runs forward migrations. It does not restore a database or perform down migrations. Do not use it as the above recovery procedure. No supported down-migration path is asserted.

## Installer and publication review

Bash syntax/help, deployment Compose configuration, tar.gz and zip creation were checked. Bash lifecycle was exercised with a disposable project, local candidate images, pull interception and a loopback test port; this does not validate GHCR authentication/downloads or genuine previous published version rollback. Native Windows Docker Desktop lifecycle is not validated and is deferred outside this release scope. Windows PowerShell contract CI passed on candidate 0c00a675e4f5fd8916d9ec7a54cddb0593c62b27; this does not establish Windows support. Linux container execution is not a native macOS/Windows installation test.

The publication workflow triggers on v* tags and immediately publishes version and latest GHCR tags plus a GitHub release/installer bundles. It has contents:write and packages:write, no environment approval, no dependency on CI, and no branch/commit guard. It uses mutable action references/base images. No tag dry run was performed. Existing workflow artifact generation was inspected; bundle behavior was checked without executing publication steps. Docker CI push validation now names actual stage and prod-deck branches, replacing nonexistent main. Branch pushes/PRs do not match the v* publishing trigger.

## Safe publication checklist — not executed

- Q&R independently reviews exact candidate, full release scope, recovery evidence, both architectures and installer behavior; complete macOS/Linux installer and actual prior-image artifact availability checks. Windows is deferred by explicit HQ/user decision.
- HQ approves final scope/version, recovery point and operational rollback plan. Confirm license, image visibility, supported platforms, release notes and remote version uniqueness.
- Verify release credentials/permissions and registry namespace; adopt a protected release environment/manual approval and ensure only the approved production commit can be tagged before relying on automated controls. This is a recommendation, not a claim those protections exist.
- Merge only with explicit authorization; revalidate the exact prod-deck candidate and pin recorded source SHA. Confirm all required checks passed and no later unreviewed changes exist.
- Treat pushing the v* tag as the publication action requiring separate explicit authorization. The current workflow writes latest immediately and may partially publish before a later job fails; decide latest/partial-failure handling in advance.
- After authorized publication, verify both image manifests/digests, archives/version configuration, release notes and clean-machine install/upgrade. No publication or deployment has been performed by this preparation.

Readiness remains CONDITIONAL pending Q&R, HQ scope/version approval, proven actual prior image artifact availability and publication authorization/control decisions.

## Q&R follow-up

Rehearsal reruns now create unique evidence directories and label every container/network with that invocation’s ownership token. Cleanup queries matching labels and verifies ownership before removing resource IDs, including partial setup failures. No fixed-name cleanup remains. Evidence text has trailing whitespace/terminal blank lines normalized only; underlying recorded results are unchanged.

## Rollback artifact discovery and first-release recovery

Read-only checks: GitHub release list returned no releases; repository tags API returned an empty list; publish-containers.yml run history returned no runs. Container package enumeration returned HTTP 403 (credential lacks read:packages); anonymous manifest reads for both ghcr.io/mobjack/polodeck-api:latest and polodeck-web:latest were denied. Thus no prior published image digest could be verified. This does NOT prove private images do not exist. No registry credentials were changed and no images were pushed.

Eric confirmed this is an EXISTING installation with data to preserve. The first-release/no-existing-data alternative is not applicable to this rollout. Registry publication history does not change that classification.

Operational rollback requires the actual installation’s known-good API/web image artifacts, verified pre-upgrade backup and protected configuration. Published registry digests are one way to retain images; verified local artifacts from that exact deployment are another. The historical compatibility harness and this machine’s candidate images are not substitutes.

## Existing-installation information and required evidence

Repository documentation offers two deployment paths: setup/ builds from a Git checkout, while deploy/ pulls registry images. Neither documentation nor a prod-deck branch SHA establishes what Eric’s installation actually runs. The rehearsal production-schema baseline was synthetic; actual installed migration history must be checked before treating it as representative.

HQ/deployment owner must supply or authorize collection of the following, without posting secrets:

- Host OS/CPU architecture and Docker/Compose versions; deployment owner and agreed access method. Is the installation this workstation or another host? No live host access is assumed.
- Actual deployment path (setup/, deploy/, or custom), Compose project name, files/overrides and exact database service/volume or bind-mount mapping. Documentation’s default volume name must not be assumed.
- Running API/web/PostgreSQL container image IDs, RepoDigests if present, platform and version labels. Record the running container’s immutable image ID, not merely its configured tag: local tags may have been rebuilt since the container started. If source-built, record checkout SHA and whether local modifications exist; do not collect source secrets.
- Database PostgreSQL major version, applied Prisma migration names/checksums, database size and any external files/configuration needed for recovery. Supply a redacted configuration inventory; keep credentials in the owner’s approved secret store.
- Existing backup location, date, retention, encryption/access controls, off-host copy and last successful independent restore. A backup file’s existence alone is insufficient.
- Maintenance window, all writers/device clients to quiesce, acceptable downtime/recovery point, and approval for any post-backup data reconciliation. Do not infer permission to lose recorded games/events.

### Preserving locally built running images

After explicit authorization on the actual deployment, retain the immutable running API/web image IDs and associated platform/configuration metadata. Export those exact IDs with docker image save to protected archives (not a mutable tag assumed to match), record SHA-256 archive checksums, retain off-host copies, and load them on an isolated compatible Docker host. Verify loaded image IDs and run old-code health/data reads against a separately restored pre-upgrade database. Retain the required PostgreSQL version as well. Image archives do not include database volumes, bind-mounted files or secrets; preserve those through their own approved backup process. Do not prune/rebuild/recreate the source deployment before known-good artifacts are retained.

These archives may contain sensitive build-time material and require restricted handling. No export, backup, live inspection or host access was performed in this preparation step. If the actual running artifacts cannot be recovered or an independently restored database cannot be validated, deployment remains blocked. Registry read:packages access is not mandatory if an independently verified local-artifact recovery path is established.

The pre-upgrade backup must be taken from the actual installation at an approved consistent recovery point, restored into a fresh isolated database, and validated with those actual prior artifacts before migration is authorized. The tested CARD_ISSUED incompatibility still rules out assuming image-only rollback. Preserve both pre-upgrade recovery evidence and any later incident dump; rollback/reconciliation requires explicit recovery-point approval.

## Deferred Windows validation procedure — future support only

Preparing host is Darwin with Linux Docker tooling; pwsh is not installed. No Windows/Docker Desktop environment is connected. A Linux PowerShell container would not establish Windows PowerShell 5.1 behavior, Windows filesystem/encoding, Docker Desktop/WSL2 operation or firewall/device networking. No native Windows installer execution is claimed. HQ/user explicitly deferred Windows support for the current release. The following procedure is retained as future backlog, not a current release gate.

Minimum required Windows test on an isolated supported Windows machine with Docker Desktop Linux containers/WSL2:

1. Record Windows, Docker/Compose and PowerShell versions; exercise Windows PowerShell 5.1 and PowerShell 7 if advertised. Use a clean directory (including spaces/non-ASCII in one run), unique Compose project, loopback-only spare port and synthetic data. Never use a customer database.
2. Extract both installer archives, verify expected files and source/version. Syntax/help and missing-Docker/stopped-engine/invalid-command errors must fail clearly without changing existing installations.
3. Before publication, use a TEST COPY of compose.yml with locally loaded candidate images; intercept pull only in the harness and record this limitation. Run install; verify generated secret/environment, health/UI/API and migration success. Confirm exit-code propagation on forced migration and pull failures. After authorized publication, separately repeat against registry images by approved digests.
4. Enter representative data (including Unicode player/team names), run backup and verify the SQL file restores with psql ON_ERROR_STOP into a separate empty database with matching selected records. Specifically check Windows PowerShell Set-Content UTF-8/BOM/newline behavior and failed pg_dump handling; do not accept backup success based only on file existence.
5. Exercise start/stop/status, version-specific update, uninstall preserving the volume, and reinstall preserving data. Image rollback does not restore a database; validate the documented fresh-database recovery plan instead. A prior-version test requires verified prior approved images.
6. Simulate unavailable registry/invalid credentials, occupied port and health timeout. Confirm nonzero failure, preserved data and actionable errors. Clean only labeled test resources. Retain commands, logs, image digests and restore comparisons for Q&R.

HQ/user removed Windows validation as a current release gate by limiting this release to macOS/Linux. Future Windows support still requires an approved test environment and complete guide; no further Windows implementation is included in this scope decision.

## Refreshed architecture evidence

All four builds were rerun with --no-cache from an immutable git archive of 8115e3553e41aa78ba6a76a9e6ee7293c3c96691. build-summary.txt maps each image to platform, exact source, local config identity, exported manifest digest and retained full successful audit/test/build logs under evidence/architecture-builds/. Later candidate changes are documentation/evidence only; runtime source is unchanged. These are local build digests, not claims of GHCR publication or remote manifest availability.

## Windows contract CI follow-up

windows-installer.yml runs pull-request-triggered native Windows PowerShell 5.1 and PowerShell 7 contract tests on windows-2025, with contents:read only, no publication credentials, and no service startup. Each test creates a disposable path containing spaces/Unicode, builds/extracts ZIP and tar.gz bundles, parses the installer, mocks Docker/HTTP, verifies generated and preserved environment settings, argument forwarding, migration ordering, command/health failures, non-destructive uninstall and backup Unicode/failure handling. A separate step invokes actual Compose configuration validation without contacting a daemon. CI result must be checked for the exact candidate; adding a job is not a passing result.

Discovered installer fix: failed pg_dump previously left a .sql file containing partial output. Backups now write to a unique partial path and move to the final name only after success, cleaning the partial file on failure. This does not establish database restore correctness or Windows access-control guarantees.

Real Docker Desktop/WSL2 lifecycle, PostgreSQL restore with actual pg_dump output, firewall/device access and recovery against actual deployed artifacts remain future Windows-support gates, outside the current macOS/Linux release. Existing-installation data preservation requirements remain unchanged. No runtime image rebuild was repeated for these PowerShell-only changes.

Windows CI additionally exposed advanced PowerShell binding consuming Docker -d as -Debug. Invoke-Compose now forwards raw arguments; the contract test asserts the detached flag survives.
