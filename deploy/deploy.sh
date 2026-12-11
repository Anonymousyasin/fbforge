#!/usr/bin/env bash
# fbforge/deploy/deploy.sh - one-shot install on a fresh linux vps
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/fbforge}"
SERVICE="fbforge-bot"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [ "$(id -u)" -ne 0 ]; then
    echo "run as root (sudo $0)" >&2
    exit 1
fi

if ! command -v python3 >/dev/null; then
    if command -v apt-get >/dev/null; then
        apt-get update && apt-get install -y python3
    elif command -v apk >/dev/null; then
        apk add --no-cache python3
    else
        echo "install python3 first" >&2
        exit 1
    fi
fi

install -d "$APP_DIR"
cp -r "$ROOT/fbforge" "$APP_DIR/"
cp "$ROOT/config.json" "$APP_DIR/config.json"
for item in exports profiles state; do
    install -d "$APP_DIR/$item"
done
touch "$APP_DIR/results.jsonl"

if [ ! -f "$APP_DIR/.env" ]; then
    cat > "$APP_DIR/.env" <<'EOF'
# overrides the values in config.json
FBFORGE_TG_TOKEN=
FBFORGE_TG_PASSWORD=
EOF
    chmod 600 "$APP_DIR/.env"
fi

cp "$ROOT/deploy/fbforge-bot.service" "/etc/systemd/system/$SERVICE.service"
systemctl daemon-reload
systemctl enable "$SERVICE"
systemctl restart "$SERVICE"

sleep 2
systemctl --no-pager --lines=15 status "$SERVICE" || true
echo
echo "installed at $APP_DIR"
echo "logs:  journalctl -u $SERVICE -f"
echo "stop:  systemctl stop $SERVICE"
