"""Small, explicit tabletop tools; no haunt text or automatic rule resolution."""
from copy import deepcopy

from .errors import require, integer


_NUMBERS = frozenset(range(1, 21))
_LABEL = "第50号线索编号池（1–20，不放回抽取）"


def _fresh_pool():
    # This is a set of available values, never a pre-shuffled future sequence.
    return dict(remaining=list(range(1, 21)), drawn=[], excluded=[])


def _pool(state):
    """Read and validate a saved pool, or return an unsaved legacy default."""
    haunt = state.get("haunt", {})
    if "random_pool" not in haunt:
        return _fresh_pool()
    pool = haunt["random_pool"]
    require(isinstance(pool, dict), "线索编号池存档无效")
    remaining, drawn, excluded = (pool.get(k) for k in ("remaining", "drawn", "excluded"))
    require(isinstance(remaining, list) and isinstance(drawn, list) and isinstance(excluded, list),
            "线索编号池存档无效")
    require(all(type(n) is int and n in _NUMBERS for n in remaining + excluded),
            "线索编号池存档编号无效")
    drawn_numbers = []
    for entry in drawn:
        require(isinstance(entry, dict) and type(entry.get("number")) is int
                and entry["number"] in _NUMBERS
                and isinstance(entry.get("player_id"), str)
                and entry["player_id"] in state.get("seat_order", [])
                and type(entry.get("turn")) is int and entry["turn"] >= 1,
                "线索编号池抽取记录无效")
        drawn_numbers.append(entry["number"])
    all_numbers = remaining + drawn_numbers + excluded
    require(len(all_numbers) == 20 and set(all_numbers) == _NUMBERS,
            "线索编号池存在重复或缺失编号")
    return dict(remaining=list(remaining),
                drawn=[{k: entry[k] for k in ("number", "player_id", "turn")} for entry in drawn],
                excluded=list(excluded))


def initialise_haunt_tools(state, catalog):
    """Initialise haunt 50 once; repeated calls never reset a saved pool."""
    if state.get("haunt", {}).get("number") != 50:
        return
    if "random_pool" not in state["haunt"]:
        state["haunt"]["random_pool"] = _fresh_pool()
    else:
        _pool(state)


def validate_haunt_tools(state):
    if "random_pool" in state.get("haunt", {}):
        require(state["haunt"].get("number") == 50, "线索编号池只能属于第50号")
        _pool(state)


def random_pool_view(state, catalog, viewer):
    """Public past draws only. Reading an old save must not initialise it."""
    if state.get("haunt", {}).get("number") != 50:
        return None
    pool = _pool(state)
    label = _LABEL
    if "random_pool" not in state["haunt"]:
        label += "；旧存档尚未初始化，首次使用时创建，请先校正已有编号"
    return dict(label=label, remaining_count=len(pool["remaining"]),
                drawn=deepcopy(pool["drawn"]), excluded=list(pool["excluded"]))


def apply_random_pool(state, actor, p, catalog, rng):
    """Draw or explicitly exclude values, committing only a complete operation.

    Exclusion is a setup/correction tool for the seated host or revealer and may
    run outside their turn. Draws require the living explorer's active own turn.
    GameStore owns request de-duplication, locking, persistence and public logs.
    """
    haunt = state.get("haunt", {})
    require(state.get("phase") == "haunt" and haunt.get("number") == 50,
            "仅第50号作祟可以使用线索编号池", 403)
    player = state.get("players", {}).get(actor)
    require(actor in state.get("seat_order", []) and isinstance(player, dict)
            and not player.get("spectator", False), "旁观者不能操作线索编号池", 403)
    require(isinstance(p, dict), "线索编号池参数必须是对象")
    operation = p.get("operation")
    require(operation in ("draw", "exclude"), "线索编号池只支持抽取或排除，不允许重置")
    require(haunt.get("subphase") in ("haunt_setup", "active"),
            "当前不能操作线索编号池", 403)

    if operation == "draw":
        turn = state.get("turn", {})
        entity = state.get("entities", {}).get(player.get("entity_id"))
        require(haunt.get("subphase") == "active" and turn.get("player_id") == actor
                and turn.get("stage") == "explorer", "只能在自己的探索者行动回合抽取", 403)
        require(isinstance(entity, dict) and entity.get("kind") == "explorer"
                and entity.get("status") in ("alive", "stunned"), "只有存活的探索者可以抽取", 403)
        count = integer(p.get("count", 1), 1, 2, "抽取数量")
        serial = integer(turn.get("number"), 1, 2**53 - 1, "回合数")
        pool = _pool(state)
        require(len(pool["remaining"]) >= count, "剩余线索编号不足，本次未抽取任何编号", 409)
        numbers = rng.sample(pool["remaining"], count)
        chosen = set(numbers)
        pool["remaining"] = [n for n in pool["remaining"] if n not in chosen]
        pool["drawn"].extend(dict(number=n, player_id=actor, turn=serial) for n in numbers)
        message = "抽取线索编号：" + "、".join(map(str, numbers))
    else:
        require(actor in (state.get("host_player_id"), haunt.get("revealer_player_id")),
                "只有本号揭示者或房主可以排除已有线索编号", 403)
        values = p.get("values")
        require(isinstance(values, list) and 1 <= len(values) <= 20
                and all(type(n) is int and n in _NUMBERS for n in values)
                and len(values) == len(set(values)), "请指定1至20之间互不重复的整数编号")
        pool = _pool(state)
        require(set(values) <= set(pool["remaining"]),
                "只能排除仍在池内的编号；已抽取或已排除的编号不能重新放回", 409)
        numbers = sorted(values)
        pool["remaining"] = [n for n in pool["remaining"] if n not in values]
        pool["excluded"] = sorted(pool["excluded"] + numbers)
        message = "已排除既有线索编号：" + "、".join(map(str, numbers))

    state["haunt"]["random_pool"] = pool
    return dict(message=message, numbers=list(numbers))
