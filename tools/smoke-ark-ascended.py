"""Check the ARK image under Wing's container limits.

ARK needs a 12 GB download and about 11 GB of memory, more than a CI runner has.
The default checks prove that Wine, the launcher and the Steam downloader work in
the hardened container. Set ARK_SMOKE_FULL=1 on a machine with 16 GB of free
memory and 40 GB of free disk to install, boot, stop and boot a real server.
"""
import json
import os
import subprocess
import time
import uuid

IMAGE = 'squab-ark-ascended:verify-amd64'
LAUNCHER = '/usr/local/bin/squab-ark-ascended-launcher'
name = 'squab-ark-smoke-' + uuid.uuid4().hex[:12]
volume = name + '-data'
LIMITS = ['--read-only', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
          '--pids-limit', '512', '--ulimit', 'nofile=65536:65536',
          '--tmpfs', '/tmp:rw,exec,nosuid,nodev,size=64m,mode=1777',
          '--mount', f'type=volume,source={volume},target=/data']


def docker(*args, **kwargs):
    return subprocess.check_output(['docker', *args], text=True, **kwargs).strip()


def once(memory, *command, environment=()):
    options = [part for item in environment for part in ('-e', item)]
    return subprocess.run(['docker', 'run', '--rm', *LIMITS, '--memory', memory, '--memory-swap', memory,
                           *options, '--entrypoint', command[0], IMAGE, *command[1:]],
                          text=True, capture_output=True, timeout=300)


def check_runtime():
    assert once('512m', '/usr/bin/id', '-u').stdout.strip() == '65532'
    result = once('512m', LAUNCHER, environment=['ARK_MAP=NotAMap'])
    assert result.returncode == 64, 'an unknown map must exit 64, got ' + str(result.returncode)
    # The launcher's own prefix and environment, running a Windows program from Wine.
    # Like the game it needs a full path: this trimmed prefix resolves no bare names.
    script = ('import runpy,subprocess,pathlib; m=runpy.run_path("' + LAUNCHER + '"); '
              'r=m["RUNTIME"]; (r/"home").mkdir(parents=True); '
              'e=m["wine_environment"](m["prepare_prefix"](r),r/"home"); '
              'print(subprocess.check_output(["wine",r"C:\\windows\\system32\\cmd.exe","/c","ver"],env=e,text=True))')
    result = once('2g', '/usr/bin/python3', '-c', script)
    assert 'Microsoft Windows' in result.stdout, 'Wine did not start: ' + result.stderr[-500:]
    # Anonymous Steam access and TLS, without downloading the game.
    result = once('1g', '/opt/depotdownloader/DepotDownloader', '-app', '2430930', '-os', 'windows',
                  '-osarch', '64', '-dir', '/data/manifest', '-manifest-only',
                  environment=['DOTNET_SYSTEM_GLOBALIZATION_INVARIANT=1'])
    assert result.returncode == 0, 'Steam manifest download failed: ' + result.stdout[-500:]
    print('PASS: ARK image identity, input validation, Wine and Steam downloader')


def boot(timeout):
    docker('run', '-d', '-i', '--name', name, *LIMITS, '--memory', '16g', '--memory-swap', '16g',
           '--cpus', '4', IMAGE)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = json.loads(docker('inspect', '--format', '{{json .State}}', name))
        if not state['Running']:
            raise RuntimeError('ARK exited before readiness')
        if state.get('Health', {}).get('Status') == 'healthy':
            return
        time.sleep(5)
    raise RuntimeError('ARK never became healthy')


def stop():
    # The exact stdin command used by Wing.
    result = subprocess.run(['docker', 'attach', '--sig-proxy=false', name], input='stop\n',
                            text=True, capture_output=True, timeout=300)
    state = json.loads(docker('inspect', '--format', '{{json .State}}', name))
    if result.returncode or state['Running'] or state['ExitCode'] != 0 or state['OOMKilled']:
        raise RuntimeError('ARK did not stop cleanly')
    docker('rm', name)


def at_rest(*expression):
    return docker('run', '--rm', '--mount', f'type=volume,source={volume},target=/data',
                  '--entrypoint', '/bin/sh', IMAGE, '-c', ' '.join(expression))


def check_game():
    boot(1800)
    stop()
    # Wing backups accept only regular files and directories.
    assert at_rest('find /data ! -type f ! -type d') == '', 'links or special files left in /data'
    assert at_rest('grep -rl ServerAdminPassword= /data/server/ShooterGame/Saved || true') == '', \
        'password left at rest'
    assert at_rest('ls /data/server/ShooterGame/Saved/SavedArks/TheIsland_WP/TheIsland_WP.ark')
    boot(600)
    stop()
    print('PASS: ARK install, readiness, stdin stop, clean data at rest and second boot')


try:
    check_runtime()
    if os.environ.get('ARK_SMOKE_FULL') == '1':
        check_game()
except Exception:
    subprocess.run(['docker', 'logs', '--tail', '35', name], check=False)
    raise
finally:
    subprocess.run(['docker', 'rm', '-f', name], capture_output=True, check=False)
    subprocess.run(['docker', 'volume', 'rm', volume], capture_output=True, check=False)
