import hashlib
import json
import os
from pathlib import Path
import random
import secrets
from copy import deepcopy
from datetime import datetime, timezone
from threading import RLock

from .actions import apply, LABELS
from .errors import GameError, require, text, integer
from .render_model import build_view
from .state import new_state, validate_state, uid, migrate_state
from .updates import Updates
from .permissions import require_perform, HOST_ACTIONS
from .haunt import public_announcement, reveal_dead_identities, record_death_turns, CONVERSIONS


class GameStore:
    def __init__(self, catalog, directory, rng=None):
        self.catalog = catalog
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / "game_state.json"
        self.backup = self.directory / "game_state.bak"
        self.lock = RLock()
        self.rng = rng or random.SystemRandom()
        self.updates = Updates()
        self.server_run_id = uid("boot")
        self.recovery_notice = ""
        self._valid_disk = None
        self.state = self._load()

    def _decode(self, data):
        state = json.loads(data.decode("utf-8"))
        state = migrate_state(state, self.catalog)
        if state["phase"] == "haunt":
            from .scenario_actors import initialise_shared_monsters
            from .scenario_board import initialise_scenario_board
            initialise_shared_monsters(state, self.catalog)
            initialise_scenario_board(state, self.catalog)
        validate_state(state, self.catalog)
        if state.get("undo_state"):
            prior = deepcopy(state["undo_state"])
            prior.update(recent_actions=[], log=[], undo_state=None)
            validate_state(prior, self.catalog)
        return state

    def _load(self):
        if not self.path.exists() and not self.backup.exists():
            state = new_state(self.catalog, self.rng)
            validate_state(state, self.catalog)
            self._save(state)
            self.recovery_notice = "首次启动，已创建新大厅。"
            return state
        failures = []
        for path in (self.path, self.backup):
            try:
                data = path.read_bytes()
                state = self._decode(data)
                self._valid_disk = data
                if path == self.backup:
                    self.recovery_notice = "警告：正式存档缺失或损坏，已从有效备份恢复。损坏文件已保留。"
                    if self.path.exists():
                        self._atomic(self.directory / ("game_state.corrupt-" + uid("copy") + ".json"), self.path.read_bytes())
                    self._atomic(self.path, data)
                else:
                    self.recovery_notice = "已恢复上次对局。"
                return state
            except (OSError, ValueError, KeyError, TypeError, GameError) as error:
                failures.append(f"{path.name}: {error}")
        raise RuntimeError("存档与备份均无法加载，已保留文件，停止启动：" + "; ".join(failures))

    def _atomic(self, target, data):
        temp = target.with_name(target.name + "." + secrets.token_hex(6) + ".tmp")
        try:
            with temp.open("xb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, target)
        finally:
            temp.unlink(missing_ok=True)

    def _save(self, state):
        data = json.dumps(state, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        if self._valid_disk is not None:
            self._atomic(self.backup, self._valid_disk)
        self._atomic(self.path, data)
        self._valid_disk = data

    def packet(self, viewer):
        return {"server_run_id": self.server_run_id, "game_id": self.state["game_id"],
                "version": self.state["version"], "view": build_view(self.state, viewer, self.catalog),
                "recovery_notice": self.recovery_notice}

    def snapshot(self, viewer):
        with self.lock:
            return self.packet(viewer)

    def subscribe(self, viewer):
        with self.lock:
            token, queue = self.updates.subscribe(viewer)
            queue.put_nowait(self.packet(viewer))
            return token, queue

    def unsubscribe(self, token):
        with self.lock:
            self.updates.subscribers.pop(token, None)

    def commit(self, actor, request):
        require(isinstance(request, dict), "请求必须是 JSON 对象")
        action_id = text(request.get("action_id"), 100, "请求编号")
        kind = request.get("type")
        require(isinstance(kind, str) and kind in LABELS, "不支持的操作")
        payload = request.get("payload", {})
        require(isinstance(payload, dict), "参数必须是对象")
        expected = integer(request.get("expected_version"), 0, 2**53 - 1, "局面版本")
        digest = hashlib.sha256(json.dumps([kind, payload], sort_keys=True, allow_nan=False, ensure_ascii=False).encode()).hexdigest()
        with self.lock:
            require(request.get("game_id") == self.state["game_id"], "对局已更换，请刷新后重选操作", 409)
            existing = next((r for r in self.state["recent_actions"] if r["action_id"] == action_id), None)
            if existing:
                require(existing["actor"] == actor and existing["digest"] == digest, "请求编号已被其他操作使用", 409)
                return {**self.packet(actor), "result": {"message": "该操作已经保存，未重复执行", "duplicate": True}}
            require(expected == self.state["version"], "局面已更新，请检查新状态后重新选择", 409)
            require_perform(self.state, actor, kind)
            if kind == "close_room":
                require(payload.get("confirm") is True, "关闭房间需要明确确认")
                fresh = new_state(self.catalog, self.rng, self.state["version"] + 1)
                data = json.dumps(fresh, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
                try:
                    self._atomic(self.path, data)
                    self.backup.unlink(missing_ok=True)
                except OSError as error:
                    raise GameError("保存失败，房间没有关闭，请检查磁盘后重试", 500) from error
                self._valid_disk = data
                self.state = fresh
                self.recovery_notice = "房主已关闭房间，原对局与存档已清除。"
                for viewer, queue in self.updates.subscribers.values():
                    self.updates.latest(queue, self.packet(viewer))
                return {**self.packet(actor),
                        "result": {"message": "房间已关闭，原对局与存档已清除", "duplicate": False}}
            candidate = deepcopy(self.state)
            action_result = None
            snapshot = {k: deepcopy(v) for k, v in self.state.items() if k not in ("undo_state", "recent_actions", "log")}
            if kind == "undo":
                require(actor in self.state["seat_order"] and self.state.get("undo_state"), "当前没有可安全撤销的操作", 403)
                candidate = deepcopy(self.state["undo_state"])
                candidate.update(version=self.state["version"], recent_actions=deepcopy(self.state["recent_actions"]),
                                 log=deepcopy(self.state["log"]), undo_state=None)
            else:
                try:
                    action_result = apply(candidate, actor, kind, payload, self.catalog, self.rng)
                    record_death_turns(self.state, candidate)
                    reveal_dead_identities(candidate)
                except (KeyError, TypeError, ValueError, AttributeError) as error:
                    raise GameError("操作参数无效，请检查所选对象和数值") from error
                # Reading secrets is irreversible: never undo across disclosure or within a haunt.
                unsafe = kind in HOST_ACTIONS or kind in ("join", "start_game", "haunt_check") or self.state["phase"] in ("haunt", "finished")
                candidate["undo_state"] = None if unsafe else snapshot
            candidate["version"] = self.state["version"] + 1
            candidate["recent_actions"] = (self.state["recent_actions"] + [dict(action_id=action_id, actor=actor, digest=digest,
                                                                               version=candidate["version"])])[-512:]
            # Logs deliberately contain no coordinates, entity IDs, token numbers or hidden outcomes.
            entity = (candidate["entities"].get(payload["entity_id"]) or self.state["entities"].get(payload["entity_id"])) if isinstance(payload.get("entity_id"), str) else None
            private = (entity is not None and entity["visibility"] != "public"
                       or kind == "private_marker"
                       or kind == "haunt_special" and candidate["haunt"]["number"] == 43
                       and payload.get("operation") == "exchange_tokens"
                       or kind == "add_monster" and payload.get("visibility") == "controller"
                       or kind == "set_counter" and payload.get("visibility") == "private"
                       or kind == "deck_tool" and payload.get("operation") in ("inspect_top", "reorder_top")
                       or kind == "add_monster" and candidate["haunt"]["number"] in (34, 43)
                       and actor not in candidate["haunt"]["revealed"])
            private = private or any(e["kind"] == "explorer" and e["visibility"] != "public"
                                     and actor in e["controller_player_ids"] for e in candidate["entities"].values())
            readers = list(entity["controller_player_ids"]) if entity else [actor]
            if kind == "private_marker" or (kind == "haunt_special" and candidate["haunt"]["number"] == 43
                                             and payload.get("operation") == "exchange_tokens"):
                readers = [actor, payload.get("other_player_id")]
            if private and kind == "roll_dice" and candidate["dice_history"]:
                candidate["dice_history"][-1]["viewer_ids"] = readers
            drawn_card_ids = []
            if kind in ("draw_card", "claim_discovery", "open_vault") or (
                    kind == "deck_tool" and payload.get("operation") == "search_draw"):
                for deck in ("item", "omen", "event"):
                    zone = "deck:" + deck
                    remaining = set(candidate["card_zones"][zone])
                    drawn_card_ids.extend(cid for cid in self.state["card_zones"][zone] if cid not in remaining)
            entry = dict(version=candidate["version"], actor=None if private else actor,
                         message=action_result["message"] if kind == "haunt_random" and action_result else LABELS[kind],
                         time=datetime.now(timezone.utc).isoformat(),
                         viewer_ids=readers if private else None)
            entry["game_id"] = candidate["game_id"]
            if drawn_card_ids:
                # All drawn effects are public. Recipient-only metadata drives popups.
                entry["card_ids"] = drawn_card_ids
                entry["card_draws"] = []
                for cid in drawn_card_ids:
                    zone = next(z for z, ids in candidate["card_zones"].items() if cid in ids)
                    entry["card_draws"].append(dict(card_id=cid, player_id=zone.partition(":")[2]))
                entry["viewer_ids"] = None
            previous_dice = {r["id"] for r in self.state["dice_history"]}
            new_dice = [{k: deepcopy(v) for k, v in r.items() if k != "viewer_ids"}
                        for r in candidate["dice_history"] if r["id"] not in previous_dice]
            if new_dice:
                entry["dice_results"] = new_dice
            if kind == "resolve_event":
                entry["settled_card_id"] = payload["card_id"]
            if candidate["haunt"]["number"] == 34 and self.state["haunt"]["number"] != 34:
                entry["identity_dealt_notice"] = "已发放奸徒身份，请各自确认自己的身份。"
            if candidate["haunt"]["number"] in CONVERSIONS and self.state["haunt"]["identities"].get(actor) == "survivor" and candidate["haunt"]["identities"].get(actor) == "traitor":
                entry["identity_change"] = dict(player_name=candidate["players"][actor]["nickname"],
                                               label=CONVERSIONS[candidate["haunt"]["number"]]["label"])
                entry["viewer_ids"] = None
            if candidate["haunt"]["number"] and (
                    candidate["haunt"]["number"] != self.state["haunt"]["number"]
                    or candidate["haunt"]["revealed"] != self.state["haunt"]["revealed"]):
                entry["haunt_announcement"] = public_announcement(candidate, self.catalog)
                entry["viewer_ids"] = None
            candidate["log"] = (self.state["log"] + [entry])[-150:]
            validate_state(candidate, self.catalog)
            try:
                self._save(candidate)
            except (OSError, ValueError) as error:
                raise GameError("保存失败，操作没有提交，请检查磁盘后重试", 500) from error
            self.state = candidate
            for viewer, queue in self.updates.subscribers.values():
                self.updates.latest(queue, self.packet(viewer))
            return {**self.packet(actor), "result": {
                "message": action_result["message"] if kind == "haunt_random" and action_result else "已保存",
                "duplicate": False}}

    def recovery_player(self, player_id, code):
        require(isinstance(player_id, str) and isinstance(code, str), "恢复信息无效", 403)
        with self.lock:
            player = self.state["players"].get(player_id)
            supplied = hashlib.sha256(code.strip().encode()).hexdigest()
            require(player is not None and secrets.compare_digest(player["recovery_hash"], supplied), "座位或恢复码不正确", 403)
        return player_id
