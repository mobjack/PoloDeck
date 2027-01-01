#!/usr/bin/env bash
# PoloDeck — configure .env and run Docker Compose from setup/.
set -euo pipefail

SETUP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SETUP_DIR}/.." && pwd)"
ENV_FILE="${SETUP_DIR}/.env"
ENV_EXAMPLE="${SETUP_DIR}/.env.example"
COMPOSE=(docker compose -f "${SETUP_DIR}/docker-compose.yml" --project-directory "${SETUP_DIR}" --env-file "${ENV_FILE}")

usage() {
  cat <<'EOF'
PoloDeck setup (Docker)

  ./setup/setup.sh              First-time: create .env with a random database password, prompt for LAN bind, start stack + migrations
  ./setup/setup.sh install      Same as no args (non-interactive if no usable console)
  ./setup/setup.sh config       Only create/update .env (interactive when console available)
  ./setup/setup.sh start        Start existing containers (uses existing .env or creates one)
  ./setup/setup.sh stop         Stop containers without removing them
  ./setup/setup.sh restart      Restart all containers
  ./setup/setup.sh migrate      Run prisma migrate deploy in the API container
  ./setup/setup.sh update       Pull latest code, rebuild/recreate containers, then migrate
  ./setup/setup.sh up           Build and start containers (compatibility command)
  ./setup/setup.sh down         Stop and remove containers (including the Compose network)
  ./setup/setup.sh build        docker compose build
  ./setup/setup.sh logs         docker compose logs -f
  ./setup/setup.sh restart-api  Rebuild and restart the API container (after api code changes)

Environment (non-interactive / CI):

  POLODECK_BIND_ADDRESS=0.0.0.0   Skip LAN prompt; use with install/up
  POLODECK_SETUP_SKIP_START=1   config/install: write .env only, do not run compose

From repo root, quick start:

  ./setup/setup.sh
EOF
}

upsert_env() {
  local key="$1" val="$2" file="$3"
  local tmp found=0 repair_bind=0 line local_line lan_line blank_line old_bind
  if [[ "${val}" == *$'\n'* || "${val}" == *$'\r'* ]]; then
    echo "error: ${key} must be a single-line value" >&2
    return 1
  fi
  tmp="$(mktemp "${file}.XXXXXX")"
  if [[ -f "$file" ]]; then
    while IFS= read -r line || [[ -n "${line}" ]]; do
      if [[ "${line}" == "${key}="* ]]; then
        printf '%s=%s\n' "${key}" "${val}" >>"${tmp}"
        found=1
        repair_bind=0
        [[ "${key}" != "POLODECK_BIND_ADDRESS" ]] || repair_bind=1
      elif [[ "${repair_bind}" -eq 1 && "${line}" == "Bind address for API (:3000) and web-app (:8080) on this machine." ]]; then
        # Old setup.sh versions wrote this exact five-line menu directly after
        # the bind assignment; remove only complete, consecutive copies.
        if ! {
          IFS= read -r local_line && [[ "${local_line}" == "  127.0.0.1 — localhost only (default)" ]] &&
          IFS= read -r lan_line && [[ "${lan_line}" == "  0.0.0.0   — all interfaces (operator devices / ESP32-S3 displays on your pool LAN)" ]] &&
          IFS= read -r blank_line && [[ -z "${blank_line}" ]] &&
          IFS= read -r old_bind && [[ "${old_bind}" == "127.0.0.1" || "${old_bind}" == "0.0.0.0" ]]
        }; then
          rm -f "${tmp}"
          echo "error: incomplete bind prompt text in ${file}; original file unchanged." >&2
          echo "Back up the file and remove the stray prompt lines manually, preserving your settings." >&2
          return 1
        fi
      else
        repair_bind=0
        printf '%s\n' "${line}" >>"${tmp}"
      fi
    done <"${file}"
  fi
  if [[ "${found}" -eq 0 ]]; then
    printf '%s=%s\n' "${key}" "${val}" >>"${tmp}"
  fi
  mv "${tmp}" "${file}"
}

# Generate 114 bits of entropy encoded as 19 URL-safe Base64 characters.
# The final 20th character is discarded; no pipeline can mask an RNG failure.
create_env_with_password() {
  local password tmp line found=0 volumes volume
  # An initialized Postgres volume keeps its original password. Do not
  # generate credentials until a successful Docker query confirms that
  # the expected volume is absent. A daemon/query error is not absence.
  if ! volumes="$(docker volume ls --format '{{.Name}}' 2>/dev/null)"; then
    echo "error: cannot verify PostgreSQL data volume; start Docker and retry. No environment file was created." >&2
    return 1
  fi
  while IFS= read -r volume; do
    if [[ "${volume}" == "${COMPOSE_PROJECT_NAME:-deckserver}_polodeck-postgres-data" ]]; then
      echo "error: existing PostgreSQL data volume found; restore the matching ${ENV_FILE} from backup before proceeding." >&2
      return 1
    fi
  done <<<"${volumes}"
  if ! command -v openssl >/dev/null 2>&1; then
    echo "error: OpenSSL is required to generate the database password; install openssl and retry." >&2
    return 1
  fi
  if ! password="$(openssl rand -base64 15)" || ! [[ "${password}" =~ ^[A-Za-z0-9+/]{20}$ ]]; then
    echo "error: secure database password generation failed; no environment file was created." >&2
    return 1
  fi
  password="${password//+/-}"
  password="${password//\//_}"
  password="${password:0:19}"

  # mktemp creates a private (0600) file. Populate it before publishing .env;
  # never copy the template password or expose the generated secret in argv.
  tmp="$(mktemp "${ENV_FILE}.XXXXXX")" || return 1
  while IFS= read -r line || [[ -n "${line}" ]]; do
    if [[ "${line}" == POSTGRES_PASSWORD=* ]]; then
      line="POSTGRES_PASSWORD=${password}"
      found=1
    fi
    printf '%s\n' "${line}" >>"${tmp}" || { rm -f "${tmp}"; return 1; }
  done <"${ENV_EXAMPLE}"
  if [[ "${found}" -eq 0 ]]; then
    rm -f "${tmp}"
    echo "error: missing POSTGRES_PASSWORD in ${ENV_EXAMPLE}" >&2
    return 1
  fi
  # Publish without overwriting a file created concurrently by another installer.
  if ! ln "${tmp}" "${ENV_FILE}"; then
    rm -f "${tmp}"
    echo "error: could not create ${ENV_FILE}; existing configuration was not overwritten." >&2
    return 1
  fi
  rm -f "${tmp}"
}

ensure_env_file() {
  if [[ ! -f "${ENV_EXAMPLE}" ]]; then
    echo "error: missing ${ENV_EXAMPLE}" >&2
    exit 1
  fi
  if [[ ! -f "${ENV_FILE}" ]]; then
    create_env_with_password
    echo "Created ${ENV_FILE} with a generated database password."
  fi
}

read_console() {
  if [[ -t 0 ]]; then
    read -r "$@"
  elif [[ -r /dev/tty ]]; then
    read -r "$@" </dev/tty
  else
    return 1
  fi
}

setup_can_prompt() {
  [[ -t 2 ]] && { [[ -t 0 ]] || [[ -r /dev/tty ]]; }
}

prompt_bind() {
  local bind_default="127.0.0.1" LAN=""
  if [[ -n "${POLODECK_BIND_ADDRESS:-}" ]] || ! setup_can_prompt; then
    printf '%s\n' "${POLODECK_BIND_ADDRESS:-${bind_default}}"
    return
  fi
  {
    echo ""
    echo "Bind address for API (:3000) and web-app (:8080) on this machine."
    echo "  127.0.0.1 — localhost only (default)"
    echo "  0.0.0.0   — all interfaces (operator devices / ESP32-S3 displays on your pool LAN)"
    echo ""
  } >&2
  if ! read_console -p "Use LAN binding (0.0.0.0)? [y/N] " LAN; then
    echo "error: unable to read LAN binding choice" >&2
    return 1
  fi
  case "${LAN}" in
    [yY]|[yY][eE][sS]) printf '%s\n' "0.0.0.0" ;;
    *) printf '%s\n' "${bind_default}" ;;
  esac
}

configure_env_interactive() {
  ensure_env_file
  local bind
  bind="$(prompt_bind)"
  upsert_env "POLODECK_BIND_ADDRESS" "${bind}" "${ENV_FILE}"
  echo "Updated POLODECK_BIND_ADDRESS=${bind} in ${ENV_FILE}"
}

run_migrate() {
  (cd "${SETUP_DIR}" && "${COMPOSE[@]}" exec -T polodeck-api npx prisma migrate deploy)
}

# One-off container: works right after `up` even if the long-running API is still restarting.
run_migrate_install() {
  local i
  for i in $(seq 1 15); do
    if (cd "${SETUP_DIR}" && "${COMPOSE[@]}" run --rm polodeck-api npx prisma migrate deploy); then
      return 0
    fi
    echo "Migrate not ready yet, retrying in 2s… (${i}/15)"
    sleep 2
  done
  echo "error: prisma migrate deploy failed after retries" >&2
  return 1
}

cmd_up() {
  ensure_env_file
  (cd "${SETUP_DIR}" && "${COMPOSE[@]}" up -d --build)
}

cmd_start() {
  ensure_env_file
  (cd "${SETUP_DIR}" && "${COMPOSE[@]}" up -d)
}

cmd_update() {
  ensure_env_file

  if [[ -d "${REPO_ROOT}/.git" ]]; then
    if ! command -v git >/dev/null 2>&1; then
      echo "error: git is required to update this checkout" >&2
      return 1
    fi
    echo "Pulling the latest PoloDeck code (fast-forward only)…"
    git -C "${REPO_ROOT}" pull --ff-only
  else
    echo "No Git checkout found; rebuilding the code already in ${REPO_ROOT}."
  fi

  echo "Rebuilding and recreating PoloDeck containers…"
  (cd "${SETUP_DIR}" && "${COMPOSE[@]}" build --pull)
  (cd "${SETUP_DIR}" && "${COMPOSE[@]}" up -d --remove-orphans)

  echo "Applying database migrations…"
  run_migrate_install
  echo "PoloDeck is updated and running."
}

cmd_install() {
  configure_env_interactive

  if [[ "${POLODECK_SETUP_SKIP_START:-}" == "1" ]]; then
    echo "POLODECK_SETUP_SKIP_START=1 — not starting containers."
    return 0
  fi

  echo ""
  echo "Building and starting stack (Postgres, API, web-app)…"
  (cd "${SETUP_DIR}" && "${COMPOSE[@]}" up -d --build)

  echo ""
  echo "Applying database migrations…"
  run_migrate_install

  echo ""
  echo "PoloDeck is up."
  echo "  API:      http://localhost:3000"
  echo "  Web app:  http://localhost:8080"
  echo "  Health:   http://localhost:3000/health"
  echo ""
  echo "Repo: ${REPO_ROOT}"
}

main() {
  local cmd="${1:-install}"
  # The shell environment takes precedence over .env in Compose. Refuse an
  # exported password on every operational command, even on existing installs.
  # Otherwise the container configuration could disagree with saved credentials.
  case "${cmd}" in
    -h | --help | help) ;;
    *)
      if [[ "${POSTGRES_PASSWORD+x}" ]]; then
        echo "error: unset POSTGRES_PASSWORD in the shell; PoloDeck uses the password saved in ${ENV_FILE}." >&2
        return 1
      fi
      ;;
  esac
  case "${cmd}" in
    config|install|start|stop|restart|update|up|down|migrate|build|restart-api)
      RECOVERY_LOCK="${SETUP_DIR}/.recovery.lock"
      if ! mkdir -m 700 "${RECOVERY_LOCK}"; then
        echo "error: another PoloDeck maintenance or recovery operation is active." >&2
        exit 1
      fi
      trap 'rmdir "${RECOVERY_LOCK}"' EXIT
      ;;
  esac
  case "${cmd}" in
    -h | --help | help)
      usage
      ;;
    config)
      echo "PoloDeck — configure ${ENV_FILE}"
      configure_env_interactive
      ;;
    install)
      echo "PoloDeck — install (Docker)"
      cmd_install
      ;;
    start)
      cmd_start
      echo "PoloDeck is running at http://localhost:8080"
      ;;
    stop)
      (cd "${SETUP_DIR}" && "${COMPOSE[@]}" stop)
      ;;
    restart)
      ensure_env_file
      (cd "${SETUP_DIR}" && "${COMPOSE[@]}" restart)
      echo "PoloDeck services restarted."
      ;;
    update)
      cmd_update
      ;;
    up)
      ensure_env_file
      cmd_up
      echo ""
      echo "Stack started. Apply migrations if this is a new database:"
      echo "  ./setup/setup.sh migrate"
      ;;
    down)
      (cd "${SETUP_DIR}" && "${COMPOSE[@]}" down)
      ;;
    migrate)
      ensure_env_file
      run_migrate
      ;;
    build)
      ensure_env_file
      (cd "${SETUP_DIR}" && "${COMPOSE[@]}" build)
      ;;
    logs)
      (cd "${SETUP_DIR}" && "${COMPOSE[@]}" logs -f)
      ;;
    restart-api)
      ensure_env_file
      echo "Rebuilding and restarting polodeck-api…"
      (cd "${SETUP_DIR}" && "${COMPOSE[@]}" up -d --build polodeck-api)
      ;;
    *)
      echo "error: unknown command: ${cmd}" >&2
      usage >&2
      exit 1
      ;;
  esac
}

main "$@"
