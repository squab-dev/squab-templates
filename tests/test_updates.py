"""A server takes the next version of its game: every template is compared with its last release."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAME = ('id', 'game', 'run_as', 'data_mount', 'ports', 'stop')
# Settings that go on purpose, by image. A server loses their value with the update.
GONE = {}


def problems(released, template, gone=()):
    """Why a server of the released version could not take the template, whatever its settings are."""
    found = [f'{key} differs' for key in SAME if released.get(key) != template.get(key)]
    before, now = released['configuration_schema'], template['configuration_schema']
    for name, old in before['properties'].items():
        new = now['properties'].get(name)
        if new is None:
            if name not in gone:
                found.append(f'{name} is gone')
            continue
        if old['type'] != new['type']:
            found.append(f'{name} has another type')
        if old.get('sensitive', False) != new.get('sensitive', False):
            found.append(f'{name} is secret in only one of them')
        if 'enum' in new and not set(old.get('enum', [None])) <= set(new['enum']):
            found.append(f'{name} allows fewer values')
        for least, most in [('minimum', 'maximum'), ('minLength', 'maxLength')]:
            lowest, highest = old.get(least, float('-inf')), old.get(most, float('inf'))
            if new.get(least, float('-inf')) > lowest or new.get(most, float('inf')) < highest:
                found.append(f'{name} has a narrower range')
    for name in now['required']:
        if name not in before['required'] and 'default' not in now['properties'][name]:
            found.append(f'{name} is required and has no default')
    return found


def last_releases():
    """The last released manifest of each image."""
    last = {}
    for path in json.loads((ROOT / 'catalog.json').read_text())['manifests']:
        image, version = re.fullmatch(r'releases/([^/]+)/([0-9.]+)\.json', path).groups()
        number = tuple(map(int, version.split('.')))
        last[image] = max(last.get(image, ((), '')), (number, path))
    return {image: json.loads((ROOT / path).read_text()) for image, (_, path) in last.items()}


class UpdateTests(unittest.TestCase):
    def test_servers_take_the_next_version_of_their_game(self):
        for image, released in last_releases().items():
            template = json.loads((ROOT / 'images' / image / 'template.json').read_text())
            with self.subTest(image=image):
                self.assertEqual(problems(released, template, GONE.get(image, ())), [])

    def test_settings_may_only_grow(self):
        def version(properties, required=(), **other):
            schema = {'type': 'object', 'required': list(required), 'properties': properties}
            return {'id': 'a', 'stop': {'command': 'stop'}, 'configuration_schema': schema, **other}

        released = version({
            'MAP': {'type': 'string', 'enum': ['a', 'b'], 'create_only': True},
            'NAME': {'type': 'string', 'minLength': 1, 'maxLength': 60},
            'PLAYERS': {'type': 'integer', 'minimum': 1, 'maximum': 20},
            'KEY': {'type': 'string', 'sensitive': True},
        }, ['NAME'])

        def changed(name, required=('NAME',), **field):
            properties = released['configuration_schema']['properties']
            return version(properties | {name: properties.get(name, {}) | field}, required)

        for template in [
                released,
                changed('MAP', enum=['b', 'c', 'a'], create_only=False),
                changed('NAME', minLength=0, maxLength=80, default='Ours'),
                changed('PLAYERS', minimum=0, maximum=100),
                changed('RULES', type='string'),
                changed('RULES', ['NAME', 'RULES'], type='string', default='easy')]:
            self.assertEqual(problems(released, template), [])
        for template, problem in [
                (dict(released, stop={'command': 'quit'}), 'stop differs'),
                (changed('MAP', enum=['a', 'c']), 'MAP allows fewer values'),
                (changed('NAME', enum=['Ours']), 'NAME allows fewer values'),
                (changed('NAME', maxLength=59), 'NAME has a narrower range'),
                (changed('NAME', minLength=2), 'NAME has a narrower range'),
                (changed('PLAYERS', minimum=2), 'PLAYERS has a narrower range'),
                (changed('PLAYERS', maximum=19), 'PLAYERS has a narrower range'),
                (changed('MAP', minLength=1), 'MAP has a narrower range'),
                (changed('PLAYERS', type='string'), 'PLAYERS has another type'),
                (changed('NAME', sensitive=True), 'NAME is secret in only one of them'),
                (changed('KEY', sensitive=False), 'KEY is secret in only one of them'),
                (changed('MAP', ['NAME', 'MAP']), 'MAP is required and has no default'),
                (changed('RULES', ['NAME', 'RULES'], type='string'), 'RULES is required and has no default')]:
            self.assertEqual(problems(released, template), [problem])
        without = version({name: field for name, field in released['configuration_schema']['properties'].items()
                           if name != 'KEY'}, ['NAME'])
        self.assertEqual(problems(released, without), ['KEY is gone'])
        self.assertEqual(problems(released, without, ['KEY']), [])
