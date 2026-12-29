# Windows support — deferred backlog

Current release: macOS and Linux only. Eric explicitly deferred Windows while a dedicated test environment is established. The long-term charter objective remains Mac, Windows and Linux.

Decision/source: [https://app.notion.com/p/445041d1a9e981b1bc1bdce678fdc1bb](https://app.notion.com/p/445041d1a9e981b1bc1bdce678fdc1bb).

Retain install.ps1, setup.ps1, the draft Windows setup notes and Windows PowerShell 5.1/7 regression CI. Passing mocked contracts and daemonless Compose configuration does not make Windows supported. Installer archives may contain this retained code; archive format is not a platform-support declaration.

Before proposing Windows support:

- Establish an isolated Windows test environment with Docker Desktop/WSL2 and representative networking.
- Validate actual install/update/uninstall, failures, persistent data, backup/restore, firewall and device connectivity using authorized test data and verified image artifacts.
- Produce a complete Windows-specific guide: prerequisites, supported versions, Docker/WSL setup, execution policy, paths/encoding, configuration, networking/firewall, upgrades, data recovery and troubleshooting.
- Obtain independent Q&R validation and HQ support-scope approval.

Existing-installation data preservation, verified deployed image artifacts, real pre-upgrade backup/restore evidence and recovery-point approval remain current release requirements. Deferring Windows does not waive them.
