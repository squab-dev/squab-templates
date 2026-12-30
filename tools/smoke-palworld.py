"""Real empty-world boot, authenticated readiness, graceful stop and recreation."""
import json
import subprocess
import threading
import time
import uuid

name = 'squab-palworld-smoke-' + uuid.uuid4().hex[:12]
volume = name + '-data'
player = 'steam_76561198000000000'  # Nobody has this account.


def docker(*args, **kwargs):
    return subprocess.check_output(['docker', *args], text=True, **kwargs).strip()


def boot():
    docker('run', '-d', '-i', '--name', name, '--read-only', '--cap-drop', 'ALL',
           '--security-opt', 'no-new-privileges', '--pids-limit', '512',
           '--memory', '6g', '--memory-swap', '6g', '--cpus', '2',
           '--tmpfs', '/tmp:rw,nosuid,nodev,size=64m,mode=1777',
           '--mount', f'type=volume,source={volume},target=/data',
           'squab-palworld:verify-amd64')
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        state = json.loads(docker('inspect', '--format', '{{json .State}}', name))
        if not state['Running']:
            raise RuntimeError('Palworld exited before readiness')
        if state.get('Health', {}).get('Status') == 'healthy':
            result = docker('exec', name, 'python3', '-c',
                'import runpy,json; m=runpy.run_path("/usr/local/bin/squab-palworld-launcher"); '
                'print(json.loads(m["api"]("GET","info"))["worldguid"])')
            return result
        time.sleep(2)
    raise RuntimeError('Palworld never became healthy')


def ask(command):
    """Send a console line the way Wing does, and return the launcher's answer, which ends like the line."""
    with subprocess.Popen(['docker', 'attach', '--sig-proxy=false', name], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as client:
        limit = threading.Timer(30, client.kill)
        limit.start()
        try:
            client.stdin.write(f'{command} {player}\n')
            client.stdin.flush()
            return next((line.strip() for line in client.stdout if line.strip().endswith(player)), None)
        finally:
            limit.cancel()
            client.kill()


def banned():
    """Who is banned, from the file that the Panel reads. The game writes its own ID behind that of the player."""
    path = '/data/SaveGames/banlist.txt'
    lines = docker('exec', name, '/bin/sh', '-c', f'test ! -e {path} || cat {path}').split()
    return [line.split(',')[0] for line in lines]


def stop():
    # Exercise the exact stdin command used by Wing; Docker stop would test a different path.
    result = subprocess.run(['docker', 'attach', '--sig-proxy=false', name],
                            input='stop\n', text=True, capture_output=True, timeout=120)
    if result.returncode:
        raise RuntimeError('Palworld console stop failed')
    state = json.loads(docker('inspect', '--format', '{{json .State}}', name))
    if state['Running'] or state['ExitCode'] != 0 or state['OOMKilled']:
        raise RuntimeError('Palworld did not stop cleanly')
    docker('rm', name)


try:
    first = boot()
    assert docker('exec', name, 'id', '-u') == '65532'
    health = json.loads(docker('inspect', '--format', '{{json .State.Health}}', name))['Log'][-1]['Output']
    assert json.loads(health) == {'players': 0}, health
    answers = {command: (ask(command), banned()) for command in ('ban', 'unban', 'kick', 'announce')}
    assert answers == {
        'ban': (f'Banned {player}', [player]),
        'unban': (f'Unbanned {player}', []),
        'kick': (f'Palworld did not kick {player}', []),  # Nobody is there.
        'announce': (f'Announced: {player}', []),
    }, answers
    stop()
    assert boot() == first, 'world identity changed after container recreation'
    stop()
    print('PASS: Palworld game API readiness, non-root execution, stdin stop and world persistence')
except Exception:
    subprocess.run(['docker', 'logs', '--tail', '35', name], check=False)
    raise
finally:
    subprocess.run(['docker', 'rm', '-f', name], capture_output=True, check=False)
    subprocess.run(['docker', 'volume', 'rm', volume], capture_output=True, check=False)
