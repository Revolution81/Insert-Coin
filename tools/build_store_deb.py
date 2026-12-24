"""
Build the Spending Edition's .deb for M5Stack's CardputerZero Store.

    python3 tools/build_store_deb.py          -> build/insert-coin_<version>_arm64.deb

What goes in (docs/SPENDING_EDITION.md has the why):
  /usr/share/APPLaunch/apps/insert-coin/    the wallet's code, plus vendor/
                                            (embit, shamir-mnemonic, qrcode,
                                            pyzbar: pure Python, each checked
                                            against requirements.lock's SHA-256)
  /usr/share/APPLaunch/bin/insert-coin      what the launcher runs (store/insert-coin)
  /usr/share/APPLaunch/applications/        the home-screen entry and its icon
  /lib/systemd/system/insert-coin-*.service the wallet's services, generated
                                            from deploy/*.service: the same
                                            users and sandboxes, no root helper,
                                            not started at boot
  /lib/systemd/system/insert-coin.socket    the launcher's icon connects here
                                            (group insertcoin) and systemd
                                            starts the wallet for it

No service runs as root (the Store refuses those), and nothing needs a
system permission at run time: a session starts by socket activation, and
the signer, network, camera and power services stop by themselves when the
wallet closes (StopWhenUnneeded). The package's maintainer scripts
(store/debian/) make the users and the data folder.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from core.update import _git_commit  # noqa: E402
from core.version import VERSION  # noqa: E402

PKG = "insert-coin"
CODE = f"/usr/share/APPLaunch/apps/{PKG}"
VENDOR = f"{CODE}/vendor"
DATA = "/var/lib/insert-coin"
ETC = "/etc/insert-coin"
VENDORED = {"embit": "embit", "shamir-mnemonic": "shamir_mnemonic", "qrcode": "qrcode",
            "pyzbar": "pyzbar"}
DEPENDS = ("python3 (>= 3.11), python3-cryptography, python3-argon2, python3-pil, "
           "python3-evdev, libzbar0t64 | libzbar0, tor, i2c-tools, alsa-utils, adduser")
# picamera2: QR scanning; NetworkManager: the Wi-Fi name in SETUP › NETWORK
RECOMMENDS = "python3-picamera2, network-manager, libsecp256k1-2 | libsecp256k1-1"

# deploy/<name>.service -> insert-coin-<name>.service
UNITS = {"czsigner": "signer", "cznet": "net", "czscan": "scan", "czwallet": "app"}
STORE_ENV = "Environment=CZ_STORE=1 CZ_APP_MODE=1 CZ_EDITION=spending"


# ------------------------------------------------------------------ units
def unit_name(old: str) -> str:
    return f"insert-coin-{UNITS[old]}.service"


def store_unit(name: str, text: str) -> str:
    """deploy/<name>.service, made into the Spending Edition's Store build."""
    out = []
    section = None
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("#"):                          # the originals' notes are about them
            continue
        if s.startswith("[") and s.endswith("]"):
            section = s
            if section == "[Install]":                 # never started at boot
                continue
        if section == "[Install]":
            continue
        # M5's splash and the Savings edition's own boot steps don't apply
        if re.match(r"(Conflicts|After|Before|Requires|Wants)=", s):
            key, _, vals = s.partition("=")
            keep = []
            for v in vals.split():
                base = v.removesuffix(".service")
                if base in UNITS:
                    keep.append(unit_name(base))
                elif base == "tor":
                    keep.append("tor.service")
            if name == "czwallet" and key == "Wants":
                keep += ["insert-coin-power.service"]
            if name == "cznet" and key == "After":
                out.append("Wants=tor.service")         # Debian's Tor, on 127.0.0.1:9050
            if not keep:
                continue
            line = f"{key}={' '.join(keep)}"
        # the signer gets no I2C (no secure chip in this edition)
        if s.startswith("DeviceAllow=/dev/i2c"):
            continue
        if s.startswith("SupplementaryGroups="):
            groups = s.partition("=")[2].split()
            groups = [g for g in groups if g not in ("i2c", "czprint", "dialout", "spi", "gpio")]
            if name == "czsigner":
                groups += ["video"]                    # the panel keeps M5's group here
            line = "SupplementaryGroups=" + " ".join(dict.fromkeys(groups))
        if s.startswith("Restart=") and name == "czwallet":
            line = "Restart=on-failure"               # EXIT TO MENU ends it for good
        line = (line.replace("/opt/czwallet-venv/bin/python", "/usr/bin/python3")
                    .replace("/opt/czwallet", CODE)
                    .replace("/etc/czwallet/signer.env", f"{ETC}/signer.env")
                    .replace("/var/lib/czwallet", DATA))
        line = re.sub(r"\s*/etc/czwallet/release_keys\.txt", "", line)
        out.append(line)
        if s == "[Unit]" and name != "czwallet":
            out.append("StopWhenUnneeded=yes")          # ends with the wallet (EXIT TO MENU)
        if s == "[Service]":
            out.append(STORE_ENV)
            out.append(f"Environment=PYTHONPATH={VENDOR}")
            if name == "czwallet":
                out.append("Environment=CZ_BATTERY=/run/insert-coin-power/battery")
                out.append("NoNewPrivileges=yes")      # no sudo, ever
    text = (f"# Insert Coin, Spending Edition (Store build): made from deploy/{name}.service by\n"
            "# tools/build_store_deb.py (same user and sandbox; no root helper,\n"
            "# not started at boot: the launcher's icon starts a session).\n"
            + re.sub(r"\n{3,}", "\n\n", "\n".join(out)).rstrip() + "\n")
    text = text.replace("Description=Insert Coin", "Description=Insert Coin (Spending Edition)", 1)
    assert "User=" in text and "User=root" not in text
    return text


POWER_UNIT = f"""[Unit]
Description=Insert Coin (Spending Edition): battery gauge and screen light
# Started and stopped with the wallet (insert-coin-app.service wants it).
StopWhenUnneeded=yes

[Service]
User=czpower
Group=czpower
# i2c: the fuel gauge's standard commands (read only); gpio: the screen
# light's switch; czsigner: to see the signer's screen-off flag
SupplementaryGroups=i2c gpio czsigner
{STORE_ENV}
ExecStart=/bin/sh {CODE}/store/insert-coin-power
ExecStopPost=/usr/bin/python3 {CODE}/store/cz-light on
RuntimeDirectory=insert-coin-power
RuntimeDirectoryMode=0755
UMask=0022
Restart=on-failure
RestartSec=5
PrivateNetwork=yes
RestrictAddressFamilies=AF_UNIX
IPAddressDeny=any
DevicePolicy=closed
DeviceAllow=/dev/i2c-1 rw
DeviceAllow=char-gpiochip rw
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
NoNewPrivileges=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
LockPersonality=yes
RestrictRealtime=yes
CapabilityBoundingSet=
"""


SOCKET_UNIT = """[Unit]
Description=Insert Coin (Spending Edition): the launcher's icon opens a session here

[Socket]
# Connecting is the whole message: systemd starts the wallet (and through
# its dependencies the signer, network, camera and power services). Only the
# launcher's user, in group insertcoin, may connect. No data is read.
ListenStream=/run/insert-coin/session.sock
SocketUser=root
SocketGroup=insertcoin
SocketMode=0660
DirectoryMode=0755
Service=insert-coin-app.service

[Install]
WantedBy=sockets.target
"""


# ---------------------------------------------------------------- vendor
def lock_hashes() -> dict[str, set[str]]:
    hashes: dict[str, set[str]] = {}
    cur = None
    for line in open(os.path.join(ROOT, "requirements.lock"), encoding="utf-8"):
        m = re.match(r"^([A-Za-z0-9_.-]+)==", line)
        if m:
            cur = m.group(1).lower()
            hashes[cur] = set()
        for h in re.findall(r"--hash=sha256:([0-9a-f]{64})", line):
            if cur:
                hashes[cur].add(h)
    return hashes


def lock_version(name: str) -> str:
    for line in open(os.path.join(ROOT, "requirements.lock"), encoding="utf-8"):
        if line.lower().startswith(name + "=="):
            return line.split("==")[1].split()[0]
    raise SystemExit(f"{name} isn't in requirements.lock")


def vendor(dest: str, cache_root: str) -> None:
    """The pure-Python packages Debian doesn't have (or has older), from
    PyPI, each file checked against requirements.lock before use. A file
    from an earlier build is used again, after the same check."""
    hashes = lock_hashes()

    def find(cache: str, dist: str, ver: str) -> list[str]:
        stem = dist.replace("-", "_").lower()
        return sorted(f for f in (os.listdir(cache) if os.path.isdir(cache) else ())
                      if f.lower().startswith((dist.lower() + "-", stem + "-")) and f"-{ver}" in f)

    def sha(path: str) -> str:
        return hashlib.sha256(open(path, "rb").read()).hexdigest()

    for dist, module in VENDORED.items():
        cache = os.path.join(cache_root, dist)
        ver = lock_version(dist)
        fmt = ["--no-binary", ":all:"] if dist == "embit" else ["--only-binary", ":all:",
                                                                 "--platform", "any"]
        # PyPI only. Raspberry Pi OS adds piwheels as an extra index in
        # /etc/pip.conf, and its rebuilt files (same names, other bytes) don't
        # match the lock: so no pip config file is read at all (--isolated
        # still reads /etc/pip.conf). A config file named on purpose (e.g. for
        # a proxy's certificate) is kept; extra indexes from the environment aren't.
        env = {k: v for k, v in os.environ.items()
               if k not in ("PIP_EXTRA_INDEX_URL", "PIP_INDEX_URL", "PIP_FIND_LINKS")}
        env.setdefault("PIP_CONFIG_FILE", os.devnull)
        files = find(cache, dist, ver)
        if not files or sha(os.path.join(cache, files[0])) not in hashes[dist.lower()]:
            shutil.rmtree(cache, ignore_errors=True)
            os.makedirs(cache)
            subprocess.run([sys.executable, "-m", "pip", "download", "-q", "--no-cache-dir",
                            "--index-url", "https://pypi.org/simple", "--no-deps",
                            "--dest", cache, *fmt, f"{dist}=={ver}"], check=True, env=env)
            files = find(cache, dist, ver)
        if not files:
            raise SystemExit(f"{dist} {ver}: nothing downloaded")
        path = os.path.join(cache, files[0])
        digest = sha(path)
        if digest not in hashes[dist.lower()]:
            raise SystemExit(f"{os.path.basename(path)}: SHA-256 {digest} isn't in requirements.lock")
        with tempfile.TemporaryDirectory() as tmp:
            if path.endswith(".whl"):
                with zipfile.ZipFile(path) as z:
                    z.extractall(tmp)
                src = os.path.join(tmp, module)
            else:
                with tarfile.open(path) as t:
                    t.extractall(tmp, filter="data")
                top = os.path.join(tmp, os.listdir(tmp)[0])
                src = next(os.path.join(r, module) for r in (top, os.path.join(top, "src"))
                           if os.path.isdir(os.path.join(r, module)))
            shutil.copytree(src, os.path.join(dest, module),
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "tests"))
            prebuilt = os.path.join(dest, module, "util", "prebuilt")
            if os.path.isdir(prebuilt):                   # embit: keep the CardputerZero's only
                for f in os.listdir(prebuilt):
                    if "linux_aarch64" not in f:
                        os.remove(os.path.join(prebuilt, f))
        print(f"vendored {dist} {ver} ({digest[:12]}...)")


# ------------------------------------------------------------------ build
def copy_code(dest: str) -> None:
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
    for d in ("core", "ui"):
        shutil.copytree(os.path.join(ROOT, d), os.path.join(dest, d), ignore=ignore)
    os.makedirs(os.path.join(dest, "tools"))
    for f in ("addon_power.py",):                     # imported by app.py, unused here
        shutil.copy2(os.path.join(ROOT, "tools", f), os.path.join(dest, "tools", f))
    for f in ("app.py", "LICENSE", "SECURITY.md", "THIRD_PARTY_NOTICES.md"):
        if os.path.exists(os.path.join(ROOT, f)):
            shutil.copy2(os.path.join(ROOT, f), os.path.join(dest, f))
    shutil.copy2(os.path.join(ROOT, "docs", "SPENDING_EDITION.md"), os.path.join(dest, "SPENDING_EDITION.md"))
    commit = _git_commit(ROOT)
    if commit:                                        # ABOUT shows it
        with open(os.path.join(dest, "BUILD"), "w", encoding="utf-8") as f:
            f.write(commit + "\n")
    os.makedirs(os.path.join(dest, "store"))
    shutil.copy2(os.path.join(ROOT, "store", "insert-coin-power"), os.path.join(dest, "store"))
    shutil.copy2(os.path.join(ROOT, "deploy", "cz-light"), os.path.join(dest, "store", "cz-light"))


def install(src: str, dest: str, mode: int) -> None:
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    shutil.copy2(src, dest)
    os.chmod(dest, mode)


def write(dest: str, text: str, mode: int = 0o644) -> None:
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.chmod(dest, mode)


def control(size_kb: int) -> str:
    return f"""Package: {PKG}
Version: {VERSION}
Architecture: arm64
Maintainer: Revolution81 <341065913+Revolution81@users.noreply.github.com>
Installed-Size: {size_kb}
Depends: {DEPENDS}
Recommends: {RECOMMENDS}
Section: utils
Priority: optional
Homepage: https://github.com/Revolution81/Insert-Coin
Description: Insert Coin Spending Edition: a Bitcoin wallet for small amounts
 A video game-themed Bitcoin wallet for the CardputerZero. The keys live in
 their own sandboxed signer, which also owns the screen and keyboard; the
 network, the camera and the menus each run as separate users. Nothing runs
 as root. For small amounts: the Savings edition (a wallet image) adds a
 radios-off Vault mode, a secure chip, fingerprint and NFC add-ons.
"""


def du_kb(path: str) -> int:
    total = 0
    for r, _, files in os.walk(path):
        for f in files:
            total += os.path.getsize(os.path.join(r, f))
    return max(1, total // 1024)


def build(out_dir: str) -> str:
    stage = os.path.join(out_dir, "store-stage")
    shutil.rmtree(stage, ignore_errors=True)
    code = stage + CODE
    copy_code(code)
    vendor(stage + VENDOR, os.path.join(out_dir, "vendor-cache"))
    for d, _, files in os.walk(stage):
        os.chmod(d, 0o755)
        for f in files:
            os.chmod(os.path.join(d, f), 0o644)
    os.chmod(f"{code}/store/insert-coin-power", 0o755)
    os.chmod(f"{code}/store/cz-light", 0o755)

    install(os.path.join(ROOT, "store", "insert-coin"), f"{stage}/usr/share/APPLaunch/bin/{PKG}", 0o755)
    write(f"{stage}/usr/share/APPLaunch/applications/{PKG}.desktop", f"""[Desktop Entry]
Type=Application
Name=Insert Coin
Comment=Bitcoin spending wallet: small amounts only
Exec=/usr/share/APPLaunch/bin/{PKG}
Terminal=false
Icon=share/images/{PKG}.png
""")
    install(os.path.join(ROOT, "deploy", "insert_coin_80.png"),
            f"{stage}/usr/share/APPLaunch/share/images/{PKG}.png", 0o644)
    for old in UNITS:
        text = open(os.path.join(ROOT, "deploy", f"{old}.service"), encoding="utf-8").read()
        write(f"{stage}/lib/systemd/system/{unit_name(old)}", store_unit(old, text))
    write(f"{stage}/lib/systemd/system/insert-coin-power.service", POWER_UNIT)
    write(f"{stage}/lib/systemd/system/insert-coin.socket", SOCKET_UNIT)
    # compiled here, for Debian 13's Python 3.13: the services can't write
    # next to the code, and the CM0 is slow to compile every screen each run
    if sys.version_info[:2] == (3, 13):
        subprocess.run([sys.executable, "-m", "compileall", "-q", "--invalidation-mode",
                        "unchecked-hash", code], check=True)
    else:
        print(f"!! built with Python {sys.version.split()[0]}: no .pyc (the device has 3.13)")

    deb = os.path.join(stage, "DEBIAN")
    os.makedirs(deb)
    write(f"{deb}/control", control(du_kb(stage)))
    for script in ("postinst", "prerm", "postrm"):
        install(os.path.join(ROOT, "store", "debian", script), f"{deb}/{script}", 0o755)

    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"{PKG}_{VERSION}_arm64.deb")
    env = dict(os.environ, SOURCE_DATE_EPOCH=os.environ.get("SOURCE_DATE_EPOCH", "1767225600"))
    subprocess.run(["dpkg-deb", "--root-owner-group", "-Zxz", "--build", stage, path],
                   check=True, env=env, stdout=subprocess.DEVNULL)
    return path


if __name__ == "__main__":
    out = build(os.path.join(ROOT, "build"))
    print(out, hashlib.sha256(open(out, "rb").read()).hexdigest())
