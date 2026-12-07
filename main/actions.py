"""Only explicit, validated operations may mutate the shared table."""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import secrets

from .errors import require, integer, text, GameError
from .geometry import EDGES, STEPS, FLOORS, world_rooms, rotate_edge, check_tile
from .state import new_state, add_tile, uid, location_valid, max_players
from .seats import birthday_first, advance
from .haunt import (enter_haunt, convert, lookup_haunt, confirm_conversion, reveal_identity,
                    start_alien_transition, can_create_alien)
from .permissions import can_control_entity, can_move_entity, can_take_turn
from .haunt_tools import apply_random_pool
from .scenario_actors import is_shared_monster, share_monster
from .scenario_board import remove_room_permanently
from .scenario_markers import apply_attachment, apply_private_marker

TRAITS = ("might", "speed", "knowledge", "sanity")
COLORS = ("red", "green", "blue", "yellow", "purple", "white", "orange", "gray")
LABELS = {
    "join": "加入或恢复座位", "choose_character": "选择角色", "start_game": "开始探索",
    "new_game": "新建游戏", "move_entity": "移动棋子", "adjust_trait": "调整属性",
    "damage": "分配伤害", "roll_dice": "掷骰", "draw_tile": "抽取探索板块",
    "place_tile": "放置探索板块", "return_tile": "归还待放板块", "edit_tile": "调整板块位置",
    "draw_card": "抽牌", "claim_discovery": "领取发现牌", "transfer_card": "转移卡牌",
    "resolve_event": "结算事件", "deck_tool": "使用牌堆工具", "set_card_state": "调整卡牌状态",
    "add_token": "添加标记", "edit_token": "修改标记", "remove_token": "移除标记",
    "add_connection": "添加连接", "edit_connection": "修改连接", "remove_connection": "移除连接",
    "edit_room": "修正房间状态", "open_vault": "确认开库成功", "room_benefit": "记录房间收益",
    "haunt_check": "作祟检定", "force_haunt": "指定作祟剧本", "ready": "完成作祟准备",
    "next_turn": "推进回合", "set_turn": "修正回合", "finish_game": "宣布胜者",
    "add_monster": "创建剧本棋子", "edit_entity": "调整棋子状态", "remove_entity": "移除剧本棋子",
    "haunt_special": "执行剧本身份操作", "set_counter": "调整目标或计数器", "undo": "撤销最近一步",
    "convert_identity": "确认公开身份转变", "reveal_identity": "公开自己的隐藏身份",
    "manual_place_tile": "特殊摆放板块", "remove_tile": "移除探索板块",
    "set_phase": "修正游戏阶段", "card_effect": "使用卡牌效果", "set_settings": "调整房间设置",
    "close_room": "关闭房间并清除存档", "confirm_save": "房主确认存档",
    "return_card": "将卡牌放回牌堆",
    "skip_discovery": "按剧本跳过发现牌", "haunt_random": "抽取剧本随机编号",
    "attachment": "调整附着标记", "private_marker": "交易私密标记",
    "permanently_remove_room": "永久移除房间（仅本局）",
}


def position(state, catalog, payload):
    pos = {"room_instance_id": payload.get("target_room_instance_id", payload.get("room_instance_id")),
           "zone_id": payload.get("target_zone_id", payload.get("zone_id"))}
    location_valid(state, catalog, pos)
    return pos


def authorized_entity(state, actor, entity_id, off_turn=False):
    entity = state["entities"].get(entity_id)
    require(entity is not None, "棋子不可操作", 403)
    allowed = can_control_entity(state, actor, entity) if off_turn else can_move_entity(state, actor, entity)
    require(allowed, "只能在对应行动回合操作自己控制的棋子", 403)
    return entity


def exploration_entity(state, actor, entity_id=None):
    """Reuse discovery for the two haunts whose monsters may explore."""
    own_id = state["players"][actor]["entity_id"]
    entity = state["entities"].get(entity_id or own_id)
    require(entity is not None, "探索棋子不存在", 403)
    if entity["kind"] == "monster":
        require(state["phase"] == "haunt" and state["haunt"]["number"] in (11, 47)
                and state["haunt"]["subphase"] == "active", "本章怪物不能探索新房间", 403)
        require(state["turn"]["player_id"] == actor and state["turn"]["stage"] == "monster"
                and actor in entity["controller_player_ids"], "只能在自己的怪物阶段探索", 403)
        require(entity["status"] == "alive", "只有可行动的怪物能够探索", 403)
    else:
        require(entity["kind"] == "explorer" and entity["instance_id"] == own_id,
                "只能用自己的探索者探索", 403)
        require(state["turn"]["player_id"] == actor and state["turn"]["stage"] == "explorer",
                "只能在自己的探索者回合探索", 403)
        require(can_move_entity(state, actor, entity), "该探索者不能探索", 403)
    return entity


def kill_explorer(state, entity):
    """Base-game death bookkeeping: drop carried cards, then skip a finished turn."""
    if entity["status"] == "dead":
        return False
    entity["status"] = "dead"
    pid = next((p for p in state["seat_order"] if state["players"][p]["entity_id"] == entity["instance_id"]), None)
    if pid is not None:
        if state["phase"] == "haunt":
            state["haunt"].setdefault("death_turns", {})[pid] = state["turn"]["number"]
        room = entity["position"]["room_instance_id"]
        carried = state["card_zones"].get("player:" + pid, [])
        state["card_zones"]["player:" + pid] = []
        state["card_zones"].setdefault("room:" + room, []).extend(carried)
        if state["turn"]["player_id"] == pid and (
                state["phase"] == "exploration"
                or state["phase"] == "haunt" and state["haunt"]["subphase"] == "active"):
            try:
                advance(state)
            except GameError:
                pass
    return True


def use_card_effect(state, actor, p, catalog, rng):
    cid = p.get("card_id")
    require(cid in catalog.cards, "卡牌不存在")
    owned = ("pending:" + actor, "player:" + actor, "active:" + actor)
    require(card_zone(state, cid) in owned, "只能使用自己持有或等待结算的卡牌效果", 403)
    require(cid == "it_is_meant_to_be", "该卡牌没有可自动执行的单独效果")
    operation = p.get("operation")
    deck = state["tile_deck"]
    if operation == "room_peek":
        require(not state["pending"]["tile"], "请先完成待放置板块", 409)
        require(len(deck) >= 2, "房间牌堆不足两张，无法使用此效果", 409)
        count = integer(p.get("count", 3), 2, 10, "查看数量")
        ids = deck[:min(count, len(deck))]
        state["deck_inspections"][actor] = dict(deck="tile", ids=ids, kind="room_choice",
                                                version=state["version"] + 1)
        return
    if operation == "choose_room_top":
        peek = state["deck_inspections"].get(actor)
        require(peek is not None and peek.get("kind") == "room_choice", "请先查看房间牌", 409)
        chosen = p.get("tile_id")
        require(chosen in peek["ids"], "请从刚才查看的房间中选择一张")
        require(all(tid in deck for tid in peek["ids"]), "房间牌堆已变化，请重新查看", 409)
        deck.remove(chosen)
        deck.insert(0, chosen)
        # The chosen room stays on top; every other tile (including the other
        # peeked ones) goes back into a freshly shuffled pile.
        rest = deck[1:]
        rng.shuffle(rest)
        deck[1:] = rest
        del state["deck_inspections"][actor]
        return
    require(False, "未知卡牌效果")


def find_room_spot(state, catalog, definition_id, floor):
    """Choose a legal cell for a movable tile, preferring a door-adjacent cell."""
    definition = catalog.tiles[definition_id]
    require(floor in definition["allowed_floors"], "该房间不能放在此楼层")
    room_definition = catalog.rooms[definition["room_ids"][0]]
    base = (room_definition.get("external_door_edges") or room_definition.get("doors"))[0]
    rooms = world_rooms(state, catalog)
    occupied = {(r["floor"], r["x"], r["y"]) for r in rooms.values()}
    candidates = []
    for room in rooms.values():
        if room["floor"] != floor:
            continue
        for edge in room["open_doors"]:
            dx, dy = STEPS[edge]
            cell = (floor, room["x"] + dx, room["y"] + dy)
            if cell not in occupied:
                target_edge = rotate_edge(edge, 180)
                rotation = ((EDGES.index(target_edge) - EDGES.index(base)) % 4) * 90
                candidates.append((room["y"] + dy, room["x"] + dx, cell[1], cell[2], rotation))
    if candidates:
        _, _, x, y, rotation = sorted(candidates)[0]
        return x, y, rotation
    floor_rooms = [r for r in rooms.values() if r["floor"] == floor] or list(rooms.values())
    min_x = min(r["x"] for r in floor_rooms) - 1
    max_x = max(r["x"] for r in floor_rooms) + 1
    min_y = min(r["y"] for r in floor_rooms) - 1
    max_y = max(r["y"] for r in floor_rooms) + 1
    for y in range(min_y, max_y + 1):
        for x in range(min_x, max_x + 1):
            if (floor, x, y) not in occupied:
                return x, y, 0
    require(False, "该楼层没有可放置的空格", 409)


def card_zone(state, card_id):
    return next((z for z, cards in state["card_zones"].items() if card_id in cards), None)


def move_card(state, catalog, card_id, target):
    require(card_id in catalog.cards, "卡牌不存在")
    source = card_zone(state, card_id)
    require(source is not None and isinstance(target, str), "卡牌区域无效")
    prefix, _, owner = target.partition(":")
    if prefix in ("player", "active"):
        require(owner in state["seat_order"], "接收者必须是本局参与者")
    elif prefix == "pending":
        require(owner in state["seat_order"], "接收者必须是本局参与者")
    elif prefix == "room":
        require(owner in world_rooms(state, catalog), "房间不存在")
    elif prefix in ("monster", "pending_monster", "active_monster"):
        require(owner in state["entities"] and is_shared_monster(state, state["entities"][owner]),
                "怪物持牌区不存在")
    elif prefix in ("deck", "discard"):
        require(owner == catalog.cards[card_id]["type"], "牌种与牌堆不符")
    else:
        require(target == "pending:resolution", "无效卡牌区域")
    state["card_zones"][source].remove(card_id)
    state["card_zones"].setdefault(target, []).append(card_id)


def draw(state, catalog, kind, player_id, rng, room_id=None, specified=None, entity_id=None):
    require(kind in ("item", "omen", "event"), "未知牌种")
    monster = state["entities"].get(entity_id) if entity_id else None
    if entity_id:
        require(monster and is_shared_monster(state, monster) and monster["status"] != "dead",
                "请选择本章存活的共享怪物")
    else:
        require(player_id in state["seat_order"], "接收者无效")
    if kind == "omen" and state["phase"] == "exploration":
        require(not state["pending"].get("omen_check"), "请先完成上次预兆的作祟检定", 409)
    deck = state["card_zones"]["deck:" + kind]
    require(bool(deck), "该牌堆已空")
    card_id = specified or deck[0]
    require(card_id in deck, "指定卡不在牌堆中")
    target = (("pending_monster:" if kind == "event" else "monster:") + entity_id) if monster else (
        "pending:" + player_id if kind == "event" else "player:" + player_id)
    move_card(state, catalog, card_id, target)
    settlements = state.setdefault("card_settlements", {})
    if kind == "event":
        settlements.pop(card_id, None)
    else:
        settlements[card_id] = state["version"] + 1
    if kind == "omen":
        state["haunt"]["omen_count"] += 1
        if state["phase"] == "exploration":
            rid = room_id or state["entities"][state["players"][player_id]["entity_id"]]["position"]["room_instance_id"]
            room = state["board"]["rooms"][rid]
            state["pending"]["omen_check"] = dict(omen_card_id=card_id, room_instance_id=rid,
                                                  room_definition_id=room["definition_id"],
                                                  revealer_player_id=player_id)
    return card_id


def return_card(state, catalog, actor, card_id, rng):
    require(card_id in catalog.cards, "卡牌不存在")
    source = card_zone(state, card_id)
    require(source is not None and not source.startswith("deck:"), "该牌已经在牌堆中", 409)
    require(not source.startswith("pending:") or source == "pending:" + actor,
            "只能放回自己等待结算的牌", 403)
    kind = catalog.cards[card_id]["type"]
    move_card(state, catalog, card_id, "deck:" + kind)
    rng.shuffle(state["card_zones"]["deck:" + kind])
    state.setdefault("card_settlements", {}).pop(card_id, None)
    if kind == "omen":
        state["haunt"]["omen_count"] = max(0, state["haunt"]["omen_count"] - 1)
        pending = state["pending"].get("omen_check")
        if pending and pending["omen_card_id"] == card_id:
            state["pending"]["omen_check"] = None


def roll(state, actor, count, purpose, rng, modifier=0):
    integer(count, 1, 100, "骰数")
    integer(modifier, -100, 100, "结果修正")
    values = [rng.randrange(3) for _ in range(count)]
    result = dict(id=uid("dice"), player_id=actor, values=values, total=sum(values) + modifier,
                  modifier=modifier, purpose=text(purpose, 80, "用途"),
                  time=datetime.now(timezone.utc).isoformat())
    state["dice_history"] = (state["dice_history"] + [result])[-200:]
    return result


def link(state, a, b, name="楼梯", **extra):
    cid = uid("link")
    state["connections"][cid] = dict(instance_id=cid, a={"room_instance_id": a, "zone_id": None},
                                    b={"room_instance_id": b, "zone_id": None},
                                    label=name, directed=False, enabled=True, **extra)


def apply(state, actor, kind, p, catalog, rng):
    require(kind in LABELS, "不支持的操作")
    require(isinstance(p, dict), "操作参数必须是对象")
    if kind == "join":
        require(actor not in state["players"], "已经加入，请直接继续")
        require(len(state["players"]) < 22, "旁观人数已达上限")
        seated = sum(not x["spectator"] for x in state["players"].values())
        spectator = state["phase"] != "lobby" or seated >= max_players(state)
        recovery = text(p["recovery_code"], 100)
        state["players"][actor] = dict(id=actor, nickname=text(p.get("nickname"), 20, "昵称"),
                                         character_id=None, entity_id=None, seat_no=None,
                                         spectator=spectator, recovery_hash=hashlib.sha256(recovery.encode()).hexdigest())
        state["card_zones"]["player:" + actor] = []
        state["card_zones"]["active:" + actor] = []
        state["card_zones"]["pending:" + actor] = []
        if state["host_player_id"] is None:
            state["host_player_id"] = actor
        return
    require(actor in state["players"], "请先加入", 403)
    if kind == "new_game":
        require(actor == state["host_player_id"], "只有建局者可新建游戏", 403)
        require(p.get("confirm") is True, "新建游戏需要明确确认")
        expanded = state.get("settings", {}).get("expanded_players", False)
        fresh = new_state(catalog, rng, state["version"], state["players"], state["host_player_id"])
        fresh["settings"]["expanded_players"] = expanded
        fresh["players"] = {}
        for pid, old in state["players"].items():
            player = {k: deepcopy(old[k]) for k in ("id", "nickname", "character_id", "entity_id", "seat_no",
                                                   "spectator", "recovery_hash")}
            player.update(seat_no=None, entity_id=None, spectator=False)
            fresh["players"][pid] = player
        limit = max_players(fresh)
        for index, pid in enumerate(fresh["players"]):
            fresh["players"][pid]["spectator"] = index >= limit
        fresh["host_player_id"] = state["host_player_id"]
        for pid in fresh["players"]:
            fresh["card_zones"]["player:" + pid] = []
            fresh["card_zones"]["active:" + pid] = []
            fresh["card_zones"]["pending:" + pid] = []
        state.clear()
        state.update(fresh)
        return
    if kind == "choose_character":
        require(state["phase"] == "lobby", "游戏已经开始")
        require(not state["players"][actor]["spectator"], "当前为旁观座位", 403)
        cid = p.get("character_id")
        require(cid in catalog.characters, "未知角色")
        character = catalog.characters[cid]
        pair = character.get("paired_character_id")
        lock_pair = not state["settings"]["expanded_players"]
        for player in state["players"].values():
            if player["id"] == actor or player["character_id"] is None:
                continue
            if player["character_id"] == cid:
                require(False, "角色已被选用", 409)
            if lock_pair and pair and player["character_id"] == pair:
                require(False, "未开启扩展人数时，同一面板正反面的角色不可同时选用", 409)
        state["players"][actor]["character_id"] = cid
        return
    if kind == "set_settings":
        require(actor == state["host_player_id"], "只有建局者可调整房间设置", 403)
        require(state["phase"] == "lobby", "游戏开始后不能调整人数上限")
        expanded = p.get("expanded_players")
        require(type(expanded) is bool, "设置值无效")
        if not expanded:
            require(sum(not x["spectator"] for x in state["players"].values()) <= 6,
                    "当前已有 7 名以上玩家；请先移除多余座位再关闭扩展人数")
            chosen = {player["character_id"] for player in state["players"].values()
                      if not player["spectator"] and player["character_id"] is not None}
            require(not any(catalog.characters[cid].get("paired_character_id") in chosen for cid in chosen),
                    "当前已同时选择同一面板的正反面；请先调整角色再关闭扩展人数")
        state["settings"]["expanded_players"] = expanded
        return
    if kind == "start_game":
        require(actor == state["host_player_id"], "由建局者开始游戏", 403)
        require(state["phase"] == "lobby", "游戏已经开始", 409)
        ids = [pid for pid, player in state["players"].items() if not player["spectator"]]
        require(3 <= len(ids) <= max_players(state), f"需要 3–{max_players(state)} 名玩家")
        require(all(state["players"][pid]["character_id"] for pid in ids), "所有玩家需先选择角色")
        if not state["settings"]["expanded_players"]:
            chosen = {state["players"][pid]["character_id"] for pid in ids}
            for cid in chosen:
                pair = catalog.characters[cid].get("paired_character_id")
                require(not (pair and pair in chosen), "未开启扩展人数时不能同时选用同一面板的正反面角色")
        rng.shuffle(ids)
        state["seat_order"] = ids
        room_ids = {}
        for definition in catalog.tiles.values():
            if definition["starting"]:
                _, rooms = add_tile(state, catalog, definition["id"], definition["allowed_floors"][0], 0, 0)
                room_ids.update({state["board"]["rooms"][rid]["definition_id"]: rid for rid in rooms})
        link(state, room_ids["grand_staircase"], room_ids["upper_landing"], "大楼梯 ↔ 楼上平台")
        for index, pid in enumerate(ids, 1):
            player = state["players"][pid]
            eid = uid("explorer")
            char = catalog.characters[player["character_id"]]
            player.update(entity_id=eid, seat_no=index)
            state["entities"][eid] = dict(instance_id=eid, kind="explorer", name=char["name_zh"],
                                          character_id=char["id"], color=char["color"],
                                          traits={t: char["traits"][t]["start_index"] for t in TRAITS},
                                          position={"room_instance_id": room_ids["entrance_hall"], "zone_id": None},
                                          faction="survivor", status="alive", visibility="public",
                                          controller_player_ids=[pid], haunt_number=None)
        state["phase"] = "exploration"
        state["turn"]["player_id"] = birthday_first(state, catalog)
        return
    require(actor in state["seat_order"], "旁观者不能修改对局", 403)
    require(state["phase"] in ("exploration", "haunt", "finished"), "请先开始游戏")
    if kind == "move_entity":
        entity = authorized_entity(state, actor, p.get("entity_id"))
        require(entity["status"] != "dead", "已死亡的棋子不能移动")
        if entity["kind"] == "explorer" and actor not in entity["controller_player_ids"]:
            require(entity["visibility"] == "public", "该棋子不可见", 403)
        entity["position"] = position(state, catalog, p)
    elif kind == "adjust_trait":
        entity = authorized_entity(state, actor, p.get("entity_id"), off_turn=True)
        trait = p.get("trait")
        require(trait in TRAITS, "属性无效")
        if entity["kind"] == "explorer":
            value = integer(p.get("index"), 0, 8, "轨道索引")
        else:
            value = p.get("value")
            if value is not None:
                integer(value, 0, 100, "属性值")
        entity["traits"][trait] = value
        lethal = p.get("lethal", False)
        require(type(lethal) is bool, "死亡结算选项无效")
        if (lethal and entity["kind"] == "explorer" and state["phase"] == "haunt"
                and value == 0 and entity["status"] != "dead"):
            kill_explorer(state, entity)
    elif kind == "damage":
        entity = authorized_entity(state, actor, p.get("entity_id"), off_turn=True)
        require(entity["kind"] == "explorer", "请选择探索者")
        damage_type = p.get("damage_type")
        require(damage_type in ("physical", "mental"), "伤害类型无效")
        allowed = ("might", "speed") if damage_type == "physical" else ("sanity", "knowledge")
        allocation = p.get("allocation")
        require(isinstance(allocation, dict) and set(allocation) <= set(allowed), "伤害分配属性无效")
        amount = integer(p.get("amount"), 1, 100, "伤害量")
        require(all(type(v) is int and v >= 0 for v in allocation.values()) and sum(allocation.values()) == amount, "分配总量需等于伤害量")
        for trait, steps in allocation.items():
            minimum = 1 if state["phase"] == "exploration" else 0
            entity["traits"][trait] = max(minimum, entity["traits"][trait] - steps)
        lethal = p.get("lethal", True)
        require(type(lethal) is bool, "死亡结算选项无效")
        if lethal and state["phase"] == "haunt" and entity["status"] != "dead" \
                and any(entity["traits"][t] == 0 for t in allowed):
            kill_explorer(state, entity)
    elif kind == "roll_dice":
        count = p.get("count")
        if p.get("entity_id"):
            entity = authorized_entity(state, actor, p["entity_id"], off_turn=True)
            trait = p.get("trait")
            require(trait in TRAITS, "请选择属性")
            value = entity["traits"].get(trait)
            if entity["kind"] == "explorer":
                value = catalog.characters[entity["character_id"]]["traits"][trait]["track"][value]
            require(value is not None and value > 0, "该棋子没有可检定的此项属性")
            count = value
        roll(state, actor, count, p.get("purpose", "普通掷骰"), rng, p.get("modifier", 0))
    elif kind == "draw_tile":
        require(not state["pending"]["tile"], "已有待放置板块，请先完成摆放", 409)
        source = world_rooms(state, catalog).get(p.get("source_room_id"))
        require(source is not None, "起始房间不存在")
        explorer = exploration_entity(state, actor, p.get("entity_id"))
        require(explorer["position"]["room_instance_id"] == source["instance_id"], "只能从探索棋子所在房间的外门探索", 403)
        edge = p.get("edge")
        require(edge in source["open_doors"], "请选择尚未连接的外门", 409)
        deck = state["tile_deck"]
        index = next((i for i, tid in enumerate(deck) if source["floor"] in catalog.tiles[tid]["allowed_floors"]), None)
        require(index is not None, "该楼层已无可探索板块")
        definition_id = deck[index]
        state["tile_deck"] = deck[index + 1:] + deck[:index]
        state["pending"]["tile"] = dict(definition_id=definition_id, source_room_id=source["instance_id"],
                                          edge=edge, player_id=actor, entity_id=explorer["instance_id"])
    elif kind == "place_tile":
        pending = state["pending"]["tile"]
        require(pending is not None, "没有待放板块")
        require(pending["player_id"] == actor, "只能放置自己抽取的探索板块", 403)
        explorer = exploration_entity(state, actor, pending.get("entity_id"))
        source = world_rooms(state, catalog)[pending["source_room_id"]]
        require(pending["edge"] in source["open_doors"], "原门口已改变，请归还板块重新选择", 409)
        angle = p.get("rotation", 0)
        require(type(angle) is int and angle in (0, 90, 180, 270), "旋转角度无效")
        definition = catalog.tiles[pending["definition_id"]]
        room_def = catalog.rooms[definition["room_ids"][0]]
        require(rotate_edge(pending["edge"], 180) in [rotate_edge(e, angle) for e in room_def["external_door_edges"]], "新板块没有与入口相对的门")
        dx, dy = STEPS[pending["edge"]]
        tile = dict(definition_id=definition["id"], floor=source["floor"], x=source["x"] + dx,
                    y=source["y"] + dy, rotation=angle)
        check_tile(state, catalog, tile)
        _, rooms = add_tile(state, catalog, **tile)
        state["pending"]["tile"] = None
        # Discovery moves the actual selected explorer or monster, never its owner.
        if explorer["kind"] == "monster":
            for rid in rooms:
                state["board"]["rooms"][rid].update(discovery_remaining=0, discovery_claimed=True)
        require(explorer["visibility"] == "public" or actor in explorer["controller_player_ids"], "请由棋子控制者本人完成放置", 403)
        zones = room_def.get("zones", [])
        base_entry = rotate_edge(rotate_edge(pending["edge"], 180), (360 - angle) % 360)
        zone = next((z["id"] for z in zones if base_entry in z["door_edges"]), None)
        explorer["position"] = {"room_instance_id": rooms[0], "zone_id": zone}
        if definition["id"] == "stairs_from_basement":
            foyer = next(rid for rid, r in state["board"]["rooms"].items() if r["definition_id"] == "foyer")
            link(state, rooms[0], foyer, "地下室楼梯 ↔ 门厅")
    elif kind == "return_tile":
        require(state["pending"]["tile"] is not None, "没有待放板块")
        require(state["pending"]["tile"]["player_id"] == actor, "只能归还自己抽取的探索板块", 403)
        state["tile_deck"].append(state["pending"]["tile"]["definition_id"])
        state["pending"]["tile"] = None
    elif kind == "edit_tile":
        tid = p.get("tile_id")
        require(tid in state["board"]["tiles"], "板块不存在")
        tile = deepcopy(state["board"]["tiles"][tid])
        tile.update({k: p[k] for k in ("floor", "x", "y", "rotation") if k in p})
        check_tile(state, catalog, tile, tid)
        state["board"]["tiles"][tid] = tile
    elif kind == "manual_place_tile":
        definition_id = p.get("definition_id")
        require(definition_id in state["tile_deck"], "板块不在探索牌堆中")
        tile = dict(definition_id=definition_id, floor=p.get("floor"), x=p.get("x"),
                    y=p.get("y"), rotation=p.get("rotation", 0))
        discovery_draw = p.get("discovery_draw", False)
        require(type(discovery_draw) is bool, "发现牌选项必须为是或否")
        check_tile(state, catalog, tile)
        _, rooms = add_tile(state, catalog, **tile)
        if not discovery_draw:
            for rid in rooms:
                state["board"]["rooms"][rid].update(discovery_remaining=0, discovery_claimed=True)
        state["tile_deck"].remove(definition_id)
    elif kind == "remove_tile":
        tid = p.get("tile_id")
        require(tid in state["board"]["tiles"], "板块不存在")
        tile = state["board"]["tiles"][tid]
        require(catalog.tiles[tile["definition_id"]]["in_exploration_deck"], "不能移除起始板块")
        rooms = {rid for rid, r in state["board"]["rooms"].items() if r["tile_instance_id"] == tid}
        require(not any(e["position"]["room_instance_id"] in rooms for e in state["entities"].values()), "请先移走板块内所有棋子")
        require(not any(t["position"]["room_instance_id"] in rooms for t in state["tokens"].values()), "请先移走板块内所有标记")
        require(not any(c[side]["room_instance_id"] in rooms for c in state["connections"].values() for side in ("a", "b")), "请先删除关联连接")
        require(not any(state["card_zones"]["room:" + rid] for rid in rooms), "请先转移房间物品")
        pending = state["pending"]["tile"]
        require(not pending or pending["source_room_id"] not in rooms, "请先处理待放置板块")
        omen = state["pending"]["omen_check"]
        require(not omen or omen["room_instance_id"] not in rooms, "请先完成本房间的作祟检定")
        for rid in rooms:
            del state["board"]["rooms"][rid]
            del state["card_zones"]["room:" + rid]
        del state["board"]["tiles"][tid]
        state["tile_deck"].append(tile["definition_id"])
    elif kind == "skip_discovery":
        require(state["phase"] == "haunt" and state["haunt"]["number"] in (16, 25, 35)
                and state["haunt"]["subphase"] == "active", "本章不能跳过发现牌", 403)
        require(state["turn"]["player_id"] == actor and state["turn"]["stage"] == "explorer",
                "只能在自己的探索者回合处理发现牌", 403)
        require(p.get("confirm") is True, "请先按本章确认可以跳过发现牌")
        room = state["board"]["rooms"].get(p.get("room_instance_id"))
        require(room is not None and not room.get("discovery_claimed")
                and room["discovery_remaining"] > 0, "该房间没有待处理的发现牌", 409)
        explorer = exploration_entity(state, actor)
        require(explorer["position"]["room_instance_id"] == room["instance_id"],
                "只能处理自己所在房间的发现牌", 403)
        room.update(discovery_remaining=0, discovery_claimed=True)
    elif kind == "haunt_random":
        return apply_random_pool(state, actor, p, catalog, rng)
    elif kind == "attachment":
        return apply_attachment(state, actor, p, catalog, rng)
    elif kind == "private_marker":
        return apply_private_marker(state, actor, p, catalog, rng)
    elif kind == "permanently_remove_room":
        return remove_room_permanently(state, actor, p, catalog, rng)
    elif kind in ("draw_card", "claim_discovery"):
        player_id = p.get("player_id", actor)
        if kind == "claim_discovery":
            require(player_id == actor, "只能为自己领取发现牌", 403)
            room = state["board"]["rooms"].get(p.get("room_instance_id"))
            require(room is not None and not room.get("discovery_claimed"), "该房间的发现牌已经领取过", 409)
            require(room["discovery_remaining"] > 0, "该房间没有待领取的发现牌", 409)
            explorer = authorized_entity(state, actor, state["players"][actor]["entity_id"])
            require(explorer["position"]["room_instance_id"] == room["instance_id"], "只能领取自己所在房间的发现牌", 403)
            reward = catalog.rooms[room["definition_id"]]["discovery_draw"]
            draw(state, catalog, reward["deck"], player_id, rng, room["instance_id"])
            room["discovery_remaining"] -= 1
            room["discovery_claimed"] = True
        else:
            require(player_id in state["seat_order"], "接收者必须是本局参与者")
            draw(state, catalog, p.get("deck"), player_id, rng, entity_id=p.get("entity_id"))
    elif kind == "transfer_card":
        cid = p.get("card_id")
        require(cid in catalog.cards and not (card_zone(state, cid) or "").startswith("deck:"), "请使用牌堆工具抽取未揭示卡牌")
        source = card_zone(state, cid)
        require(source is not None and not source.startswith(("pending:", "pending_monster:")), "等待结算的牌请先结算", 403)
        require(not str(p.get("target_zone", "")).startswith(("pending:", "pending_monster:")), "不能把牌直接放进等待结算区")
        target = p.get("target_zone")
        if isinstance(target, str) and target.startswith("deck:"):
            require(target == "deck:" + catalog.cards[cid]["type"], "牌种与牌堆不符")
            return_card(state, catalog, actor, cid, rng)
        else:
            move_card(state, catalog, cid, target)
    elif kind == "return_card":
        return_card(state, catalog, actor, p.get("card_id"), rng)
    elif kind == "resolve_event":
        cid = p.get("card_id")
        require(cid in catalog.cards and catalog.cards[cid]["type"] == "event", "请选择事件")
        monster = state["entities"].get(p.get("entity_id"))
        if monster and is_shared_monster(state, monster):
            require(card_zone(state, cid) == "pending_monster:" + monster["instance_id"], "该怪物没有待结算的此牌", 409)
            target = "active_monster:" + monster["instance_id"] if p.get("keep") else "discard:event"
        else:
            require(card_zone(state, cid) == "pending:" + actor, "只能结算自己抽到的事件牌", 409)
            target = "active:" + actor if p.get("keep") else "discard:event"
        move_card(state, catalog, cid, target)
        state.setdefault("card_settlements", {})[cid] = state["version"] + 1
    elif kind == "deck_tool":
        deck_type = p.get("deck")
        require(deck_type in ("item", "omen", "event", "tile"), "未知牌种")
        deck = state["tile_deck"] if deck_type == "tile" else state["card_zones"]["deck:" + deck_type]
        operation = p.get("operation")
        if not can_take_turn(state, actor) and state["haunt"].get("subphase") != "haunt_setup":
            require(operation == "search_draw" and p.get("entity_id") in state["entities"]
                    and is_shared_monster(state, state["entities"][p["entity_id"]]),
                    "回合外只允许为共享怪物按规则抽取指定卡牌", 403)
        if operation == "inspect_top":
            count = integer(p.get("count", 3), 1, 20, "查看数量")
            state["deck_inspections"][actor] = dict(deck=deck_type, ids=deck[:count], version=state["version"] + 1)
        elif operation == "shuffle":
            rng.shuffle(deck)
        elif operation == "search_top":
            # Directed retrieval: place the chosen card or room tile on top of its pile.
            if deck_type == "tile":
                chosen = p.get("tile_id") or p.get("card_id")
                require(chosen in deck, "该房间不在探索牌堆中", 409)
                deck.remove(chosen)
                deck.insert(0, chosen)
            else:
                cid = p.get("card_id")
                require(cid in catalog.cards and catalog.cards[cid]["type"] == deck_type, "牌种不符")
                require(cid in deck, "该牌不在对应牌堆中", 409)
                deck.remove(cid)
                deck.insert(0, cid)
        elif operation == "move_room":
            require(deck_type == "tile", "只有房间板块可以移动")
            tid = p.get("tile_id")
            require(tid in state["board"]["tiles"], "板块不存在")
            tile = state["board"]["tiles"][tid]
            definition = catalog.tiles[tile["definition_id"]]
            require(len(definition["allowed_floors"]) > 1, "该房间不是可移动房间")
            floor = p.get("floor")
            require(floor in definition["allowed_floors"], "该房间不能放在此楼层")
            x, y, rotation = find_room_spot(state, catalog, tile["definition_id"], floor)
            moved = dict(definition_id=tile["definition_id"], floor=floor, x=x, y=y, rotation=rotation)
            check_tile(state, catalog, moved, tid)
            tile.update(floor=floor, x=x, y=y, rotation=rotation)
        elif operation == "search_draw":
            require(deck_type != "tile", "指定房间请使用定向检索或特殊摆放工具")
            player_id = p.get("player_id", actor)
            require(player_id in state["seat_order"], "接收者必须是本局参与者")
            draw(state, catalog, deck_type, player_id, rng, specified=p.get("card_id"), entity_id=p.get("entity_id"))
        elif operation == "reorder_top":
            ids = p.get("card_ids")
            require(isinstance(ids, list) and 1 <= len(ids) <= 20 and all(isinstance(c, str) for c in ids), "排序列表无效")
            require(len(ids) == len(set(ids)) and set(ids) == set(deck[:len(ids)]), "只能重排当前顶部所选张数")
            deck[:len(ids)] = ids
        elif operation == "return_shuffle":
            require(deck_type != "tile", "房间板块请使用移除工具归还")
            cid = p.get("card_id")
            require(cid in catalog.cards and catalog.cards[cid]["type"] == deck_type, "牌种不符")
            return_card(state, catalog, actor, cid, rng)
        else:
            require(False, "未知牌堆操作")
    elif kind == "card_effect":
        use_card_effect(state, actor, p, catalog, rng)
    elif kind == "set_card_state":
        cid = p.get("card_id")
        require(cid in catalog.cards, "卡牌不存在")
        require(not (card_zone(state, cid) or "").startswith("deck:"), "未揭示卡牌不能修改")
        require(can_take_turn(state, actor) or state["haunt"].get("subphase") == "haunt_setup"
                or (card_zone(state, cid) or "").startswith(("monster:", "pending_monster:", "active_monster:")),
                "回合外只允许修改共享怪物卡牌状态", 403)
        key = text(p.get("key"), 60, "状态名称")
        value = p.get("value")
        require(value is None or type(value) in (bool, int, str), "状态值只能是文字、整数或开关")
        if isinstance(value, str):
            require(len(value) <= 500, "状态文字过长")
        state["card_states"][cid][key] = value
    elif kind == "add_token":
        tid = uid("token")
        shape, color = p.get("shape", "circle"), p.get("color", "yellow")
        require(shape in ("circle", "square", "triangle", "pentagon") and color in COLORS, "标记形状或颜色无效")
        state["tokens"][tid] = dict(instance_id=tid, label=text(p.get("label"), 60, "标记名称"),
                                     shape=shape, color=color, value=integer(p.get("value", 1), -9999, 9999),
                                     position=position(state, catalog, p), source=p.get("source", "manual"))
    elif kind in ("edit_token", "remove_token"):
        tid = p.get("token_id")
        require(tid in state["tokens"], "标记不存在")
        if kind == "remove_token":
            del state["tokens"][tid]
        else:
            token = state["tokens"][tid]
            if "value" in p:
                token["value"] = integer(p["value"], -9999, 9999)
            if "label" in p:
                token["label"] = text(p["label"], 60)
            if "room_instance_id" in p:
                token["position"] = position(state, catalog, p)
    elif kind in ("add_connection", "edit_connection", "remove_connection"):
        cid = p.get("connection_id")
        if kind == "remove_connection":
            require(cid in state["connections"], "连接不存在")
            del state["connections"][cid]
        elif kind == "edit_connection":
            require(cid in state["connections"], "连接不存在")
            for key in ("enabled", "directed"):
                if key in p:
                    require(type(p[key]) is bool, "连接开关无效")
                    state["connections"][cid][key] = p[key]
            if "label" in p:
                state["connections"][cid]["label"] = text(p["label"], 100)
        else:
            a, b = p.get("a"), p.get("b")
            location_valid(state, catalog, a)
            location_valid(state, catalog, b)
            require(type(p.get("directed", False)) is bool, "方向无效")
            cid = uid("link")
            state["connections"][cid] = dict(instance_id=cid, a=a, b=b, label=text(p.get("label", "特殊通道"), 100),
                                              enabled=True, directed=p.get("directed", False))
    elif kind == "edit_room":
        rid = p.get("room_instance_id")
        require(rid in state["board"]["rooms"], "房间不存在")
        room = state["board"]["rooms"][rid]
        if "window_edges" in p:
            edges = p["window_edges"]
            require(isinstance(edges, list) and all(e in EDGES for e in edges), "窗边无效")
            room["window_edges_override"] = list(dict.fromkeys(edges))
        if "key" in p:
            key = text(p["key"], 60)
            value = p.get("value")
            require(value is None or type(value) in (bool, int, str), "房间状态值无效")
            if isinstance(value, str):
                require(len(value) <= 500, "状态文字过长")
            room["state"][key] = value
    elif kind == "open_vault":
        room = state["board"]["rooms"].get(p.get("room_instance_id"))
        require(room and room["definition_id"] == "vault", "请选择金库")
        explorer = authorized_entity(state, actor, state["players"][actor]["entity_id"])
        require(explorer["position"]["room_instance_id"] == room["instance_id"], "只能打开自己所在的金库", 403)
        require(p.get("player_id", actor) == actor, "只能为自己领取开库奖励", 403)
        require(not room["state"].get("is_empty"), "金库已经搜空", 409)
        require(p.get("confirm_success") is True, "请先按规则检定并确认成功")
        for _ in range(2):
            draw(state, catalog, "item", p.get("player_id", actor), rng)
        room["state"].update(is_open=True, is_empty=True)
    elif kind == "room_benefit":
        room = state["board"]["rooms"].get(p.get("room_instance_id"))
        require(room is not None, "房间不存在")
        entity = authorized_entity(state, actor, p.get("entity_id"))
        require(entity["kind"] == "explorer", "请选择探索者")
        require(entity["instance_id"] not in room["used_by"], "该探索者已使用本房间一次性收益", 409)
        room["used_by"].append(entity["instance_id"])
    elif kind == "haunt_check":
        require(state["phase"] == "exploration", "当前不是探索阶段")
        omen = state["pending"].get("omen_check")
        require(omen is not None, "没有待进行的作祟检定", 409)
        # Unknown sources are resolved explicitly before rolling, rather than guessed.
        number = lookup_haunt(catalog, omen["room_definition_id"], omen["omen_card_id"])
        result = roll(state, actor, 6, "作祟检定", rng)
        state["haunt"]["last_check"] = deepcopy(result)
        state["pending"]["omen_check"] = None
        if result["total"] < state["haunt"]["omen_count"]:
            state["haunt"]["trigger"] = deepcopy(omen)
            enter_haunt(state, catalog, number, omen["revealer_player_id"], rng)
    elif kind == "force_haunt":
        require(actor == state["host_player_id"] and p.get("confirm") is True, "由建局者确认指定剧本", 403)
        require(state["phase"] == "exploration", "只能在探索阶段指定剧本")
        enter_haunt(state, catalog, p.get("number"), p.get("revealer_player_id", actor), rng)
    elif kind == "ready":
        require(state["phase"] == "haunt" and state["haunt"]["subphase"] == "haunt_setup", "当前不是作祟准备阶段")
        if actor not in state["haunt"]["ready"]:
            state["haunt"]["ready"].append(actor)
        if set(state["haunt"]["ready"]) == set(state["seat_order"]):
            state["haunt"]["subphase"] = "active"
    elif kind == "next_turn":
        advance(state)
    elif kind == "confirm_save":
        require(actor == state["host_player_id"], "只有建局者可确认存档", 403)
        state["confirmed_save"] = dict(player_id=actor, version=state["version"] + 1,
                                       time=datetime.now(timezone.utc).isoformat())
    elif kind == "close_room":
        require(False, "请通过房主房间管理入口关闭房间")
    elif kind == "set_turn":
        require(p.get("player_id") in state["seat_order"], "回合玩家无效")
        require(p.get("stage", "explorer") in ("explorer", "monster"), "回合阶段无效")
        state["turn"].update(player_id=p["player_id"], stage=p.get("stage", "explorer"),
                             monster_anchor_player_id=p["player_id"] if p.get("stage") == "monster" else None)
    elif kind == "set_phase":
        require(actor == state["host_player_id"] and p.get("confirm") is True, "由建局者确认阶段修正", 403)
        phase = p.get("phase")
        allowed = ("haunt", "finished") if state["haunt"]["number"] else ("exploration", "finished")
        require(phase in allowed, "阶段修正不能抹除或重分已经揭示的身份；请使用新建游戏")
        state["phase"] = phase
        if phase == "haunt":
            subphase = p.get("subphase", state["haunt"]["subphase"])
            require(subphase in ("haunt_setup", "active"), "作祟子阶段无效")
            state["haunt"]["subphase"] = subphase
    elif kind == "finish_game":
        require(p.get("confirm") is True, "请确认游戏结束")
        winners = p.get("winners", [])
        require(isinstance(winners, list) and all(w in state["seat_order"] or w in ("survivor", "traitor") for w in winners), "胜者无效")
        state["phase"] = "finished"
        state["winners"] = list(dict.fromkeys(winners))
        state["winner_note"] = text(p.get("note", "已按当前剧本确认胜负"), 300)
    elif kind == "add_monster":
        require(state["phase"] == "haunt", "作祟开始后才可创建剧本棋子")
        number = state["haunt"]["number"]
        role = state["haunt"]["identities"].get(actor)
        source = p.get("source", "traitor_monster")
        controller = actor
        counterpart = None
        if source == "twin":
            require(number == 12 and actor == state["haunt"]["revealer_player_id"], "由本剧本揭示者设置双胞胎", 403)
            counterpart = p.get("counterpart_player_id")
            require(counterpart in state["seat_order"], "需指定双胞胎对应玩家")
            require(not any(e.get("source") == "twin" and e.get("counterpart_player_id") == counterpart for e in state["entities"].values()), "对应双胞胎已存在", 409)
            explorer = state["entities"][state["players"][counterpart]["entity_id"]]
            controller = counterpart if explorer["status"] == "dead" else actor
        elif source == "statue":
            require(number == 42 and role == "survivor", "只有本剧本英雄可激活雕像", 403)
        elif source == "alien":
            require(can_create_alien(state, actor), "需非血清致死并跳过一次自己的回合，再于下次自己的回合转化", 403)
            require(not any(e.get("source") == "alien" and actor in e["controller_player_ids"]
                            for e in state["entities"].values()), "自己的外星人已经存在", 409)
            state["haunt"]["alien_transitions"][actor]["completed"] = True
            state["haunt"]["revealed"] = list(set(state["haunt"]["revealed"] + [actor]))
        else:
            shared = bool(state["haunt"].get("shared_monsters"))
            require(source == "traitor_monster" and (role == "traitor" or shared) and number != 43,
                    "只有奸徒可创建自己的怪物；第43号须使用外星人转化入口", 403)
        name = text(p.get("name"), 60, "棋子名称")
        count = integer(p.get("count", 1), 1, 20, "数量")
        if state["haunt"].get("shared_monsters"):
            require(count == 1 and not any(is_shared_monster(state, e) for e in state["entities"].values()),
                    "单怪物剧本只保留一个共享怪物，请编辑现有怪物", 409)
        require(len(state["entities"]) + count <= 200, "棋子数量过多")
        require(count == 1 or source not in ("twin", "statue", "alien"), "此类型每次只创建一个")
        attrs = p.get("traits", {})
        require(isinstance(attrs, dict) and set(attrs) <= set(TRAITS), "怪物属性无效")
        for value in attrs.values():
            require(value is None or type(value) is int and 0 <= value <= 100, "属性需为整数或留空")
        visibility = p.get("visibility", "public")
        require(visibility in ("public", "controller"), "可见性无效")
        require(source != "alien" or visibility == "public", "转化后的外星人必须公开", 403)
        color = p.get("color", "red")
        require(color in COLORS, "颜色无效")
        for i in range(count):
            eid = uid("monster")
            state["entities"][eid] = dict(instance_id=eid, kind="monster", name=name + (str(i + 1) if count > 1 else ""),
                                          traits={t: attrs.get(t) for t in TRAITS}, position=position(state, catalog, p),
                                          faction=role, status="alive", visibility=visibility, color=color,
                                          controller_player_ids=[controller], haunt_number=number,
                                          source=source, counterpart_player_id=counterpart)
            if state["haunt"].get("shared_monsters"):
                share_monster(state, state["entities"][eid])
    elif kind in ("edit_entity", "remove_entity"):
        entity = authorized_entity(state, actor, p.get("entity_id"), off_turn=True)
        if kind == "remove_entity":
            require(entity["kind"] != "explorer", "探索者请改为死亡状态")
            if is_shared_monster(state, entity):
                zones = [prefix + ":" + entity["instance_id"] for prefix in ("monster", "pending_monster", "active_monster")]
                require(not any(state["card_zones"].get(zone) for zone in zones), "请先转移或结算怪物的全部卡牌", 409)
                for zone in zones:
                    state["card_zones"].pop(zone, None)
            state["haunt"].get("attachments", {}).pop(entity["instance_id"], None)
            del state["entities"][entity["instance_id"]]
        else:
            if "status" in p:
                require(p["status"] in ("alive", "stunned", "dead"), "状态无效")
                if p["status"] == "dead" and entity["kind"] == "explorer":
                    kill_explorer(state, entity)
                else:
                    entity["status"] = p["status"]
            if "name" in p and entity["kind"] != "explorer":
                entity["name"] = text(p["name"], 60)
            if "visibility" in p:
                require(entity["kind"] != "explorer" and actor in entity["controller_player_ids"], "不能修改此棋子可见性", 403)
                require(p["visibility"] in ("public", "controller"), "可见性无效")
                require(entity.get("source") != "alien" or p["visibility"] == "public",
                        "转化后的外星人必须公开", 403)
                require(not is_shared_monster(state, entity) or p["visibility"] == "public", "共享怪物必须公开", 403)
                entity["visibility"] = p["visibility"]
    elif kind == "convert_identity":
        require(p.get("confirm") is True, "请先按本章确认转变条件")
        confirm_conversion(state, actor)
    elif kind == "reveal_identity":
        require(p.get("confirm") is True, "公开身份后无法收回，请明确确认")
        reveal_identity(state, actor, p.get("reason"))
    elif kind == "haunt_special":
        require(state["phase"] == "haunt", "当前没有作祟")
        number = state["haunt"]["number"]
        operation = p.get("operation")
        if number == 9 and operation == "convert_self":
            require(p.get("confirm") is True, "请先按章节确认转变条件")
            confirm_conversion(state, actor)
        elif number == 34 and operation == "reveal_self":
            require(p.get("confirm") is True, "请确认达到公开身份条件")
            reveal_identity(state, actor)
        elif number == 43 and operation == "exchange_tokens":
            require(can_take_turn(state, actor) and state["turn"]["stage"] == "explorer"
                    and state["entities"][state["players"][actor]["entity_id"]]["status"] != "dead",
                    "只能在本人存活的探索者回合交换暗标记", 403)
            apply_private_marker(state, actor, dict(operation="exchange", other_player_id=p.get("other_player_id")), catalog, rng)
        elif number == 43 and operation == "start_alien_transform":
            require(p.get("confirm") is True and state["haunt"]["subphase"] == "active",
                    "请确认非血清致死且已进入作祟行动阶段", 403)
            start_alien_transition(state, actor)
            if actor not in state["haunt"]["revealed"]:
                state["haunt"]["revealed"].append(actor)
        elif number == 43 and operation == "cancel_alien_transform":
            require(p.get("confirm") is True, "请确认血清使本人永久死亡")
            transition = state["haunt"].get("alien_transitions", {}).get(actor)
            require(transition and not transition["completed"] and not transition["cancelled"],
                    "没有可取消的待转化状态", 409)
            transition["cancelled"] = True
            if state["turn"]["player_id"] == actor:
                advance(state)
        elif number == 12 and operation == "take_twin":
            explorer = state["entities"][state["players"][actor]["entity_id"]]
            require(explorer["status"] == "dead", "探索者死亡后才能接管双胞胎")
            twin = next((e for e in state["entities"].values() if e.get("source") == "twin" and e.get("counterpart_player_id") == actor), None)
            require(twin is not None, "请先由揭示者建立对应双胞胎")
            twin["controller_player_ids"] = [actor]
        else:
            require(False, "该剧本不支持此项身份操作")
    elif kind == "set_counter":
        require(state["phase"] == "haunt", "请在作祟阶段设置目标")
        visibility = p.get("visibility", "public")
        require(visibility in ("public", "private"), "计数器可见性无效")
        require(visibility == "private" or state["haunt"]["subphase"] == "haunt_setup"
                or can_take_turn(state, actor), "回合外只能修改自己的秘密计数器", 403)
        key = text(p.get("name"), 60, "名称")
        value = p.get("value")
        require(type(value) in (str, int), "目标或计数值无效")
        if isinstance(value, str):
            require(len(value) <= 500, "目标文字过长")
        counter_id = (actor if visibility == "private" else "public") + ":" + key
        state["haunt"]["counters"][counter_id] = dict(name=key, value=value, visibility=visibility,
                                                       owner=actor if visibility == "private" else None)
    else:
        require(False, "此操作需通过状态存储入口执行")
