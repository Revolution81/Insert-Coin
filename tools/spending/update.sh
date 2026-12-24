#!/bin/bash
# Insert Coin Update: puts the newest Insert Coin from GitHub on this device.
#
# Shows what changed and asks first. Then it builds the new version and
# starts it out of sight with a throwaway wallet. Only if that works is it
# installed. The version before is kept, and B puts it back. The wallet's
# data (/var/lib/insert-coin) is never touched.
#
# Only for the hand-installed Spending Edition. The Savings Edition takes
# nothing but updates signed with the release key.
main() {
  local repo apps keep built have new deb old
  cd "$(dirname "$(readlink -f "$0")")/../.." || return 1
  repo=$PWD
  # the launcher may run apps as root; git and the build belong to the owner
  if [ "$(id -u)" = 0 ] && [ "$(stat -c %u "$repo")" != 0 ]; then
    local u; u=$(stat -c %U "$repo")
    exec runuser -u "$u" -- env HOME="$(getent passwd "$u" | cut -d: -f6)" bash "$repo/tools/spending/update.sh" "$@"
  fi
  apps=${COIN_APPS:-/usr/share/APPLaunch}
  keep=$repo/build/keep
  built=$repo/build/store-stage/usr/share/APPLaunch/apps/insert-coin
  mkdir -p "$keep"

  if systemctl is-active -q insert-coin-app.service 2>/dev/null; then
    echo "Insert Coin is open. Close it first:"
    echo "SETUP > EXIT TO MENU"
    return 1
  fi

  have=$(cat "$apps/apps/insert-coin/BUILD" 2>/dev/null || echo none)
  if [ "${1:-}" != --first ]; then
    echo "Installed: $have"
    if [ -s "$keep/previous.deb" ]; then
      ask "Enter = check for update, B = go back: "
      case $answer in [bB]*) go_back; return;; esac
    fi
  fi

  echo "Checking GitHub..."
  if ! git fetch -q origin main; then
    echo "CAN'T REACH GITHUB. Check Wi-Fi."; echo "Nothing changed."; return 1
  fi
  if ! git merge-base --is-ancestor HEAD FETCH_HEAD; then
    echo "STOPPED: GitHub's history was rewritten."
    echo "Nothing changed. Tell Claude before going on."; return 1
  fi
  new=$(git rev-parse --short=7 FETCH_HEAD)
  if [ "$have" = "$new" ]; then echo "Already up to date."; return 0; fi

  echo "New: $(git show FETCH_HEAD:core/version.py | sed -n 's/^VERSION = "\(.*\)"/\1/p') ($new)"
  if git cat-file -e "$have^{commit}" 2>/dev/null; then
    git log --format='- %s' "$have..FETCH_HEAD" | head -8
  fi
  if [ "${1:-}" != --first ]; then
    ask "Install it? Y = yes: "
    case $answer in [yY]*) ;; *) echo "Nothing changed."; return 0;; esac
  fi

  old=$(git rev-parse HEAD)
  if ! git merge -q --ff-only FETCH_HEAD; then
    echo "FAILED: files here were changed by hand."; echo "Nothing changed."; return 1
  fi
  echo "Building (a few minutes)..."
  if ! python3 tools/build_store_deb.py >build/update.log 2>&1; then
    fail "$old" "It didn't build."; return 1
  fi
  echo "Testing it..."
  if ! timeout 600 python3 tools/spending/check.py "$built" >>build/update.log 2>&1; then
    fail "$old" "The new version doesn't start."; return 1
  fi
  deb=$(ls -t build/insert-coin_*_arm64.deb | head -1)
  echo "Installing..."
  if ! put "$deb"; then
    if [ -s "$keep/current.deb" ]; then
      echo "Putting the old version back..."; put "$keep/current.deb"
    fi
    fail "$old" "It didn't install."; return 1
  fi
  if [ -s "$keep/current.deb" ]; then mv -f "$keep/current.deb" "$keep/previous.deb"; fi
  mv -f "$deb" "$keep/current.deb"
  echo "READY: $(cat "$apps/apps/insert-coin/BUILD" 2>/dev/null)"
}

put() { sudo apt-get install -y --reinstall --allow-downgrades "$(readlink -f "$1")" >>build/update.log 2>&1; }

fail() {
  tail -5 build/update.log
  git reset -q --keep "$1"
  echo "FAILED: $2"
  echo "Your wallet stays on the old version."
  echo "Send Claude a photo of this screen."
}

go_back() {
  echo "Going back..."
  if ! put "$keep/previous.deb"; then tail -5 build/update.log; echo "FAILED."; return 1; fi
  mv -f "$keep/current.deb" "$keep/swap.deb" 2>/dev/null
  mv -f "$keep/previous.deb" "$keep/current.deb"
  mv -f "$keep/swap.deb" "$keep/previous.deb" 2>/dev/null
  echo "READY: back on $(cat "$apps/apps/insert-coin/BUILD" 2>/dev/null)"
}

ask() { answer=; read -rp "$1" answer || true; }

main "$@"; result=$?
if [ -t 0 ] && [ "${1:-}" != --first ]; then read -rp "Press Enter to close. "; fi
exit $result
