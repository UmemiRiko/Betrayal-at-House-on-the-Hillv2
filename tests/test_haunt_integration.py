"""Integration coverage for chapter tools through commits, views and disk saves."""
from copy import deepcopy
import random
from tempfile import TemporaryDirectory
import unittest

from main.catalog import Catalog
from main.errors import GameError
from main.game_store import GameStore
from main.geometry import world_rooms
from main.seats import turn_participants
from main.state import uid, validate_state
from tests.test_feedback import seed

CATALOG = Catalog()


class HauntIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.reset_table()

    def reset_table(self):
        self.temp = TemporaryDirectory(prefix="haunt-integration-")
        self.addCleanup(self.temp.cleanup)
        self.store = GameStore(CATALOG, self.temp.name, random.Random(55043))
        self.go = seed(self.store)

    @property
    def state(self):
        return self.store.state

    def view(self, actor):
        return self.store.snapshot(actor)["view"]

    def explorer(self, actor):
        return self.state["entities"][self.state["players"][actor]["entity_id"]]

    def room(self, definition="entrance_hall"):
        return next(rid for rid, r in self.state["board"]["rooms"].items() if r["definition_id"] == definition)

    def haunt(self, number, ready=True):
        self.go("p0", "force_haunt", number=number, revealer_player_id="p0", confirm=True)
        if ready:
            for pid in self.state["seat_order"]:
                self.go(pid, "ready")

    def traitor(self):
        return next(pid for pid, role in self.state["haunt"]["identities"].items() if role == "traitor")

    def turn(self, actor, stage="explorer"):
        self.go("p0", "set_turn", player_id=actor, stage=stage)

    def denied(self, actor, kind, **payload):
        before, disk, rng = deepcopy(self.state), self.store.path.read_bytes(), self.store.rng.getstate()
        with self.assertRaises(GameError):
            self.go(actor, kind, **payload)
        self.assertEqual(self.state, before)
        self.assertEqual(self.store.path.read_bytes(), disk)
        self.assertEqual(self.store.rng.getstate(), rng)

    def add_monster(self, actor, **payload):
        before = set(self.state["entities"])
        self.go(actor, "add_monster", **dict(dict(name="Test monster", count=1,
                room_instance_id=self.room(), traits={"might": 4, "speed": 3}), **payload))
        return (set(self.state["entities"]) - before).pop()

    def until_turn(self, actor):
        for _ in range(12):
            if self.state["turn"]["player_id"] == actor and self.state["turn"]["stage"] == "explorer":
                return
            self.go(self.state["turn"]["player_id"], "next_turn")
        self.fail("Expected retained explorer turn was not reached")

    def alien_transition(self):
        self.haunt(43)
        infected = self.traitor()
        other = next(pid for pid in self.state["seat_order"] if pid != infected)
        self.turn(other)
        self.go(infected, "edit_entity", entity_id=self.explorer(infected)["instance_id"], status="dead")
        self.go(infected, "reveal_identity", reason="non_serum_death", confirm=True)
        return infected, other

    def alien_creation_turn(self, infected):
        self.turn(infected)
        skipped = self.state["turn"]["number"]
        self.go(infected, "next_turn")
        self.assertEqual(self.state["haunt"]["alien_transitions"][infected]["skipped_turn"], skipped)
        self.until_turn(infected)
        self.assertGreater(self.state["turn"]["number"], skipped)

    def test_50_public_draw_idempotency_and_atomic_wrong_turn(self):
        self.haunt(50)
        self.turn("p1")
        request = dict(action_id=uid("a"), game_id=self.state["game_id"],
                       expected_version=self.state["version"], type="haunt_random",
                       payload=dict(operation="draw", count=2))
        self.store.commit("p1", request)
        numbers = [entry["number"] for entry in self.state["haunt"]["random_pool"]["drawn"]]
        self.assertEqual(len(numbers), 2)
        for viewer in (None, "p0", "p1", "p2"):
            entry = self.view(viewer)["log"][-1]
            self.assertEqual(entry["actor"], "p1")
            self.assertIn("抽取线索编号", entry["message"])
            for number in numbers:
                self.assertIn(str(number), entry["message"])
        before, rng = deepcopy(self.state), self.store.rng.getstate()
        retry = self.store.commit("p1", request)
        self.assertTrue(retry["result"]["duplicate"])
        self.assertEqual(self.state, before)
        self.assertEqual(self.store.rng.getstate(), rng)
        self.denied("p2", "haunt_random", operation="draw", count=1)

    def test_50_restart_keeps_pool_and_legacy_pool_is_lazy(self):
        self.haunt(50)
        self.turn("p1")
        self.go("p1", "haunt_random", operation="draw", count=2)
        pool = deepcopy(self.state["haunt"]["random_pool"])
        restored = GameStore(CATALOG, self.temp.name, random.Random(99))
        self.assertEqual(restored.state["haunt"]["random_pool"], pool)
        self.assertEqual(restored.snapshot(None)["view"]["haunt"]["random_pool"]["remaining_count"], 18)
        restored.state["haunt"].pop("random_pool")
        restored._save(restored.state)
        legacy = GameStore(CATALOG, self.temp.name, random.Random(101))
        self.assertNotIn("random_pool", legacy.state["haunt"])
        self.assertIn("旧存档", legacy.snapshot("p0")["view"]["haunt"]["random_pool"]["label"])
        self.assertNotIn("random_pool", legacy.state["haunt"])
        request = dict(action_id=uid("a"), game_id=legacy.state["game_id"],
                       expected_version=legacy.state["version"], type="haunt_random",
                       payload=dict(operation="exclude", values=[1, 8, 20]))
        legacy.commit("p0", request)
        self.assertEqual(legacy.state["haunt"]["random_pool"]["excluded"], [1, 8, 20])
        self.assertEqual(len(legacy.state["haunt"]["random_pool"]["remaining"]), 17)

    def test_setup_tools_work_without_ready_or_current_turn(self):
        self.haunt(16, ready=False)
        owner = self.traitor()
        self.go("p1", "add_token", label="Prepared token", shape="pentagon", room_instance_id=self.room())
        self.go("p2", "manual_place_tile", definition_id="crypt", floor="basement", x=4, y=4, rotation=0)
        self.assertTrue(self.state["board"]["rooms"][self.room("crypt")]["discovery_claimed"])
        mid = self.add_monster(owner, visibility="controller")
        self.go(owner, "edit_entity", entity_id=mid, name="Prepared Phantom", visibility="public")
        self.go(owner, "adjust_trait", entity_id=mid, trait="might", value=6)
        self.go("p1", "set_counter", name="Prepared public", value=2, visibility="public")
        self.go("p2", "set_counter", name="Prepared private", value="secret goal", visibility="private")
        self.assertEqual(self.state["haunt"]["subphase"], "haunt_setup")
        self.assertEqual(self.state["entities"][mid]["traits"]["might"], 6)
        self.assertFalse(any(c["name"] == "Prepared private" for c in self.view("p1")["haunt"]["counters"]))
        self.assertTrue(any(c["name"] == "Prepared private" for c in self.view("p2")["haunt"]["counters"]))
        validate_state(self.state, CATALOG)

    def test_9_conversion_can_be_confirmed_off_turn(self):
        self.haunt(9)
        self.turn("p0")
        self.go("p1", "adjust_trait", entity_id=self.explorer("p1")["instance_id"], trait="sanity", index=0, lethal=False)
        self.go("p1", "convert_identity", confirm=True)
        self.assertEqual(self.state["haunt"]["identities"]["p1"], "traitor")
        self.assertEqual(self.state["turn"]["player_id"], "p0")
        self.assertIn("identity_change", self.view("p2")["log"][-1])

    def test_16_and_39_reaction_monsters_keep_controller_boundary(self):
        for number in (16, 39):
            with self.subTest(number=number):
                if number == 39:
                    self.reset_table()
                self.haunt(number)
                owner = self.traitor()
                other = next(pid for pid in self.state["seat_order"] if pid != owner)
                self.turn(other)
                mid = self.add_monster(owner, visibility="controller")
                self.assertNotIn(mid, self.view(other)["entities"])
                self.go(owner, "edit_entity", entity_id=mid, visibility="public")
                self.assertIn(mid, self.view(other)["entities"])
                self.go(owner, "edit_entity", entity_id=mid, visibility="controller")
                self.denied(other, "edit_entity", entity_id=mid, name="Stolen control")
                self.denied(other, "adjust_trait", entity_id=mid, trait="might", value=99)
                self.assertEqual(self.state["turn"]["player_id"], other)

    def test_12_dead_owner_takes_twin_and_edits_in_shared_revealer_stage(self):
        self.haunt(12, ready=False)
        mid = self.add_monster("p0", source="twin", counterpart_player_id="p1")
        for pid in self.state["seat_order"]:
            self.go(pid, "ready")
        self.turn("p2")
        self.go("p1", "edit_entity", entity_id=self.explorer("p1")["instance_id"], status="dead")
        self.go("p1", "haunt_special", operation="take_twin", confirm=True)
        self.assertEqual(self.state["entities"][mid]["controller_player_ids"], ["p1"])
        self.turn("p0", "monster")
        self.go("p1", "edit_entity", entity_id=mid, status="stunned")
        self.go("p1", "adjust_trait", entity_id=mid, trait="might", value=5)
        self.assertEqual(self.state["turn"]["player_id"], "p0")
        self.assertTrue(self.view("p1")["entities"][mid]["can_control"])
        self.denied("p0", "edit_entity", entity_id=mid, name="Wrong controller")
        self.assertNotIn("p1", turn_participants(self.state))

    def test_43_reveal_requires_non_serum_reason_and_transition_is_private(self):
        self.haunt(43)
        infected = self.traitor()
        other = next(pid for pid in self.state["seat_order"] if pid != infected)
        self.turn(other)
        self.go(infected, "edit_entity", entity_id=self.explorer(infected)["instance_id"], status="dead")
        self.denied(infected, "reveal_identity", confirm=True)
        self.denied(infected, "reveal_identity", confirm=True, reason="serum")
        self.go(infected, "reveal_identity", confirm=True, reason="non_serum_death")
        self.assertEqual(self.state["haunt"]["alien_transitions"][infected],
                         dict(skipped_turn=None, completed=False, cancelled=False))
        self.assertIn("alien_transition", self.view(infected)["haunt"])
        for viewer in (None, other):
            self.assertNotIn("alien_transition", self.view(viewer)["haunt"])
        self.assertIn(infected, self.state["haunt"]["revealed"])

    def test_43_skip_then_create_public_alien_without_bypass_or_duplicates(self):
        infected, other = self.alien_transition()
        payload = dict(source="alien", name="Alien", count=1, room_instance_id=self.room(), traits={"might": 6})
        self.turn(infected)
        self.denied(infected, "add_monster", **payload)
        skipped = self.state["turn"]["number"]
        self.go(infected, "next_turn")
        self.assertEqual(self.state["haunt"]["alien_transitions"][infected]["skipped_turn"], skipped)
        self.denied(infected, "add_monster", **payload)
        self.until_turn(infected)
        self.denied(infected, "add_monster", **dict(payload, source="traitor_monster"))
        self.denied(infected, "add_monster", **dict(payload, visibility="controller"))
        self.denied(infected, "add_monster", **dict(payload, count=2))
        self.assertTrue(self.view(infected)["haunt"]["alien_transition"]["can_create"])
        mid = self.add_monster(infected, source="alien", visibility="public")
        self.assertTrue(self.state["haunt"]["alien_transitions"][infected]["completed"])
        self.assertIn(mid, self.view(other)["entities"])
        self.denied(infected, "add_monster", **payload)
        self.go(infected, "next_turn")
        self.assertEqual(self.state["turn"]["stage"], "monster")
        self.assertEqual(self.state["turn"]["player_id"], infected)

    def test_43_cancel_transition_removes_dead_seat_from_future_turns(self):
        infected, _ = self.alien_transition()
        self.turn(infected)
        self.go(infected, "haunt_special", operation="cancel_alien_transform", confirm=True)
        self.assertTrue(self.state["haunt"]["alien_transitions"][infected]["cancelled"])
        self.assertNotIn(infected, turn_participants(self.state))
        self.assertNotEqual(self.state["turn"]["player_id"], infected)
        self.denied(infected, "haunt_special", operation="start_alien_transform", confirm=True)

    def test_43_created_alien_cannot_be_hidden_by_later_edit(self):
        infected, _ = self.alien_transition()
        self.alien_creation_turn(infected)
        mid = self.add_monster(infected, source="alien", visibility="public")
        self.go(infected, "next_turn")
        self.denied(infected, "edit_entity", entity_id=mid, visibility="controller")

    def test_41_hidden_exploration_pending_is_only_visible_to_owner(self):
        self.haunt(41)
        hidden = self.traitor()
        self.turn(hidden)
        entity = self.explorer(hidden)
        self.assertEqual(entity["visibility"], "controller")
        source = world_rooms(self.state, CATALOG)[entity["position"]["room_instance_id"]]
        edge = source["open_doors"][0]
        self.go(hidden, "draw_tile", source_room_id=source["instance_id"], edge=edge)
        version = self.state["version"]
        self.assertEqual(self.view(hidden)["pending"]["tile"]["source_room_id"], source["instance_id"])
        for viewer in (None, *[pid for pid in self.state["seat_order"] if pid != hidden]):
            view = self.view(viewer)
            self.assertIsNone(view["pending"]["tile"])
            self.assertNotIn(entity["instance_id"], view["entities"])
            self.assertFalse(any(entry["version"] == version for entry in view["log"]))


if __name__ == "__main__":
    unittest.main()
