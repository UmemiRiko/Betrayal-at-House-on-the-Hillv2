import json
from queue import Queue, Empty, Full
from .errors import require
from .state import uid


class Updates:
    """All registry operations run under the GameStore lock."""
    def __init__(self, limit=16):
        self.limit = limit
        self.subscribers = {}

    @staticmethod
    def latest(queue, value):
        try:
            queue.put_nowait(value)
        except Full:
            try:
                queue.get_nowait()
            except Empty:
                pass
            queue.put_nowait(value)

    def subscribe(self, player_id):
        require(len(self.subscribers) < self.limit, "同步连接已达上限，请关闭多余游戏标签页", 429)
        token, queue = uid("sub"), Queue(maxsize=1)
        self.subscribers[token] = (player_id, queue)
        return token, queue


def event_stream(store, token, queue):
    try:
        while True:
            try:
                packet = queue.get(timeout=15)
            except Empty:
                yield ": heartbeat\n\n"
                continue
            event_id = f"{packet['server_run_id']}:{packet['game_id']}:{packet['version']}"
            yield f"id: {event_id}\nevent: state\ndata: {json.dumps(packet, ensure_ascii=False, allow_nan=False)}\n\n"
    finally:
        store.unsubscribe(token)
