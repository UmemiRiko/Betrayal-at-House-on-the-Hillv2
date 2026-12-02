"""Rebuild curated common-rule excerpts from the supplied second-edition PDF."""
import hashlib
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from main.catalog import Catalog
from pypdf import PdfReader


def normalize(text):
    return re.sub(r"\s+", " ", text).strip()


# Boundaries refer to the public common rulebook, never another haunt's secrets.
SPECS = {
    "hidden_traitor": ("隐藏奸徒通则", [17, 18], [9, 10], [
        (9, "A few of the haunts feature a hidden traitor", "F3148UU00_",
         "少数作祟使用隐藏奸徒，其身份对其他玩家保密。取同色小怪物标记，编号从 1 到玩家人数，洗混后每人暗发一枚（S 面朝上）。拿到 1 号的是奸徒。从揭示者左手边玩家开始，按正常方向继续。具体剧本可以改变发标记方式。"),
        (10, "Haunts with hidden traitors do not appear", "Unless the haunt says otherwise, the hidden traitor",
         "隐藏奸徒剧本的目标和能力写在《好人规则书》的对应章节中，由所有玩家共同阅读；不使用《奸徒规则书》中另一号剧本的内容。"),
        (10, "Unless the haunt says otherwise, the hidden traitor", "Whenever an explorer dies",
         "除非本章另有规定，隐藏奸徒可随时翻开自己的 1 号标记公开身份。例如，可以在面对陷阱或危险时公开身份，以使用通常的奸徒能力避免该效果或伤害。"),
        (10, "Whenever an explorer dies", "Unless the haunt says otherwise, any explorer",
         "探索者死亡时，该玩家翻开自己的标记公开身份。除此以外，只有奸徒可以主动翻开自己的暗标记；其他玩家不能随意公开暗标记。你可以声称自己不是奸徒，但其他人只能选择是否相信。具体剧本的公开身份例外优先。"),
        (10, "Unless the haunt says otherwise, any explorer", "Unless the haunt says otherwise, everyone",
         "除非本章另有规定，作祟开始后，任何探索者都可因真实或假装的怀疑攻击另一名探索者；具体攻击仍遵守通常的回合与次数规则。"),
        (10, "Unless the haunt says otherwise, everyone", "How Monsters Work",
         "除非本章另有规定，所有讨论都必须让全桌玩家听见；不能离开桌边进行私下讨论。"),
    ]),
    "traitor_powers": ("奸徒的新能力", [17], [9], [
        (9, "When your explorer becomes a traitor", "• You can use any beneficial text",
         "探索者成为奸徒时，解除此前抽到的事件对自己的妨碍，例如瓦砾或蛛网。除非本章另有规定，奸徒还可使用下列能力。隐藏奸徒应同时遵守隐藏身份及本章的公开限制。"),
        (9, "• You can use any beneficial text", "• You can choose not to be affected",
         "可以利用房间的有益文字，并忽略有害文字。通过旋转墙不必检定；使用神秘电梯时可选择它到达的楼层。进入煤槽仍须滑到地下室平台。"),
        (9, "• You can choose not to be affected", "• After you finish your turn",
         "可以选择不受事件牌或咬伤预兆的影响。若选择接受某张牌的影响，必须在读牌后、掷骰或进行牌上任何操作前决定；一旦接受，就必须承担掷骰结果和惩罚。"),
        (9, "• After you finish your turn", "Haunts with a Hidden Traitor",
         "自己的回合结束后，移动并攻击所控制的所有怪物。即使奸徒死亡，仍由该玩家控制怪物；某些作祟中，怪物仍能替奸徒完成获胜目标。"),
    ]),
    "monsters": ("怪物行动通则", [18], [10], [
        (10, "Monsters behave a little differently", "• Monsters move differently.",
         "除非本章另有规定，怪物遵守以下规则。每只怪物完成移动和全部行动后，才轮到下一只。"),
        (10, "• Monsters move differently.", "• Most monsters can’t be killed.",
         "怪物回合开始时，掷与速度相等数量的骰子，总点数就是可移动格数。同类怪物成群时，例如蝙蝠或僵尸，只掷一次；该类每只怪物均可移动这个格数。"),
        (10, "• Most monsters can’t be killed.", "• Like explorers, a monster can attack",
         "多数怪物不会被杀死。怪物受到任何伤害时改为眩晕，将标记翻到 S 面，并跳过其下一个回合；该回合结束时翻回。眩晕怪物不阻碍探索者移动。本章即使规定受伤时采用其他处理，明确造成眩晕的效果仍可使其眩晕。"),
        (10, "• Like explorers, a monster can attack", "• Like the tr aitor, monsters",
         "怪物每回合也只能攻击一次，常可用力量以外的属性攻击。除非本章允许，怪物不能进行基础规则第 13 页所列的特殊攻击。"),
        (10, "• Like the tr aitor, monsters", "• Monsters can use the special movement",
         "怪物可忽略房间板块的有害文字；进入煤槽仍须滑到地下室平台。通过旋转墙不必掷骰，可以自由沿煤槽或坍塌房间上下移动，也可攀上画廊。但不能利用食物储藏室、健身房等房间文字增加属性。"),
        (10, "• Monsters can use the special movement", "• Monsters can’t explore new rooms.",
         "怪物可使用卡牌提供的特殊移动方式，例如秘密楼梯和秘密通道。"),
        (10, "• Monsters can’t explore new rooms.", "• Monsters can’t carry items",
         "怪物不能探索新房间。"),
        (10, "• Monsters can’t carry items", "• If a monster gets stuck in the basement",
         "除非本章允许，怪物不能携带物品。允许携物的怪物眩晕时会掉落所有物品，在房间放置物品堆标记；必须等到某个不再眩晕的回合，才能重新拾取。"),
        (10, "• If a monster gets stuck in the basement", "What Happens to My Stuff if I Die?",
         "若怪物被困地下室且无法到达英雄处，奸徒可在自己的回合从房间堆搜索地下室楼梯，接在任一地下室空门旁，然后洗混房间堆。若本章允许怪物探索新房间，则不适用这条解困规则。"),
    ]),
    "special_attacks": ("特殊攻击通则", [13], [7], [
        (7, "Distance Attacks:", "Stealing Items:",
         "远程攻击：左轮手枪的能力属于远程攻击，可攻击视线内另一个房间的目标。视线必须沿连续、不中断的直线门道延伸。若远程攻击的目标击败你，你不受伤害；某些怪物也能进行远程攻击。"),
        (7, "Stealing Items:", "F3148UU00_",
         "偷取物品：若攻击本应造成至少 2 点身体伤害，可改为偷取一件可交易的物品或预兆，不造成该次伤害。不能通过远程攻击偷取。部分作祟会修改此规则，应以本章说明为准。"),
    ]),
}


def build():
    catalog = Catalog()
    path = "rules/规则书.pdf"
    raw = (catalog.root / path).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != catalog.sources[path]["sha256"]:
        raise ValueError("Common rulebook changed")
    reader = PdfReader(catalog.root / path)
    pages = {i + 1: normalize(p.extract_text()) for i, p in enumerate(reader.pages)}
    refs = {}
    for key, (title, printed, pdf, parts) in SPECS.items():
        paragraphs = []
        for page, start, end, zh in parts:
            text = pages[page]
            left = text.index(start)
            right = text.index(end, left + len(start))
            paragraphs.append(dict(source=text[left:right].strip(), zh=zh, pdf_page=page))
        refs[key] = dict(id=key, title_zh=title, source_path=path, source_sha256=digest,
                         printed_pages=printed, pdf_pages=pdf, translation_method="prepared_translation_checked_against_source",
                         paragraphs=paragraphs)
    output = catalog.root / "rules" / "translations" / "common_references.json"
    output.write_text(json.dumps(dict(schema_version=1, references=refs), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Built {len(refs)} common-rule references.")


if __name__ == "__main__":
    build()
