from copy import deepcopy
from .errors import require, integer

EDGES = ("north", "east", "south", "west")
STEPS = {"north": (0, -1), "east": (1, 0), "south": (0, 1), "west": (-1, 0)}
FLOORS = ("basement", "ground", "upper")
SAFE_HOUSE_DEFINITION = dict(id="safe_house", name_zh="安全屋", name_en="Safe House",
                             doors=[], external_door_edges=[], window_edges=[], zones=[],
                             rules=[], symbols=[], tags=[], allowed_floors=["ground"],
                             discovery_draw=None, initial_state={})


def rotate_edge(edge, angle):
    return EDGES[(EDGES.index(edge) + angle // 90) % 4]


def rotate_point(point, angle):
    x, y = point
    return {0: (x, y), 90: (-y, x), 180: (-x, -y), 270: (y, -x)}[angle]


def tile_cells(definition, tile):
    offsets = definition.get("room_offsets", {r: [0, 0] for r in definition["room_ids"]})
    points = {r: rotate_point(o, tile["rotation"]) for r, o in offsets.items()}
    min_x = min(p[0] for p in points.values())
    min_y = min(p[1] for p in points.values())
    return {r: (x - min_x + tile["x"], y - min_y + tile["y"])
            for r, (x, y) in points.items()}


def world_rooms(state, catalog):
    result = {}
    for rid, room in state["board"]["rooms"].items():
        tile = state["board"]["tiles"][room["tile_instance_id"]]
        definition = catalog.rooms[room["definition_id"]]
        x, y = tile_cells(catalog.tiles[tile["definition_id"]], tile)[definition["id"]]
        item = deepcopy(room)
        item.update(x=x, y=y, floor=tile["floor"], rotation=tile["rotation"])
        item["doors"] = [rotate_edge(e, tile["rotation"]) for e in definition["doors"]]
        item["external_doors"] = [rotate_edge(e, tile["rotation"])
                                  for e in definition["external_door_edges"]]
        windows = room.get("window_edges_override")
        if windows is None:
            windows = definition.get("window_edges", [])
        item["windows"] = [rotate_edge(e, tile["rotation"]) for e in windows]
        result[rid] = item
    for rid, room in state["board"].get("virtual_rooms", {}).items():
        item = deepcopy(room)
        item.update(tile_instance_id=None, doors=[], external_doors=[], windows=[])
        result[rid] = item
    occupied = {(r["floor"], r["x"], r["y"]): r for r in result.values()}
    for room in result.values():
        room["outward_windows"] = [e for e in room["windows"]
                                   if (room["floor"], room["x"] + STEPS[e][0],
                                       room["y"] + STEPS[e][1]) not in occupied]
        room["open_doors"] = [e for e in room["external_doors"]
                              if (room["floor"], room["x"] + STEPS[e][0],
                                  room["y"] + STEPS[e][1]) not in occupied]
        room["blocked_doors"] = []
        for edge in room["doors"]:
            dx, dy = STEPS[edge]
            neighbor = occupied.get((room["floor"], room["x"] + dx, room["y"] + dy))
            if neighbor and rotate_edge(edge, 180) not in neighbor["doors"]:
                room["blocked_doors"].append(edge)
    return result


def check_tile(state, catalog, tile, ignore=None):
    require(tile["definition_id"] in catalog.tiles, "未知板块")
    require(tile["floor"] in catalog.tiles[tile["definition_id"]]["allowed_floors"], "板块不适用于该楼层")
    require(tile["rotation"] in (0, 90, 180, 270), "旋转角度无效")
    integer(tile["x"], -100, 100, "横坐标")
    integer(tile["y"], -100, 100, "纵坐标")
    occupied = {(r["floor"], r["x"], r["y"]) for r in world_rooms(state, catalog).values()
                if r["tile_instance_id"] != ignore}
    for x, y in tile_cells(catalog.tiles[tile["definition_id"]], tile).values():
        require((tile["floor"], x, y) not in occupied, "板块与现有房间重叠", 409)
