import io
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import socket
import struct
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader(
    'ark_ascended', str(ROOT / 'images/ark-ascended/squab-ark-ascended-launcher'))
spec = importlib.util.spec_from_loader(loader.name, loader)
ark = importlib.util.module_from_spec(spec)
loader.exec_module(ark)


def packet(identifier, kind, body):
    payload = body + b'\0\0'
    return struct.pack('<iii', len(payload) + 8, identifier, kind) + payload


class RconServer:
    """Answers one scripted RCON connection."""

    def __init__(self, replies):
        self.listener = socket.create_server(('127.0.0.1', 0))
        self.port = self.listener.getsockname()[1]
        self.received = []
        self.thread = threading.Thread(target=self.serve, args=(replies,), daemon=True)
        self.thread.start()

    def serve(self, replies):
        connection, _ = self.listener.accept()
        with connection:
            for reply in replies:
                size, = struct.unpack('<i', ark.receive(connection, 4))
                self.received.append(ark.receive(connection, size)[8:-2])
                connection.sendall(reply)

    def close(self):
        self.thread.join(5)
        self.listener.close()


class ArkAscendedTests(unittest.TestCase):
    def test_template_and_launcher_agree(self):
        template = json.loads((ROOT / 'images/ark-ascended/template.json').read_text())
        fields = template['configuration_schema']['properties']
        self.assertEqual(tuple(fields['ARK_MAP']['enum']), ark.MAPS)
        self.assertEqual(template['ports'], [{'name': 'game', 'protocol': 'udp', 'container_port': ark.GAME_PORT}])
        defaults = {name: str(field['default']).lower() if field['type'] == 'boolean' else str(field['default'])
                    for name, field in fields.items() if 'default' in field}
        settings = ark.configuration(defaults)
        self.assertEqual(settings, ark.configuration({}))
        self.assertEqual((settings['name'], settings['map'], settings['players'], settings['update'], settings['port']),
                         ('Squab ARK', 'TheIsland_WP', 20, True, 7777))
        ark.configuration({'ARK_MAX_PLAYERS': str(fields['ARK_MAX_PLAYERS']['maximum']),
                           'ARK_SERVER_NAME': 'x' * fields['ARK_SERVER_NAME']['maxLength'],
                           'ARK_MODS': ','.join(['1' * 10] * 64)[:fields['ARK_MODS']['maxLength']]})
        for name in ('ARK_SERVER_PASSWORD', 'ARK_ADMIN_PASSWORD'):
            self.assertTrue(fields[name]['sensitive'])

    def test_backups_hold_what_people_made_and_not_the_game(self):
        template = json.loads((ROOT / 'images/ark-ascended/template.json').read_text())
        include, exclude = template['backup']['include'], template['backup']['exclude']
        patterns = ['[^/]*'.join(map(re.escape, pattern.split('*'))) for pattern in exclude]

        def kept_in_backup(path):
            parents = [path, *map(str, PurePosixPath(path).parents)]
            return (any(parent in include for parent in parents)
                    and not any(re.fullmatch(pattern, parent) for pattern in patterns for parent in parents))

        saved, binaries, log, executable, state = (
            str(path.relative_to(ark.DATA)) for path in (ark.SAVED, ark.BINARIES, ark.GAME_LOG, ark.EXECUTABLE, ark.STATE))
        world = f'{saved}/SavedArks/Ragnarok_WP'
        for path in [f'{world}/Ragnarok_WP.ark', f'{world}/0002abc.arkprofile', f'{world}/1234567890.arktribe',
                     f'{world}/0002abc.profilebak', f'{world}/1234567890.tribebak',
                     f'{saved}/Config/WindowsServer/GameUserSettings.ini', f'{saved}/Config/WindowsServer/Game.ini',
                     f'{saved}/SaveGames/mod.sav', f'{binaries}/BanList.txt',
                     f'{binaries}/PlayersExclusiveJoinList.txt', f'{binaries}/PlayersJoinNoCheckList.txt']:
            with self.subTest(path=path):
                self.assertTrue(kept_in_backup(path))
        for path in [executable, log, f'{state}/installed', 'server/ShooterGame/Content/Paks/pakchunk0-WindowsServer.pak',
                     f'{world}/Ragnarok_WP_29.12.2026_02.16.33.ark', f'{world}/Ragnarok_WP_29.12.2026_02.16.33.arkrbf',
                     f'{world}/Ragnarok_WP_AntiCorruptionBackup.bak', f'{saved}/Cache/a/b', f'{saved}/ServerMetrics/a',
                     f'{saved}/Crashes/a/b']:
            with self.subTest(path=path):
                self.assertFalse(kept_in_backup(path))

    def test_invalid_configuration_is_rejected(self):
        for name, value in [('ARK_MAP', 'TheIsland'), ('ARK_MAP', 'TheIsland_WP?cheat'), ('ARK_MAX_PLAYERS', '0'),
                            ('ARK_MAX_PLAYERS', '101'), ('ARK_MAX_PLAYERS', '\u0661'), ('ARK_MAX_PLAYERS', '9' * 5000),
                            ('ARK_PUBLIC_PORT', '80'), ('ARK_PUBLIC_PORT', '70000'), ('ARK_MODS', '12;34'),
                            ('ARK_MODS', '12,'), ('ARK_MODS', '-log'), ('ARK_SERVER_NAME', 'a?b'),
                            ('ARK_SERVER_NAME', 'a\nb'), ('ARK_SERVER_NAME', 'x' * 64), ('ARK_UPDATE_ON_START', 'yes'),
                            ('ARK_ADMIN_PASSWORD', 'plain'), ('ARK_ADMIN_PASSWORD_FILE', '/etc/passwd')]:
            with self.subTest(name=name, value=value[:20]), self.assertRaises(ark.Fail) as caught:
                ark.configuration({name: value})
            self.assertEqual(caught.exception.code, 64)

    def test_mods_and_port_reach_the_game_as_separate_arguments(self):
        command = ark.game_command(ark.configuration({'ARK_MODS': '928793, 929420', 'ARK_PUBLIC_PORT': '27005'}))
        self.assertIn('-mods=928793,929420', command)
        self.assertIn('-port=27005', command)
        self.assertIn('TheIsland_WP?listen', command)
        self.assertFalse(any(part.startswith('-mods') for part in ark.game_command(ark.configuration({}))))

    def test_secret_files(self):
        with tempfile.TemporaryDirectory() as temporary, patch.object(ark, 'SECRETS', temporary + '/'):
            path = Path(temporary) / 'ARK_ADMIN_PASSWORD'
            environ = {'ARK_ADMIN_PASSWORD_FILE': str(path)}
            path.write_text('Good-pass_1!')
            self.assertEqual(ark.configuration(environ)['admin'], 'Good-pass_1!')
            for value in ['', 'has space', 'question?mark', 'quo"te', 'semi;colon', 'back\\slash', 'x' * 65, 'ü']:
                path.write_text(value)
                with self.subTest(value=value), self.assertRaises(ark.Fail) as caught:
                    ark.configuration(environ)
                if value:
                    self.assertNotIn(value, str(caught.exception).replace('?, ", ; or \\', ''))
            path.unlink()
            path.symlink_to('/etc/hostname')
            with self.assertRaises(ark.Fail):
                ark.configuration(environ)

    def test_settings_keep_owner_values_and_drop_passwords_at_rest(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary).resolve() / 'Config/GameUserSettings.ini'
            path.parent.mkdir()
            path.write_text('[ServerSettings]\r\nTamingSpeedMultiplier=3.0\r\nserveradminpassword=old\r\n'
                            'ServerPassword=gone\r\n\r\n[Other]\r\nServerPassword=not-ours\r\nPaths=a\r\nPaths=b\r\n')
            settings = ark.configuration({'ARK_SERVER_NAME': 'Über ARK'})
            ark.configure(path, settings, 'secret-admin')
            lines = ark.read_settings(path)
            self.assertEqual(lines[:4], ['[ServerSettings]', 'TamingSpeedMultiplier=3.0',
                                         'ServerAdminPassword=secret-admin', 'RCONEnabled=True'])
            self.assertIn('SessionName=Über ARK', lines)
            self.assertNotIn('ServerPassword=gone', lines)
            self.assertEqual([line for line in lines if line.startswith('Paths')], ['Paths=a', 'Paths=b'])
            ark.scrub(path)
            clean = ark.read_settings(path)
            self.assertFalse(any('secret-admin' in line for line in clean))
            self.assertIn('ServerPassword=not-ours', clean)
            self.assertIn('TamingSpeedMultiplier=3.0', clean)
            before = path.read_bytes()
            ark.scrub(path)
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(oct(path.stat().st_mode & 0o777), '0o600')

    def test_linked_settings_are_not_followed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            target = root / 'original'
            target.write_text('do not overwrite')
            path = root / 'GameUserSettings.ini'
            path.symlink_to(target)
            with self.assertRaises(ark.Fail):
                ark.configure(path, ark.configuration({}), 'admin')
            self.assertEqual(target.read_text(), 'do not overwrite')

    def rcon(self, replies, command='ListPlayers'):
        with tempfile.TemporaryDirectory() as temporary:
            auth = Path(temporary) / 'auth'
            auth.write_text('pw')
            server = RconServer(replies)
            try:
                with patch.object(ark, 'RCON_AUTH', auth):
                    return ark.rcon(command, 5, server.port), server
            finally:
                server.close()

    def test_rcon_waits_through_keep_alive_packets(self):
        keep = packet(0, 0, b'Keep Alive')
        answer, server = self.rcon([keep + packet(1, 2, b''), keep + keep + packet(2, 0, b'World Saved \n ')], 'SaveWorld')
        self.assertEqual(answer, 'World Saved')
        self.assertEqual(server.received, [b'pw', b'SaveWorld'])

    def test_rcon_rejects_bad_credentials_and_oversized_packets(self):
        with self.assertRaises(ValueError):
            self.rcon([packet(-1, 2, b'')])
        with self.assertRaises(ValueError):
            self.rcon([struct.pack('<i', 2**30)])

    def test_unrecognised_player_lists_are_unknown_not_empty(self):
        for answer, expected in [('No Players Connected', []), ('0. Okan, 0002abc', [('0002abc', 'Okan')]),
                                 ('0. A, B, 0002abc\r\n1. Ü 2\u2028,0002def', [('0002abc', 'A, B'), ('0002def', 'Ü 2')]),
                                 ('0. 1. A, 9, 0002abc', [('0002abc', '1. A, 9')]), ('0. , 0002abc', [('0002abc', '')]),
                                 ('', None), ('Server received, But no response!!', None),
                                 ('0. A, 0002abc\nbroken', None), ('0. A, not known', None)]:
            with self.subTest(answer=answer):
                self.assertEqual(ark.connected(answer), expected)

    def health(self):
        output = io.StringIO()
        with patch.object(ark.sys, 'argv', ['ark', '--healthcheck']), patch('sys.stdout', output):
            return ark.main(), output.getvalue()

    def test_health_check_reports_players_without_depending_on_them(self):
        for answer, code, expected in [('No Players Connected', 0, '{"players": 0}\n'),
                                       ('0. Zoë "Z", 0002abc\n1. Ben, 0002def', 0,
                                        '{"players": 2}\n{"player_list": [{"id": "0002abc", "name": "Zo\\u00eb \\"Z\\""}, '
                                        '{"id": "0002def", "name": "Ben"}]}\n'),
                                       ('Server received, But no response!!', 0, ''), ('', 1, '')]:
            with self.subTest(answer=answer), patch.object(ark, 'rcon', return_value=answer):
                self.assertEqual(self.health(), (code, expected))

    def test_names_fit_into_what_docker_keeps(self):
        for name, players, shown in [('Ben', 60, 60), ('Ben', 100, 67), ('ü' * 200, 100, 9)]:
            answer = '\n'.join(f'{number}. {name}, {number:032d}' for number in range(players))
            with self.subTest(name=name, players=players), patch.object(ark, 'rcon', return_value=answer):
                code, output = self.health()
                self.assertEqual(code, 0)
                self.assertLess(len(output.encode()), 4096)
                count, names = map(json.loads, output.splitlines())
                self.assertEqual(count, {'players': players})
                self.assertEqual(names['player_list'],
                                 [{'id': f'{number:032d}', 'name': name[:64]} for number in range(shown)])

    def test_health_check_tells_how_much_of_the_download_is_there(self):
        with tempfile.TemporaryDirectory() as temporary:
            server, busy = Path(temporary, 'server'), Path(temporary, 'downloading')
            mib = 1024 * 1024

            def write(name, size, written=0):
                path = server / name
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open('wb') as stream:
                    stream.write(os.urandom(written))
                    stream.truncate(size)
                    stream.flush()
                    os.fsync(stream.fileno())

            for item in [patch.object(ark, 'SERVER', server), patch.object(ark, 'DOWNLOADING', busy),
                         patch.object(ark, 'SAVED', server / 'ShooterGame/Saved'),
                         patch.object(ark, 'rcon', return_value='No Players Connected')]:
                item.start()
                self.addCleanup(item.stop)
            busy.touch()
            self.assertEqual(self.health(), (1, ''))
            write('ShooterGame/Content/large.ucas', 8 * mib, 2 * mib)
            write('ShooterGame/Content/done.pak', mib, mib)
            for number in range(40):  # Each takes a whole block.
                write(f'Engine/{number}', 1, 1)
            # Neither the owner's files nor the old version of a file belong to the download.
            write('ShooterGame/Saved/SavedArks/world.ark', mib)
            write('.DepotDownloader/staging/large.ucas', mib)
            (server / 'folder').symlink_to(server / '.DepotDownloader', target_is_directory=True)
            (server / 'file').symlink_to('done.pak')
            code, output = self.health()
            self.assertEqual(code, 1)
            progress = json.loads(output)['download']
            self.assertEqual(progress['total_bytes'], 9 * mib + 40)
            self.assertAlmostEqual(progress['bytes'], 3 * mib, delta=64 * 1024)
            self.assertEqual(output.count('\n'), 1)
            write('ShooterGame/Content/large.ucas', 8 * mib, 8 * mib)
            self.assertEqual(self.health(), (1, ''))
            busy.unlink()
            self.assertEqual(self.health(), (0, '{"players": 0}\n'))

    def fake_download(self, temporary, script, installed):
        root = Path(temporary)
        state, server = root / 'state', root / 'server'
        server.mkdir()
        executable = server / 'ark.exe'
        if installed:
            state.mkdir()
            (state / 'installed').touch()
            executable.touch()
        tool = root / 'downloader'
        tool.write_text(f'#!/bin/sh\necho "$@" > {root}/arguments\n' + script.format(exe=executable))
        tool.chmod(0o755)
        patches = [patch.object(ark, 'STATE', state), patch.object(ark, 'SERVER', server),
                   patch.object(ark, 'EXECUTABLE', executable), patch.object(ark, 'DOWNLOADER', str(tool)),
                   patch.object(ark, 'RUNTIME', root / 'runtime'), patch.object(ark, 'log'),
                   patch.object(ark, 'DOWNLOADING', root / 'downloading')]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        return state / 'installed', root / 'arguments'

    def test_first_download_is_verified_and_recorded(self):
        with tempfile.TemporaryDirectory() as temporary:
            marker, arguments = self.fake_download(temporary, "echo ' 50.00% file'; touch {exe}", False)
            self.assertTrue(ark.install(True, threading.Event(), lambda child: None))
            self.assertTrue(marker.exists())
            self.assertIn('-app 2430930 -os windows', arguments.read_text())
            self.assertIn('-validate', arguments.read_text())

    def test_only_the_download_of_the_game_itself_is_told(self):
        with tempfile.TemporaryDirectory() as temporary:
            busy = Path(temporary, 'downloading')
            # Steam's shared files come first. Their size would be taken for the whole.
            self.fake_download(temporary, f'''
                echo Downloading depot 1004; sleep 0.2; test -e {busy} && exit 1
                echo Downloading depot 2430931
                for i in $(seq 500); do test -e {busy} && touch {{exe}} && exit; sleep 0.01; done''', False)
            self.assertTrue(ark.install(True, threading.Event(), lambda child: None))
            self.assertFalse(busy.exists())

    def test_unreachable_steam_starts_the_installed_version(self):
        with tempfile.TemporaryDirectory() as temporary:
            marker, arguments = self.fake_download(temporary, 'echo Unable to connect; exit 1', True)
            self.assertTrue(ark.install(True, threading.Event(), lambda child: None))
            self.assertTrue(marker.exists())
            self.assertNotIn('-validate', arguments.read_text())

    def test_interrupted_update_never_starts_mixed_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            marker, _ = self.fake_download(temporary, "echo ' 12.50% file'; exit 1", True)
            with self.assertRaises(ark.Fail):
                ark.install(True, threading.Event(), lambda child: None)
            self.assertFalse(marker.exists())

    def test_updates_can_be_turned_off_only_after_installation(self):
        with tempfile.TemporaryDirectory() as temporary:
            _, arguments = self.fake_download(temporary, 'exit 1', True)
            self.assertTrue(ark.install(False, threading.Event(), lambda child: None))
            self.assertFalse(arguments.exists())

    def test_public_port_relay_keeps_clients_apart(self):
        game = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        listener = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        clients = [socket.socket(socket.AF_INET, socket.SOCK_DGRAM) for _ in range(2)]
        stopping = threading.Event()
        game.bind(('127.0.0.1', 0))
        listener.bind(('127.0.0.1', 0))
        address = listener.getsockname()
        for item in [game, *clients]:
            item.settimeout(5)
        thread = threading.Thread(target=ark.relay, args=(listener, game.getsockname(), stopping))
        thread.start()
        try:
            seen = []
            for index, client in enumerate(clients):
                client.sendto(b'hello %d' % index, address)
                data, source = game.recvfrom(100)
                self.assertEqual(data, b'hello %d' % index)
                seen.append(source)
            self.assertNotEqual(*seen)
            for index, source in reversed(list(enumerate(seen))):
                game.sendto(b'reply %d' % index, source)
            for index, client in enumerate(clients):
                self.assertEqual(client.recvfrom(100), (b'reply %d' % index, address))
        finally:
            stopping.set()
            thread.join(5)
            for item in [game, listener, *clients]:
                item.close()
        self.assertFalse(thread.is_alive())
