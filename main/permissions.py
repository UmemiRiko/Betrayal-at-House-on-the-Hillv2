"""Turn/ownership policy only; action budgets and rule exceptions are not enforced yet.

Dice rolls, trait changes and damage allocation deliberately work outside the turn
owner's action window: most checks and damage are triggered by another player's
card or haunt effect. Moving, drawing, exploring and ending the turn still belong
to the current actor.
"""
from .errors import require
from .haunt import can_confirm_conversion, can_reveal_identity
from .scenario_actors import is_shared_monster, shared_monster_stage

HOST_ACTIONS = frozenset({"new_game", "force_haunt", "set_turn", "set_phase", "finish_game",
                          "set_settings", "close_room", "confirm_save"})
LOBBY_ACTIONS = frozenset({"join", "choose_character", "start_game"})
OFF_TURN_ACTIONS = frozenset({"roll_dice", "adjust_trait", "damage", "edit_entity", "card_effect",
                              "resolve_event", "move_entity", "draw_card", "transfer_card", "return_card"})
SETUP_ACTIONS = frozenset({"add_monster", "add_token", "edit_token", "remove_token",
                          "add_connection", "edit_connection", "remove_connection", "edit_room",
                          "edit_tile", "manual_place_tile", "remove_tile", "deck_tool", "set_counter",
                          "set_card_state", "permanently_remove_room"})


def can_take_turn(state, actor):
    return (actor in state["seat_order"] and state["turn"]["player_id"] == actor
            and (state["phase"] == "exploration"
                 or state["phase"] == "haunt" and state["haunt"]["subphase"] == "active"))


def can_perform(state, actor, kind):
    if kind == "join":
        return actor not in state["players"]
    if kind in HOST_ACTIONS:
        return actor is not None and actor == state["host_player_id"]
    if kind in LOBBY_ACTIONS:
        return state["phase"] == "lobby" and actor in state["players"]
    if actor not in state["seat_order"]:
        return False
    if kind in ("attachment", "private_marker"):
        return (state["phase"] == "haunt" and state["haunt"]["subphase"] in ("haunt_setup", "active")
                and (kind != "private_marker" or state["haunt"].get("number") == 43))
    if kind == "next_turn" and shared_monster_stage(state):
        return True
    if kind in ("add_monster", "set_card_state", "deck_tool") and state["phase"] == "haunt" and state["haunt"].get("shared_monsters"):
        return True  # Payload checks distinguish shared-monster work from other tools.
    if kind == "convert_identity":
        return can_confirm_conversion(state, actor)
    if kind == "reveal_identity":
        return can_reveal_identity(state, actor)
    setup = state["phase"] == "haunt" and state["haunt"]["subphase"] == "haunt_setup"
    if kind == "ready":
        return setup and actor not in state["haunt"]["ready"]
    if kind in SETUP_ACTIONS and setup:
        return True  # The existing chapter/controller checks still apply.
    if kind == "haunt_random":
        return (state["phase"] == "haunt" and state["haunt"].get("number") == 50
                and (setup or state["haunt"]["subphase"] == "active"))
    if kind == "haunt_special" and state["phase"] == "haunt" and state["haunt"].get("number") in (12, 43):
        return True  # Each operation validates its own identity and timing.
    if kind == "set_counter" and state["phase"] == "haunt":
        return True  # Off-turn edits are restricted to the actor's private notes.
    if (kind == "add_monster" and state["phase"] == "haunt" and state["haunt"].get("number") in (16, 39)
            and state["haunt"]["identities"].get(actor) == "traitor"):
        return True  # The Phantom/Assassin can react during a hero's turn.
    if state["phase"] not in ("exploration", "haunt"):
        return False
    if kind in OFF_TURN_ACTIONS:
        return True
    if not can_take_turn(state, actor):
        return False
    if kind == "undo":
        return bool(state.get("undo_state") and state["log"] and state["log"][-1]["actor"] == actor)
    if state["turn"]["stage"] == "monster" and kind in {
            "draw_tile", "place_tile", "return_tile", "claim_discovery", "open_vault", "room_benefit", "haunt_check"}:
        if kind in ("draw_tile", "place_tile", "return_tile") and state["haunt"].get("number") in (11, 47):
            return True
        return False
    return True


def require_perform(state, actor, kind):
    if kind in HOST_ACTIONS:
        message = "此操作仅限建局者管理"
    elif kind in ("move_entity", "draw_card", "transfer_card"):
        message = "当前不能执行此操作；请确认对局阶段与目标对象"
    elif kind in OFF_TURN_ACTIONS:
        message = "当前不能执行此操作；请确认你控制该角色或卡牌"
    else:
        message = "当前不能执行此操作；请等待自己的行动回合"
    require(can_perform(state, actor, kind), message, 403)


def can_control_entity(state, actor, entity):
    """Ownership is enough for off-turn checks and trait work; moving still needs the turn."""
    if is_shared_monster(state, entity):
        return actor in state["seat_order"] and state["phase"] == "haunt"
    if actor not in entity["controller_player_ids"]:
        return False
    if state["phase"] not in ("exploration", "haunt"):
        return False
    if entity["kind"] == "monster":
        haunt = state["haunt"]
        if state["phase"] == "haunt" and (haunt["subphase"] == "haunt_setup" or haunt.get("number") in (16, 39)):
            return True
        if (haunt.get("number") == 12 and entity.get("source") == "twin"
                and state["turn"]["player_id"] == haunt.get("revealer_player_id")
                and state["turn"]["stage"] == "monster" and haunt.get("subphase") == "active"):
            return True
        return state["turn"]["stage"] == "monster" and can_take_turn(state, actor)
    return True


def can_move_entity(state, actor, entity):
    """Friends-table rule: any seated player may move any visible, living piece at any time.

    Turn ownership and monster-stage binding are intentionally not enforced for
    movement. The server still checks the board target, the zone and hidden
    entities; stats, damage and card resolution keep their own ownership rules.
    """
    if actor not in state["seat_order"] or state["phase"] not in ("exploration", "haunt"):
        return False
    if entity["visibility"] != "public" and actor not in entity["controller_player_ids"]:
        return False
    return entity["status"] != "dead"
