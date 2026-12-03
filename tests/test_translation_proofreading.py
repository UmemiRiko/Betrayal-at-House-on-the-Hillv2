"""Translation integrity, text-only component updates and private reading regression."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from main.app import create_app
from main.catalog import Catalog
from main.localization import apply_component_translations
from rules.validate_translations import validate_proofreading
from tests.test_feedback import seed


def without_chinese(value):
    if isinstance(value, dict):
        return {k: without_chinese(v) for k, v in value.items() if not k.endswith('_zh')}
    if isinstance(value, list):
        return [without_chinese(v) for v in value]
    return value


class TranslationDataTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = Catalog()

    def test_all_reviewed_sources_digests_and_terms(self):
        self.assertEqual(validate_proofreading(self.catalog), (100, 80, 47))

    def test_component_wording_keeps_save_fingerprint_and_mechanical_data(self):
        catalog = self.catalog
        manifest = catalog.read('rules/base_data_manifest.json')
        expected = hashlib.sha256(''.join(entry['sha256'] for entry in manifest['catalogs']).encode()).hexdigest()
        self.assertEqual(catalog.fingerprint, expected)
        for filename in ('cards/items.json', 'cards/omens.json', 'cards/events.json', 'rooms/rooms.json'):
            key = 'rooms' if filename.startswith('rooms/') else 'cards'
            for record in catalog.read(filename)[key]:
                actual = getattr(catalog, key)[record['id']]
                self.assertEqual(without_chinese(record), without_chinese(actual), record['id'])
                self.assertEqual(record['name_zh'], actual['name_zh'])

    def test_component_text_layer_cannot_override_dice_or_other_mechanics(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'rules/translations/components.zh-CN.json'
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(dict(schema_version=1, base_sources={}, overrides=dict(cards=dict(axe={'rules.0.bonus_dice':99})))), encoding='utf8')
            catalog = SimpleNamespace(root=Path(folder), cards=deepcopy(self.catalog.cards), rooms={}, read=lambda _:dict(catalogs=[]))
            before = deepcopy(catalog.cards)
            with self.assertRaisesRegex(ValueError, '只允许修改中文文字'):
                apply_component_translations(catalog)
            self.assertEqual(catalog.cards, before)

    def test_repaired_chapter_tables_and_complete_search_paragraph(self):
        root = self.catalog.root / 'rules/translations/zh-CN/survivor'
        chapter = json.loads((root/'31.json').read_text(encoding='utf8'))
        paragraph = next(p for p in chapter['paragraphs'] if 'Heroes can still explore' in p['source'])
        for value in ('Knowledge', 'Speed', '4+', 'symbol.'):
            self.assertIn(value, paragraph['source'])
        for value in ('知识', '速度', '4+', '每间房间'):
            self.assertIn(value, paragraph['zh'])
        chapter = json.loads((root/'50.json').read_text(encoding='utf8'))
        texts = [p['zh'] for p in chapter['paragraphs']]
        for clue, room in ((14,'熔炉房'), (15,'塔楼'), (16,'深渊')):
            text = next(t for t in texts if t.startswith(f'{clue}号：'))
            self.assertIn(room, text)
        self.assertLess(next(i for i,t in enumerate(texts) if t.startswith('20号：')), texts.index('特殊攻击规则'))


class PrivateReviewedChapterTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(prefix='translation-test-')
        self.addCleanup(self.temp.cleanup)
        self.app = create_app(self.temp.name, {'TESTING': True})
        self.store = self.app.extensions['game_store']
        self.go = seed(self.store)
        self.client = self.app.test_client()

    def read_as(self, player):
        with self.client.session_transaction() as session:
            session['player_id'] = player
        return self.client.get('/api/haunt/chapter?side=traitor&number=50')

    def test_reviewed_17_keeps_faction_filter_and_original_text(self):
        self.go('p0','force_haunt',number=17,revealer_player_id='p0',confirm=True)
        for player, identity in self.store.state['haunt']['identities'].items():
            response = self.read_as(player)
            self.assertEqual(response.status_code,200)
            data = response.get_json()
            self.assertEqual((data['number'],data['side']),(17,'traitor' if identity=='traitor' else 'survivor'))
            self.assertEqual(data['translation_method'],'ai_proofread_against_source')
            self.assertTrue(all(p['source'] and p['zh'] for p in data['paragraphs']))
            self.assertNotIn('恶作剧鬼',json.dumps(data,ensure_ascii=False))
        response = self.client.get('/haunt/chapter')
        self.assertIn('已按英文原文逐段精校',response.get_data(as_text=True))
        self.assertEqual(response.headers['Cache-Control'],'no-store')
        self.assertEqual(self.read_as('spectator').status_code,403)

    def test_hidden_34_shared_body_still_shows_only_own_identity(self):
        self.go('p0','force_haunt',number=34,revealer_player_id='p0',confirm=True)
        bodies = []
        for player, identity in self.store.state['haunt']['identities'].items():
            data = self.read_as(player).get_json()
            self.assertEqual(data['my_identity'],identity)
            self.assertEqual(data['side'],'survivor')
            self.assertNotIn('identities',data)
            bodies.append(data['paragraphs'])
        self.assertTrue(all(body==bodies[0] for body in bodies))
