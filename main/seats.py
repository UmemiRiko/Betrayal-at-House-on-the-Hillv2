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


def _pending_alien_transition(state, player_id):
    haunt = state["haunt"]
    if state["phase"] != "haunt" or haunt.get("number") != 43:
        return None
    transition = haunt.get("alien_transitions", {}).get(player_id)
    if transition and not transition.get("completed") and not transition.get("cancelled"):
        return transition
    return None


def retains_explorer_turn(state, player_id):
    """Whether this seat still needs its explorer/haunt-resolution stage."""
    explorer = state["entities"][state["players"][player_id]["entity_id"]]
    if explorer["status"] != "dead":
        return True
    if state["phase"] != "haunt":
        return False
    haunt = state["haunt"]
    number, role = haunt.get("number"), haunt["identities"].get(player_id)
    if number == 21 and role == "survivor":
        return True
    if number in (22, 33, 44) and role == "traitor":
        return True
    return _pending_alien_transition(state, player_id) is not None


def has_monster_turn(state, player_id):
    """Keep chapter-wide monster stages separate from individual piece ownership."""
    if state["phase"] != "haunt":
        return False
    haunt = state["haunt"]
    number = haunt.get("number")
    group = haunt.get("shared_monsters")
    if group and player_id == group["anchor_player_id"]:
        return True
    if number == 12 and player_id == haunt.get("revealer_player_id"):
        return True
    if number == 27:
        original = haunt.get("initial_traitor_player_id")
        if original is None:
            revealed = haunt.get("revealed", [])
            original = revealed[0] if revealed else None
        if player_id == original:
            return True
    return any(e["kind"] == "monster" and e["status"] != "dead"
               and not e.get("shared_monster")
               and player_id in e["controller_player_ids"]
               and not (number == 12 and e.get("source") == "twin")
               for e in state["entities"].values())


def turn_participants(state):
    return [pid for pid in state["seat_order"]
            if retains_explorer_turn(state, pid) or has_monster_turn(state, pid)]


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
    explorer = state["entities"][state["players"][current]["entity_id"]]
    dead = explorer["status"] == "dead"
    transition = _pending_alien_transition(state, current) if dead else None
    skip_monsters = False
    if turn["stage"] != "monster":
        if transition is not None and transition.get("skipped_turn") is None:
            transition["skipped_turn"] = turn["number"]
            skip_monsters = True
        haunt = state["haunt"]
        if (state["phase"] == "haunt" and haunt.get("number") == 33 and dead
                and haunt["identities"].get(current) == "traitor"
                and haunt.get("death_turns", {}).get(current) == turn["number"]):
            skip_monsters = True
    if turn["stage"] != "monster" and not skip_monsters and has_monster_turn(state, current):
        turn["stage"] = "monster"
        turn["monster_anchor_player_id"] = current
        return
    for pid in clockwise(state, anchor or current):
        explorer_turn = retains_explorer_turn(state, pid)
        if explorer_turn or has_monster_turn(state, pid):
            completed = set(turn["round_completed"]) | {anchor or current}
            if set(turn_participants(state)).issubset(completed):
                turn["round_number"] += 1
                completed.clear()
            turn.update(player_id=pid, stage="explorer" if explorer_turn else "monster", monster_anchor_player_id=None if explorer_turn else pid,
                        number=turn["number"] + 1, round_completed=[p for p in state["seat_order"] if p in completed])
            return
    require(False, "没有可行动探索者，请手动指定回合或结束游戏")
