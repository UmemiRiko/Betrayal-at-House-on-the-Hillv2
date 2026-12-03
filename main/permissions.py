"""Turn/ownership policy only; action budgets and rule exceptions are not enforced yet.

Dice rolls, trait changes and damage allocation deliberately work outside the turn
owner's action window: most checks and damage are triggered by another player's
card or haunt effect. Moving, drawing, exploring and ending the turn still belong
to the current actor.
"""
from .errors import require
from .haunt import can_confirm_conversion, can_reveal_identity

HOST_ACTIONS = frozenset({"new_game", "force_haunt", "set_turn", "set_phase", "finish_game",
                          "set_settings", "close_room", "confirm_save"})
LOBBY_ACTIONS = frozenset({"join", "choose_character", "start_game"})
OFF_TURN_ACTIONS = frozenset({"roll_dice", "adjust_trait", "damage", "edit_entity", "card_effect",
                              "resolve_event", "move_entity", "draw_card", "transfer_card", "return_card"})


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
    if kind == "convert_identity":
        return can_confirm_conversion(state, actor)
    if kind == "reveal_identity":
        return can_reveal_identity(state, actor)
    setup = state["phase"] == "haunt" and state["haunt"]["subphase"] == "haunt_setup"
    if kind == "ready":
        return setup and actor not in state["haunt"]["ready"]
    if kind == "add_monster" and setup:
        return True  # The existing chapter/controller checks still apply.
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
    if actor not in entity["controller_player_ids"]:
        return False
    if state["phase"] not in ("exploration", "haunt"):
        return False
    if entity["kind"] == "monster":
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
