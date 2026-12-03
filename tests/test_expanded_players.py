"""Expanded seats and two-sided character selection follow the lobby setting."""
from copy import deepcopy
import random
from tempfile import TemporaryDirectory
import unittest

from main.catalog import Catalog
from main.errors import GameError
from main.game_store import GameStore
from main.state import max_players, uid, validate_state
from tests.test_feedback import seed

CATALOG = Catalog()


class ExpandedPlayersTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(prefix='expanded-players-test-')
        self.addCleanup(self.temp.cleanup)
        self.store = GameStore(CATALOG, self.temp.name, random.Random(12))

    def go(self, actor, kind, **payload):
        return self.store.commit(actor, dict(action_id=uid('a'), game_id=self.store.state['game_id'],
            expected_version=self.store.state['version'], type=kind, payload=payload))

    def join(self, count):
        for i in range(count):
            self.go(f'p{i}', 'join', nickname=f'Player {i}', recovery_code=f'test-p{i}')

    def pair(self):
        character = next(iter(CATALOG.characters.values()))
        return character['id'], character['paired_character_id']

    def test_default_still_limits_six_seats_and_locks_other_side(self):
        self.join(7)
        self.assertEqual(max_players(self.store.state), 6)
        self.assertTrue(self.store.state['players']['p6']['spectator'])
        front, back = self.pair()
        self.go('p0', 'choose_character', character_id=front)
        with self.assertRaises(GameError):
            self.go('p1', 'choose_character', character_id=back)

    def test_setting_immediately_allows_both_sides_with_three_players(self):
        self.join(3)
        front, back = self.pair()
        self.go('p0', 'choose_character', character_id=front)
        self.go('p0', 'set_settings', expanded_players=True)
        self.go('p1', 'choose_character', character_id=back)
        with self.assertRaises(GameError):
            self.go('p2', 'choose_character', character_id=front)
        third = next(cid for cid in CATALOG.characters if cid not in (front, back))
        self.go('p2', 'choose_character', character_id=third)
        self.go('p0', 'start_game')
        self.assertEqual(len(self.store.state['seat_order']), 3)
        validate_state(self.store.state, CATALOG)

    def test_twelve_unique_characters_start_reload_and_new_game(self):
        go = seed(self.store, 12)
        state = self.store.state
        self.assertEqual(max_players(state), 12)
        self.assertEqual(len(state['seat_order']), 12)
        self.assertEqual({p['character_id'] for p in state['players'].values()}, set(CATALOG.characters))
        self.assertEqual(len(state['entities']), 12)
        reloaded = GameStore(CATALOG, self.temp.name)
        self.assertEqual(reloaded.state['seat_order'], state['seat_order'])
        validate_state(reloaded.state, CATALOG)
        go('p0', 'new_game', confirm=True)
        self.assertTrue(self.store.state['settings']['expanded_players'])
        self.assertEqual(sum(not p['spectator'] for p in self.store.state['players'].values()), 12)
        go('p0', 'start_game')
        self.assertEqual(len(self.store.state['seat_order']), 12)

    def test_thirteenth_join_is_spectator_and_limit_cannot_be_disabled(self):
        self.join(1)
        self.go('p0', 'set_settings', expanded_players=True)
        for i in range(1, 13):
            self.go(f'p{i}', 'join', nickname=f'Player {i}', recovery_code=f'test-p{i}')
        self.assertEqual(sum(not p['spectator'] for p in self.store.state['players'].values()), 12)
        self.assertTrue(self.store.state['players']['p12']['spectator'])
        before = deepcopy(self.store.state)
        with self.assertRaises(GameError):
            self.go('p0', 'set_settings', expanded_players=False)
        self.assertEqual(self.store.state, before)

    def test_disabling_requires_resolving_existing_two_sided_selection(self):
        self.join(3)
        self.go('p0', 'set_settings', expanded_players=True)
        front, back = self.pair()
        self.go('p0', 'choose_character', character_id=front)
        self.go('p1', 'choose_character', character_id=back)
        with self.assertRaises(GameError):
            self.go('p0', 'set_settings', expanded_players=False)
        self.assertTrue(self.store.state['settings']['expanded_players'])
        other = next(cid for cid in CATALOG.characters if cid not in (front, back))
        self.go('p1', 'choose_character', character_id=other)
        self.go('p0', 'set_settings', expanded_players=False)
        self.assertEqual(max_players(self.store.state), 6)
