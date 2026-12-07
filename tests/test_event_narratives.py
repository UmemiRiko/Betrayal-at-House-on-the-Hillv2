"""Narrative coverage without changing the reviewed card mechanics or saves."""
from copy import deepcopy
import json
import unittest

from main.catalog import Catalog
from rules.event_narratives import apply_event_narratives


def mechanics(value):
    if isinstance(value, dict):
        return {k: mechanics(v) for k, v in value.items() if not k.endswith('_zh')}
    if isinstance(value, list):
        return [mechanics(v) for v in value]
    return value


class EventNarrativeTest(unittest.TestCase):
    def test_every_base_event_has_story_and_valid_source_location(self):
        catalog = Catalog()
        events = [card for card in catalog.public()['cards'].values() if card['type'] == 'event']
        self.assertEqual(len(events), 45)
        for card in events:
            with self.subTest(card=card['id']):
                self.assertTrue(card['flavor_zh'].strip())
                self.assertNotIn('<', card['flavor_zh'])
                self.assertEqual(catalog.cards[card['id']]['source_refs'], ['atlas_event'])
                self.assertEqual(set(catalog.cards[card['id']]['source_locator']), {'row', 'column'})

    def test_all_rolls_ranges_quantities_and_save_hashes_are_unchanged(self):
        catalog = Catalog()
        raw = catalog.read('cards/events.json')['cards']
        fingerprint = catalog.fingerprint
        before = deepcopy(catalog.cards)
        apply_event_narratives(catalog)
        self.assertEqual(catalog.fingerprint, fingerprint)
        self.assertEqual(catalog.cards, before)
        for base in raw:
            with self.subTest(card=base['id']):
                self.assertEqual(mechanics(catalog.cards[base['id']]), mechanics(base))

    def test_result_stories_reach_public_catalog_with_their_exact_result_ranges(self):
        cards = Catalog().public()['cards']
        self.assertIn('茶和蛋糕', cards['phone_call']['rules'][0]['outcomes'][0]['story_zh'])
        self.assertEqual(cards['phone_call']['rules'][0]['outcomes'][0]['min'], 4)
        self.assertIn('棺材', cards['funeral']['rules'][0]['outcomes'][2]['story_zh'])
        self.assertEqual(cards['funeral']['rules'][0]['outcomes'][2]['max'], 1)
        self.assertIn('幻象消失', cards['funeral']['rules'][0]['outcomes'][0]['story_zh'])
        self.assertNotIn('story_zh', cards['footsteps']['rules'][0]['outcomes'][0])


if __name__ == '__main__':
    unittest.main()
