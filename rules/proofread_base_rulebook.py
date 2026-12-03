"""Source-checked corrections to the existing Chinese base-rule transcription."""
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / 'rules/ChineseRules.md'


def apply():
    text = PATH.read_text(encoding='utf8')
    backup = ROOT / 'tmp/proofreading/base_rulebook_original.md'
    backup.parent.mkdir(parents=True, exist_ok=True)
    if not backup.exists():
        backup.write_text(text, encoding='utf8')
    # Rejoin line wraps inside Chinese sentences before checking names/conditions.
    text = re.sub(r'(?<=[\u3400-\u9fff，、：；“（])\n[ \t]*(?=[\u3400-\u9fff”）])', '', text)
    replacements = [
        ('叛徒手册', '奸徒规则书'), ('求生之秘', '好人规则书'), ('叛徒', '奸徒'),
        ('探险者', '探索者'), ('探险家', '探索者'), ('探索家', '探索者'),
        ('作业', '作祟'), ('道具', '物品'), ('指示物', '标记'),
        ('物理伤害', '身体伤害'), ('物理属性', '身体属性'),
        ('“女士”', '“疯汉”'), ('女孩、女士', '女孩、疯汉'), ('狗、女孩、女儿', '狗、女孩、疯汉'),
        ('力量、速度、知识、意志', '力量、速度、知识、理智'),
        ('地下室入口', '地下室平台'), ('楼上入口', '楼上平台'),
        ('主人卧室', '主卧室'), ('运煤坡道', '煤槽'), ('躲方房间', '坍塌房间'),
        ('塌方房间', '坍塌房间'), ('塌方下方', '坍塌房间下方'), ('垃圾房', '杂物房'),
        ('裂口', '深渊'), ('保险库', '金库'), ('高塔', '塔楼'), ('楼座', '画廊'),
        ('橱柜', '食品储藏室'), ('螺旋走廊', '积尘走廊'), ('燃烧房', '烧焦房间'),
        ('隐秘通道', '秘密通道'), ('隐蔽楼梯', '秘密楼梯'), ('神秘滑道', '神秘滑道'),
        ('“血之首”', '“鲜血匕首”'), ('“献祭之首”', '“献祭匕首”'),
        ('斧子', '斧头'), ('左轮枪', '左轮手枪'), ('“矛”', '“长矛”'), ('使用矛攻击', '使用长矛攻击'),
        ('“咬”', '“噬咬”'), ('| 咬 |', '| 噬咬 |'),
        ('投作祟骰', '进行作祟检定'), ('作祟骰', '作祟检定'),
        ('属性骰', '属性检定'), ('任务骰', '任务检定'),
        ('投速度骰', '进行速度检定'), ('投理智骰', '进行理智检定'), ('投知识骰', '进行知识检定'),
        ('掷知识骰4+', '进行知识检定，结果达到4+'), ('驱邪', '驱魔'),
        ('击昏', '眩晕'), ('击晕', '眩晕'), ('木乃伊降临', '木乃伊出没'),
        ('回合/伤害轨', '回合／伤害轨道'), ('奸徒揭示者', '作祟揭示者'),
        ('作祟入口显示', '作祟条目显示'), ('Zoe的', '佐伊的'), ('Zoe就会', '佐伊就会'),
        ('Jenny要', '珍妮要'), ('Jenny依然', '珍妮依然'),
    ]
    for old, new in replacements:
        text = text.replace(old, new)
    text = re.sub(r'(?<!地下)墓穴', '地下墓穴', text)
    text = text.replace('| 露台 | 24 | 7 | 32 | 5 | 16 |', '| 阳台 | 24 | 7 | 32 | 5 | 16 |')
    text = text.replace('庭院', '露台')
    text = re.sub(r'入口(?!大厅)', '入口大厅', text)
    text = text.replace('丢弃', '放下').replace('放下该牌', '弃掉该牌')
    text = text.replace('与奸徒类型，怪物', '与奸徒一样，怪物')
    text = text.replace('除非作者另有说明', '除非作祟另有说明')
    text = text.replace('当任务允许怪物探索新房间时', '当作祟允许怪物探索新房间时')
    text = text.replace('让它们受其保护', '由探索者带领它们')
    text = text.replace('可以移动等于你当前速度的格数', '最多可以移动等于你当前速度的格数')
    text = text.replace('该楼层不能再移动其他板块了', '该楼层不再留有能够连接新房间的门口')
    text = text.replace('以及发生了移动', '即使电梯发生移动，标记也随板块一起移动')
    text = text.replace('物品或者药剂', '物品或者预兆')
    text = text.replace('以及预兆牌才都是武器', '以及预兆牌长矛都是武器')
    text = text.replace('物品牌斧头、匕首、左轮手枪、献祭匕首', '物品牌斧头、鲜血匕首、左轮手枪、献祭匕首')
    text = text.replace('每个回合中，你可以攻击一名对手一次。', '在自己的每个回合中，你最多可以发起一次攻击，攻击同一房间内的一名对手。')
    text = text.replace('你和你的对手使用另一种属性', '你和你的对手使用效果指定的另一种属性')
    text = text.replace('当某个属性让你使用理智或知识进行攻击', '当某个效果让你使用理智或知识进行攻击')
    text = text.replace('那么你就不用这个属性进行攻击', '那么你就不能用这个属性进行攻击')
    text = text.replace('当你击败对手时，你做其他事情，而不是造成伤害', '有些效果会让你在击败对手时改为执行其他事项，而不造成伤害')
    text = text.replace('被眩晕的怪物依然要投骰子才能击败', '处于眩晕状态的怪物仍会掷骰防御')
    text = text.replace('它然你能够攻击', '它让你能够攻击')
    text = text.replace('盗取物品的的特殊规则', '偷取物品的特殊规则')
    text = text.replace('投掷作祟检定', '进行作祟检定')
    text = text.replace('但你移动煤槽上时，依旧会滑倒地下室平台', '但进入煤槽时，你依旧须滑到地下室平台')
    text = text.replace('通常你必须立刻做些什么', '你可能需要立即执行某些效果')
    text = text.replace('任务目标', '作祟目标').replace('任务手册', '作祟规则书')
    text = text.replace('某些任务中', '某些作祟中')
    text = text.replace('每次攻击，你只能使用一件武器，但你可以携带多余一件', '每次攻击只能使用一件武器，但可以携带多件武器')
    text = text.replace('或摧毁某个。', '或摧毁某个物体。')
    text = text.replace('或者摧毁某个。', '或者摧毁某个物体。')
    text = text.replace('然后同样操作', '然后按相同方式重新查表')
    text = text.replace('以此继续这个房间进行', '继续按这种方式逐个尝试房间')
    text = text.replace('第一个回合总是有奸徒左侧的玩家开始', '第一个回合总是由奸徒左手边的玩家开始')
    text = text.replace('有时候让奸徒有优势，因为该玩家不知道你试图做什么', '有时候，正因为奸徒不知道你们的计划，英雄才占有优势')
    text = text.replace('不允许离开在一边就行交谈', '不允许离开桌边私下交谈')
    text = text.replace('前门（在入口大厅）通常是关闭的', '前门（在入口大厅）通常锁闭')
    text = text.replace('通过一次成功的进行作祟检定', '通过一次触发作祟的检定')
    text = text.replace('毁某个。', '毁某个物体。')
    text = text.replace('可以有移动等于结果的骰子', '可以移动的格数等于掷骰总点数')
    text = text.replace('特殊行动是触发', '特殊行动时触发')
    text = text.replace('非怪物受到任何伤害时', '如果怪物本应受到任何伤害')
    # Replace whole definitions whose OCR errors change rule meaning.
    text = re.sub(r'\*\*眩晕：\*\*[^\n]+', '**眩晕：**除非作祟另有说明，怪物被击败时通常不会死亡。如果怪物本应受到任何伤害，改为使其眩晕并跳过下一个回合。眩晕怪物不会阻碍对手的移动。', text)
    text = re.sub(r'如果你有同伴（狗、女孩、疯汉），[^\n]+', '如果你有同伴（狗、女孩、疯汉），同伴卡牌和标记（若有）留在你的探索者死亡的房间，相应预兆牌放在一旁。其他探索者进入该房间时，接管该同伴并拿取其预兆牌。其余物品掉落在房间地面：放置物品堆标记，并将相应卡牌放在一旁；其他探索者之后可以来此拾取物品并拿取卡牌。', text)
    # Remove transcription-agent narration, rather than treating it as game text.
    text = re.sub(r'^我会按页面[^\n]*', '', text, flags=re.M)
    if text.startswith('> 来源：VLM'):
        text = text.replace('> 来源：VLM 重新识别（替换 OCR 版本）', '> 基础规则中文校订稿：保留原译者署名，2026-12-03 由 AI 对照本地第二版英文《规则书.pdf》逐段核对并统一项目术语，非官方译文。下方 Page 编号沿用原识别稿顺序，并非当前双页英文 PDF 的实际页号。原识别稿备份于 tmp/proofreading/base_rulebook_original.md。\n> 校订说明：作祟检定按正文印刷第 15 页使用 6 颗骰子；英文词汇表印刷第 21 页的骰数与正文不一致，不据该词条改变玩法。英文词汇表“属性／掷骰”的个别页码也有偏差，应分别核对正文第 5／12 页。')
    PATH.write_text(text, encoding='utf8')
    data = dict(schema_version=1, language='zh-CN', revision='zh-CN-proofread-2026-12-03-v1',
                path=str(PATH.relative_to(ROOT)).replace('\\','/'), page_sections=23,
                translation_sha256=hashlib.sha256(PATH.read_bytes()).hexdigest(),
                source_path='rules/规则书.pdf', source_sha256=hashlib.sha256((ROOT/'rules/规则书.pdf').read_bytes()).hexdigest(),
                scope='all_existing_rule_text_checked_against_local_English_base_rulebook',
                notes=['保留出版及原译者署名；不把水印、识别不确定说明和卡牌插图内原文当作规则正文。', '原文词汇表作祟骰数量与正文不一致，沿用正文的六骰规则并显式注明。'])
    (ROOT/'rules/translations/base_rulebook_review.json').write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n', encoding='utf8')
    # The same Alien entity must have one name in chapters and interface labels.
    for filename in ('main/actions.py','main/static/js/ui.js','rules/READING_POLICY.md','注意事项.md'):
        path = ROOT / filename
        current = path.read_text(encoding='utf8')
        path.write_text(current.replace('异形','外星人'), encoding='utf8')


if __name__ == '__main__':
    apply()
