#!/usr/bin/env bash
# One-time setup, run on the Pi by `deploy.ps1 -Setup` (safe to run again):
# system packages, SPI and I2C for the Inky Impression, a venv with the app's packages plus
# Pimoroni's inky library, a systemd service that starts the frame at boot, Raspberry Pi
# Connect for remote access, and a link to GitHub so scripts/pi-pull.sh can update from there.
# Reboot afterwards so the SPI changes take effect.
set -euo pipefail
cd "$(dirname "$0")/.."
APP_DIR="$(pwd)"
REPO_URL=https://github.com/akraftzenk/pi-movie-quotes.git

echo "== System packages"
sudo apt-get update
# python3-dev and build-essential are only a fallback, for a package with no prebuilt wheel.
sudo apt-get install -y git python3-venv python3-dev build-essential rpi-connect-lite

echo "== SPI and I2C (the panel's data bus and its ID chip)"
sudo raspi-config nonint do_spi 0
sudo raspi-config nonint do_i2c 0
CONFIG_TXT=/boot/firmware/config.txt
# inky drives chip-select itself. Without this line the kernel holds GPIO8 and inky stops with
# "Woah there, some pins we need are in use!".
if ! grep -q '^dtoverlay=spi0-0cs' "$CONFIG_TXT"; then
    echo 'dtoverlay=spi0-0cs' | sudo tee -a "$CONFIG_TXT" >/dev/null
fi

echo "== Python packages"
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/pip install --quiet --upgrade pip
.venv/bin/pip install --upgrade -r requirements.txt inky
sha256sum requirements.txt | cut -d' ' -f1 > .venv/.requirements.sha256

echo "== Service"
sed -e "s|@USER@|$USER|g" -e "s|@APP_DIR@|$APP_DIR|g" deploy/moviequotes.service \
    | sudo tee /etc/systemd/system/moviequotes.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable moviequotes

echo "== Raspberry Pi Connect (remote shell from a browser, for when the frame is away)"
# Linger keeps Connect running with nobody logged in, so it survives reboots.
sudo loginctl enable-linger "$USER"
rpi-connect on || echo "Could not turn Connect on; try again after the reboot: rpi-connect on"

echo "== GitHub link (for scripts/pi-pull.sh)"
# Turns the copied folder into a clone without touching any file: data/, cache/ and .venv
# are gitignored, so later pulls leave them alone.
if [ ! -d .git ]; then
    git init --quiet --initial-branch=main
    git remote add origin "$REPO_URL"
fi
git fetch --quiet origin main
git reset --quiet origin/main

# config.toml arrives from Windows set to the emulator; the Pi always drives the real panel.
sed -i 's/^display = .*/display = "inky"/' config.toml

echo
echo "Setup done. Reboot to turn on SPI; the frame starts by itself after that:"
echo "    sudo reboot"
if ! rpi-connect status 2>/dev/null | grep -qi "signed in: yes"; then
    echo "Then sign the Pi in to Raspberry Pi Connect, once:"
    echo "    rpi-connect signin"
fi
