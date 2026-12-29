# PoloDeck setup on Windows — deferred draft

Windows is **not supported in the current release**. These retained instructions are an unvalidated draft for future work, not a supported installation guide. macOS/Linux are the current release targets. A dedicated Windows test environment and complete Windows-specific guide are required before support is reconsidered. See [Windows backlog](../docs/releases/windows-deferred.md).

## Prerequisites

- **Windows 10/11** (64-bit).
- **Docker Desktop for Windows** with the **WSL 2 backend** (recommended). Hyper-V operation has not been validated.
  - Download: <https://www.docker.com/products/docker-desktop/>
  - After install, start Docker Desktop and wait until it reports **"Engine running"**.
- **PowerShell 5.1+** (ships with Windows) or PowerShell 7+.

Verify Docker is ready in a PowerShell window:

```powershell
docker version
docker compose version
```

Both commands should succeed. If `docker` is not recognized, make sure Docker Desktop is running and that you opened a new terminal after installing it.

## Quick start

From the repository root in PowerShell:

```powershell
.\setup\setup.ps1
```

This first-time install will:

1. Create `setup\.env` from `setup\.env.example` if it does not exist.
2. Prompt whether to bind the ports to your LAN (`0.0.0.0`) or localhost only (`127.0.0.1`).
3. Build and start Postgres, the API, and the web app.
4. Apply the database migrations.

When it finishes:

- **Web app:** <http://localhost:8080>
- **API:** <http://localhost:3000>
- **Health:** <http://localhost:3000/health>

## If PowerShell blocks the script

Windows may block local scripts depending on your execution policy. If you see an error like *"running scripts is disabled on this system"*, run it with a one-off bypass:

```powershell
powershell -ExecutionPolicy Bypass -File setup\setup.ps1
```

Or allow scripts for the current session only:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\setup\setup.ps1
```

## Command reference

Run any of these from the repository root:

| Command | Description |
| --- | --- |
| `.\setup\setup.ps1` | First-time install: copy `.env`, prompt for LAN bind, start the stack, run migrations |
| `.\setup\setup.ps1 install` | Same as no args (non-interactive if no usable console) |
| `.\setup\setup.ps1 config` | Only create/update `setup\.env` |
| `.\setup\setup.ps1 start` | Start the stack; creates missing containers without forcing a rebuild |
| `.\setup\setup.ps1 stop` | Stop the stack while keeping its containers |
| `.\setup\setup.ps1 restart` | Restart Postgres, the API, and the web app |
| `.\setup\setup.ps1 migrate` | Run `prisma migrate deploy` in the API container |
| `.\setup\setup.ps1 update` | Fast-forward the Git checkout, refresh/rebuild images, recreate the stack, and migrate |
| `.\setup\setup.ps1 up` | Build and start containers (compatibility/development command) |
| `.\setup\setup.ps1 down` | Stop and remove containers and the Compose network; database data remains in its volume |
| `.\setup\setup.ps1 build` | `docker compose build` |
| `.\setup\setup.ps1 logs` | Follow container logs |
| `.\setup\setup.ps1 restart-api` | Rebuild and restart just the API container |
| `.\setup\setup.ps1 help` | Show usage |

### Day-to-day service recovery

These commands do not remove the PostgreSQL data volume:

```powershell
.\setup\setup.ps1 start
.\setup\setup.ps1 stop
.\setup\setup.ps1 restart
.\setup\setup.ps1 migrate
.\setup\setup.ps1 update
```

`restart` is the quickest first step when a service becomes unresponsive. `update` uses
`git pull --ff-only`, so it refuses to rewrite local commits or resolve a divergent branch. It then
pulls current base images, rebuilds the local PoloDeck images, recreates the services, and applies
database migrations.

### Non-interactive / CI

Set these environment variables to skip the prompts:

| Variable | Purpose |
| --- | --- |
| `POLODECK_BIND_ADDRESS=0.0.0.0` | Skip the LAN prompt; use with `install`/`up` |
| `POLODECK_SETUP_SKIP_START=1` | `config`/`install`: write `.env` only, do not run compose |

Example (PowerShell session variable):

```powershell
$env:POLODECK_BIND_ADDRESS = '0.0.0.0'
.\setup\setup.ps1 install
```

## LAN access

By default the published ports bind to `127.0.0.1` (localhost only). To let operator devices reach the stack, choose LAN binding when prompted, or set `POLODECK_BIND_ADDRESS=0.0.0.0` in `setup\.env`. Physical shot clocks and scoreboards will be available in a future release and will use the same binding.

The web-app nginx container proxies `/api/` and `/socket.io/` to the API, so clients usually only need port **8080**.

> Only expose `0.0.0.0` on networks you trust. On Windows you may also be prompted by Windows Defender Firewall to allow Docker/`vpnkit` through — allow it on private networks so LAN clients can connect.

## Manual Docker Compose (optional)

The script just wraps Docker Compose. You can run it directly:

```powershell
cd setup
docker compose up -d --build
```

## Limitations

Passing PowerShell contract tests does not establish Docker Desktop, database recovery, firewall or device connectivity support. All remaining instructions in this draft require validation in the future Windows test environment.
