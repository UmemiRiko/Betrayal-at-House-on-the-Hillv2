from datetime import date, datetime, timedelta, timezone
from .errors import require


def left_of(state, player_id):
    """Clockwise ascending seat ring: left = +1, including N -> 1."""
    seats = state["seat_order"]
    return seats[(seats.index(player_id) + 1) % len(seats)]


def right_of(state, player_id):
    """Right = -1 on the same fixed ring, including 1 -> N."""
    seats = state["seat_order"]
    return seats[(seats.index(player_id) - 1) % len(seats)]


def neighbors(state, player_id):
    if player_id not in state["seat_order"]:
        return {"left_player_id": None, "right_player_id": None}
    return {"left_player_id": left_of(state, player_id), "right_player_id": right_of(state, player_id)}


def clockwise(state, player_id, include_self=False):
    """Walk toward successive left neighbors; do not filter dead/offline seats."""
    seats = state["seat_order"]
    index = seats.index(player_id)
    offset = 0 if include_self else 1
    return [seats[(index + i) % len(seats)] for i in range(offset, len(seats) + offset)]


def birthday_first(state, catalog, today=None):
    today = today or datetime.now(timezone(timedelta(hours=8))).date()
    def until(pid):
        char = catalog.characters[state["players"][pid]["character_id"]]
        b = char["birthday"]
        birthday = date(today.year, b["month"], b["day"])
        if birthday < today:
            birthday = birthday.replace(year=today.year + 1)
        return (birthday - today).days
    return min(state["seat_order"], key=until)


def turn_participants(state):
    result = []
    for pid in state["seat_order"]:
        alive = state["entities"][state["players"][pid]["entity_id"]]["status"] != "dead"
        awaiting = (state["phase"] == "haunt" and state["haunt"]["number"] == 21
                    and state["haunt"]["identities"].get(pid) == "survivor")
        monsters = any(e["kind"] == "monster" and e["status"] != "dead" and pid in e["controller_player_ids"]
                       for e in state["entities"].values())
        if alive or awaiting or monsters:
            result.append(pid)
    return result


def ensure_round_tracking(state):
    turn = state["turn"]
    active = turn_participants(state)
    size = max(1, len(active))
    turn.setdefault("round_number", (turn["number"] - 1) // size + 1)
    if "round_completed" not in turn:
        offset = (turn["number"] - 1) % size
        index = active.index(turn["player_id"]) if turn["player_id"] in active else 0
        turn["round_completed"] = [active[(index - step) % size] for step in range(offset, 0, -1)] if active else []


def advance(state):
    current = state["turn"]["player_id"]
    require(current in state["seat_order"], "当前回合未指定")
    turn = state["turn"]
    ensure_round_tracking(state)
    anchor = turn.get("monster_anchor_player_id")
    controlled = any(e["kind"] == "monster" and e["status"] != "dead"
                     and current in e["controller_player_ids"] for e in state["entities"].values())
    if state["phase"] == "haunt" and turn["stage"] != "monster" and controlled:
        turn["stage"] = "monster"
        turn["monster_anchor_player_id"] = current
        return
    for pid in clockwise(state, anchor or current):
        eid = state["players"][pid]["entity_id"]
        alive = state["entities"][eid]["status"] != "dead"
        awaiting_zombie = (state["phase"] == "haunt" and state["haunt"]["number"] == 21
                           and state["haunt"]["identities"].get(pid) == "survivor" and not alive)
        monsters = any(e["kind"] == "monster" and e["status"] != "dead" and pid in e["controller_player_ids"]
                       for e in state["entities"].values())
        if alive or awaiting_zombie or monsters:
            completed = set(turn["round_completed"]) | {anchor or current}
            if set(turn_participants(state)).issubset(completed):
                turn["round_number"] += 1
                completed.clear()
            turn.update(player_id=pid, stage="explorer" if alive or awaiting_zombie else "monster", monster_anchor_player_id=None if alive or awaiting_zombie else pid,
                        number=turn["number"] + 1, round_completed=[p for p in state["seat_order"] if p in completed])
            return
    require(False, "没有可行动探索者，请手动指定回合或结束游戏")
