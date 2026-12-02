"""Rebuild base-2e haunt indexes from the supplied PDFs (requires PyMuPDF).

This is a data preparation tool, not a game server or automatic haunt engine.
PDF page numbers in the generated catalogs are 1-based.
"""
import hashlib
import json
from pathlib import Path
import re

import pymupdf

ROOT = Path(__file__).resolve().parents[1]


def load(path):
    return json.loads((ROOT / path).read_text(encoding='utf-8'))


def save(path, data):
    (ROOT / path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def envelope(key, rows):
    return dict(schema_version='1.0.0', game='Betrayal at House on the Hill',
                edition=2, scope='base', language='zh-CN', record_count=len(rows), **{key: rows})


def main():
    traitor_path = 'rules/奸徒规则书.pdf'
    survivor_path = 'rules/好人规则书.pdf'
    traitor = pymupdf.open(ROOT / traitor_path)
    survivor = pymupdf.open(ROOT / survivor_path)
    assert len(traitor) == len(survivor) == 56
    assert 'Haunt revealer' in traitor[1].get_text()
    assert 'The Mummy Walks' in survivor[2].get_text()

    room_ids = ['abandoned_room', 'balcony', 'catacombs', 'charred_room', 'dining_room',
                'furnace_room', 'gallery', 'gymnasium', 'junk_room', 'kitchen',
                'master_bedroom', 'pentagram_chamber', 'servants_quarters']
    omen_ids = ['bite', 'book', 'crystal_ball', 'dog', 'girl', 'holy_symbol', 'madman',
                'mask', 'medallion', 'ring', 'skull', 'spear', 'spirit_board']
    halves = []
    for page_index, width in [(1, 5), (2, 8)]:
        chart_text = traitor[page_index].get_text().split('Haunt Traitor', 1)[0]
        values = [int(n) for n in re.findall(r'^\s*(\d{1,2})\s*$', chart_text, re.M)]
        assert len(values) == 13 * width, (page_index, len(values))
        halves.append([values[i*width:(i+1)*width] for i in range(13)])
    matrix = [a+b for a,b in zip(*halves)]
    # Independently transcribed from the two rendered chart pages.
    expected = [
        [18,7,12,38,1,9,45,42,49,28,34,43,48],
        [24,7,32,5,16,6,11,25,49,20,47,39,2],
        [4,7,23,46,1,13,10,25,49,41,37,43,48],
        [24,33,23,38,30,13,31,48,44,20,47,15,8],
        [24,3,27,5,16,6,45,42,21,20,37,39,40],
        [4,33,32,38,30,13,10,42,36,28,34,15,2],
        [18,3,19,19,19,22,10,25,36,41,37,15,8],
        [35,29,12,46,1,22,11,22,21,41,47,43,48],
        [4,33,27,46,1,9,11,25,44,17,17,17,40],
        [18,3,23,46,16,22,31,32,36,41,37,39,2],
        [35,29,27,5,16,6,10,35,44,20,47,43,2],
        [26,50,32,50,26,26,45,14,14,26,14,50,40],
        [35,29,12,5,30,9,31,42,21,28,34,15,8],
    ]
    assert matrix == expected, 'PDF extraction differs from visual transcription'
    rows = [dict(id=rid, room_id=rid, haunts_by_omen=dict(zip(omen_ids, numbers)),
                 source_refs=['official_traitor_tome'], source_pdf_pages=[2,3])
            for rid,numbers in zip(room_ids,matrix)]
    chart = envelope('rows', rows)
    chart['omen_order'] = omen_ids
    chart['notes_zh'] = '用触发作祟的预兆牌与发现该牌的房间查表；不能使用结算后移动到的房间，也不能对表外房间随机猜号。'
    save('rules/haunt_chart.json', chart)

    titles = ['The Mummy Walks','The Séance','Frog-Leg Stew','The Web of Destiny',
              'I Was a Teenage Lycanthrope','The Floating Eye','Carnivorous Ivy','Wail of the Banshee',
              'The Dance of Death','Family Gathering','Let Them In','Fleshwalkers','Perchance to Dream',
              'The Stars Are Right','Here There Be Dragons','The Phantom’s Embrace','A Breath of Wind',
              'United We Stand','A Friend for the Ages','Ghost Bride','House of the Living Dead',
              'The Abyss Gazes Back','Tentacled Horror','Fly Away Home','Voodoo','Pay the Piper',
              'Amok Flesh','Ring of King Solomon','Frankenstein’s Legacy','Tomb of Dracula','Airborne',
              'Lost','An Invocation of Darkness','Guillotines','Small Change','Better with Friends',
              'Checkmate','Hellbeasts','The Heir','Buried Alive','Invisible Traitor','Comes the Hero',
              'The Star-Sickness','Death Doth Find Us All','Tick, Tick, Tick','The Feast','Worm Ouroboros',
              'Stacked Like Cordwood','You Wear It Well','Treasure Hunt']

    def stat(trait, direction, exclude=False):
        return dict(kind='trait_extreme', trait=trait, direction=direction, exclude_revealer=exclude)

    revealer = dict(kind='revealer')
    left = dict(kind='left_of_revealer')
    selectors = {n:dict(revealer) for n in range(1,51)}
    for n in [16,17,19,22,23,26,40,48]:
        selectors[n] = dict(left)
    for n,trait,direction,exclude in [
        (3,'knowledge','min',True),(4,'might','max',True),(6,'sanity','min',False),
        (13,'sanity','min',True),(15,'speed','min',True),(27,'knowledge','max',True),
        (28,'knowledge','max',True),(32,'sanity','max',False),(35,'knowledge','max',False),
        (37,'might','min',False),(38,'knowledge','min',True),(39,'speed','max',True),
        (42,'might','max',False),(45,'knowledge','max',True)]:
        selectors[n] = stat(trait,direction,exclude)
    for n,cid,fallback in [
        (7,'father_rhinehardt',stat('sanity','max')),(20,'vivian_lopez',left),
        (24,'brandon_jaspers',stat('speed','min')),(25,'zoe_ingstrom',stat('knowledge','max')),
        (36,'missy_dubourde',stat('speed','max')),(46,'madame_zostra',stat('speed','min')),
        (49,'heather_granville',stat('knowledge','max'))]:
        selectors[n] = dict(kind='character_or_fallback', character_id=cid, fallback=fallback)
    selectors[21] = dict(kind='age_extreme', direction='max', exclude_revealer=True)
    selectors[44] = dict(kind='age_extreme', direction='min', exclude_revealer=True)
    selectors[9] = dict(kind='none_initially', later_conversion='haunt_9_sanity_or_ballroom')
    for n in [12,31,50]:
        selectors[n] = dict(kind='none')
    selectors[34] = dict(kind='hidden_token_deal', tokens_per_player=1, pool_size_multiplier=1, traitor_token=1)
    selectors[43] = dict(kind='hidden_token_deal', tokens_per_player=2, pool_size_multiplier=2,
                         traitor_token=1, permanent_conversion_on_receive=True,
                         reveal_token_voluntarily=False)
    haunts = []
    for n,title in enumerate(titles,1):
        tp = n+3
        sp = n+2 + (n>=35) + (n>=44)
        survivor_pages = [sp,sp+1] if n in [34,43,50] else [sp]
        # Confirm the physical-page mapping against the PDF's haunt number.
        assert re.search(rf'(?m)^\s*{n}\s*$',traitor[tp-1].get_text())
        assert re.search(rf'(?m)^\s*{n}\s*$',survivor[sp-1].get_text())
        policy = 'shared_survivor' if n in [9,12,31,34,43,50] else 'by_faction'
        entry = dict(id=f'haunt_{n:02}', number=n, title_en=title,
                     traitor_selector=selectors[n],
                     source_refs=['official_traitor_tome','official_survival'],
                     documents=dict(survivor=dict(path=survivor_path,pdf_pages=survivor_pages),
                                    traitor=dict(path=traitor_path,pdf_pages=[tp])),
                     initial_document_policy=policy,
                     initial_turn_anchor=('left_of_revealer' if n in [12,34,43] else
                                          'group_confirm_left_of_revealer_default' if n in [9,31,50] else
                                          'left_of_traitor'),
                     monster_setup_mode='manual_from_current_chapter',
                     entity_control_policy='explicit_controller_ids_with_haunt_overrides',
                     effect_resolution='manual')
        if n == 9:
            entry['notes_zh'] = '开始时全员读好人章节；之后可有多名玩家转为奸徒，转变者解锁本号奸徒章节。'
        elif n == 12:
            entry['notes_zh'] = '无奸徒；邪恶双胞胎按规则移动，玩家角色死亡后由该玩家控制对应双胞胎。怪物回合在揭示者之后。'
        elif n == 34:
            entry['notes_zh'] = '隐藏身份数字与公开座次编号是两套独立编号；全员阅读本号好人章节（共两页）。'
        elif n == 43:
            entry['notes_zh'] = '每人暗持两枚数字标记，收到1号者永久转变；不能因转交1号而恢复好人，也不能自愿公开该标记。全员读好人章节两页。'
        elif n in [13,24]:
            entry['window_policy_overrides'] = ['false_windows_count_for_specified_escape_or_bat_entry_effect_only']
        haunts.append(entry)
    catalog = envelope('haunts',haunts)
    catalog['page_numbering'] = '1-based physical PDF pages; not printed page numbers'
    catalog['tie_break_zh'] = '先剔除被规则排除的揭示者；属性并列时，揭示者若在候选中则优先，否则从揭示者左侧沿固定座次环选首位候选。'
    catalog['limitations_zh'] = ['这是剧本选择、身份选择与章节定位数据；不是50个剧本的自动行动或胜负引擎。',
                                 '怪物种类、数量、数值及特殊行动从当前章节按规则建立；不能只从“有奸徒”推断怪物存在。']
    save('rules/haunts.json',catalog)

    sources = load('rules/data_sources.json')
    for sid,path,title in [('official_traitor_tome',traitor_path,"Traitor’s Tome, Second Edition"),
                           ('official_survival',survivor_path,'Secrets of Survival, Second Edition')]:
        sources['sources'] = [s for s in sources['sources'] if s['id'] != sid]
        sources['sources'].append(dict(id=sid,kind='official_user_supplied_pdf',path=path,title=title,
                                       sha256=hashlib.sha256((ROOT/path).read_bytes()).hexdigest(),
                                       used_for=['haunt_chart','traitor_selection','chapter_page_mapping']))
    sources['record_count'] = len(sources['sources'])
    save('rules/data_sources.json',sources)
    manifest = load('rules/base_data_manifest.json')
    for path,key,count in [('rules/haunt_chart.json','rows',13),('rules/haunts.json','haunts',50)]:
        manifest['catalogs'] = [e for e in manifest['catalogs'] if e['path'] != path]
        manifest['catalogs'].append(dict(path=path,records_key=key,record_count=count,
                                       sha256=hashlib.sha256((ROOT/path).read_bytes()).hexdigest()))
    manifest['counts'].update(haunt_chart_rows=13,haunt_chart_cells=169,haunts=50)
    save('rules/base_data_manifest.json',manifest)
    print('Extracted 169 chart cells, 50 selectors and 100 chapter references.')


if __name__ == '__main__':
    main()
