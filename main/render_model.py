from copy import deepcopy
from .geometry import world_rooms
from .actions import LABELS
from .permissions import can_perform, can_take_turn, can_control_entity, can_move_entity
from .seats import neighbors
from .haunt import public_announcement, CONVERSIONS, can_create_alien
from .haunt_tools import random_pool_view
from .scenario_actors import shared_monsters_view, is_shared_monster
from .scenario_markers import attachment_options, attachments_view, private_markers_view


def floor_tile_counts(state, catalog):
    remaining = state["tile_deck"]
    result = {}
    for floor in ("upper", "ground", "basement"):
        result[floor] = dict(
            exclusive=sum(1 for tid in remaining if catalog.tiles[tid]["allowed_floors"] == [floor]),
            total=sum(1 for tid in remaining if floor in catalog.tiles[tid]["allowed_floors"]))
    return result


def build_view(state, viewer_player_id, catalog):
    """Whitelist the response, including nested fields. Never serialize the save."""
    haunt = state["haunt"]
    viewer_role = haunt["identities"].get(viewer_player_id)
    players = {}
    for pid, player in state["players"].items():
        players[pid] = {k: deepcopy(player[k]) for k in
                        ("id", "nickname", "character_id", "entity_id", "seat_no", "spectator")}
        players[pid].update(neighbors(state, pid))
        entity = state["entities"].get(player["entity_id"])
        if entity:
            players[pid]["status"] = entity["status"]
        if pid == viewer_player_id or pid in haunt["revealed"]:
            players[pid]["faction"] = haunt["identities"].get(pid)
    entities = {}
    for eid, entity in state["entities"].items():
        controlled = viewer_player_id in entity["controller_player_ids"]
        if entity["visibility"] != "public" and not controlled:
            continue
        visible = {k: deepcopy(entity[k]) for k in ("instance_id", "kind", "name", "color", "traits",
                                                    "position", "status", "visibility")}
        if entity["kind"] == "explorer":
            visible["character_id"] = entity["character_id"]
            pid = next((p for p in state["seat_order"] if state["players"][p]["entity_id"] == eid), None)
            if pid == viewer_player_id or pid in haunt["revealed"]:
                visible["faction"] = haunt["identities"].get(pid)
        visible["is_controller"] = controlled
        visible["can_control"] = can_control_entity(state, viewer_player_id, entity)
        visible["can_move"] = can_move_entity(state, viewer_player_id, entity)
        visible["shared_monster"] = is_shared_monster(state, entity)
        if controlled:
            visible["source"] = entity.get("source")
        entities[eid] = visible
    own_pending = "pending:" + str(viewer_player_id)
    zones = {zone: deepcopy(ids) for zone, ids in state["card_zones"].items()
             if not zone.startswith("deck:")
             and (not zone.startswith("pending:") or zone == own_pending)}
    visible_cards = {c for ids in zones.values() for c in ids}
    pending = deepcopy(state["pending"])
    # Omen checks retain their public trigger, never a live explorer coordinate.
    if pending["tile"]:
        owner = pending["tile"]["player_id"]
        eid = pending["tile"].get("entity_id") or state["players"][owner]["entity_id"]
        if eid not in entities:
            pending["tile"] = None
    number = haunt.get("number")
    h_view = {k: deepcopy(haunt.get(k)) for k in ("number", "omen_count", "subphase", "ready", "last_check", "turn_note")}
    if number:
        definition = catalog.haunts[number]
        h_view.update(title=definition["title_en"], notes=definition.get("notes_zh", ""),
                      revealer_player_id=haunt.get("revealer_player_id"),
                      announcement=public_announcement(state, catalog),
                      window_notes=definition.get("window_policy_overrides", []),
                      my_identity=viewer_role, my_tokens=deepcopy(haunt["secret_tokens"].get(viewer_player_id, [])) if number == 43 else [],
                      chapter_available=viewer_player_id in haunt["identities"],
                      conversion=deepcopy(CONVERSIONS.get(number)),
                      can_add_monster=viewer_role == "traitor" or number == 42 and viewer_role == "survivor"
                      or number == 12 and viewer_player_id == haunt["revealer_player_id"])
        h_view["shared_monsters"] = shared_monsters_view(state)
        if h_view["shared_monsters"]:
            h_view["can_add_monster"] = viewer_player_id in state["seat_order"]
        h_view["attachment_options"] = attachment_options(state)
        if number in (34, 43):
            h_view["private_markers"] = private_markers_view(state, viewer_player_id)
        if number == 50:
            h_view["random_pool"] = random_pool_view(state, catalog, viewer_player_id)
        if number == 43 and viewer_player_id in haunt.get("alien_transitions", {}):
            h_view["alien_transition"] = deepcopy(haunt["alien_transitions"][viewer_player_id])
            h_view["alien_transition"]["can_create"] = can_create_alien(state, viewer_player_id)
    h_view["counters"] = [deepcopy(c) for c in haunt["counters"].values()
                          if c["visibility"] == "public" or c["owner"] == viewer_player_id]
    if "confirmed_save" in state:
        h_view["confirmed_save"] = deepcopy(state["confirmed_save"])
    rooms = world_rooms(state, catalog)
    for room in rooms.values():
        room["used_by"] = [eid for eid in room["used_by"] if eid in entities]
    return dict(game_id=state["game_id"], version=state["version"], phase=state["phase"],
                viewer_player_id=viewer_player_id, host_player_id=state["host_player_id"],
                settings=deepcopy(state.get("settings", {})), players=players,
                permissions={"can_act": can_take_turn(state, viewer_player_id),
                             "allowed_actions": [kind for kind in LABELS
                                                 if can_perform(state, viewer_player_id, kind)]},
                seat_order=deepcopy(state["seat_order"]),
                board={"tiles": deepcopy(state["board"]["tiles"]), "rooms": rooms},
                entities=entities, card_zones=zones, attachments=attachments_view(state, viewer_player_id),
                card_states={cid: deepcopy(state["card_states"][cid]) for cid in visible_cards},
                deck_counts={kind: len(state["card_zones"]["deck:" + kind]) for kind in ("item", "omen", "event")},
                floor_counts=floor_tile_counts(state, catalog),
                pending_count=len(zones.get(own_pending, [])),
                settled_card_ids=sorted((cid for zone, ids in zones.items() if not zone.startswith(("pending:", "pending_monster:"))
                                         for cid in ids), key=lambda cid: state.get("card_settlements", {}).get(cid, 0), reverse=True),
                tile_count=len(state["tile_deck"]), tokens=deepcopy(state["tokens"]),
                deck_inspection=deepcopy(state["deck_inspections"].get(viewer_player_id)),
                connections=deepcopy(state["connections"]), pending=pending, turn=deepcopy(state["turn"]),
                haunt=h_view,
                dice_history=[{k: deepcopy(v) for k, v in d.items() if k != "viewer_ids"}
                              for d in state["dice_history"] if not d.get("viewer_ids") or viewer_player_id in d["viewer_ids"]],
                log=[{**{k: deepcopy(v) for k, v in entry.items() if k not in ("viewer_ids", "card_draws")},
                      "card_draws": [deepcopy(d) for d in entry.get("card_draws", []) if d["player_id"] == viewer_player_id]}
                     for entry in state["log"] if not entry.get("viewer_ids") or viewer_player_id in entry["viewer_ids"]],
                can_undo=can_perform(state, viewer_player_id, "undo"),
                winners=deepcopy(state["winners"]), winner_note=state.get("winner_note", ""))
