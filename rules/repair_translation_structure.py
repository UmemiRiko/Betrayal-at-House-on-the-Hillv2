"""Repair verified PDF line-wrap headings; keep an explicit source repair trail."""
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WRAPS = {
    1: ("The Mummy Must Do This during", "Its Turn"),
    2: ("If You Summon the", "Ghost First . . ."),
    4: ("The Spider Must Do This during", "Its Turn"),
    20: ("How to Get the Ghost Bride", "Married"),
    22: ("Each Player Must Do This", "Every Turn"),
    29: ("Frankenstein’s", "Monster"),
    32: ("How to Prevent the Heroes’", "Escape"),
    47: ("Ouroboros", "Head"),
}


def main():
    changed = 0
    for path in (ROOT / "rules/translations/zh-CN").glob('*/*.json'):
        data = json.loads(path.read_text(encoding='utf-8'))
        parts, dirty = data['paragraphs'], False
        for part in parts:
            if re.fullmatch(r'(?:Speed|Might|Sanity|Knowledge)\s+(?:\d+|X)', part['source']) and part['kind'] != 'stats':
                part['kind'] = 'stats'
                dirty = True
        expected = WRAPS.get(data['number']) if data['side'] == 'traitor' else None
        if expected:
            for index in range(len(parts)-1):
                if (parts[index]['source'], parts[index+1]['source']) == expected:
                    first, second = parts[index:index+2]
                    if first['pdf_page'] != second['pdf_page']:
                        raise ValueError('Unexpected cross-page heading')
                    first['source'] += ' ' + second['source']
                    first['zh'] += ' ' + second['zh']
                    del parts[index+1]
                    data.setdefault('source_repairs', []).append(dict(kind='joined_wrapped_heading',
                        originals=list(expected), source=first['source'], pdf_page=first['pdf_page']))
                    dirty = True
                    break
        if dirty:
            source = [{k: p[k] for k in ('kind', 'source', 'pdf_page')} for p in parts]
            data['source_content_sha256'] = hashlib.sha256(json.dumps(source, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
            changed += 1
    print(f'Repaired source structure in {changed} chapters.')


if __name__ == '__main__':
    main()
