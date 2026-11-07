"""release_files.sh against a sandbox server: only ssh, scp, sudo, systemctl and cargo are stand-ins."""
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'quant/scripts/release_files.sh'

pytestmark = pytest.mark.skipif(os.name == 'nt' or not shutil.which('bash'), reason='needs a POSIX shell')


def tool(folder, name, body):
    path = folder / name
    path.write_text('#!/usr/bin/env bash\n' + body, encoding='utf-8', newline='\n')
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


def git(repo, *args):
    env = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@t', GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@t')
    return subprocess.run(['git', '-C', str(repo), *args], check=True, capture_output=True, text=True, env=env).stdout.strip()


class Sandbox:
    def __init__(self, base):
        self.base = base
        self.server = base / 'server'
        self.repo = base / 'repo'
        self.bin = base / 'bin'
        self.events = base / 'events.log'
        self.bin.mkdir()
        for rel, text in (('quant/dashboard/app.py', 'old app\n'), ('quant/universe/db.py', 'old db\n'),
                          ('bin/xnlh-ops', '#!/bin/sh\n# old\nexit 0\n')):
            path = self.server / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding='utf-8', newline='\n')
        (self.server / 'bin/xnlh-ops').chmod(0o755)
        (self.server / 'backup').mkdir()
        bare = base / 'origin.git'
        subprocess.run(['git', 'init', '-q', '--bare', '-b', 'main', str(bare)], check=True)
        subprocess.run(['git', 'init', '-q', '-b', 'main', str(self.repo)], check=True)
        git(self.repo, 'remote', 'add', 'origin', str(bare))
        for rel, text in (('quant/dashboard/app.py', 'new app\n'), ('quant/universe/db.py', 'new db\n')):
            path = self.repo / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding='utf-8', newline='\n')
        git(self.repo, 'add', '.')
        git(self.repo, 'commit', '-qm', 'one')
        git(self.repo, 'push', '-q', 'origin', 'HEAD:refs/heads/main')
        self.sha = git(self.repo, 'rev-parse', 'HEAD')
        self.gwt = base / 'gwt'
        subprocess.run(['git', 'clone', '-q', str(bare), str(self.gwt)], check=True)
        (self.gwt / 'quant-rs').mkdir()
        (self.gwt / '.git/info/exclude').write_text('quant-rs\n', encoding='utf-8')
        self.target = base / 'target'
        self.active = base / 'dashboard_active'
        self.active.write_text('active', encoding='utf-8')
        # ssh runs the command here; the probe and every real call go through it.
        tool(self.bin, 'ssh', f'''
echo "ssh $*" >> {self.events}
[ -e {base}/ssh_swallows ] && case "$*" in *"bash -s"*) cat >/dev/null; exit 0;; esac
while [ $# -gt 0 ]; do case "$1" in -o|-i|-p) shift 2;; admin@*|*@*) shift; break;; *) shift;; esac; done
exec bash -c "$*"
''')
        tool(self.bin, 'scp', r'''
for a; do src=$dst; dst=$a; done
exec cp "$src" "${dst#*:}"
''')
        tool(self.bin, 'sudo', f'''
case "$1 $2" in "systemctl restart")
  echo "restart $3" >> {self.events}
  [ -e {base}/heal_on_second_restart ] && [ "$(grep -c restart {self.events})" = 2 ] && echo active > {self.active}
  exit 0;; esac
exec "$@"
''')
        tool(self.bin, 'systemctl', f'cat {self.active}\n')
        tool(self.bin, 'sleep', 'exit 0\n')
        tool(self.bin, 'cargo', f'''
mkdir -p {self.target}/release
printf '#!/bin/sh\\nexit %s\\n' "$(cat {base}/ops_exit 2>/dev/null || echo 0)" > {self.target}/release/xnlh-ops
chmod +x {self.target}/release/xnlh-ops
''')

    def run(self, *args):
        env = dict(os.environ, PATH=f'{self.bin}:{os.environ["PATH"]}', XNLH_REPO=str(self.repo),
                   XNLH_GATE_WT=str(self.gwt), XNLH_REMOTE_ROOT=str(self.server), CARGO_TARGET_DIR=str(self.target),
                   XNLH_SSH_KEY='unused', GIT_SSH_COMMAND='true')
        env.pop('GIT_DIR', None)
        return subprocess.run(['bash', str(SCRIPT), *args], env=env, capture_output=True, text=True, timeout=120)

    def text(self, rel):
        return (self.server / rel).read_text(encoding='utf-8')

    def restarts(self):
        return self.events.read_text(encoding='utf-8').count('restart xnlh-dashboard')


@pytest.fixture
def box(tmp_path):
    return Sandbox(tmp_path)


def test_files_are_swapped_backed_up_and_mode_kept(box):
    (box.server / 'quant/universe/db.py').chmod(0o640)
    done = box.run(box.sha, 'quant/universe/db.py')
    assert done.returncode == 0, done.stdout + done.stderr
    assert box.text('quant/universe/db.py') == 'new db\n'
    assert box.text(f'backup/release-{box.sha[:7]}/quant/universe/db.py') == 'old db\n'
    assert stat.S_IMODE((box.server / 'quant/universe/db.py').stat().st_mode) == 0o640
    assert not list(box.server.rglob('*.stage'))
    assert box.restarts() == 0, 'a non-dashboard file must not restart the dashboard'
    assert box.text('quant/dashboard/app.py') == 'old app\n'
    assert not Path(f'/tmp/xnlh-files-{box.sha[:7]}').exists()


def test_a_dashboard_file_restarts_only_the_dashboard(box):
    assert box.run(box.sha, 'quant/dashboard/app.py').returncode == 0
    assert box.restarts() == 1
    assert 'xnlh-real' not in box.events.read_text(encoding='utf-8').replace('xnlh-real-', '')


def test_a_dead_dashboard_puts_the_old_files_back(box):
    box.active.write_text('failed', encoding='utf-8')
    (box.base / 'heal_on_second_restart').touch()
    done = box.run(box.sha, 'quant/universe/db.py', 'quant/dashboard/app.py')
    assert done.returncode == 1
    assert 'dashboard not active' in done.stdout
    assert box.text('quant/dashboard/app.py') == 'old app\n'
    assert box.text('quant/universe/db.py') == 'old db\n'
    assert box.restarts() == 2


def test_a_commit_not_on_main_is_refused(box):
    (box.repo / 'quant/universe/db.py').write_text('unmerged\n', encoding='utf-8')
    git(box.repo, 'commit', '-qam', 'local only')
    done = box.run(git(box.repo, 'rev-parse', 'HEAD'), 'quant/universe/db.py')
    assert done.returncode == 1 and 'not on main' in done.stderr
    assert box.text('quant/universe/db.py') == 'old db\n'


@pytest.mark.parametrize('path', ['.env', 'quant/../.env', 'quant/.env.dashboard', '/opt/xnlh/.env',
                                  'quant/universe/universe.db', 'bin/xnlh-real', 'quant-rs/x'])
def test_paths_outside_the_allowed_set_are_refused(box, path):
    done = box.run(box.sha, path)
    assert done.returncode == 1 and 'refusing path' in done.stderr


def test_nothing_to_do_is_refused(box):
    assert box.run(box.sha).returncode == 1


def test_a_path_missing_from_the_commit_changes_nothing(box):
    done = box.run(box.sha, 'quant/universe/db.py', 'quant/universe/absent.py')
    assert done.returncode == 1 and 'absent.py' in done.stderr
    assert box.text('quant/universe/db.py') == 'old db\n'


def test_a_new_file_is_refused_and_earlier_swaps_are_undone(box):
    (box.server / 'quant/universe/db.py').unlink()
    done = box.run(box.sha, 'quant/dashboard/app.py', 'quant/universe/db.py')
    assert done.returncode == 1 and 'not on the server' in done.stdout
    assert box.text('quant/dashboard/app.py') == 'old app\n'


def test_ops_is_replaced_and_backed_up(box):
    old = box.text('bin/xnlh-ops')
    (box.base / 'ops_exit').write_text('0', encoding='utf-8')
    done = box.run(box.sha, '--ops')
    assert done.returncode == 0, done.stdout + done.stderr
    assert box.text(f'backup/release-{box.sha[:7]}/bin/xnlh-ops') == old
    assert box.text('bin/xnlh-ops') != old
    assert box.restarts() == 0


def test_an_ops_binary_that_does_not_run_is_rolled_back(box):
    old = box.text('bin/xnlh-ops')
    (box.base / 'ops_exit').write_text('7', encoding='utf-8')
    done = box.run(box.sha, '--ops')
    assert done.returncode == 1 and 'does not run' in done.stdout
    assert box.text('bin/xnlh-ops') == old


def test_a_remote_script_that_never_ran_is_not_success(box):
    (box.base / 'ssh_swallows').write_text('', encoding='utf-8')
    done = box.run(box.sha, 'quant/universe/db.py')
    assert done.returncode == 3
    assert 'RELEASE_UNKNOWN' in done.stderr


def test_a_failed_restore_is_unknown_not_old_files_back(box):
    (box.base / 'ops_exit').write_text('1', encoding='utf-8')
    tool(box.bin, 'cmp', 'exit 1\n')
    done = box.run(box.sha, '--ops')
    assert done.returncode == 3, done.stdout + done.stderr
    assert 'RESTORE_FAILED bin/xnlh-ops' in done.stdout


def test_a_dashboard_still_down_after_restore_is_unknown(box):
    box.active.write_text('failed', encoding='utf-8')
    done = box.run(box.sha, 'quant/dashboard/app.py')
    assert done.returncode == 3, done.stdout + done.stderr
    assert 'RESTORE_FAILED dashboard not active' in done.stdout
    assert box.text('quant/dashboard/app.py') == 'old app\n'
