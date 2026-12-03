"""Regression coverage for the December feedback against the current v1.3 code."""
from copy import deepcopy
import random
from tempfile import TemporaryDirectory
import unittest

from main.app import create_app
from main.catalog import Catalog
from main.errors import GameError
from main.game_store import GameStore
from main.state import uid, validate_state

CATALOG = Catalog()


def seed(store, count=3):
    def go(actor, kind, **payload):
        return store.commit(actor, dict(action_id=uid('a'), game_id=store.state['game_id'],
            expected_version=store.state['version'], type=kind, payload=payload))
    for i in range(count):
        go(f'p{i}', 'join', nickname=f'Player {i}', recovery_code=f'preview-p{i}')
        if i == 0 and count > 6:
            go('p0', 'set_settings', expanded_players=True)
    chosen, colors = [], set()
    for cid, char in CATALOG.characters.items():
        if count > 6 or char['color'] not in colors:
            chosen.append(cid)
            colors.add(char['color'])
        if len(chosen) == count:
            break
    for i, cid in enumerate(chosen):
        go(f'p{i}', 'choose_character', character_id=cid)
    go('p0', 'start_game')
    go('p0', 'set_turn', player_id='p0')
    return go


class FeedbackTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(prefix='house-feedback-')
        self.addCleanup(self.temp.cleanup)
        self.store = GameStore(CATALOG, self.temp.name, random.Random(31))
        self.go = seed(self.store)

    def draw(self, kind, actor='p0', recipient=None):
        cid = self.store.state['card_zones']['deck:'+kind][0]
        self.go(actor, 'draw_card', deck=kind, player_id=recipient or actor)
        return cid

    def assert_denied_unchanged(self, actor, kind, **payload):
        before = deepcopy(self.store.state)
        with self.assertRaises(GameError):
            self.go(actor, kind, **payload)
        self.assertEqual(self.store.state, before)

    def haunt(self, number=34):
        self.go('p0', 'force_haunt', number=number, revealer_player_id='p0', confirm=True)
        for pid in self.store.state['seat_order']:
            self.go(pid, 'ready')

    def test_event_draw_public_effect_and_recipient_only_popup(self):
        cid = self.draw('event', recipient='p1')
        for pid in ('p0', 'p1', 'p2', None):
            view = self.store.snapshot(pid)['view']
            self.assertEqual(view['log'][-1]['card_ids'], [cid])
            self.assertEqual(view['log'][-1]['card_draws'], [{'card_id':cid, 'player_id':'p1'}] if pid == 'p1' else [])
            self.assertEqual('pending:p1' in view['card_zones'], pid == 'p1')
        self.assert_denied_unchanged('p0', 'resolve_event', card_id=cid)

    def test_all_draw_types_emit_popup_metadata(self):
        for kind in ('item', 'event', 'omen'):
            cid = self.draw(kind)
            entry = self.store.snapshot('p0')['view']['log'][-1]
            self.assertEqual(entry['card_draws'], [{'card_id':cid, 'player_id':'p0'}])
            self.assertEqual(entry['game_id'], self.store.state['game_id'])

    def test_return_all_card_types_off_turn(self):
        for kind in ('item', 'event', 'omen'):
            cid = self.draw(kind, actor='p1')
            self.go('p1', 'return_card', card_id=cid)
            self.assertIn(cid, self.store.state['card_zones']['deck:'+kind])
            self.assertNotIn(cid, self.store.state['card_settlements'])
            validate_state(self.store.state, CATALOG)

    def test_omen_return_decrements_and_cancels_pending_check(self):
        cid = self.draw('omen')
        self.assertEqual(self.store.state['haunt']['omen_count'], 1)
        self.go('p0', 'return_card', card_id=cid)
        self.assertEqual(self.store.state['haunt']['omen_count'], 0)
        self.assertIsNone(self.store.state['pending']['omen_check'])
        self.assert_denied_unchanged('p0', 'return_card', card_id=cid)
        self.draw('omen')
        self.assertEqual(self.store.state['haunt']['omen_count'], 1)

    def test_old_deck_tool_omen_return_uses_same_bookkeeping(self):
        cid = self.draw('omen')
        self.go('p0', 'deck_tool', deck='omen', operation='return_shuffle', card_id=cid)
        self.assertEqual(self.store.state['haunt']['omen_count'], 0)
        self.assertIsNone(self.store.state['pending']['omen_check'])

    def test_transfer_to_deck_cannot_bypass_omen_count(self):
        cid = self.draw('omen')
        self.go('p0', 'transfer_card', card_id=cid, target_zone='deck:omen')
        self.assertEqual(self.store.state['haunt']['omen_count'], 0)

    def test_cannot_return_someone_elses_pending_event(self):
        cid = self.draw('event', actor='p1')
        self.assert_denied_unchanged('p0', 'return_card', card_id=cid)

    def test_settled_cards_newest_first(self):
        first, second = self.draw('event'), self.draw('event')
        self.go('p0', 'resolve_event', card_id=second, keep=True)
        self.go('p0', 'resolve_event', card_id=first, keep=False)
        view = self.store.snapshot('p0')['view']
        self.assertEqual(view['settled_card_ids'][:2], [first, second])
        self.go('p0', 'return_card', card_id=first)
        self.assertEqual(self.store.snapshot('p0')['view']['settled_card_ids'], [second])

    def test_pending_events_do_not_appear_as_settled(self):
        cid = self.draw('event')
        self.assertNotIn(cid, self.store.snapshot('p0')['view']['settled_card_ids'])

    def test_settlement_order_persists_across_restart(self):
        first, second = self.draw('event'), self.draw('event')
        for cid in (first, second):
            self.go('p0', 'resolve_event', card_id=cid)
        reloaded = GameStore(CATALOG, self.temp.name)
        self.assertEqual(reloaded.snapshot('p0')['view']['settled_card_ids'][:2], [second, first])

    def test_dice_result_attached_to_its_action(self):
        self.go('p1', 'roll_dice', count=4, purpose='Reaction', modifier=2)
        entry = self.store.snapshot('p2')['view']['log'][-1]
        self.assertEqual(len(entry['dice_results']), 1)
        roll = entry['dice_results'][0]
        self.assertEqual(roll['total'], sum(roll['values'])+2)
        self.assertEqual(roll['purpose'], 'Reaction')

    def test_duplicate_draw_request_does_not_draw_again(self):
        state = self.store.state
        request = dict(action_id=uid('a'), game_id=state['game_id'], expected_version=state['version'],
                       type='draw_card', payload={'deck':'event'})
        self.store.commit('p0', request)
        version = self.store.state['version']
        result = self.store.commit('p0', request)
        self.assertTrue(result['result']['duplicate'])
        self.assertEqual(self.store.state['version'], version)
        self.assertEqual(len(self.store.state['card_zones']['pending:p0']), 1)

    def test_return_room_and_floor_inventory(self):
        tile_id = CATALOG.rooms['ballroom']['tile_id']
        before = len(self.store.state['tile_deck'])
        self.go('p0', 'manual_place_tile', definition_id=tile_id, floor='ground', x=5, y=5)
        tid = next(tid for tid, t in self.store.state['board']['tiles'].items() if t['definition_id']==tile_id)
        self.go('p0', 'remove_tile', tile_id=tid)
        self.assertEqual(len(self.store.state['tile_deck']), before)
        self.assertIn(tile_id, self.store.state['tile_deck'])

    def test_cannot_return_starting_or_occupied_room(self):
        tid = next(iter(self.store.state['board']['tiles']))
        self.assert_denied_unchanged('p0', 'remove_tile', tile_id=tid)
        definition = CATALOG.rooms['ballroom']['tile_id']
        self.go('p0', 'manual_place_tile', definition_id=definition, floor='ground', x=5, y=5)
        room = next(r for r in self.store.state['board']['rooms'].values() if r['definition_id']=='ballroom')
        self.go('p1', 'move_entity', entity_id=self.store.state['players']['p1']['entity_id'], target_room_instance_id=room['instance_id'])
        self.assert_denied_unchanged('p0', 'remove_tile', tile_id=room['tile_instance_id'])

    def test_three_player_round_only_advances_after_all_three(self):
        for i in range(3):
            self.assertEqual(self.store.state['turn']['round_number'], 1)
            self.go(self.store.state['turn']['player_id'], 'next_turn')
        self.assertEqual(self.store.state['turn']['round_number'], 2)
        self.assertEqual(self.store.state['turn']['number'], 4)

    def test_eight_player_round_and_character_pairs(self):
        with TemporaryDirectory() as directory:
            store = GameStore(CATALOG, directory, random.Random(11))
            go = seed(store, 8)
            for i in range(8):
                self.assertEqual(store.state['turn']['round_number'], 1)
                go(store.state['turn']['player_id'], 'next_turn')
            self.assertEqual(store.state['turn']['round_number'], 2)

    def test_monster_stage_does_not_complete_an_extra_turn(self):
        self.go('p0', 'force_haunt', number=34, revealer_player_id='p0', confirm=True)
        traitor = next(pid for pid, role in self.store.state['haunt']['identities'].items() if role=='traitor')
        room = self.store.state['entities'][self.store.state['players'][traitor]['entity_id']]['position']['room_instance_id']
        self.go(traitor, 'add_monster', name='Test monster', room_instance_id=room)
        for pid in self.store.state['seat_order']:
            self.go(pid, 'ready')
        for i in range(3):
            actor = self.store.state['turn']['player_id']
            self.go(actor, 'next_turn')
            if self.store.state['turn']['stage']=='monster':
                self.assertEqual(self.store.state['turn']['round_number'], 1)
                self.go(actor, 'next_turn')
        self.assertEqual(self.store.state['turn']['round_number'], 2)

    def test_dead_player_does_not_block_round_completion(self):
        self.haunt()
        actor = self.store.state['turn']['player_id']
        dead = next(pid for pid in self.store.state['seat_order'] if pid!=actor)
        self.go(dead, 'edit_entity', entity_id=self.store.state['players'][dead]['entity_id'], status='dead')
        for _ in range(2):
            self.go(self.store.state['turn']['player_id'], 'next_turn')
        self.assertEqual(self.store.state['turn']['round_number'], 2)

    def test_haunt_resets_whole_round_but_keeps_private_roles(self):
        for _ in range(5):
            self.go(self.store.state['turn']['player_id'], 'next_turn')
        self.haunt()
        self.assertEqual(self.store.state['turn']['round_number'], 1)
        self.assertEqual(self.store.state['turn']['number'], 1)
        for viewer in ('p0','p1','p2'):
            view = self.store.snapshot(viewer)['view']
            for pid in ('p0','p1','p2'):
                self.assertEqual('faction' in view['players'][pid], pid==viewer)

    def test_schema_two_migration_preserves_serial_and_events(self):
        cid = self.draw('event')
        state = self.store.state
        state['turn'].pop('round_number')
        state['turn'].pop('round_completed')
        state.pop('card_settlements')
        serial = state['turn']['number']
        self.store._save(state)
        reloaded = GameStore(CATALOG, self.temp.name)
        self.assertEqual(reloaded.state['turn']['number'], serial)
        self.assertIn(cid, reloaded.state['card_zones']['pending:p0'])
        self.assertEqual(reloaded.state['turn']['round_number'], 1)

    def test_http_views_keep_own_pending_permissions(self):
        self.draw('event', recipient='p1')
        app = create_app(self.temp.name, {'TESTING':True})
        client = app.test_client()
        with client.session_transaction() as session:
            session['player_id']='p2'
        data = client.get('/api/bootstrap').get_json()['view']
        self.assertNotIn('pending:p1', data['card_zones'])
        self.assertIn('event', CATALOG.cards[data['log'][-1]['card_ids'][0]]['type'])
        self.assertEqual(data['log'][-1]['card_draws'], [])

    def test_two_vault_rewards_both_have_popup_metadata(self):
        definition = CATALOG.rooms['vault']
        floor = definition['allowed_floors'][0]
        self.go('p0', 'manual_place_tile', definition_id=definition['tile_id'], floor=floor, x=6, y=6)
        room = next(r for r in self.store.state['board']['rooms'].values() if r['definition_id']=='vault')
        zones = definition.get('zones', [])
        self.go('p0', 'move_entity', entity_id=self.store.state['players']['p0']['entity_id'],
                target_room_instance_id=room['instance_id'], target_zone_id=zones[0]['id'] if zones else None)
        self.go('p0', 'open_vault', room_instance_id=room['instance_id'], confirm_success=True)
        entry = self.store.snapshot('p0')['view']['log'][-1]
        self.assertEqual(len(entry['card_ids']), 2)
        self.assertEqual({d['card_id'] for d in entry['card_draws']}, set(entry['card_ids']))
        self.assertEqual(self.store.snapshot('p1')['view']['log'][-1]['card_draws'], [])

    def test_private_dice_still_private_after_log_merge(self):
        self.haunt(41)
        traitor = next(p for p, role in self.store.state['haunt']['identities'].items() if role=='traitor')
        self.go(traitor, 'roll_dice', count=2, purpose='Private roll')
        version = self.store.state['version']
        self.assertEqual(len(self.store.snapshot(traitor)['view']['log'][-1]['dice_results']), 1)
        for pid in self.store.state['seat_order']:
            if pid != traitor:
                self.assertFalse(any(e['version']==version for e in self.store.snapshot(pid)['view']['log']))
                self.assertFalse(any(r['purpose']=='Private roll' for r in self.store.snapshot(pid)['view']['dice_history']))


if __name__ == '__main__':
    unittest.main()
