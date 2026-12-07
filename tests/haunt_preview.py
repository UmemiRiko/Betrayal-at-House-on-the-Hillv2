"""Disposable UI acceptance fixture. Never opens data/runtime."""
from tempfile import TemporaryDirectory

from flask import jsonify
from waitress import serve

from main.app import create_app
from main.geometry import STEPS, rotate_edge, check_tile, world_rooms
from main.errors import GameError
from main.state import new_state
from tests.test_feedback import seed


def prepare(app, number=50):
    store, catalog = app.extensions['game_store'], app.extensions['catalog']
    with store.lock:
        store.state = new_state(catalog, store.rng)
        go = seed(store)
        if number == 50:
            go('p0', 'deck_tool', deck='event', operation='search_draw', card_id='phone_call')
            go('p0', 'roll_dice', count=50, purpose='骰子对比验收')
        go('p0', 'force_haunt', number=number, revealer_player_id='p1' if number == 50 else 'p0', confirm=True)
        result = dict(number=number)
        if number == 50:
            return result
        owner = next((pid for pid, role in store.state['haunt']['identities'].items()
                      if role == 'traitor'), 'p0')
        result['actor'] = owner
        if number in (11, 47):
            room = next(rid for rid, r in store.state['board']['rooms'].items()
                        if r['definition_id'] == 'basement_landing')
            before = set(store.state['entities'])
            go(owner, 'add_monster', name='Browser snake', count=1,
               room_instance_id=room, traits=dict(speed=1, might=6))
            mid = (set(store.state['entities']) - before).pop()
            result.update(monster_id=mid, source_room=room)
        for pid in store.state['seat_order']:
            go(pid, 'ready')
        if number == 43:
            other = next(pid for pid in store.state['seat_order'] if pid != owner)
            go('p0', 'set_turn', player_id=other, stage='explorer')
            go(owner, 'edit_entity', entity_id=store.state['players'][owner]['entity_id'], status='dead')
        elif number in (16, 25, 35):
            go('p0', 'set_turn', player_id='p0', stage='explorer')
            go('p0', 'manual_place_tile', definition_id='crypt', floor='basement',
               x=4, y=4, discovery_draw=True)
            room = next(rid for rid, r in store.state['board']['rooms'].items() if r['definition_id'] == 'crypt')
            go('p0', 'move_entity', entity_id=store.state['players']['p0']['entity_id'], room_instance_id=room)
            result.update(actor='p0', room_id=room)
        elif number in (11, 47):
            go('p0', 'set_turn', player_id=owner, stage='monster')
            source = world_rooms(store.state, catalog)[room]
            target = catalog.rooms['crypt']
            for edge in source['open_doors']:
                dx, dy = STEPS[edge]
                for angle in (0, 90, 180, 270):
                    if rotate_edge(edge, 180) not in [rotate_edge(e, angle) for e in target['external_door_edges']]:
                        continue
                    tile = dict(definition_id='crypt', floor='basement', x=source['x']+dx,
                                y=source['y']+dy, rotation=angle)
                    try:
                        check_tile(store.state, catalog, tile)
                    except GameError:
                        continue
                    go(owner, 'deck_tool', deck='tile', operation='search_top', tile_id='crypt')
                    result.update(edge=edge, rotation=angle)
                    return result
            raise RuntimeError('No legal monster discovery placement')
        return result


def main():
    with TemporaryDirectory(prefix='house-haunt-ui-') as directory:
        app = create_app(directory)
        prepare(app)

        @app.post('/qa/scenario/<int:number>')
        def scenario(number):
            if number not in (11, 16, 25, 35, 43, 47, 50):
                return jsonify(error='Unknown fixture'), 400
            return jsonify(prepare(app, number))

        print('Disposable haunt UI acceptance: http://127.0.0.1:5057', flush=True)
        serve(app, host='127.0.0.1', port=5057, threads=32)


if __name__ == '__main__':
    main()
