#!/usr/bin/env bash
# PoloDeck customer installer and lifecycle helper for macOS/Linux.
set -euo pipefail

DEPLOY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="${DEPLOY_DIR}/.env"
ENV_EXAMPLE="${DEPLOY_DIR}/.env.example"
COMPOSE=(docker compose --project-directory "${DEPLOY_DIR}" --env-file "${ENV_FILE}" -f "${DEPLOY_DIR}/compose.yml")

usage() {
  cat <<'EOF'
PoloDeck Docker installer

  ./deploy/install.sh install             Configure, pull, migrate, and start PoloDeck
  ./deploy/install.sh update [VERSION]    Pull and start latest or a specific version
  ./deploy/install.sh rollback VERSION    Return to a previously published version
  ./deploy/install.sh start|stop|status   Manage the stack
  ./deploy/install.sh down                Remove containers; keep data and configuration
  ./deploy/install.sh logs                Follow application logs
  ./deploy/install.sh backup              Create a verified local .set archive (see backup.sh --help)
  ./deploy/install.sh uninstall           Interactively remove installation and data (see uninstall.sh)

Docker Desktop/Engine, Docker Compose, and OpenSSL are prerequisites.
EOF
}

require_docker() {
  if ! command -v docker >/dev/null 2>&1; then
    echo "Docker is required: https://docs.docker.com/get-docker/" >&2
    exit 1
  fi
  docker compose version >/dev/null
  docker info >/dev/null
}

upsert_env() {
  local key="$1" value="$2" tmp
  tmp="$(mktemp)"
  awk -v key="${key}" -v value="${value}" '
    BEGIN { found=0 }
    index($0, key "=") == 1 { print key "=" value; found=1; next }
    { print }
    END { if (!found) print key "=" value }
  ' "${ENV_FILE}" >"${tmp}"
  mv "${tmp}" "${ENV_FILE}"
}

env_value() {
  local key="$1"
  sed -n "s/^${key}=//p" "${ENV_FILE}" | tail -n 1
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
    if [[ "${volume}" == "${COMPOSE_PROJECT_NAME:-polodeck}_polodeck-postgres-data" ]]; then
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

ensure_env() {
  if [[ ! -f "${ENV_FILE}" ]]; then
    if [[ ! -f "${ENV_EXAMPLE}" ]]; then
      echo "error: missing ${ENV_EXAMPLE}" >&2
      return 1
    fi
    create_env_with_password
    echo "Created ${ENV_FILE} with a generated database password."
  fi
}

wait_for_health() {
  local port i
  port="$(env_value POLODECK_PORT)"
  port="${port:-8080}"
  for i in $(seq 1 30); do
    if curl -fsS "http://127.0.0.1:${port}/health" >/dev/null 2>&1; then
      echo "PoloDeck is ready at http://localhost:${port}"
      return 0
    fi
    sleep 2
  done
  echo "PoloDeck did not become healthy. Run ./deploy/install.sh logs." >&2
  return 1
}

deploy_version() {
  local version="${1:-}"
  ensure_env
  if [[ -n "${version}" ]]; then
    upsert_env POLODECK_VERSION "${version#v}"
  fi
  "${COMPOSE[@]}" config --quiet
  "${COMPOSE[@]}" pull
  "${COMPOSE[@]}" up -d postgres
  "${COMPOSE[@]}" run --rm polodeck-api npx prisma migrate deploy
  "${COMPOSE[@]}" up -d --remove-orphans
  wait_for_health
}

cmd="${1:-install}"
# The shell environment takes precedence over .env in Compose. Refuse an
# exported password on every operational command, even on existing installs.
# Otherwise the container configuration could disagree with saved credentials.
case "${cmd}" in
  -h | --help | help) ;;
  *)
    if [[ "${POSTGRES_PASSWORD+x}" ]]; then
      echo "error: unset POSTGRES_PASSWORD in the shell; PoloDeck uses the password saved in ${ENV_FILE}." >&2
      exit 1
    fi
    ;;
esac
case "${cmd}" in
  install|update|rollback|start|stop|down)
    RECOVERY_LOCK="${DEPLOY_DIR}/.recovery.lock"
    if ! mkdir -m 700 "${RECOVERY_LOCK}"; then
      echo "error: another PoloDeck maintenance or recovery operation is active." >&2
      exit 1
    fi
    trap 'rmdir "${RECOVERY_LOCK}"' EXIT
    ;;
esac
case "${cmd}" in
  install)
    require_docker
    deploy_version
    ;;
  update)
    require_docker
    deploy_version "${2:-latest}"
    ;;
  rollback)
    [[ -n "${2:-}" ]] || { echo "rollback requires a version" >&2; exit 1; }
    require_docker
    deploy_version "${2}"
    ;;
  start)
    require_docker; ensure_env; "${COMPOSE[@]}" up -d; wait_for_health
    ;;
  stop)
    require_docker; ensure_env; "${COMPOSE[@]}" stop
    ;;
  status)
    require_docker; [[ -f "${ENV_FILE}" ]] || { echo "Missing .env." >&2; exit 1; }; "${COMPOSE[@]}" ps
    ;;
  logs)
    require_docker; [[ -f "${ENV_FILE}" ]] || { echo "Missing .env." >&2; exit 1; }; "${COMPOSE[@]}" logs -f
    ;;
  down)
    require_docker; ensure_env; "${COMPOSE[@]}" down
    ;;
  backup)
    shift; exec "${DEPLOY_DIR}/backup.sh" "$@"
    ;;
  uninstall)
    shift; exec "${DEPLOY_DIR}/uninstall.sh" "$@"
    ;;
  -h|--help|help)
    usage
    ;;
  *)
    echo "Unknown command: ${cmd}" >&2
    usage >&2
    exit 1
    ;;
esac
