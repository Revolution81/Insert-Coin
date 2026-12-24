#!/bin/bash
# Installs Insert Coin's Spending Edition on M5Stack's own system, and adds
# the Insert Coin Update icon to the home screen. Safe to run again.
#
#   git clone --depth 1 https://github.com/Revolution81/Insert-Coin ~/coin
#   bash ~/coin/tools/spending/install.sh
#
# Run it as yourself, not with sudo: it asks for root only where it needs it.
set -eu
[ -z "${SUDO_USER:-}" ] || { echo "Run this without sudo."; exit 1; }
cd "$(dirname "$0")/../.."
here=$PWD
case $here in *[!A-Za-z0-9/._-]*) echo "Move this folder to a path without spaces or symbols."; exit 1;; esac
apps=${COIN_APPS:-/usr/share/APPLaunch}
if [ ! -d "$apps/applications" ]; then
  echo "This needs M5Stack's own system, with its home screen."
  echo "The Savings wallet card can't run it: use another SD card."
  exit 1
fi

echo "Getting what it needs..."
sudo apt-get update
sudo apt-get install -y git python3-pip python3-cryptography python3-argon2 python3-pil python3-evdev
sudo apt-get install -y libzbar0t64 || sudo apt-get install -y libzbar0

bash "$here/tools/spending/update.sh" --first

printf '[Desktop Entry]\nType=Application\nName=Insert Coin Update\nComment=Update Insert Coin from GitHub\nExec=bash %s\nTerminal=true\nIcon=share/images/insert-coin.png\n' \
  "$here/tools/spending/update.sh" | sudo tee "$apps/applications/insert-coin-update.desktop" >/dev/null
echo
echo "Done. Restart the device once: sudo reboot"
echo "Then open Insert Coin from the home screen."
