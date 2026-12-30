#!/usr/bin/env bash
set -euo pipefail

# Install the repo's systemd unit + restart-policy drop-in for looki-mcp.
# Pattern follows nexus-discord-gateway/scripts/deploy-service.sh steps 6/9.
# Does NOT restart the service — restart is a deliberate separate step.

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SERVICE_UNIT="looki-mcp.service"

cd "$ROOT_DIR"

if [[ ! -f "systemd/${SERVICE_UNIT}" ]]; then
  echo "FATAL: systemd/${SERVICE_UNIT} not found; run from the looki-mcp repository." >&2
  exit 1
fi

# reviewed-apply takes the files from this commit on GitHub (it must be merged and
# reviewed), installs them as root and reloads systemd: homelab docs/security/reviewed-applies.md.
echo "[1/2] Installing unit and restart-policy drop-in..."
sudo -n /usr/local/sbin/reviewed-apply units looki-mcp "$(git rev-parse HEAD)" \
  "systemd/${SERVICE_UNIT}" "systemd/${SERVICE_UNIT}.d/restart-policy.conf" --agent "${DEPLOY_AGENT:-looki-mcp-deploy}"

echo "[2/2] Verifying repo and deployed files match..."
diff "systemd/${SERVICE_UNIT}" "/etc/systemd/system/${SERVICE_UNIT}"
diff "systemd/${SERVICE_UNIT}.d/restart-policy.conf" \
  "/etc/systemd/system/${SERVICE_UNIT}.d/restart-policy.conf"

echo "Install complete: repo and /etc/systemd/system are in sync."
