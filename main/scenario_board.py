"""Explicit scenario board tools, separate from ordinary exploration recycling."""
from .errors import require
from .geometry import tile_cells
from .state import uid

SAFE_HOUSE_HAUNTS = frozenset({4, 6, 16, 18, 31, 35, 46})


def _safe_house_spot(state, catalog):
    positions = []
    for tile in state["board"]["tiles"].values():
        positions.extend(tile_cells(catalog.tiles[tile["definition_id"]], tile).values())
    positions.extend((room["x"], room["y"]) for room in state["board"].get("virtual_rooms", {}).values())
    if not positions:
        return 5, 0
    min_x, max_x = min(x for x, _ in positions), max(x for x, _ in positions)
    min_y, max_y = min(y for _, y in positions), max(y for _, y in positions)
    middle_x = max(-100, min(100, (min_x + max_x) // 2))
    middle_y = max(-100, min(100, (min_y + max_y) // 2))
    # Prefer a visibly separated room beyond the current house's bounding box.
    candidates = [(max_x + 5, middle_y), (min_x - 5, middle_y),
                  (middle_x, max_y + 5), (middle_x, min_y - 5)]
    occupied = set(positions)
    for x, y in candidates:
        if -100 <= x <= 100 and -100 <= y <= 100 and (x, y) not in occupied:
            return x, y
    # Houses can already reach both coordinate limits; choose a free distant
    # boundary cell instead of overflowing coordinates or overlapping a room.
    boundary = {(x, y) for n in range(-100, 101)
                for x, y in ((-100, n), (100, n), (n, -100), (n, 100))}
    free = boundary - occupied
    if not free:
        free = {(x, y) for x in range(-100, 101) for y in range(-100, 101)} - occupied
    require(bool(free), "地图坐标范围内没有可放置安全屋的空位", 409)
    return max(free, key=lambda cell: (min(abs(cell[0] - x) + abs(cell[1] - y) for x, y in occupied),
                                       abs(cell[0] - middle_x) + abs(cell[1] - middle_y), cell))


def initialise_scenario_board(state, catalog):
    """Add one remote virtual safe house; never reset an existing house or turn."""
    if state.get("phase") != "haunt" or state.get("haunt", {}).get("number") not in SAFE_HOUSE_HAUNTS:
        return None
    board = state["board"]
    existing = next((rid for rid, room in board.get("virtual_rooms", {}).items()
                     if room.get("definition_id") == "safe_house"), None)
    if existing is not None:
        return existing
    x, y = _safe_house_spot(state, catalog)
    rid = uid("safe-house")
    room = dict(instance_id=rid, definition_id="safe_house", floor="ground", x=x, y=y,
                rotation=0, discovery_remaining=0, discovery_claimed=True, state={}, used_by=[], virtual=True)
    board.setdefault("virtual_rooms", {})[rid] = room
    state["card_zones"].setdefault("room:" + rid, [])
    return rid


def remove_room_permanently(state, actor, p, catalog, rng):
    """Remove one whole physical tile after the table clears all its contents.

    The caller owns turn policy and persistence. This function validates every
    reference before mutation and never recycles the removed definition.
    """
    require(state.get("phase") in ("exploration", "haunt"), "请在进行中的对局移除房间", 403)
    require(actor in state.get("seat_order", []), "仅本局参与者可以移除房间", 403)
    require(isinstance(p, dict) and p.get("confirm") is True,
            "请明确确认永久移除整块板块及其全部房间")
    board = state["board"]
    requested_room = p.get("room_instance_id")
    require(requested_room is None or isinstance(requested_room, str), "房间编号无效")
    require(requested_room not in board.get("virtual_rooms", {}), "安全屋等虚拟房间不能永久移除")
    requested_tile = p.get("tile_id")
    require(requested_tile is None or isinstance(requested_tile, str), "板块编号无效")
    if requested_room is not None:
        room = board["rooms"].get(requested_room)
        require(room is not None, "待移除房间不存在")
        require(requested_tile is None or requested_tile == room["tile_instance_id"], "房间与板块不一致")
        requested_tile = room["tile_instance_id"]
    require(requested_tile in board["tiles"], "请选择要永久移除的整块板块")
    tile = board["tiles"][requested_tile]
    definition_id = tile["definition_id"]
    require(definition_id in catalog.tiles, "待移除板块定义不存在")
    rooms = {rid for rid, room in board["rooms"].items() if room["tile_instance_id"] == requested_tile}
    require(bool(rooms), "待移除板块没有房间")
    require(not any(entity.get("position", {}).get("room_instance_id") in rooms
                    for entity in state["entities"].values()),
            "请先转移整块板块内的所有棋子（包括尸体）；组合板块会整体删除", 409)
    require(not any(token.get("position", {}).get("room_instance_id") in rooms
                    for token in state["tokens"].values()),
            "请先转移或清理整块板块内的所有标记", 409)
    require(not any(state["card_zones"].get("room:" + rid) for rid in rooms),
            "请先转移整块板块内的地面卡牌，永久删除不会销毁玩家物品", 409)
    require(not any(connection.get(side, {}).get("room_instance_id") in rooms
                    for connection in state["connections"].values() for side in ("a", "b")),
            "请先删除连接到整块板块的所有特殊连接", 409)
    pending = state.get("pending", {}).get("tile")
    require(not pending or pending.get("source_room_id") not in rooms,
            "请先处理以该板块为起点的待放置房间", 409)
    require(not pending or pending.get("definition_id") != definition_id,
            "待放置板块与待删除板块重复，请先处理待放置板块", 409)
    omen = state.get("pending", {}).get("omen_check")
    require(not omen or omen.get("room_instance_id") not in rooms,
            "请先完成该房间尚未进行的作祟检定", 409)
    removed = state.get("removed_tiles", [])
    require(isinstance(removed, list) and definition_id not in removed,
            "此板块已记录为永久移除，请先修正局面", 409)
    require(definition_id not in state["tile_deck"], "板块同时出现在房屋和牌堆中，请先修正局面", 409)
    # Commit only after all blockers pass, including for starting combination tiles.
    for rid in rooms:
        del board["rooms"][rid]
        state["card_zones"].pop("room:" + rid, None)
    del board["tiles"][requested_tile]
    state.setdefault("removed_tiles", []).append(definition_id)
    inspections = state.get("deck_inspections", {})
    for viewer, inspection in list(inspections.items()):
        if inspection.get("deck") == "tile" and definition_id in inspection.get("ids", []):
            del inspections[viewer]
    return dict(message="已永久移除整块板块及其全部房间（本局不再进入房间牌堆）",
                tile_id=requested_tile, definition_id=definition_id, room_instance_ids=sorted(rooms))
