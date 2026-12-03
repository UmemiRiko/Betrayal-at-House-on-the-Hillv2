"""Reviewed wording for all 80 cards and 47 rooms; base mechanics stay intact.

Source: user-preserved tmp.zip/research English component atlas, and the supplied
second-edition rulebook printed pages 7–13. Empty overrides mean the existing
wording was checked and retained, not that a record was skipped.
"""
from datetime import datetime, timezone
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CARDS = {
    "armor": {"notes_zh": "此物品不能被偷取。"},
    "blood_dagger": {"notes_zh": "此物品不能交易或主动放下，但可以被偷取；被偷走时，原持有者受到 2 颗骰子的身体伤害。"},
    "bell": {
        "rules.2.outcomes.0.effect_zh": "可使任意数量未受阻碍的英雄，各朝铃铛持有者靠近 1 格。",
        "rules.2.outcomes.1.effect_zh": "奸徒可使任意数量怪物，各朝铃铛持有者靠近 1 格。如果持牌者本人是奸徒，此结果无效果；如果没有奸徒，所有怪物均朝铃铛持有者靠近 1 格。",
    },
    "pickpockets_gloves": {"rules.0.summary_zh": "与另一名探索者处于同一房间时，你可以弃掉扒手手套，拿取该探索者携带的任意一件物品。"},
    "bite": {"notes_zh": "此预兆不能主动放下、交易或被偷取。"},
    "dog": {
        "notes_zh": "此预兆是同伴，不能主动放下、交易或被偷取。用一枚与其他怪物颜色不同的小怪物标记表示狗，先放在你所在的房间。",
        "rules.2.summary_zh": "每个自己的回合一次，狗可经门和楼梯前往距离不超过 6 格的已发现房间，并在本回合返回；返回前可拾取、携带和／或放下 1 件物品。狗不受对手阻挡，不能走单向通道或需要检定的房间，也不能携带会减慢移动的物品。",
    },
    "girl": {"notes_zh": "此预兆是同伴，不能主动放下、交易或被偷取。"},
    "madman": {"notes_zh": "此预兆是同伴，不能主动放下、交易或被偷取。"},
    "spirit_board": {"rules.1.summary_zh": "作祟后使用通灵板时，奸徒可使任意数量怪物，各朝通灵板持有者靠近 1 格。如果持牌者本人是奸徒，可以不移动这些怪物；如果没有奸徒，所有怪物都朝通灵板持有者靠近 1 格。"},
    "it_is_meant_to_be": {"rules.0.choices.1.effect_zh": "掷 4 颗骰子并记下结果。未来你选择的一次掷骰，可以直接用该记录值替代掷骰；如果记录值高于被替代掷骰的最大可能结果，则采用该最大可能结果。"},
    "lights_out": {
        "rules.0.summary_zh": "保留此牌；受影响期间，你的每个回合最多移动 1 格。",
        "rules.1.summary_zh": "在与另一名探索者同处一室的情况下结束自己的回合，或在熔炉房结束自己的回合时，弃掉此牌。如果持有‘蜡烛’，也须弃掉此牌。弃牌后恢复正常移动。",
    },
    "revolving_wall": {"rules.0.summary_zh": "在当前房间一面没有出口的墙上，或房间的一个角落，放置墙上开关标记。如果开关另一侧没有房间，从房间牌堆中依次翻找适合当前楼层的房间并摆放；若该楼层已无剩余房间，则弃掉此事件。随后，将自己的探索者移到开关另一侧的房间。"},
    "mystic_slide": {"rules.1.outcomes.1.effect_zh": "从房间牌堆中依次翻找并摆放一块地下室房间板块。使用者坠落到该房间，受到 1 颗骰子的身体伤害；如果牌堆已无地下室房间，则选择一个已在场的地下室房间。如果不是使用者自己的回合，不为落入的房间抽牌。"},
    "the_lost_one": {
        "rules.1.outcomes.2.effect_zh": "从房间牌堆中依次翻找，直到找到一块楼上房间板块；将其摆放，并把自己的探索者移到那里。",
        "rules.1.outcomes.3.effect_zh": "从房间牌堆中依次翻找，直到找到一块地下室房间板块；将其摆放，并把自己的探索者移到那里。",
    },
}
ROOMS = {
    "chapel": {"rules.0.summary_zh": "在这里结束自己的回合时，理智上升 1 格。每名探索者每局只能从礼拜堂获得这项收益一次。"},
    "gymnasium": {"rules.0.summary_zh": "在这里结束自己的回合时，速度上升 1 格。每名探索者每局只能从健身房获得这项收益一次。"},
    "larder": {"rules.0.summary_zh": "在这里结束自己的回合时，力量上升 1 格。每名探索者每局只能从食品储藏室获得这项收益一次。"},
    "library": {"rules.0.summary_zh": "在这里结束自己的回合时，知识上升 1 格。每名探索者每局只能从图书馆获得这项收益一次。"},
    "crypt": {"rules.0.summary_zh": "在这里结束自己的回合时，受到 1 点精神伤害。"},
    "furnace_room": {"rules.0.summary_zh": "在这里结束自己的回合时，受到 1 点身体伤害。"},
    "vault": {
        "rules.0.summary_zh": "进入金库时，位于锁着的金库门外。每个自己的回合，可以尝试一次知识检定来开门。",
        "rules.0.outcomes.1.effect_zh": "金库门保持关闭，本回合停止移动。",
    },
    "collapsed_room": {
        "rules.0.summary_zh": "只有首次发现坍塌房间的探索者必须进行速度检定，结果达到 5+ 才能避免坠落。",
        "rules.0.outcomes.1.effect_zh": "坠入地下室，受到 1 颗骰子的身体伤害。第一名从这里坠落的探索者抽取并摆放一块地下室房间板块，将‘坍塌房间下方’标记放在落点，供之后坠落者使用。新板块须接在已有地下室房间旁；若没有其他房间，则接在地下室平台旁。",
        "rules.2.summary_zh": "如果最先进入坍塌房间的角色是怪物，则不抽取新板块，改为选择一个已有的地下室房间，将该怪物标记放在那里。",
    },
    "mystic_elevator": {"rules.0.summary_zh": "英雄每个自己的回合只能使用一次神秘电梯。进入时，或整个自己的回合留在电梯内未移动而结束时，掷 2 颗骰子。将电梯整块板块及其中所有内容移到目标楼层的一个合法连接门口。"},
}


def build():
    manifest = json.loads((ROOT / 'rules/base_data_manifest.json').read_text(encoding='utf8'))
    files = ['cards/items.json', 'cards/omens.json', 'cards/events.json', 'rooms/rooms.json']
    reviewed = {'cards': [], 'rooms': []}
    for filename in files:
        key = 'rooms' if filename.startswith('rooms/') else 'cards'
        data = json.loads((ROOT / filename).read_text(encoding='utf8'))
        reviewed[key].extend(record['id'] for record in data[key])
    data = dict(schema_version=1, language='zh-CN', revision='zh-CN-proofread-2026-12-03-v1',
                reviewed_at=datetime.now(timezone.utc).isoformat(), reviewed=reviewed,
                review_scope='all_mechanical_explanations_and_canonical_names',
                sources=['用户备份 tmp.zip 中的英文组件参考图：research/3.jpg、4.jpg、5.jpg、1.jpg、2.jpg',
                         'rules/规则书.pdf，印刷第 7–13 页的房间、物品、检定及攻击补充规则'],
                base_sources={entry['path']: entry['sha256'] for entry in manifest['catalogs'] if entry['path'] in files},
                overrides={'cards': CARDS, 'rooms': ROOMS})
    (ROOT / 'rules/translations/components.zh-CN.json').write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf8')


if __name__ == '__main__':
    build()
