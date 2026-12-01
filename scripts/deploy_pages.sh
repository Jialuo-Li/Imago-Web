#!/usr/bin/env bash
set -euo pipefail

# One-command deploy of Imago-Web to https://jialuo-li.github.io/imago/
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WEB_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
TMP_DIR="$(mktemp -d /tmp/imago_pages_push.XXXXXX)"

# Optional settings, from the environment or from .env.local at the repository root (not committed):
#   IMAGO_SSH_KEY                    private key to push with (default: your SSH configuration)
#   IMAGO_GIT_NAME, IMAGO_GIT_EMAIL  commit identity in the temporary clone (default: your git configuration)
if [[ -f "${WEB_ROOT}/.env.local" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "${WEB_ROOT}/.env.local"
  set +a
fi
SSH_KEY="${IMAGO_SSH_KEY:-}"

cleanup() {
  rm -rf "${TMP_DIR}"
}
trap cleanup EXIT

if [[ -n "${SSH_KEY}" ]]; then
  [[ -f "${SSH_KEY}" ]] || { echo "IMAGO_SSH_KEY: no such file: ${SSH_KEY}" >&2; exit 1; }
  export GIT_SSH_COMMAND="ssh -i ${SSH_KEY} -o StrictHostKeyChecking=accept-new"
fi

echo "[1/3] Cloning Jialuo-Li/Jialuo-Li.github.io..."
git clone --depth 1 git@github.com:Jialuo-Li/Jialuo-Li.github.io.git "${TMP_DIR}"

echo "[2/3] Syncing Imago-Web into imago/..."
rm -rf "${TMP_DIR}/imago"
mkdir -p "${TMP_DIR}/imago"
cp -a "${WEB_ROOT}/index.html" "${WEB_ROOT}/static" "${TMP_DIR}/imago/"

cd "${TMP_DIR}"
if [[ -n "${IMAGO_GIT_NAME:-}" ]]; then git config user.name "${IMAGO_GIT_NAME}"; fi
if [[ -n "${IMAGO_GIT_EMAIL:-}" ]]; then git config user.email "${IMAGO_GIT_EMAIL}"; fi
git add imago
if git diff --cached --quiet; then
  echo "No changes to deploy (https://jialuo-li.github.io/imago/ is already up to date)."
  exit 0
fi

MSG="${1:-Update Imago interactive project page}"
git commit -m "${MSG}"
echo "[3/3] Pushing to main..."
git push origin main
echo "Deployed live to https://jialuo-li.github.io/imago/"
