"""Eight-player disposable feedback fixture; never opens data/runtime."""
from tempfile import TemporaryDirectory
from waitress import serve
from main.app import create_app
from tests.test_feedback import seed


def main():
    with TemporaryDirectory(prefix='house-feedback-preview-') as directory:
        app = create_app(directory)
        store = app.extensions['game_store']
        go = seed(store, 8)
        catalog = app.extensions['catalog']
        go('p0', 'manual_place_tile', definition_id=catalog.rooms['bedroom']['tile_id'], floor='upper', x=4, y=2)
        room = next(r for r in store.state['board']['rooms'].values() if r['definition_id']=='bedroom')
        go('p1', 'move_entity', entity_id=store.state['players']['p1']['entity_id'], target_room_instance_id=room['instance_id'])
        print('Disposable 8-player feedback preview: http://127.0.0.1:5056', flush=True)
        serve(app, host='127.0.0.1', port=5056, threads=32)


if __name__ == '__main__':
    main()
