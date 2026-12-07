"""Shared tabletop monster actors, separate from the fixed human seating ring."""
import uuid

from .errors import require

SHARED_CHAPTERS = frozenset({1, 17})


def is_shared_monster(state, entity):
    return bool(state['haunt'].get('number') in SHARED_CHAPTERS
                and entity.get('kind') == 'monster' and entity.get('shared_monster'))


def shared_monster_stage(state):
    group = state['haunt'].get('shared_monsters')
    return bool(group and state['phase'] == 'haunt' and state['haunt'].get('subphase') == 'active'
                and state['turn']['stage'] == 'monster'
                and state['turn']['player_id'] == group['anchor_player_id'])


def shared_monsters_view(state):
    group = state['haunt'].get('shared_monsters')
    if not group or state['haunt'].get('number') not in SHARED_CHAPTERS:
        return None
    return dict(enabled=True, label='怪物', anchor_player_id=group['anchor_player_id'],
                entity_ids=[eid for eid, e in state['entities'].items() if is_shared_monster(state, e)],
                active=shared_monster_stage(state), setup_complete=group.get('setup_complete', False))


def share_monster(state, entity):
    entity.update(shared_monster=True, controller_player_ids=list(state['seat_order']), visibility='public')
    for prefix in ('monster', 'pending_monster', 'active_monster'):
        state['card_zones'].setdefault(prefix + ':' + entity['instance_id'], [])


def _create(state, name, attrs, room_id, color='purple'):
    eid = 'monster-' + uuid.uuid4().hex
    entity = dict(instance_id=eid, kind='monster', name=name,
                  traits=dict(zip(('speed', 'might', 'sanity', 'knowledge'), attrs)),
                  position=dict(room_instance_id=room_id, zone_id=None), faction='traitor',
                  status='alive', visibility='public', color=color, controller_player_ids=[],
                  haunt_number=state['haunt']['number'], source='traitor_monster', counterpart_player_id=None)
    state['entities'][eid] = entity
    share_monster(state, entity)
    return entity


def initialise_shared_monsters(state, catalog):
    haunt = state['haunt']
    if haunt.get('number') not in SHARED_CHAPTERS:
        return
    anchor = haunt.get('initial_traitor_player_id') or next(
        (pid for pid in state['seat_order'] if haunt['identities'].get(pid) == 'traitor'), None)
    require(anchor in state['seat_order'], '共享怪物阶段缺少奸徒锚点')
    group = haunt.setdefault('shared_monsters', dict(anchor_player_id=anchor, setup_complete=False))
    existing = [e for e in state['entities'].values()
                if e['kind'] == 'monster' and e.get('source') == 'traitor_monster']
    for entity in existing:
        share_monster(state, entity)
    if existing:
        group['setup_complete'] = True
    if not group['setup_complete'] and haunt['number'] in (1, 17):
        pid = anchor if haunt['number'] == 1 else haunt['revealer_player_id']
        pos = state['entities'][state['players'][pid]['entity_id']]['position']
        name, attrs = ('木乃伊', (3, 8, 5, None)) if haunt['number'] == 1 else ('吵闹鬼', (3, 4, 4, None))
        entity = _create(state, name, attrs, pos['room_instance_id'])
        entity['position'] = dict(pos)
        group['setup_complete'] = True
