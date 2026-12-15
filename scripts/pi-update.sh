#!/usr/bin/env bash
# Run on the Pi by deploy.ps1 after each copy: reinstall Python packages only if
# requirements.txt changed, point the config at the real panel, and restart the frame.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -x .venv/bin/python ]; then
    echo "No .venv on the Pi yet: run the first-time setup with  .\\scripts\\deploy.ps1 -Setup" >&2
    exit 1
fi

stamp=.venv/.requirements.sha256
want="$(sha256sum requirements.txt | cut -d' ' -f1)"
if [ "$(cat "$stamp" 2>/dev/null)" != "$want" ]; then
    echo "requirements.txt changed: installing packages..."
    .venv/bin/pip install --quiet -r requirements.txt
    echo "$want" > "$stamp"
fi

# config.toml arrives from Windows set to the emulator; the Pi always drives the real panel.
sed -i 's/^display = .*/display = "inky"/' config.toml

if [ -f /etc/systemd/system/moviequotes.service ]; then
    sudo systemctl restart moviequotes
    echo "Restarted. The new quote takes about 30 s to draw."
fi
