"""Special discovery uses the selected piece without changing normal discovery."""
from copy import deepcopy
import random
from tempfile import TemporaryDirectory
import unittest

from main.actions import apply
from main.catalog import Catalog
from main.errors import GameError
from main.game_store import GameStore
from main.geometry import STEPS, check_tile, rotate_edge, world_rooms
from main.state import validate_state
from tests.test_feedback import seed

CATALOG = Catalog()


class HauntExplorationTest(unittest.TestCase):
    def setUp(self):
        self.reset_table()

    def reset_table(self):
        self.temp = TemporaryDirectory(prefix="haunt-exploration-test-")
        self.addCleanup(self.temp.cleanup)
        self.store = GameStore(CATALOG, self.temp.name, random.Random(1147))
        self.go = seed(self.store)

    @property
    def state(self):
        return self.store.state

    def room(self, definition):
        return next(rid for rid, room in self.state["board"]["rooms"].items()
                    if room["definition_id"] == definition)

    def explorer(self, actor="p0"):
        return self.state["entities"][self.state["players"][actor]["entity_id"]]

    def haunt(self, number):
        self.go("p0", "force_haunt", number=number, revealer_player_id="p0", confirm=True)
        self.state["haunt"]["identities"] = {pid: "traitor" if pid == "p0" else "survivor"
                                               for pid in self.state["seat_order"]}
        for pid in self.state["seat_order"]:
            self.go(pid, "ready")
        self.go("p0", "set_turn", player_id="p0", stage="explorer")

    def monster(self):
        before = set(self.state["entities"])
        self.go("p0", "add_monster", name="Chapter explorer", count=1,
                room_instance_id=self.room("basement_landing"), traits={"speed": 4})
        return (set(self.state["entities"]) - before).pop()

    def plan(self, entity_id, tile_id="crypt"):
        entity = self.state["entities"][entity_id]
        source = world_rooms(self.state, CATALOG)[entity["position"]["room_instance_id"]]
        definition = CATALOG.tiles[tile_id]
        room = CATALOG.rooms[definition["room_ids"][0]]
        for edge in source["open_doors"]:
            dx, dy = STEPS[edge]
            for angle in (0, 90, 180, 270):
                if rotate_edge(edge, 180) not in [rotate_edge(e, angle) for e in room["external_door_edges"]]:
                    continue
                tile = dict(definition_id=tile_id, floor=source["floor"],
                            x=source["x"] + dx, y=source["y"] + dy, rotation=angle)
                try:
                    check_tile(self.state, CATALOG, tile)
                except GameError:
                    continue
                self.state["tile_deck"].remove(tile_id)
                self.state["tile_deck"].insert(0, tile_id)
                return dict(source_room_id=source["instance_id"], edge=edge), angle
        self.fail("No legal test discovery placement")

    def denied(self, actor, kind, **payload):
        before = deepcopy(self.state)
        with self.assertRaises(GameError):
            self.go(actor, kind, **payload)
        self.assertEqual(self.state, before)

    def test_monster_discovery_moves_only_selected_piece_and_consumes_symbol(self):
        for number in (11, 47):
            with self.subTest(number=number):
                if number == 47:
                    self.reset_table()
                self.haunt(number)
                mid = self.monster()
                original = deepcopy(self.explorer()["position"])
                self.go("p0", "set_turn", player_id="p0", stage="monster")
                plan, angle = self.plan(mid)
                self.go("p0", "draw_tile", entity_id=mid, **plan)
                self.assertEqual(self.state["pending"]["tile"]["entity_id"], mid)
                self.go("p0", "place_tile", rotation=angle)
                room_id = self.room("crypt")
                self.assertEqual(self.state["entities"][mid]["position"]["room_instance_id"], room_id)
                self.assertEqual(self.explorer()["position"], original)
                self.assertEqual(self.state["board"]["rooms"][room_id]["discovery_remaining"], 0)
                self.assertTrue(self.state["board"]["rooms"][room_id]["discovery_claimed"])
                self.go("p0", "set_turn", player_id="p1", stage="explorer")
                self.go("p1", "move_entity", entity_id=self.explorer("p1")["instance_id"], room_instance_id=room_id)
                self.denied("p1", "claim_discovery", room_instance_id=room_id)
                validate_state(self.state, CATALOG)

    def test_monsters_require_allowed_chapter_controller_turn_and_live_status(self):
        self.haunt(11)
        mid = self.monster()
        plan, _ = self.plan(mid)
        self.denied("p0", "draw_tile", entity_id=mid, **plan)
        self.go("p0", "set_turn", player_id="p1", stage="monster")
        self.denied("p1", "draw_tile", entity_id=mid, **plan)
        self.go("p0", "set_turn", player_id="p0", stage="monster")
        for status in ("stunned", "dead"):
            self.state["entities"][mid]["status"] = status
            self.denied("p0", "draw_tile", entity_id=mid, **plan)
        self.state["entities"][mid]["status"] = "alive"
        self.state["haunt"]["number"] = 10
        self.denied("p0", "draw_tile", entity_id=mid, **plan)

    def test_monster_stage_cannot_fall_back_to_actor_explorer(self):
        self.haunt(11)
        plan, _ = self.plan(self.explorer()["instance_id"], "kitchen")
        self.go("p0", "set_turn", player_id="p0", stage="monster")
        self.denied("p0", "draw_tile", **plan)
        self.denied("p0", "draw_tile", entity_id=self.explorer("p1")["instance_id"], **plan)

    def test_place_revalidates_monster_controller_and_stage(self):
        self.haunt(47)
        mid = self.monster()
        self.go("p0", "set_turn", player_id="p0", stage="monster")
        plan, angle = self.plan(mid)
        self.go("p0", "draw_tile", entity_id=mid, **plan)
        self.state["entities"][mid]["controller_player_ids"] = ["p1"]
        self.denied("p0", "place_tile", rotation=angle)
        self.state["entities"][mid]["controller_player_ids"] = ["p0"]
        self.go("p0", "set_turn", player_id="p0", stage="explorer")
        self.denied("p0", "place_tile", rotation=angle)

    def test_normal_and_legacy_pending_exploration_keep_discovery(self):
        self.go("p0", "move_entity", entity_id=self.explorer()["instance_id"], room_instance_id=self.room("basement_landing"))
        plan, angle = self.plan(self.explorer()["instance_id"])
        self.go("p0", "draw_tile", **plan)
        self.state["pending"]["tile"].pop("entity_id")
        self.go("p0", "place_tile", rotation=angle)
        room_id = self.room("crypt")
        self.assertFalse(self.state["board"]["rooms"][room_id]["discovery_claimed"])
        self.assertGreater(self.state["board"]["rooms"][room_id]["discovery_remaining"], 0)
        self.go("p0", "claim_discovery", room_instance_id=room_id)
        self.assertTrue(self.state["board"]["rooms"][room_id]["discovery_claimed"])

    def test_manual_placement_defaults_to_no_discovery_and_can_opt_in(self):
        for tile_id, x, draw in (("crypt", 4, False), ("kitchen", 5, True)):
            floor = "basement" if tile_id == "crypt" else "ground"
            self.go("p0", "manual_place_tile", definition_id=tile_id, floor=floor,
                    x=x, y=4, rotation=0, **({"discovery_draw": True} if draw else {}))
            room = self.state["board"]["rooms"][self.room(tile_id)]
            self.assertEqual(room["discovery_claimed"], not draw)
            self.assertEqual(room["discovery_remaining"] > 0, draw)
        validate_state(self.state, CATALOG)

    def test_skip_discovery_chapter_guard_confirmation_position_and_once(self):
        self.haunt(16)
        self.go("p0", "move_entity", entity_id=self.explorer()["instance_id"], room_instance_id=self.room("basement_landing"))
        plan, angle = self.plan(self.explorer()["instance_id"])
        self.go("p0", "draw_tile", **plan)
        self.go("p0", "place_tile", rotation=angle)
        room_id = self.room("crypt")
        self.denied("p0", "skip_discovery", room_instance_id=room_id)
        self.denied("p1", "skip_discovery", room_instance_id=room_id, confirm=True)
        self.go("p0", "move_entity", entity_id=self.explorer()["instance_id"], room_instance_id=self.room("entrance_hall"))
        self.denied("p0", "skip_discovery", room_instance_id=room_id, confirm=True)
        self.go("p0", "move_entity", entity_id=self.explorer()["instance_id"], room_instance_id=room_id)
        self.go("p0", "set_turn", player_id="p0", stage="monster")
        self.denied("p0", "skip_discovery", room_instance_id=room_id, confirm=True)
        self.go("p0", "set_turn", player_id="p0", stage="explorer")
        self.denied("p0", "skip_discovery", room_instance_id=self.room("entrance_hall"), confirm=True)
        for number in (15, 24, 34):
            self.state["haunt"]["number"] = number
            self.denied("p0", "skip_discovery", room_instance_id=room_id, confirm=True)
        for number in (16, 25, 35):
            self.state["haunt"]["number"] = number
            self.state["board"]["rooms"][room_id].update(discovery_claimed=False, discovery_remaining=1)
            cards = deepcopy(self.state["card_zones"])
            self.go("p0", "skip_discovery", room_instance_id=room_id, confirm=True)
            self.assertEqual(self.state["card_zones"], cards)
            self.assertTrue(self.state["board"]["rooms"][room_id]["discovery_claimed"])
            self.denied("p0", "skip_discovery", room_instance_id=room_id, confirm=True)

    def test_random_pool_action_returns_delegated_result(self):
        self.haunt(50)
        result = apply(self.state, "p0", "haunt_random", dict(operation="draw", count=2), CATALOG, random.Random(1))
        self.assertEqual(len(result["numbers"]), 2)
        self.assertEqual(len(self.state["haunt"]["random_pool"]["remaining"]), 18)

    def test_death_turn_is_saved_before_33_advances_and_is_not_rewritten(self):
        self.haunt(33)
        self.monster()
        self.state["turn"]["number"] = 7
        self.go("p0", "edit_entity", entity_id=self.explorer()["instance_id"], status="dead")
        self.assertEqual(self.state["haunt"]["death_turns"]["p0"], 7)
        self.assertNotEqual(self.state["turn"]["player_id"], "p0")
        self.assertEqual(self.state["turn"]["stage"], "explorer")
        self.go("p0", "edit_entity", entity_id=self.explorer()["instance_id"], status="dead")
        self.assertEqual(self.state["haunt"]["death_turns"]["p0"], 7)

    def test_pentagonal_room_token_is_valid(self):
        self.go("p0", "add_token", label="Shared item", shape="pentagon", room_instance_id=self.room("entrance_hall"))
        self.assertEqual(next(iter(self.state["tokens"].values()))["shape"], "pentagon")
        validate_state(self.state, CATALOG)


if __name__ == "__main__":
    unittest.main()
