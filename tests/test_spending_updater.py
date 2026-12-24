"""tools/spending/update.sh (the Insert Coin Update icon), against a small stand-in
repo: what it installs, when it refuses, and that a bad version never
replaces a working one."""
import os
import shutil
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pytestmark = pytest.mark.skipif(not (shutil.which("bash") and shutil.which("git")),
                                reason="needs bash and git")

BUILD = '''import os, subprocess, sys
v = open("core/version.py").read().split('"')[1]
if os.path.exists("BROKEN_BUILD"): sys.exit("no build")
c = subprocess.check_output(["git", "rev-parse", "--short=7", "HEAD"], text=True).strip()
os.makedirs("build", exist_ok=True)
open(f"build/insert-coin_{v}_arm64.deb", "w").write(c)
'''
CHECK = 'import os, sys\nsys.exit("no start" if os.path.exists("BROKEN_START") else 0)\n'
# "installs" a package by copying its commit to where the real one puts BUILD
SUDO = '''#!/bin/sh
for deb; do :; done
[ -e "$COIN_APPS/refuse" ] && { rm "$COIN_APPS/refuse"; exit 1; }
cp "$deb" "$COIN_APPS/apps/insert-coin/BUILD"
'''


@pytest.fixture
def dev(tmp_path):
    env = dict(os.environ, COIN_APPS=str(tmp_path / "apps"), HOME=str(tmp_path),
               PATH=f"{tmp_path / 'bin'}:{os.environ['PATH']}",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    (tmp_path / "apps/apps/insert-coin").mkdir(parents=True)
    (tmp_path / "bin").mkdir()
    for name, text in (("sudo", SUDO), ("systemctl", '#!/bin/sh\n[ -e "$COIN_APPS/open" ]\n')):
        (tmp_path / "bin" / name).write_text(text)
        (tmp_path / "bin" / name).chmod(0o755)
    up = tmp_path / "github"
    (up / "tools/spending").mkdir(parents=True)
    (up / "core").mkdir()
    (up / ".gitignore").write_text("build/\n")
    (up / "tools/build_store_deb.py").write_text(BUILD)
    (up / "tools/spending/check.py").write_text(CHECK)
    shutil.copy(os.path.join(ROOT, "tools/spending/update.sh"), up / "tools/spending")

    class Dev:
        def git(self, *a, cwd=up):
            return subprocess.check_output(["git", *a], cwd=cwd, env=env, text=True).strip()

        def push(self, version, *flags):
            for f in ("BROKEN_BUILD", "BROKEN_START"):
                (up / f).unlink(missing_ok=True)
            for f in flags:
                (up / f).write_text("x")
            (up / "core/version.py").write_text(f'VERSION = "{version}"\n')
            self.git("add", "-A")
            self.git("commit", "-qm", f"version {version}")
            return self.git("rev-parse", "--short=7", "HEAD")

        def run(self, keys="", *args):
            r = subprocess.run(["bash", str(tmp_path / "coin/tools/spending/update.sh"), *args],
                               input=keys, env=env, text=True, capture_output=True)
            return r.returncode, r.stdout + r.stderr

        @property
        def installed(self):
            p = tmp_path / "apps/apps/insert-coin/BUILD"
            return p.read_text() if p.exists() else None

        apps = tmp_path / "apps"

    d = Dev()
    d.git("init", "-q", "-b", "main")
    d.first = d.push("1")
    subprocess.check_call(["git", "clone", "-q", "--depth", "1", f"file://{up}",
                           str(tmp_path / "coin")], env=env)
    code, out = d.run("", "--first")
    assert code == 0 and d.installed == d.first, out
    return d


def test_update_no_and_go_back(dev):
    assert "Already up to date" in dev.run()[1]
    new = dev.push("2")
    code, out = dev.run("n\n")
    assert code == 0 and "version 2" in out and dev.installed == dev.first      # asked, said no
    code, out = dev.run("y\n")
    assert code == 0 and "READY" in out and dev.installed == new
    code, out = dev.run("b\n")
    assert code == 0 and dev.installed == dev.first                             # back
    code, out = dev.run("\ny\n")
    assert code == 0 and dev.installed == new                                   # and forward


@pytest.mark.parametrize("flag", ["BROKEN_BUILD", "BROKEN_START"])
def test_bad_version_is_never_installed(dev, flag):
    dev.push("2", flag)
    code, out = dev.run("y\n")
    assert code == 1 and "FAILED" in out and dev.installed == dev.first
    fixed = dev.push("3")
    assert dev.run("y\n")[0] == 0 and dev.installed == fixed                    # the fix goes on


def test_failed_install_puts_the_old_one_back(dev):
    dev.push("2")
    (dev.apps / "refuse").write_text("")
    code, out = dev.run("y\n")
    assert code == 1 and "Putting the old version back" in out and dev.installed == dev.first


def test_refuses_when_open_offline_or_rewritten(dev, tmp_path):
    dev.push("2")
    (dev.apps / "open").write_text("")
    assert "Insert Coin is open" in dev.run("y\n")[1]
    (dev.apps / "open").unlink()
    (tmp_path / "github").rename(tmp_path / "gone")
    code, out = dev.run("y\n")
    assert code == 1 and "CAN'T REACH GITHUB" in out
    (tmp_path / "gone").rename(tmp_path / "github")
    dev.git("checkout", "-q", "--orphan", "other")
    dev.git("commit", "-qm", "rewritten")
    dev.git("branch", "-M", "main")
    code, out = dev.run("y\n")
    assert code == 1 and "history was rewritten" in out
    assert dev.installed == dev.first
