"""Cross-chapter corrections found during independent terminology/quantity QA."""
import hashlib
import json
from pathlib import Path
from proofreading_tools import write_reviewed

ROOT = Path(__file__).resolve().parents[1]
CHANGES = {
    (2, 'survivor', 10): [('放在自己的人物卡上', '放在自己探索者的角色卡上')],
    (5, 'traitor', 3): [('在你的角色卡上', '在你的探索者的角色卡上')],
    (15, 'survivor', 5): [('如何屠龙', '如何杀死巨龙')],
    (19, 'survivor', 8): [('放一枚知识检定标记', '放 1 枚知识检定标记')],
    (23, 'survivor', 12): [('三枚标记全部放入后', '全部 3 枚标记放入后')],
    (23, 'traitor', 8): [('该生物的头来杀死它', '该生物的头部，以将其杀死')],
    (28, 'survivor', 6): [('按通常规则使其眩晕', '按通常的怪物规则使其眩晕')],
    (34, 'survivor', 8): [('若项圈即将杀死你', '若项圈即将杀死你的探索者')],
    (43, 'survivor', 19): [('变成外星人', '该探索者变成外星人')],
    (44, 'traitor', 10): [('力量和速度各增加1点', '力量增加 1 点，速度增加 1 点')],
    (44, 'traitor', 11): [('理智和知识各增加1点', '理智增加 1 点，知识增加 1 点')],
    (44, 'traitor', 13): [('一项身体属性和一项精神属性各降低1点', '一项身体属性降低 1 点，一项精神属性降低 1 点')],
    (44, 'traitor', 14): [('力量和速度各降低1点', '力量降低 1 点，速度降低 1 点')],
    (48, 'survivor', 10): [('选择一项精神属性和一项身体属性，各降低1点', '选择一项精神属性降低 1 点，并选择一项身体属性降低 1 点')],
    (48, 'traitor', 12): [('选择一项精神属性和一项身体属性，各降低1点', '选择一项精神属性降低 1 点，并选择一项身体属性降低 1 点')],
}


def apply():
    touched = {}
    for (number, side, index), replacements in CHANGES.items():
        path = ROOT / f'rules/translations/zh-CN/{side}/{number:02}.json'
        doc = touched.setdefault((number, side), json.loads(path.read_text(encoding='utf8')))
        for old, new in replacements:
            text = doc['paragraphs'][index]['zh']
            if old in text and new not in text:
                doc['paragraphs'][index]['zh'] = text.replace(old, new)
    for (number, side), doc in touched.items():
        write_reviewed(number, side, [p['zh'] for p in doc['paragraphs']], notes=doc['proofreading']['notes'] + ['跨章节术语及显式数量复核。'])

    path = ROOT / 'rules/translations/zh-CN/survivor/31.json'
    doc = json.loads(path.read_text(encoding='utf8'))
    parts = doc['paragraphs']
    if parts[8]['source'].endswith('an omen') and parts[9]['source'].startswith('symbol.'):
        original = parts[8:10]
        assert original[0]['pdf_page'] == original[1]['pdf_page']
        combined = dict(original[0])
        combined['source'] = original[0]['source'] + ' ' + original[1]['source']
        combined['zh'] = original[0]['zh'] + original[1]['zh']
        parts[8:10] = [combined]
        doc.setdefault('source_repairs', []).append(dict(reason='预兆图标将同一自然段分断；合并原书同页连续文本，不增删原文', original=original, combined=combined['source'], pdf_page=combined['pdf_page']))
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
        write_reviewed(31, 'survivor', [p['zh'] for p in parts], notes=doc['proofreading']['notes'] + ['合并预兆图标两侧断开的同一自然段，确保完整呈现知识／速度 4+ 搜索降落伞。'])


if __name__ == '__main__':
    apply()
