import io
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
loader = importlib.machinery.SourceFileLoader('palworld', str(ROOT / 'images/palworld/squab-palworld-launcher'))
spec = importlib.util.spec_from_loader(loader.name, loader)
palworld = importlib.util.module_from_spec(spec)
loader.exec_module(palworld)


class PalworldTests(unittest.TestCase):
    def test_managed_credentials_rotate_without_losing_gameplay_settings(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            config = root / 'Config/LinuxServer/PalWorldSettings.ini'
            config.parent.mkdir(parents=True)
            config.write_text('[/Script/Pal.PalGameWorldSettings]\n'
                'OptionSettings=(ExpRate=2.5,ServerDescription="Friends, (only)",'
                'AdminPassword="old",RESTAPIEnabled=False,RCONEnabled=True,bUseAuth=False)\n')
            palworld.configure(root, 'f' * 64, 'My "world"', 8)
            written = config.read_text()
            self.assertIn('ExpRate=2.5', written)
            self.assertIn('ServerDescription="Friends, (only)"', written)
            self.assertIn('ServerName="My \\"world\\""', written)
            self.assertNotIn('"old"', written)
            self.assertIn('RESTAPIEnabled=True', written)
            self.assertIn('RCONEnabled=False', written)
            self.assertIn('bUseAuth=True', written)
            palworld.configure(root, 'a' * 64, 'My world', 12)
            self.assertNotIn('f' * 64, config.read_text())
            self.assertIn('ExpRate=2.5', config.read_text())

    def test_malformed_or_symlinked_settings_are_not_overwritten(self):
        for text in ['ServerName="unterminated', 'bad-field=1', 'Something=(a=1', 'Something=1)']:
            with self.subTest(text=text), self.assertRaises(ValueError):
                palworld.settings_fields(text)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            config = root / 'Config/LinuxServer/PalWorldSettings.ini'
            config.parent.mkdir(parents=True)
            target = root / 'original'
            target.write_text('do not overwrite')
            config.symlink_to(target)
            with self.assertRaises(ValueError):
                palworld.configure(root, 'a' * 64, 'Name', 4)
            self.assertEqual(target.read_text(), 'do not overwrite')

    def test_readiness_requires_game_identity_and_a_loaded_world(self):
        for response, expected in [({'version':'v1','worldguid':'abcd'}, True),
                                   ({'version':'v1','worldguid':''}, False),
                                   ({'version':'v1'}, False), ([], False)]:
            with self.subTest(response=response), patch.object(palworld, 'api', return_value=json.dumps(response)):
                self.assertEqual(bool(palworld.healthy()), expected)

    def test_player_count_is_unknown_unless_valid(self):
        for body, expected in [(b'{"currentplayernum":0}', 0), (b'{"currentplayernum":4}', 4),
                               (b'{"currentplayernum":true}', None), (b'{"currentplayernum":-1}', None),
                               (b'{}', None), (b'[]', None), (b'no', None)]:
            with self.subTest(body=body), patch.object(palworld, 'api', return_value=body):
                self.assertEqual(palworld.player_count(), expected)
        with patch.object(palworld, 'api', side_effect=OSError):
            self.assertIsNone(palworld.player_count())

    def test_health_check_reports_players_without_depending_on_them(self):
        ben, zoe = ('steam_1', 'Ben'), ('steam_2', 'Zoë')
        for healthy, players, names, code, expected in [
                (True, 0, [ben], 0, '{"players": 0}\n'), (True, None, [ben], 0, ''), (False, 2, [ben], 1, ''),
                (True, 2, [], 0, '{"players": 2}\n{"player_list": []}\n'),
                (True, 1, [ben, zoe], 0, '{"players": 2}\n{"player_list": [{"id": "steam_1", "name": "Ben"}, '
                                         '{"id": "steam_2", "name": "Zo\\u00eb"}]}\n')]:
            output = io.StringIO()
            with self.subTest(healthy=healthy, players=players), \
                    patch.object(palworld, 'healthy', return_value=healthy), \
                    patch.object(palworld, 'player_count', return_value=players), \
                    patch.object(palworld, 'connected', return_value=names), \
                    patch.object(palworld.sys, 'argv', ['palworld', '--healthcheck']), patch('sys.stdout', output):
                self.assertEqual(palworld.main(), code)
                self.assertEqual(output.getvalue(), expected)

    def test_names_come_without_anything_else_about_a_player(self):
        ben = {'name': ' Ben ', 'accountName': 'secret', 'playerId': 'AFAF', 'userId': 'steam_1', 'ip': '192.0.2.1'}
        for body, expected in [({'players': [ben]}, [('steam_1', 'Ben')]), ({'players': []}, []), ({}, []), ([], []),
                               ({'players': {'userId': 'steam_1'}}, []),
                               ({'players': [None, 'x', {}, {'userId': 'steam_1'}, dict(ben, name=' '), dict(ben, name=5),
                                             dict(ben, userId=''), dict(ben, userId='a b'), dict(ben, userId=5),
                                             dict(ben, userId='x' * 65), dict(ben, userId='steam_2')]},
                                [('steam_2', 'Ben')])]:
            with self.subTest(body=body), patch.object(palworld, 'api', return_value=json.dumps(body)) as api:
                self.assertEqual(palworld.connected(), expected)
                api.assert_called_once_with('GET', 'players', timeout=1)
        for failure in [OSError, ValueError, palworld.http.client.HTTPException]:
            with patch.object(palworld, 'api', side_effect=failure):
                self.assertEqual(palworld.connected(), [])

    def test_names_fit_into_what_docker_keeps(self):
        for name, count, shown in [('\U0001f984' * 80, 32, 4), ('B', 200, 83)]:
            players = [(f'steam_{number:017d}', name) for number in range(count)]
            line = palworld.player_list(players)
            with self.subTest(name=name):
                self.assertLess(len(line.encode()), 4060)
                self.assertEqual(json.loads(line)['player_list'],
                                 [{'id': player, 'name': name[:64]} for player, name in players[:shown]])

    def test_players_are_kicked_and_banned_by_id_only(self):
        for command, action, answer in [('kick steam_1', 'kick', 'Kicked steam_1'), ('ban steam_1', 'ban', 'Banned steam_1'),
                                        ('unban steam_1', 'unban', 'Unbanned steam_1')]:
            with self.subTest(command=command), patch.object(palworld, 'api') as api:
                self.assertEqual(palworld.player_command(command), answer)
                api.assert_called_once_with('POST', action, {'userid': 'steam_1'})
                api.side_effect = ValueError
                self.assertEqual(palworld.player_command(command), f'Palworld did not {action} steam_1')
        for command in ['kick', 'kick ', 'kick a b', 'kick "a"', 'kick a\nban b', 'kick ' + 'x' * 65, 'shutdown 1', 'KICK a']:
            with self.subTest(command=command), patch.object(palworld, 'api') as api:
                self.assertIsNone(palworld.player_command(command))
                api.assert_not_called()

    def test_a_message_goes_to_everybody_who_plays(self):
        for command in ['announce The server restarts in 10 minutes.', 'announce   The server restarts in 10 minutes. ']:
            with self.subTest(command=command), patch.object(palworld, 'api') as api:
                self.assertEqual(palworld.announcement(command), 'Announced: The server restarts in 10 minutes.')
                api.assert_called_once_with('POST', 'announce', {'message': 'The server restarts in 10 minutes.'})
        for failure in [OSError, ValueError, palworld.http.client.HTTPException]:
            with patch.object(palworld, 'api', side_effect=failure):
                self.assertEqual(palworld.announcement('announce Hello'), 'Palworld did not show the message')
        for command in ['announce', 'announce ', 'Announce Hello', 'announcement Hello', 'say announce Hello', 'save']:
            with self.subTest(command=command), patch.object(palworld, 'api') as api:
                self.assertIsNone(palworld.announcement(command))
                api.assert_not_called()

    def test_bounded_launch_settings(self):
        for value in ['0', '33', '-1', '1; touch file', '9' * 5000, '\u0661']:
            with self.subTest(value=value), patch.dict(os.environ, PALWORLD_PLAYERS=value), self.assertRaises(ValueError):
                palworld.integer('PALWORLD_PLAYERS', 32, 1, 32)

