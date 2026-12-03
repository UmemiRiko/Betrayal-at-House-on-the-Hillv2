"""Canonical proofreading terms sourced from the actual game catalog."""
from collections import defaultdict
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def normalize_source(text):
    text = text.replace('’', "'").replace('ﬂ', 'fl').replace('ﬁ', 'fi')
    # Repair common split ligatures in the supplied PDF's selectable text.
    text = re.sub(r'(?<=\w)(fi|fl)\s+(?=[a-z])', r'\1', text)
    text = re.sub(r'\b(fi|fl)\s+(?=[a-z])', r'\1', text)
    text = re.sub(r'\s*/\s*', '/', text)
    return re.sub(r'\s+', ' ', text).strip()


def canonical_terms(catalog):
    data = json.loads((ROOT / 'rules/translation_glossary.json').read_text(encoding='utf-8'))
    terms = defaultdict(set)
    for collection in (catalog.characters, catalog.rooms, catalog.cards):
        for item in collection.values():
            terms[normalize_source(item['name_en'])].add(item['name_zh'])
    for english, chinese in data['terms'].items():
        terms[normalize_source(english)].add(chinese)
    for alias, canonical in data['plural_aliases'].items():
        terms[normalize_source(alias)].update(terms[normalize_source(canonical)])
    return terms, data


def required_terms(source, number, terms, catalog_names=()):
    text = normalize_source(source)
    candidates = []
    for english, chinese in terms.items():
        if english == 'Death' and number != 37 or english in ('Root', 'Roots') and number != 7:
            continue
        if english == 'Bride' and number != 30:
            continue
        if english in ('Arm', 'Arms', 'Head') and number != 23 or english in ('Tip', 'Tips') and number != 7:
            continue
        # Proper names require their capitalization: lowercase nightmare, bat,
        # victim or alien can be ordinary narration rather than a named creature.
        flags = 0 if english in catalog_names or english[0].isupper() else re.I
        pattern = r'(?<![A-Za-z])' + re.escape(english) + r'(?![A-Za-z])'
        for match in re.finditer(pattern, text, flags):
            candidates.append((match.start(), match.end(), english, chinese))
    occupied, required = set(), []
    for start, end, english, chinese in sorted(candidates, key=lambda x: -(x[1]-x[0])):
        cells = set(range(start, end))
        if occupied & cells:
            continue
        occupied |= cells
        if english not in {name for name, _ in required}:
            required.append((english, chinese))
    return required


def term_failures(catalog, paths=None):
    terms, glossary = canonical_terms(catalog)
    catalog_names = {normalize_source(item['name_en']) for coll in (catalog.characters, catalog.rooms, catalog.cards) for item in coll.values()}
    paths = paths or sorted((catalog.root / 'rules/translations/zh-CN').glob('*/*.json'))
    failures = []
    for path in paths:
        doc = json.loads(path.read_text(encoding='utf-8'))
        for index, part in enumerate(doc['paragraphs']):
            for english, expected in required_terms(part['source'], doc['number'], terms, catalog_names):
                if not any(word in part['zh'] for word in expected):
                    failures.append((doc['number'], doc['side'], index, english, sorted(expected)))
            for word in glossary['forbidden_translations']:
                if word in part['zh']:
                    failures.append((doc['number'], doc['side'], index, 'forbidden:'+word, []))
    return failures


if __name__ == '__main__':
    import sys
    sys.path.insert(0, str(ROOT))
    from main.catalog import Catalog
    failures = term_failures(Catalog())
    print(f'{len(failures)} canonical-term findings')
    for finding in failures:
        print(*finding, sep=' | ')
