from .errors import require, integer
from .seats import left_of, clockwise
from .haunt_tools import initialise_haunt_tools

CONVERSIONS = {
    5: dict(label="狼人", condition="已被狼人或狗咬伤，并在本回合开始时理智 4+ 检定失败。", timing="own_turn"),
    9: dict(label="奸徒", condition="已按本章检定或理智条件转变。", timing="immediate"),
    21: dict(label="僵尸", condition="探索者已死亡，且已到死亡后的下一个本人回合。转变后按本章使用僵尸数值和控制规则。", timing="own_turn_after_death"),
    27: dict(label="黏液人", condition="本人已与黏液怪标记处于同一房间，立即成为其同类并帮助敌方获胜；按本章弃掉所有物品与预兆。", timing="immediate"),
    30: dict(label="吸血鬼", condition="本人的速度因支配攻击降到骷髅。被普通攻击杀死不满足条件；恢复速度及属性加成需按章节处理。", timing="immediate"),
}


def can_confirm_conversion(state, actor):
    haunt = state["haunt"]
    spec = CONVERSIONS.get(haunt.get("number"))
    if not spec or state["phase"] != "haunt" or haunt["subphase"] != "active" or haunt["identities"].get(actor) != "survivor":
        return False
    entity = state["entities"][state["players"][actor]["entity_id"]]
    if spec["timing"] == "own_turn_after_death":
        death_turn = haunt.get("death_turns", {}).get(actor, -1)
        return (entity["status"] == "dead" and state["turn"]["player_id"] == actor
                and state["turn"]["stage"] == "explorer" and state["turn"]["number"] > death_turn)
    if entity["status"] == "dead":
        return False
    return spec["timing"] == "immediate" or state["turn"]["player_id"] == actor and state["turn"]["stage"] == "explorer"


def confirm_conversion(state, actor):
    require(can_confirm_conversion(state, actor), "当前不能确认转变；请核对本章时机、存活状态和本人身份", 403)
    convert(state, actor)
    state["haunt"].setdefault("conversions", {})[actor] = CONVERSIONS[state["haunt"]["number"]]["label"]
    state["haunt"]["revealed"].append(actor)


def can_reveal_identity(state, actor):
    haunt = state["haunt"]
    if state["phase"] != "haunt" or haunt.get("number") not in (34, 43) or actor not in haunt["identities"] or actor in haunt["revealed"]:
        return False
    entity = state["entities"][state["players"][actor]["entity_id"]]
    if haunt["number"] == 43:
        return haunt["identities"][actor] == "traitor" and entity["status"] == "dead"
    return haunt["identities"][actor] == "traitor" or entity["status"] == "dead"


def reveal_identity(state, actor, reason=None):
    require(can_reveal_identity(state, actor), "本章不允许此时公开身份；好人生前不能主动公开，第 43 号不可任意翻开暗标记", 403)
    if state["haunt"]["number"] == 43:
        require(reason == "non_serum_death", "第 43 号仅在本人确认非血清致死、须宣告第三阶段转化时公开", 403)
        start_alien_transition(state, actor)
    state["haunt"]["revealed"].append(actor)


def reveal_dead_identities(state):
    # No blanket rule for 43: serum and third-stage transformation have exceptions.
    if state["phase"] == "haunt" and state["haunt"]["number"] == 34:
        for pid in state["seat_order"]:
            if state["entities"][state["players"][pid]["entity_id"]]["status"] == "dead" and pid not in state["haunt"]["revealed"]:
                state["haunt"]["revealed"].append(pid)


def record_death_turns(previous, state):
    if state["phase"] == "haunt":
        turns = state["haunt"].setdefault("death_turns", {})
        for pid in state["seat_order"]:
            eid = state["players"][pid]["entity_id"]
            if state["entities"][eid]["status"] == "dead" and previous["entities"][eid]["status"] != "dead":
                turns[pid] = previous["turn"]["number"]


def start_alien_transition(state, actor):
    haunt = state["haunt"]
    require(state["phase"] == "haunt" and haunt.get("number") == 43
            and haunt["identities"].get(actor) == "traitor", "仅第43号已感染者可以宣告转化", 403)
    explorer = state["entities"][state["players"][actor]["entity_id"]]
    require(explorer["status"] == "dead", "仅非血清致死后开始第三阶段转化", 403)
    require(actor not in haunt.get("alien_transitions", {})
            and not any(e.get("source") == "alien" and actor in e["controller_player_ids"]
                        for e in state["entities"].values()), "已经处理过外星人转化，不能重新开始", 409)
    haunt.setdefault("alien_transitions", {})[actor] = dict(skipped_turn=None, completed=False, cancelled=False)


def can_create_alien(state, actor):
    haunt = state["haunt"]
    transition = haunt.get("alien_transitions", {}).get(actor)
    explorer = state["entities"].get(state["players"].get(actor, {}).get("entity_id"), {})
    return bool(state["phase"] == "haunt" and haunt.get("number") == 43
                and haunt.get("subphase") == "active" and haunt["identities"].get(actor) == "traitor"
                and explorer.get("status") == "dead" and transition
                and not transition.get("completed") and not transition.get("cancelled")
                and transition.get("skipped_turn") is not None
                and state["turn"]["player_id"] == actor and state["turn"]["stage"] == "explorer"
                and state["turn"]["number"] > transition["skipped_turn"])


def lookup_haunt(catalog, room_definition_id, omen_card_id):
    number = catalog.chart.get(room_definition_id, {}).get(omen_card_id)
    require(number in catalog.haunts, "该预兆来源不在查询表中，请确认来源或由建局者指定剧本")
    return number


def public_announcement(state, catalog):
    """Only public trigger facts and explicitly revealed identities belong here."""
    haunt = state["haunt"]
    number = haunt.get("number")
    if not number:
        return None
    trigger = haunt.get("trigger") or {}
    room = catalog.rooms.get(trigger.get("room_definition_id"), {})
    omen = catalog.cards.get(trigger.get("omen_card_id"), {})
    revealer = haunt.get("revealer_player_id")
    known_traitors = [pid for pid in state["seat_order"] if pid in haunt["revealed"]
                     and haunt["identities"].get(pid) == "traitor"]
    names = [state["players"][pid]["nickname"] for pid in known_traitors]
    if number in (34, 43):
        label = "已公开：" + "、".join(names) + "（仍保留隐藏身份）" if names else "身份隐藏，按本章条件公开"
    elif names:
        label = "、".join(names)
    elif number == 9:
        label = "暂未出现奸徒，后续按本章转变"
    else:
        label = "本剧本无奸徒"
    return dict(number=number, triggered=bool(trigger), room_name=room.get("name_zh", "人工指定，未记录房间"),
                omen_name=omen.get("name_zh", "人工指定，未记录预兆"),
                revealer_name=state["players"].get(revealer, {}).get("nickname", "未指定"),
                traitor_names=names, traitor_label=label)


def select_traitor(state, catalog, selector, revealer):
    kind = selector["kind"]
    if kind in ("none", "none_initially", "hidden_token_deal"):
        return None
    if kind == "revealer":
        return revealer
    if kind == "left_of_revealer":
        return left_of(state, revealer)
    if kind == "character_or_fallback":
        for pid in state["seat_order"]:
            if state["players"][pid]["character_id"] == selector["character_id"]:
                return pid
        return select_traitor(state, catalog, selector["fallback"], revealer)
    candidates = [p for p in state["seat_order"]
                  if not (selector.get("exclude_revealer") and p == revealer)]
    def score(pid):
        player = state["players"][pid]
        char = catalog.characters[player["character_id"]]
        if kind == "age_extreme":
            return char["age"]
        trait = selector["trait"]
        entity = state["entities"][player["entity_id"]]
        return char["traits"][trait]["track"][entity["traits"][trait]]
    best = (min if selector["direction"] == "min" else max)(map(score, candidates))
    tied = [p for p in candidates if score(p) == best]
    return next(p for p in clockwise(state, revealer, include_self=True) if p in tied)


def enter_haunt(state, catalog, number, revealer, rng):
    integer(number, 1, 50, "剧本编号")
    require(revealer in state["seat_order"], "揭示者必须是在座玩家")
    definition = catalog.haunts[number]
    traitor = select_traitor(state, catalog, definition["traitor_selector"], revealer)
    haunt = state["haunt"]
    haunt.update(number=number, revealer_player_id=revealer, subphase="haunt_setup",
                 identities={}, secret_tokens={}, ready=[], counters={}, goals={}, revealed=[], conversions={}, death_turns={},
                 initial_traitor_player_id=traitor, alien_transitions={})
    for pid in state["seat_order"]:
        haunt["identities"][pid] = "traitor" if pid == traitor else "survivor"
    if number == 34:
        # The red token only deals an immutable identity; no token is needed online.
        traitor = rng.choice(state["seat_order"])
        haunt["identities"][traitor] = "traitor"
        tokens = list(range(2, len(state["seat_order"]) + 1))
        rng.shuffle(tokens)
        haunt["secret_tokens"] = {pid: [1] if pid == traitor else [tokens.pop()]
                                  for pid in state["seat_order"]}
    elif number == 43:
        count = 2
        tokens = list(range(1, len(state["seat_order"]) * count + 1))
        rng.shuffle(tokens)
        for pid in state["seat_order"]:
            hand = [tokens.pop() for _ in range(count)]
            haunt["secret_tokens"][pid] = hand
            if 1 in hand:
                haunt["identities"][pid] = "traitor"
    elif traitor:
        haunt["revealed"].append(traitor)
    state["phase"] = "haunt"
    initialise_haunt_tools(state, catalog)
    from .scenario_actors import initialise_shared_monsters
    from .scenario_board import initialise_scenario_board
    initialise_shared_monsters(state, catalog)
    initialise_scenario_board(state, catalog)
    state["pending"]["omen_check"] = None
    for pid in state["seat_order"]:
        entity = state["entities"][state["players"][pid]["entity_id"]]
        entity["faction"] = haunt["identities"][pid]
        if number == 41 and pid == traitor:
            entity["visibility"] = "controller"
    anchor = traitor if definition["initial_turn_anchor"] == "left_of_traitor" and traitor else revealer
    state["turn"].update(player_id=left_of(state, anchor), stage="explorer",
                         monster_anchor_player_id=None, number=1, round_number=1, round_completed=[])
    haunt["turn_note"] = ("本剧本无公开奸徒锚点，默认从揭示者左侧开始，请按章节确认。"
                          if number in (9, 31, 50) else "请按当前章节完成设置后准备。")


def document_side(state, player_id):
    haunt = state["haunt"]
    require(state["phase"] in ("haunt", "finished") and haunt.get("number"), "当前没有作祟章节", 403)
    require(player_id in haunt["identities"], "旁观者不能阅读秘密章节", 403)
    if haunt["number"] in (12, 31, 34, 43, 50):
        return "survivor"
    return haunt["identities"][player_id]


def convert(state, player_id):
    state["haunt"]["identities"][player_id] = "traitor"
    entity = state["entities"][state["players"][player_id]["entity_id"]]
    entity["faction"] = "traitor"
