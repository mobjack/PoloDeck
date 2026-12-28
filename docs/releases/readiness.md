# Release preparation — approval pending

Source stage: `286372a31d14e239db4e82dfe4072e0a06fc4d37`.
Prior production branch: `22599800a0d8d80bc660f2535a5d4ee1b7bb2079`.
This report does not authorize publication, deployment or a final version.

## Proposed scope and draft notes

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

CARD_ISSUED was then inserted. Prior Prisma failed reading it with “Value 'CARD_ISSUED' not found in enum 'GameEventType'”. Restoring the pre-upgrade backup into a fresh database restored selected data fingerprints and old-client event reads. Do not approve image-only rollback against the upgraded database. The old production Docker build fails current audit; the historical test harness omitted only its audit step in a disposable copy. That image is not a deployable or approved release artifact; verified prior published images/digests remain necessary for operational rollback.

### Operational recovery procedure for Q&R review

1. Identify and retain exact prior API/web image digests, configuration and secret storage; verify availability before upgrade. Stop application writers and device submissions for a maintenance window.
2. Run pg_dump of the prior database; record checksum, migration history and image digests. Independently restore it into an isolated database and verify representative records and prior-code behavior before proceeding.
3. Preserve the backup off-host. Apply forward migrations and new images; verify health, API, operator behavior and data integrity before reopening writes.
4. On rollback, stop writers again. Preserve an additional post-upgrade dump for investigation. Restore the verified PRE-upgrade dump into a NEW empty database/volume using psql -v ON_ERROR_STOP=1 (or pg_restore --exit-on-error for a custom-format dump). Never restore blindly over an occupied schema.
5. Point pinned prior images at that restored database/configuration; validate old-client reads, scores, devices and health before reopening access. Keep the upgraded database isolated for reconciliation. Any writes after the original backup are absent from the restored database and require explicit HQ/customer recovery-point acceptance and manual reconciliation.

The installer rollback command only selects old images and runs forward migrations. It does not restore a database or perform down migrations. Do not use it as the above recovery procedure. No supported down-migration path is asserted.

## Installer and publication review

Bash syntax/help, deployment Compose configuration, tar.gz and zip creation were checked. Bash lifecycle was exercised with a disposable project, local candidate images, pull interception and a loopback test port; this does not validate GHCR authentication/downloads or genuine previous published version rollback. PowerShell/Windows execution is unavailable on this host and remains a Q&R gate. Linux container execution is not a native macOS/Windows installation test.

The publication workflow triggers on v* tags and immediately publishes version and latest GHCR tags plus a GitHub release/installer bundles. It has contents:write and packages:write, no environment approval, no dependency on CI, and no branch/commit guard. It uses mutable action references/base images. No tag dry run was performed. Existing workflow artifact generation was inspected; bundle behavior was checked without executing publication steps. Docker CI push validation now names actual stage and prod-deck branches, replacing nonexistent main. Branch pushes/PRs do not match the v* publishing trigger.

## Safe publication checklist — not executed

- Q&R independently reviews exact candidate, full release scope, recovery evidence, both architectures and installer behavior; complete Windows/PowerShell and actual prior-image availability checks.
- HQ approves final scope/version, recovery point and operational rollback plan. Confirm license, image visibility, supported platforms, release notes and remote version uniqueness.
- Verify release credentials/permissions and registry namespace; adopt a protected release environment/manual approval and ensure only the approved production commit can be tagged before relying on automated controls. This is a recommendation, not a claim those protections exist.
- Merge only with explicit authorization; revalidate the exact prod-deck candidate and pin recorded source SHA. Confirm all required checks passed and no later unreviewed changes exist.
- Treat pushing the v* tag as the publication action requiring separate explicit authorization. The current workflow writes latest immediately and may partially publish before a later job fails; decide latest/partial-failure handling in advance.
- After authorized publication, verify both image manifests/digests, archives/version configuration, release notes and clean-machine install/upgrade. No publication or deployment has been performed by this preparation.

Readiness remains CONDITIONAL pending Q&R, HQ scope/version approval, Windows validation, proven prior image availability and publication authorization/control decisions.

## Q&R follow-up

Rehearsal reruns now create unique evidence directories and label every container/network with that invocation’s ownership token. Cleanup queries matching labels and verifies ownership before removing resource IDs, including partial setup failures. No fixed-name cleanup remains. Evidence text has trailing whitespace/terminal blank lines normalized only; underlying recorded results are unchanged.
