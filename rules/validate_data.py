"""Validate the second-edition base data with the Python standard library only.

Run from any directory: python path/to/rules/validate_data.py
"""
from collections import Counter
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
TRAITS = {'might', 'speed', 'knowledge', 'sanity'}
FLOORS = {'upper', 'ground', 'basement'}
EDGES = {'north', 'east', 'south', 'west'}
ERRORS = []
CHECKS = 0


def check(condition, message):
    global CHECKS
    CHECKS += 1
    if not condition:
        ERRORS.append(message)


def no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'duplicate JSON key: {key}')
        result[key] = value
    return result


def load(relative):
    return json.loads((ROOT / relative).read_text(encoding='utf-8'),
                      object_pairs_hook=no_duplicate_keys)


def walk_rules(value, label):
    if isinstance(value, list):
        for item in value:
            walk_rules(item, label)
    elif isinstance(value, dict):
        if 'timing' in value:
            check(bool(value.get('summary_zh')), f'{label}: missing rule summary')
        if 'outcomes' in value:
            seen = set()
            for outcome in value['outcomes']:
                lower, upper = outcome['min'], outcome['max']
                check(type(lower) is int and lower >= 0, f'{label}: invalid outcome lower bound')
                check(upper is None or (type(upper) is int and upper >= lower),
                      f'{label}: invalid outcome upper bound')
                points = set(range(lower, 33 if upper is None else upper + 1))
                check(not (seen & points), f'{label}: overlapping outcome ranges')
                seen.update(points)
                check(bool(outcome.get('effect_zh')), f'{label}: missing outcome effect')
            roll = value.get('roll', {})
            if roll.get('kind') == 'fixed':
                dice = max([roll['dice_count'], *value.get('dice_override_by_room', {}).values()])
                check(set(range(2*dice + 1)) <= seen, f'{label}: fixed roll has missing results')
            elif roll.get('kind') in {'trait', 'trait_choice', 'each_trait'}:
                check(set(range(17)) <= seen, f'{label}: trait roll has missing results')
        if 'roll' in value:
            roll = value['roll']
            if roll['kind'] == 'trait':
                check(roll['trait'] in TRAITS, f'{label}: unknown roll trait')
            elif roll['kind'] in {'trait_choice', 'each_trait'}:
                check(set(roll['traits']) <= TRAITS and bool(roll['traits']), f'{label}: invalid trait choices')
            elif roll['kind'] == 'fixed':
                check(type(roll['dice_count']) is int and roll['dice_count'] > 0,
                      f'{label}: invalid fixed dice count')
            else:
                check(False, f'{label}: unsupported roll kind')
        for item in value.values():
            walk_rules(item, label)


def main():
    refresh_hashes = '--refresh-hashes' in sys.argv[1:]
    if any(arg != '--refresh-hashes' for arg in sys.argv[1:]):
        print('Usage: python rules/validate_data.py [--refresh-hashes]')
        return 2
    manifest = load('rules/base_data_manifest.json')
    sources = {s['id']: s for s in load('rules/data_sources.json')['sources']}
    records = {}
    for entry in manifest['catalogs']:
        path = entry['path']
        data = load(path)
        rows = data[entry['records_key']]
        records[path] = rows
        check(data['edition'] == 2 and data['scope'] == 'base', f'{path}: incorrect edition/scope')
        check(data['record_count'] == len(rows) == entry['record_count'], f'{path}: count mismatch')
        if not refresh_hashes:
            check(hashlib.sha256((ROOT/path).read_bytes()).hexdigest() == entry['sha256'], f'{path}: stale manifest hash')
        check(len({r['id'] for r in rows}) == len(rows), f'{path}: duplicate IDs')
        for row in rows:
            check(bool(re.fullmatch(r'[a-z][a-z0-9_]*', row['id'])), f'{path}: invalid stable ID')
            for source in row.get('source_refs', []):
                check(source in sources, f'{row["id"]}: unknown source {source}')
            for source in row.get('source_refs', []):
                if 'source_locator' in row and 'grid' in sources.get(source, {}):
                    pos, grid = row['source_locator'], sources[source]['grid']
                    check(1 <= pos['row'] <= grid['rows'], f'{row["id"]}: invalid atlas row')
                    check(1 <= pos['column'] <= grid['columns'], f'{row["id"]}: invalid atlas column')
                    if pos['row'] == grid['rows']:
                        check(pos['column'] <= grid.get('last_row_count', grid['columns']),
                              f'{row["id"]}: atlas position in empty last-row slot')
            walk_rules(row.get('rules', []), row['id'])

    chars = {r['id']:r for r in records['character/characters.json']}
    rooms = {r['id']:r for r in records['rooms/rooms.json']}
    tiles = {r['id']:r for r in records['rooms/tiles.json']}
    cards = [r for path in ['cards/items.json', 'cards/omens.json', 'cards/events.json'] for r in records[path]]
    card_by_id = {r['id']:r for r in cards}
    check(len(chars) == 12, 'expected 12 explorers')
    check(len(rooms) == 47, 'expected 47 logical rooms')
    check(len(tiles) == 45, 'expected 45 physical tiles')
    check(len(cards) == len(card_by_id) == 80, 'expected 80 cards with unique physical-card IDs')
    check(Counter(c['type'] for c in cards) == {'item':22, 'omen':13, 'event':45}, 'incorrect deck composition')
    duplicates = {name:n for name,n in Counter(c['name_en'] for c in cards).items() if n > 1}
    check(duplicates == {'Image in the Mirror':2}, 'incorrect duplicate-title handling')
    check(Counter(c['color'] for c in chars.values()) == dict.fromkeys(
        ['red','blue','green','yellow','white','purple'], 2), 'incorrect explorer color pairs')
    for character in chars.values():
        cid=character['id']
        check(set(character['traits']) == TRAITS, f'{cid}: missing trait')
        partner=chars.get(character['paired_character_id'], {})
        check(partner.get('paired_character_id') == cid and partner.get('color') == character['color'],
              f'{cid}: asymmetric character-board pairing')
        date(2000,character['birthday']['month'],character['birthday']['day'])
        for name,stat in character['traits'].items():
            track=stat['track']
            check(len(track)==9 and track[0]==0 and all(type(v) is int and 1<=v<=8 for v in track[1:]),
                  f'{cid}/{name}: malformed track')
            check(track == sorted(track),f'{cid}/{name}: unordered track')
            check(1<=stat['start_index']<=8 and track[stat['start_index']]==stat['start_value'],
                  f'{cid}/{name}: incorrect starting index/value')
    for room in rooms.values():
        rid=room['id']
        check(bool(room['allowed_floors']) and set(room['allowed_floors'])<=FLOORS, f'{rid}: invalid floor')
        check(set(room['doors'])<=EDGES and len(room['doors'])==len(set(room['doors'])), f'{rid}: invalid doors')
        check(set(room['external_door_edges'])<=set(room['doors']), f'{rid}: external doorway is not a door')
        check(set(room['window_edges'])<=EDGES and len(room['window_edges'])==len(set(room['window_edges'])),
              f'{rid}: invalid window edges')
        check(bool(room['window_edges'])==room['has_windows'], f'{rid}: window flag/geometry mismatch')
        check(room['tile_id'] in tiles and rid in tiles[room['tile_id']]['room_ids'], f'{rid}: orphan room')
        check(set(room['related_room_ids'])<=rooms.keys(), f'{rid}: unknown related room')
        for zone in room.get('zones',[]):
            check(set(zone['door_edges'])<=set(room['doors']), f'{rid}: invalid zone doorway')
    tile_room_ids=[]
    for tile in tiles.values():
        tile_room_ids.extend(tile['room_ids'])
        check(tile['quantity']==1, f'{tile["id"]}: incorrect physical quantity')
        check(len(tile['room_ids'])==len(tile['footprint']), f'{tile["id"]}: invalid footprint')
        check(set(tile['allowed_floors'])<=FLOORS, f'{tile["id"]}: expansion floor')
        check(tile['starting'] != tile['in_exploration_deck'], f'{tile["id"]}: incorrect setup/deck flags')
    check(Counter(tile_room_ids)==Counter(rooms.keys()), 'physical tiles do not partition logical rooms')
    check(sum(t['in_exploration_deck'] for t in tiles.values())==42, 'expected 42 exploration tiles')
    check(sum(t['starting'] for t in tiles.values())==3, 'expected 3 starting physical tiles')
    check(sum(r['is_starting_room'] for r in rooms.values())==5, 'expected 5 starting logical rooms')
    for card in cards:
        cid=card['id']
        check(card['quantity']==1 and bool(card['rules']),f'{cid}: missing mechanical rules')
        check(set(card['related_room_ids'])<=rooms.keys(),f'{cid}: dangling room reference')
        check(set(card['related_card_ids'])<=card_by_id.keys(),f'{cid}: dangling card reference')
        check(all(type(v) is bool for v in card['transfer'].values()),f'{cid}: invalid transfer flags')
    # These details differ in several public data files; validate the chosen corrections.
    check(rooms['balcony']['doors']==['north','south'], 'Balcony must have 2 opposite doors')
    check(rooms['game_room']['doors']==['north','south','east'], 'Game Room must have 3 doors')
    check(rooms['stairs_from_basement']['doors']==['north','south'], 'Basement Stairs must have 2 doors')
    check(set(rooms['gymnasium']['allowed_floors'])=={'upper','basement'}, 'Gymnasium floor mismatch')
    check(rooms['vault']['discovery_draw']=={'deck':'event','count':1}, 'Vault immediate draw mismatch')
    check(rooms['vault']['printed_symbols']=={'event':1,'item':2}, 'Vault conditional reward symbols missing')
    check(chars['peter_akimoto']['birthday']=={'month':9,'day':3}, 'Peter birthday mismatch')
    check(chars['ox_bellows']['age']==23, 'Ox age mismatch')
    check(load('cards/omens.json')['haunt_roll']['trigger_condition']['operator']=='<', '2e haunt inequality mismatch')

    expected_windows = {'bedroom':['south'], 'chapel':['south'], 'dining_room':['west'],
                        'master_bedroom':['south'], 'grand_staircase':['south']}
    check({r['id']:r['window_edges'] for r in rooms.values() if r['has_windows']} == expected_windows,
          'window geometry differs from verified room atlas')
    for cid in ['shrieking_wind','the_beckoning']:
        condition=card_by_id[cid]['rules'][0]['target_room_filter']
        check(condition['any_of'][1]=={'has_outside_facing_window':True} and not condition['false_windows_count'],
              f'{cid}: missing outward-facing-window condition')
    chart=load('rules/haunt_chart.json')
    haunts=load('rules/haunts.json')['haunts']
    omen_ids={c['id'] for c in cards if c['type']=='omen'}
    check(len(chart['rows'])==13 and len(chart['omen_order'])==13, 'haunt chart dimensions')
    check({h['number'] for h in haunts}==set(range(1,51)), 'missing base haunt number')
    for row in chart['rows']:
        check(row['room_id'] in rooms, 'haunt chart references unknown room')
        check(set(row['haunts_by_omen'])==omen_ids, 'haunt chart missing omen column')
        check(all(type(n) is int and 1<=n<=50 for n in row['haunts_by_omen'].values()), 'invalid haunt chart cell')
    def validate_selector(selector):
        kind=selector['kind']
        check(kind in {'revealer','left_of_revealer','trait_extreme','age_extreme',
                       'character_or_fallback','none','none_initially','hidden_token_deal'}, 'unknown traitor selector')
        if kind=='trait_extreme':
            check(selector['trait'] in TRAITS and selector['direction'] in {'min','max'}, 'bad traitor trait')
        if kind=='character_or_fallback':
            check(selector['character_id'] in chars, 'unknown preferred traitor character')
            validate_selector(selector['fallback'])
    for haunt in haunts:
        validate_selector(haunt['traitor_selector'])
        for side,document in haunt['documents'].items():
            pdf_path = ROOT / document['path']
            if not pdf_path.is_file() and document['path'] in {s.get('path') for s in sources.values()}:
                pdf_path = ROOT / Path(document['path']).name
            check(pdf_path.is_file(), f'{haunt["id"]}: missing {side} PDF')
            check(bool(document['pdf_pages']) and all(type(p) is int and 3<=p<=55 for p in document['pdf_pages']),
                  f'{haunt["id"]}: bad {side} physical pages')
    for side,expected_pages in [('traitor',set(range(4,54))),('survivor',set(range(3,56)))]:
        pages=[p for h in haunts for p in h['documents'][side]['pdf_pages']]
        check(set(pages)==expected_pages and len(pages)==len(set(pages)), f'{side}: missing or overlapping chapters')
    by_number={h['number']:h for h in haunts}
    check(by_number[43]['traitor_selector']['tokens_per_player']==2 and
          by_number[43]['traitor_selector']['permanent_conversion_on_receive'], 'haunt 43 infection/deal exception')
    check(all(by_number[n]['initial_document_policy']=='shared_survivor' for n in [9,12,31,34,43,50]),
          'special haunt chapter visibility mismatch')

    # Optional independent comparison with the downloaded public reference, never execute its JS.
    reference=ROOT/'tmp/research/character-room-card-data.js'
    if reference.exists():
        text=reference.read_text(encoding='utf-8')
        block=text.split('window.Betrayal.rooms',1)[0]
        pattern=r'("(?:\\.|[^"\\])*"):\s*\{\s*colorClass:\s*"([^"]+)",\s*traits:\s*\[(.*?)\n\s*\],\n\s*\}'
        source_chars={}
        for match in re.finditer(pattern,block,re.S):
            name=json.loads(match.group(1))
            if name=='Monster':
                continue
            stats={}
            for stat in re.finditer(r'name:\s*"(\w+)"\s*,\s*values:\s*\[([0-9, ]+)\]\s*,\s*start:\s*(\d+)',match.group(3)):
                key={'Knowl':'knowledge'}.get(stat.group(1),stat.group(1).lower())
                stats[key]=([int(v) for v in stat.group(2).split(',')],int(stat.group(3)))
            source_chars[name]=(match.group(2),stats)
        check(len(source_chars)==12,'independent source parser did not find 12 explorers')
        for character in chars.values():
            color,stats=source_chars.get(character['name_en'],(None,{}))
            check(color==character['color'], f'{character["id"]}: color differs from reference')
            for trait,stat in character['traits'].items():
                check(stats.get(trait)==(stat['track'],stat['start_index']),
                      f'{character["id"]}/{trait}: differs from independent reference')
        for name,kind in [('items','item'),('omens','omen'),('events','event')]:
            match=re.search(r'window\.Betrayal\.'+name+r'\s*=\s*\[(.*?)\];',text,re.S)
            names=re.findall(r'"([^"\n]+)"',match.group(1)) if match else []
            check(Counter(names)==Counter(c['name_en'] for c in cards if c['type']==kind),
                  f'{name}: inventory differs from independent base-game list')
        print('Independent explorer tracks and 80-card inventory compared.')
    if ERRORS:
        print('\n'.join('ERROR: '+message for message in ERRORS))
        print(f'FAILED: {len(ERRORS)} errors / {CHECKS} checks')
        return 1
    if refresh_hashes:
        for entry in manifest['catalogs']:
            entry['sha256'] = hashlib.sha256((ROOT/entry['path']).read_bytes()).hexdigest()
        (ROOT/'rules/base_data_manifest.json').write_text(
            json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print('Manifest hashes refreshed after content validation.')
    print(f'PASS: {CHECKS} checks; 12 explorers, 47 rooms / 45 tiles (42 draw tiles), 80 cards.')
    return 0


if __name__=='__main__':
    try:
        sys.exit(main())
    except (ValueError,KeyError,TypeError,OSError) as error:
        print(f'ERROR: {error}')
        sys.exit(1)
