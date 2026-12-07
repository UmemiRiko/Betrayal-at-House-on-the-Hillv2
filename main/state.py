import uuid
from copy import deepcopy
from .errors import require
from .geometry import FLOORS, EDGES, tile_cells
from .seats import ensure_round_tracking

SCHEMA = 2


def uid(prefix):
    return prefix + "-" + uuid.uuid4().hex


def max_players(state):
    return 12 if (state.get("settings") or {}).get("expanded_players") else 6


def new_state(catalog, rng, version=0, players=None, host=None):
    state = dict(schema_version=SCHEMA, catalog_fingerprint=catalog.fingerprint,
                 game_id=uid("g"), version=version, phase="lobby", players=deepcopy(players or {}),
                 host_player_id=host, seat_order=[], settings={"expanded_players": False},
                 board={"tiles": {}, "rooms": {}},
                 entities={}, card_zones={}, card_states={}, tokens={}, connections={},
                 pending={"tile": None, "omen_check": None}, tile_deck=[], removed_tiles=[],
                 turn={"player_id": None, "number": 1, "round_number": 1, "round_completed": [], "stage": "explorer", "monster_anchor_player_id": None},
                 haunt={"omen_count": 0, "number": None, "identities": {}, "secret_tokens": {},
                        "revealed": [], "ready": [], "subphase": None, "counters": {}, "goals": {}},
                 dice_history=[], deck_inspections={}, card_settlements={}, recent_actions=[], log=[], undo_state=None, winners=[])
    for pid, player in state["players"].items():
        player.update(seat_no=None, entity_id=None, spectator=False)
        state["card_zones"]["player:" + pid] = []
        state["card_zones"]["active:" + pid] = []
        state["card_zones"]["pending:" + pid] = []
    for kind in ("item", "omen", "event"):
        deck = [c["id"] for c in catalog.cards.values() if c["type"] == kind]
        rng.shuffle(deck)
        state["card_zones"]["deck:" + kind] = deck
        state["card_zones"]["discard:" + kind] = []
    state["card_states"] = {c["id"]: deepcopy(c.get("initial_state", {})) for c in catalog.cards.values()}
    state["tile_deck"] = [t["id"] for t in catalog.tiles.values() if t["in_exploration_deck"]]
    rng.shuffle(state["tile_deck"])
    return state


def migrate_state(state, catalog):
    """Upgrade a saved schema-1 game in memory; never rewrites component data."""
    version = state.get("schema_version")
    if version == SCHEMA:
        return migrate_feedback_state(state)
    require(version == 1, "存档格式不兼容，需要人工迁移")
    state["schema_version"] = SCHEMA
    state.setdefault("settings", {"expanded_players": False})
    if not isinstance(state["settings"].get("expanded_players"), bool):
        state["settings"]["expanded_players"] = False
    turn = state.setdefault("turn", {})
    turn.setdefault("number", 1)
    legacy = state["card_zones"].pop("pending:resolution", [])
    if legacy:
        owner = state["turn"].get("player_id") or state.get("host_player_id")
        if owner in state["players"]:
            state["card_zones"].setdefault("pending:" + owner, []).extend(legacy)
        else:
            for cid in legacy:
                kind = catalog.cards[cid]["type"] if cid in catalog.cards else "event"
                state["card_zones"].setdefault("discard:" + kind, []).append(cid)
    for pid in state["players"]:
        state["card_zones"].setdefault("player:" + pid, [])
        state["card_zones"].setdefault("active:" + pid, [])
        state["card_zones"].setdefault("pending:" + pid, [])
    for room in state["board"]["rooms"].values():
        room.setdefault("discovery_claimed", room.get("discovery_remaining", 0) == 0)
    if not isinstance(state.get("deck_inspections"), dict):
        state["deck_inspections"] = {}
    undo = state.get("undo_state")
    if isinstance(undo, dict) and undo.get("schema_version") != SCHEMA:
        migrate_state(undo, catalog)
    return migrate_feedback_state(state)


def migrate_feedback_state(state):
    state.setdefault("removed_tiles", [])
    ensure_round_tracking(state)
    if "card_settlements" not in state:
        # Legacy saves have no cross-zone settlement timestamps. Preserve each
        # zone's append order; all future settlements receive exact versions.
        state["card_settlements"] = {cid: index for zone, ids in state["card_zones"].items()
                                     if not zone.startswith(("deck:", "pending:"))
                                     for index, cid in enumerate(ids)}
    if isinstance(state.get("undo_state"), dict):
        migrate_feedback_state(state["undo_state"])
    return state


def add_tile(state, catalog, definition_id, floor, x, y, rotation=0):
    tid = uid("t")
    tile = dict(instance_id=tid, definition_id=definition_id, floor=floor, x=x, y=y, rotation=rotation)
    state["board"]["tiles"][tid] = tile
    rooms = []
    for definition_room_id in catalog.tiles[definition_id]["room_ids"]:
        definition = catalog.rooms[definition_room_id]
        rid = uid("r")
        reward = definition.get("discovery_draw")
        room = dict(instance_id=rid, definition_id=definition_room_id, tile_instance_id=tid,
                    discovery_remaining=reward["count"] if reward else 0,
                    discovery_claimed=not reward,
                    state=deepcopy(definition.get("initial_state", {})), used_by=[])
        state["board"]["rooms"][rid] = room
        state["card_zones"]["room:" + rid] = []
        rooms.append(rid)
    return tid, rooms


def location_valid(state, catalog, position):
    require(isinstance(position, dict), "位置格式无效")
    rid = position.get("room_instance_id")
    if rid in state["board"].get("virtual_rooms", {}):
        require(position.get("zone_id") is None, "安全屋没有分区")
        return
    require(rid in state["board"]["rooms"], "位置引用无效")
    definition = catalog.rooms[state["board"]["rooms"][rid]["definition_id"]]
    zones = [z["id"] for z in definition.get("zones", [])]
    require(position.get("zone_id") in zones if zones else position.get("zone_id") is None, "请指定有效房间区域")


def validate_state(state, catalog):
    require(state["schema_version"] == SCHEMA, "存档格式不兼容，需要人工迁移")
    require(state["catalog_fingerprint"] == catalog.fingerprint, "存档与当前组件数据不匹配")
    require(type(state["version"]) is int and state["version"] >= 0, "存档版本无效")
    require(state["phase"] in ("lobby", "exploration", "haunt", "finished"), "阶段无效")
    require(isinstance(state["game_id"], str), "游戏编号无效")
    settings = state.get("settings")
    require(isinstance(settings, dict) and type(settings.get("expanded_players")) is bool, "房间设置无效")
    players = state["players"]
    require(len(players) <= 22, "玩家与旁观人数过多")
    require(state["host_player_id"] is None or state["host_player_id"] in players, "主机引用失效")
    seats = state["seat_order"]
    require(len(seats) == len(set(seats)) and all(p in players for p in seats), "座次引用无效")
    for index, pid in enumerate(seats, 1):
        require(players[pid]["seat_no"] == index, "固定座次不一致")
    if state["phase"] != "lobby":
        require(3 <= len(seats) <= max_players(state), f"需保留 3–{max_players(state)} 个固定座位")
        require(state["turn"]["player_id"] in seats, "回合引用无效")
        require(type(state["turn"].get("number")) is int and state["turn"]["number"] >= 1, "回合数无效")
        require(type(state["turn"].get("round_number", 1)) is int and state["turn"].get("round_number", 1) >= 1, "整轮数无效")
        completed = state["turn"].get("round_completed", [])
        require(isinstance(completed, list) and len(completed) == len(set(completed)) and set(completed) <= set(seats), "本轮行动记录无效")
    board = state["board"]
    occupied, placed_definitions, definitions = set(), [], []
    for tid, tile in board["tiles"].items():
        require(tile["instance_id"] == tid and tile["definition_id"] in catalog.tiles, "板块引用无效")
        definition = catalog.tiles[tile["definition_id"]]
        require(tile["floor"] in definition["allowed_floors"] and tile["rotation"] in (0, 90, 180, 270), "板块方位无效")
        require(all(type(tile[k]) is int and -100 <= tile[k] <= 100 for k in ("x", "y")), "坐标无效")
        placed_definitions.append(tile["definition_id"])
        for x, y in tile_cells(definition, tile).values():
            cell = (tile["floor"], x, y)
            require(cell not in occupied, "板块重叠")
            occupied.add(cell)
        room_defs = [r["definition_id"] for r in board["rooms"].values() if r["tile_instance_id"] == tid]
        require(sorted(room_defs) == sorted(definition["room_ids"]), "组合板块房间不完整")
    require(len(set(placed_definitions)) == len(placed_definitions), "板块被重复放置")
    virtual = board.get("virtual_rooms", {})
    require(isinstance(virtual, dict), "虚拟房间格式无效")
    for rid, room in virtual.items():
        require(rid not in board["rooms"] and room.get("instance_id") == rid
                and room.get("definition_id") == "safe_house" and room.get("virtual") is True
                and room.get("floor") == "ground" and room.get("rotation") == 0
                and all(type(room.get(k)) is int and -100 <= room[k] <= 100 for k in ("x", "y")),
                "安全屋引用或坐标无效")
        cell = (room["floor"], room["x"], room["y"])
        require(cell not in occupied, "安全屋与其他房间重叠")
        occupied.add(cell)
    for rid, room in board["rooms"].items():
        require(room["instance_id"] == rid and room["tile_instance_id"] in board["tiles"], "房间引用无效")
        require(room["definition_id"] in catalog.rooms, "未知房间")
        require(type(room["discovery_remaining"]) is int and room["discovery_remaining"] >= 0, "发现奖励无效")
        require(type(room.get("discovery_claimed")) is bool, "发现牌状态无效")
        require(all(e in EDGES for e in (room.get("window_edges_override") or [])), "窗边无效")
    for eid, entity in state["entities"].items():
        require(eid == entity["instance_id"], "棋子实例无效")
        location_valid(state, catalog, entity["position"])
        require(entity["kind"] in ("explorer", "monster", "companion"), "棋子类型无效")
        require(entity["status"] in ("alive", "stunned", "dead"), "棋子状态无效")
        require(entity["visibility"] in ("public", "controller"), "可见性无效")
        require(all(p in seats for p in entity["controller_player_ids"]), "控制者引用无效")
        if entity["kind"] == "explorer":
            require(entity["character_id"] in catalog.characters, "角色引用无效")
            require(set(entity["traits"]) == {"might", "speed", "sanity", "knowledge"}, "属性不完整")
            require(all(type(v) is int and 0 <= v <= 8 for v in entity["traits"].values()), "属性轨道索引无效")
        else:
            require(all(v is None or type(v) is int and 0 <= v <= 100 for v in entity["traits"].values()), "怪物属性无效")
    for pid, player in players.items():
        require(player["id"] == pid, "玩家实例无效")
        if pid in seats:
            eid = player["entity_id"]
            require(eid in state["entities"] and state["entities"][eid]["kind"] == "explorer", "探索者引用无效")
            require(state["entities"][eid]["character_id"] == player["character_id"], "角色映射不一致")
    cards = []
    for zone, ids in state["card_zones"].items():
        prefix, _, owner = zone.partition(":")
        require(prefix in ("deck", "discard", "room", "player", "active", "pending",
                           "monster", "pending_monster", "active_monster"), "未知卡牌区域")
        if prefix == "room":
            require(owner in board["rooms"] or owner in virtual, "房间牌区引用无效")
        if prefix in ("monster", "pending_monster", "active_monster"):
            require(owner in state["entities"] and state["entities"][owner].get("shared_monster") is True,
                    "怪物牌区引用无效")
        if prefix in ("player", "active", "pending"):
            require(owner in players, "玩家牌区引用无效")
        if prefix in ("deck", "discard"):
            require(owner in ("item", "omen", "event"), "牌堆类型无效")
            require(all(cid in catalog.cards and catalog.cards[cid]["type"] == owner for cid in ids), "卡牌类型错误")
        cards.extend(ids)
    require(len(cards) == len(catalog.cards) and set(cards) == set(catalog.cards), "卡牌缺失或重复归属")
    require(set(state["card_states"]) == set(catalog.cards), "卡牌状态不完整")
    for obj in state["tokens"].values():
        location_valid(state, catalog, obj["position"])
    for obj in state["connections"].values():
        location_valid(state, catalog, obj["a"])
        location_valid(state, catalog, obj["b"])
    pending = state["pending"]["tile"]
    if pending:
        require(pending["source_room_id"] in board["rooms"] and pending["player_id"] in seats, "待放置引用失效")
        if "entity_id" in pending:
            require(pending["entity_id"] in state["entities"], "待放置探索棋子引用失效")
    definitions = state["tile_deck"] + ([pending["definition_id"]] if pending else [])
    definitions += [d for d in placed_definitions if catalog.tiles[d]["in_exploration_deck"]]
    removed = state.get("removed_tiles", [])
    require(isinstance(removed, list) and len(removed) == len(set(removed))
            and all(d in catalog.tiles and d not in placed_definitions and d not in state["tile_deck"]
                    and (not pending or pending["definition_id"] != d) for d in removed), "永久移除板块记录无效")
    definitions += [d for d in removed if catalog.tiles[d]["in_exploration_deck"]]
    expected = {t["id"] for t in catalog.tiles.values() if t["in_exploration_deck"]}
    require(len(definitions) == len(expected) and set(definitions) == expected, "探索板块缺失或重复")
    haunt = state["haunt"]
    require(type(haunt["omen_count"]) is int and haunt["omen_count"] >= 0, "预兆计数无效")
    if haunt["number"] is not None:
        require(haunt["number"] in catalog.haunts, "剧本编号无效")
        require(set(haunt["identities"]) == set(seats), "身份记录不完整")
        require(all(v in ("survivor", "traitor") for v in haunt["identities"].values()), "阵营无效")
        conversions = haunt.get("conversions", {})
        require(isinstance(conversions, dict) and all(pid in seats and haunt["identities"][pid] == "traitor"
                and label in ("狼人", "奸徒", "僵尸", "黏液人", "吸血鬼") for pid, label in conversions.items()), "转变记录无效")
        death_turns = haunt.get("death_turns", {})
        require(isinstance(death_turns, dict) and all(pid in seats and type(turn) is int and turn >= 1
                for pid, turn in death_turns.items()), "死亡回合记录无效")
        require(haunt.get("initial_traitor_player_id") is None or haunt["initial_traitor_player_id"] in seats,
                "初始奸徒引用无效")
        transitions = haunt.get("alien_transitions", {})
        require(isinstance(transitions, dict), "外星人转化记录无效")
        for pid, transition in transitions.items():
            require(haunt["number"] == 43 and pid in seats and haunt["identities"].get(pid) == "traitor"
                    and isinstance(transition, dict) and type(transition.get("completed")) is bool
                    and type(transition.get("cancelled")) is bool
                    and not (transition["completed"] and transition["cancelled"])
                    and (transition.get("skipped_turn") is None or type(transition["skipped_turn"]) is int
                         and transition["skipped_turn"] >= 1), "外星人转化记录无效")
        if haunt["number"] == 34:
            require(sum(v == "traitor" for v in haunt["identities"].values()) == 1, "第 34 号必须恰有一名奸徒")
        # Old 34 saves may contain only their immutable identity; the private
        # marker view supplies a stable read-only token for those games.
        if haunt["number"] == 43 or haunt["number"] == 34 and haunt["secret_tokens"]:
            count = 2 if haunt["number"] == 43 else 1
            hands = haunt["secret_tokens"]
            require(set(hands) == set(seats) and all(isinstance(h, list) and
                    (haunt["number"] == 43 or len(h) == count) for h in hands.values()), "秘密标记数量不符")
            tokens = [t for h in hands.values() for t in h]
            require(sorted(tokens) == list(range(1, len(seats) * count + 1)), "秘密标记重复或缺失")
    from .haunt_tools import validate_haunt_tools
    validate_haunt_tools(state)
    return True
