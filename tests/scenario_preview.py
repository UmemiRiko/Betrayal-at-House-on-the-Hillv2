"""Disposable scenario UI fixture: 5058 only, never opens data/runtime."""
import json
import random
from pathlib import Path
from tempfile import TemporaryDirectory

from flask import jsonify
from waitress import serve

from main.app import create_app
from main.state import new_state
from tests.test_feedback import seed


def prepare(app, scene='1'):
    store, catalog = app.extensions['game_store'], app.extensions['catalog']
    number = 4 if scene in ('ordinary', 'starting') else int(scene)
    with store.lock:
        store.rng = random.Random(8071 + number)
        store.state = new_state(catalog, store.rng)
        go = seed(store)
        go('p0', 'force_haunt', number=number, revealer_player_id='p0', confirm=True)
        for pid in store.state['seat_order']:
            go(pid, 'ready')
        go('p0', 'set_turn', player_id='p0', stage='explorer')
        result = dict(number=number, scene=scene)
        if scene in ('ordinary', 'starting'):
            go('p0', 'manual_place_tile', definition_id=catalog.rooms['ballroom']['tile_id'],
               floor='ground', x=4, y=2)
            room = next(r for r in store.state['board']['rooms'].values()
                        if r['definition_id'] == ('ballroom' if scene == 'ordinary' else 'entrance_hall'))
            result.update(room_id=room['instance_id'], tile_id=room['tile_instance_id'])
            if scene == 'starting':
                safe = next(iter(store.state['board']['virtual_rooms']))
                for pid in store.state['seat_order']:
                    go('p0', 'move_entity', entity_id=store.state['players'][pid]['entity_id'],
                       room_instance_id=safe)
                for cid in list(store.state['connections']):
                    go('p0', 'remove_connection', connection_id=cid)
        return result


def main():
    with TemporaryDirectory(prefix='house-scenario-ui-') as directory:
        app = create_app(directory)
        Path('tmp').mkdir(exist_ok=True)
        Path('tmp/scenario-preview-runtime.json').write_text(
            json.dumps(dict(runtime=directory)), encoding='utf8')
        prepare(app)

        @app.post('/qa/scenario/<scene>')
        def scenario(scene):
            if scene not in ('1', '17', '3', '4', '34', '43', 'ordinary', 'starting'):
                return jsonify(error='Unknown disposable fixture'), 400
            return jsonify(prepare(app, scene))

        print('Disposable scenario UI acceptance: http://127.0.0.1:5058', flush=True)
        serve(app, host='127.0.0.1', port=5058, threads=32)


if __name__ == '__main__':
    main()
