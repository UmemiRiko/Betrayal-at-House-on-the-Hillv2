"""Chapter-scoped tabletop badges and private numbered markers.

Badges are labels only: they never move a piece, transfer a card, change a
trait, or assign an identity. Private marker transfers likewise never assign
an identity. Callers must keep their action logs private to the participants.
"""
from copy import deepcopy

from .errors import require, integer
from .state import uid


# Keys are public menu IDs, not free-form state names. Entries follow the
# chapter's own carried tokens/capture rules; 20's NPC and haunt 49 are excluded.
_ATTACHMENTS = {
    2: (("bones", "携带骸骨"),),
    3: (("frog", "携带青蛙"), ("mandrake_root", "曼德拉草根")),
    4: (("webbed", "蛛网受困"), ("spider_eggs", "蜘蛛卵")),
    5: (("silver_bullets", "银弹"),),
    7: (("creeper_tip", "被藤梢抓住"), ("plant_spray", "除草喷剂")),
    14: (("corpse", "携带尸体"), ("paint", "颜料")),
    15: (("antique_armor", "古董盔甲"), ("shield", "盾牌")),
    17: (("candle", "蜡烛"),),
    19: (("paint", "颜料"),),
    20: (("groom_corpse", "新郎尸体"),),
    23: (("sucker", "被吸盘抓住"),),
    24: (("bat", "附着蝙蝠"),),
    27: (("ingredient", "原料"),),
    29: (("torch", "火把"),),
    31: (("parachute", "降落伞"),),
    34: (("key", "钥匙"), ("collar", "项圈")),
    35: (("aboard_plane", "已登机"), ("cat_captured", "被猫抓住")),
    36: (("rowboat", "划艇"),),
    37: (("holy_seal", "圣印"),),
    42: (("corpse", "携带尸体"),),
    43: (("herbs", "草药"), ("serum", "血清")),
    44: (("aging", "衰老标记"),),
    45: (("time_bomb", "定时炸弹"),),
    46: (("victim", "同行受害者"),),
}
MAX_ATTACHMENTS_PER_ENTITY = 64
MAX_ATTACHMENTS_TOTAL = 512


def _active_haunt(state):
    haunt = state.get("haunt", {})
    return (state.get("phase") == "haunt"
            and haunt.get("subphase") in ("haunt_setup", "active"))


def _seated(state, actor):
    if not isinstance(actor, str):
        return False
    player = state.get("players", {}).get(actor)
    return (actor in state.get("seat_order", []) and isinstance(player, dict)
            and not player.get("spectator", False))


def _can_see(entity, viewer):
    return (entity.get("visibility") == "public"
            or viewer is not None and viewer in entity.get("controller_player_ids", []))


def _operation(p, allowed_keys):
    require(isinstance(p, dict) and set(p) <= set(allowed_keys) | {"operation", "op"},
            "标记操作参数无效")
    operation = p.get("operation", p.get("op"))
    require("operation" not in p or "op" not in p or p["operation"] == p["op"],
            "标记操作参数无效")
    return operation


def attachment_options(state):
    """Return only the current chapter's menu; never expose an all-haunt menu."""
    if state.get("phase") not in ("haunt", "finished"):
        return []
    return [dict(id=kind, label=label)
            for kind, label in _ATTACHMENTS.get(state["haunt"].get("number"), ())]


def attachments_view(state, viewer):
    """Public badges on public entities, plus badges on the viewer's hidden pieces."""
    labels = {row["id"]: row["label"] for row in attachment_options(state)}
    result = {}
    attachments = state.get("haunt", {}).get("attachments", {})
    if not isinstance(attachments, dict):
        return result
    for eid, records in attachments.items():
        entity = state.get("entities", {}).get(eid)
        if not entity or not _can_see(entity, viewer) or not isinstance(records, list):
            continue
        visible = [dict(id=row["id"], kind=row["kind"], label=labels[row["kind"]])
                   for row in records if isinstance(row, dict)
                   and isinstance(row.get("id"), str) and isinstance(row.get("kind"), str)
                   and row["kind"] in labels]
        if visible:
            result[eid] = visible
    return result


def _attachment_records(state):
    records = deepcopy(state.get("haunt", {}).get("attachments", {}))
    require(isinstance(records, dict), "附着标记记录无效")
    ids = []
    for eid, entries in records.items():
        require(isinstance(eid, str) and isinstance(entries, list)
                and len(entries) <= MAX_ATTACHMENTS_PER_ENTITY, "附着标记记录无效")
        for row in entries:
            require(isinstance(row, dict) and set(row) == {"id", "kind", "label"}
                    and isinstance(row["id"], str) and 0 < len(row["id"]) <= 100
                    and isinstance(row["kind"], str) and isinstance(row["label"], str),
                    "附着标记记录无效")
            ids.append(row["id"])
    require(len(ids) <= MAX_ATTACHMENTS_TOTAL and len(ids) == len(set(ids)),
            "附着标记数量或编号无效")
    return records


def apply_attachment(state, actor, p, catalog, rng):
    """Add/remove a badge on a visible entity; no turn, role, or stat side effects."""
    require(_active_haunt(state) and _seated(state, actor), "当前不能调整附着标记", 403)
    operation = _operation(p, {"entity_id", "kind", "attachment_id"})
    require(operation in ("add", "remove"), "未知附着标记操作")
    entity_id = p.get("entity_id")
    require(isinstance(entity_id, str), "棋子不可操作", 403)
    entity = state.get("entities", {}).get(entity_id)
    require(entity is not None and _can_see(entity, actor), "棋子不可操作", 403)
    labels = {row["id"]: row["label"] for row in attachment_options(state)}
    records = _attachment_records(state)
    entries = records.get(entity_id, [])
    if operation == "add":
        kind = p.get("kind")
        require(isinstance(kind, str) and kind in labels, "本章没有这种附着标记")
        require("attachment_id" not in p, "新增标记不能指定编号")
        require(len(entries) < MAX_ATTACHMENTS_PER_ENTITY
                and sum(map(len, records.values())) < MAX_ATTACHMENTS_TOTAL, "附着标记数量过多")
        records[entity_id] = entries + [dict(id=uid("attachment"), kind=kind, label=labels[kind])]
    else:
        require("kind" not in p, "移除标记请只指定标记编号")
        attachment_id = p.get("attachment_id")
        require(isinstance(attachment_id, str), "请选择附着标记")
        row = next((row for row in entries if row["id"] == attachment_id), None)
        require(row is not None and row["kind"] in labels, "附着标记不存在")
        remaining = [row for row in entries if row["id"] != attachment_id]
        if remaining:
            records[entity_id] = remaining
        else:
            records.pop(entity_id, None)
    state["haunt"]["attachments"] = records
    return dict(message="已调整角色附着标记")


def _readonly_34_hand(state, viewer):
    """Old saves stored only the immutable identity; derive a stable read-only ID."""
    haunt = state["haunt"]
    hands = haunt.get("secret_tokens", {})
    if (isinstance(hands, dict) and isinstance(hands.get(viewer), list)
            and len(hands[viewer]) == 1 and type(hands[viewer][0]) is int
            and 1 <= hands[viewer][0] <= len(state["seat_order"])):
        return list(hands[viewer])
    identities = haunt.get("identities", {})
    if identities.get(viewer) == "traitor":
        return [1]
    heroes = [pid for pid in state["seat_order"] if identities.get(pid) != "traitor"]
    return [heroes.index(viewer) + 2] if viewer in heroes else []


def private_markers_view(state, viewer):
    """Only the viewer's hand. No other hand sizes, recipients, or identity hints."""
    empty = dict(hand=[], can_trade=False)
    if state.get("phase") not in ("haunt", "finished") or not _seated(state, viewer):
        return empty
    number = state["haunt"].get("number")
    if number == 34:
        hand = _readonly_34_hand(state, viewer)
    elif number == 43:
        hands = state["haunt"].get("secret_tokens", {})
        hand = hands.get(viewer, []) if isinstance(hands, dict) else []
    else:
        return empty
    limit = len(state["seat_order"]) * (2 if number == 43 else 1)
    if not isinstance(hand, list):
        hand = []
    own = [dict(id=n, label=f"暗标记 {n}") for n in hand
           if type(n) is int and 1 <= n <= limit]
    return dict(hand=own, can_trade=number == 43 and _active_haunt(state) and bool(own))


def _private_hands(state):
    seats = state["seat_order"]
    hands = deepcopy(state["haunt"].get("secret_tokens", {}))
    require(isinstance(hands, dict) and set(hands) == set(seats), "暗标记记录无效")
    numbers = []
    limit = len(seats) * 2
    for hand in hands.values():
        require(isinstance(hand, list) and len(hand) <= limit
                and all(type(n) is int and 1 <= n <= limit for n in hand), "暗标记记录无效")
        numbers.extend(hand)
    require(len(numbers) == limit and set(numbers) == set(range(1, limit + 1)), "暗标记记录无效")
    return hands


def apply_private_marker(state, actor, p, catalog, rng):
    """Exchange/give owned numbered markers without changing any identities.

    ``token_id`` is an integer from the actor's own hand. Omit it only for a
    fully random exchange; the other party's contribution is always random.
    Giving all markers away is permitted. Result messages contain no numbers.
    """
    require(_active_haunt(state) and _seated(state, actor)
            and state["haunt"].get("number") == 43, "当前不能交易暗标记", 403)
    operation = _operation(p, {"token_id", "other_player_id"})
    require(operation in ("exchange", "give", "transfer"), "未知暗标记操作")
    other = p.get("other_player_id")
    require(other != actor and _seated(state, other), "请选择另一位入座玩家", 403)
    hands = _private_hands(state)
    own, theirs = hands[actor], hands[other]
    require(bool(own) and (operation != "exchange" or bool(theirs)), "无法完成此次暗标记操作")
    selected = p.get("token_id")
    if "token_id" in p:
        integer(selected, 1, len(state["seat_order"]) * 2, "自己的标记编号")
        require(selected in own, "只能选择自己持有的暗标记", 403)
    else:
        require(operation == "exchange", "转交时请选择自己的暗标记")
    # Every rejection above is state- and RNG-neutral.
    own_index = own.index(selected) if "token_id" in p else rng.randrange(len(own))
    if operation == "exchange":
        other_index = rng.randrange(len(theirs))
        own[own_index], theirs[other_index] = theirs[other_index], own[own_index]
    else:
        theirs.append(own.pop(own_index))
    state["haunt"]["secret_tokens"] = hands
    return dict(message="已完成私密暗标记交易")
