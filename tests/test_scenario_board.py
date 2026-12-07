"""Scenario board tools validate content before removing an entire physical tile."""
from copy import deepcopy
import random
import unittest

from main.catalog import Catalog
from main.errors import GameError
from main.geometry import tile_cells
from main.scenario_board import initialise_scenario_board, remove_room_permanently
from main.state import new_state, add_tile

CATALOG = Catalog()


class ScenarioBoardTest(unittest.TestCase):
    def setUp(self):
        self.rng = random.Random(416)
        self.state = new_state(CATALOG, self.rng)
        self.state.update(phase="haunt", seat_order=["p0", "p1"])
        self.state["haunt"].update(number=16, subphase="haunt_setup")
        self.state["turn"].update(player_id="p0", number=4)
        for definition in CATALOG.tiles.values():
            if definition["starting"]:
                add_tile(self.state, CATALOG, definition["id"], definition["allowed_floors"][0], 0, 0)

    def place(self, definition="crypt", x=4, y=4):
        tile_id, rooms = add_tile(self.state, CATALOG, definition,
                                  CATALOG.tiles[definition]["allowed_floors"][0], x, y)
        self.state["tile_deck"].remove(definition)
        return tile_id, rooms

    def remove(self, **payload):
        return remove_room_permanently(self.state, "p0", dict(confirm=True, **payload), CATALOG, self.rng)

    def deny_unchanged(self, payload, actor="p0"):
        before, rng = deepcopy(self.state), self.rng.getstate()
        with self.assertRaises(GameError):
            remove_room_permanently(self.state, actor, payload, CATALOG, self.rng)
        self.assertEqual(self.state, before)
        self.assertEqual(self.rng.getstate(), rng)

    def test_safe_house_is_one_virtual_room_and_preserves_physical_board_and_turn(self):
        before = deepcopy(self.state)
        rid = initialise_scenario_board(self.state, CATALOG)
        room = self.state["board"]["virtual_rooms"][rid]
        self.assertEqual(room["definition_id"], "safe_house")
        self.assertTrue(room["virtual"])
        self.assertEqual(room["floor"], "ground")
        self.assertEqual(room["discovery_remaining"], 0)
        self.assertTrue(room["discovery_claimed"])
        self.assertNotIn("tile_instance_id", room)
        self.assertEqual(self.state["board"]["tiles"], before["board"]["tiles"])
        self.assertEqual(self.state["board"]["rooms"], before["board"]["rooms"])
        self.assertEqual(self.state["turn"], before["turn"])
        self.assertEqual(self.state["tile_deck"], before["tile_deck"])
        self.assertEqual(self.state["entities"], before["entities"])
        self.assertEqual(self.state["card_zones"]["room:" + rid], [])
        max_x = max(x for tile in before["board"]["tiles"].values()
                    for x, _ in tile_cells(CATALOG.tiles[tile["definition_id"]], tile).values())
        self.assertGreaterEqual(room["x"], max_x + 5)

    def test_safe_house_is_scoped_to_authorised_haunts_and_never_resets_existing(self):
        base = deepcopy(self.state)
        for number in (4, 6, 16, 18, 31, 35, 46):
            self.state["haunt"]["number"] = number
            rid = initialise_scenario_board(self.state, CATALOG)
            self.assertIsNotNone(rid)
            self.state["board"]["virtual_rooms"][rid]["state"]["note"] = "preserve"
            self.state["card_zones"]["room:" + rid] = ["spear"]
            before = deepcopy(self.state)
            self.assertEqual(initialise_scenario_board(self.state, CATALOG), rid)
            self.assertEqual(self.state, before)
            self.assertEqual(len(self.state["board"]["virtual_rooms"]), 1)
        for number in (1, 15, 32, 39, 50):
            state = deepcopy(base)
            state["haunt"]["number"] = number
            before = deepcopy(state)
            self.assertIsNone(initialise_scenario_board(state, CATALOG))
            self.assertEqual(state, before)
        state = deepcopy(base)
        state["phase"] = "exploration"
        before = deepcopy(state)
        self.assertIsNone(initialise_scenario_board(state, CATALOG))
        self.assertEqual(state, before)

    def test_safe_house_falls_back_within_coordinate_limits_without_overlap(self):
        for definition, x, y in (("crypt", -100, -100), ("kitchen", 100, 100),
                                  ("tower", -100, 100), ("ballroom", 100, -100)):
            self.place(definition, x, y)
        rid = initialise_scenario_board(self.state, CATALOG)
        room = self.state["board"]["virtual_rooms"][rid]
        occupied = {point for tile in self.state["board"]["tiles"].values()
                    for point in tile_cells(CATALOG.tiles[tile["definition_id"]], tile).values()}
        self.assertTrue(-100 <= room["x"] <= 100 and -100 <= room["y"] <= 100)
        self.assertNotIn((room["x"], room["y"]), occupied)

    def test_remove_physical_tile_never_recycles_and_invalidates_room_inspections(self):
        tile_id, rooms = self.place()
        self.state["deck_inspections"] = {
            "p0": dict(deck="tile", ids=["crypt", "kitchen"], version=2),
            "p1": dict(deck="tile", ids=["tower"], version=3),
            "p2": dict(deck="item", ids=["spear"], version=4)}
        held = deepcopy(self.state["card_zones"])
        result = self.remove(room_instance_id=rooms[0])
        self.assertEqual(result["definition_id"], "crypt")
        self.assertEqual(result["room_instance_ids"], rooms)
        self.assertEqual(self.state["removed_tiles"], ["crypt"])
        self.assertNotIn(tile_id, self.state["board"]["tiles"])
        self.assertNotIn("crypt", self.state["tile_deck"])
        self.assertNotIn(rooms[0], self.state["board"]["rooms"])
        self.assertNotIn("room:" + rooms[0], self.state["card_zones"])
        self.assertNotIn("p0", self.state["deck_inspections"])
        self.assertEqual(set(self.state["deck_inspections"]), {"p1", "p2"})
        for zone, cards in held.items():
            if zone != "room:" + rooms[0]:
                self.assertEqual(self.state["card_zones"][zone], cards)
        self.deny_unchanged(dict(tile_id=tile_id, confirm=True))

    def test_starting_combination_is_removed_whole_even_when_selected_by_one_room(self):
        tile_id, tile = next((tid, t) for tid, t in self.state["board"]["tiles"].items()
                             if len(CATALOG.tiles[t["definition_id"]]["room_ids"]) > 1)
        rooms = {rid for rid, room in self.state["board"]["rooms"].items() if room["tile_instance_id"] == tile_id}
        self.assertEqual(len(rooms), 3)
        result = self.remove(room_instance_id=next(iter(rooms)))
        self.assertEqual(set(result["room_instance_ids"]), rooms)
        self.assertTrue(rooms.isdisjoint(self.state["board"]["rooms"]))
        self.assertTrue(all("room:" + rid not in self.state["card_zones"] for rid in rooms))
        self.assertIn(tile["definition_id"], self.state["removed_tiles"])
        self.assertNotIn(tile["definition_id"], self.state["tile_deck"])

    def test_every_content_blocker_is_atomic_including_dead_pieces(self):
        tile_id, rooms = self.place()
        rid = rooms[0]
        baseline = deepcopy(self.state)
        for kind in ("living", "dead", "token", "cards", "connection", "pending", "omen"):
            with self.subTest(kind=kind):
                self.state = deepcopy(baseline)
                if kind in ("living", "dead"):
                    self.state["entities"]["piece"] = dict(status="dead" if kind == "dead" else "alive",
                                                           position=dict(room_instance_id=rid))
                elif kind == "token":
                    self.state["tokens"]["token"] = dict(position=dict(room_instance_id=rid))
                elif kind == "cards":
                    self.state["card_zones"]["room:" + rid] = ["spear"]
                elif kind == "connection":
                    self.state["connections"]["link"] = dict(a=dict(room_instance_id=self.room_outside(rid)),
                                                              b=dict(room_instance_id=rid))
                elif kind == "pending":
                    self.state["pending"]["tile"] = dict(source_room_id=rid, definition_id="tower")
                else:
                    self.state["pending"]["omen_check"] = dict(room_instance_id=rid)
                self.deny_unchanged(dict(tile_id=tile_id, confirm=True))

    def room_outside(self, excluded):
        return next(rid for rid in self.state["board"]["rooms"] if rid != excluded)

    def test_safe_house_and_invalid_targets_or_confirmation_are_rejected_atomically(self):
        tile_id, rooms = self.place()
        other_tile, _ = self.place("kitchen", 6, 6)
        safe = initialise_scenario_board(self.state, CATALOG)
        for payload in (dict(tile_id=tile_id), dict(tile_id=tile_id, confirm=1),
                        dict(room_instance_id=safe, confirm=True), dict(tile_id="missing", confirm=True),
                        dict(room_instance_id=rooms[0], tile_id=other_tile, confirm=True),
                        dict(room_instance_id=[], confirm=True), dict(tile_id=[], confirm=True)):
            self.deny_unchanged(payload)
        self.deny_unchanged(dict(tile_id=tile_id, confirm=True), actor="observer")

    def test_combination_checks_all_rooms_before_deleting_anything(self):
        tile_id, tile = next((tid, t) for tid, t in self.state["board"]["tiles"].items()
                             if len(CATALOG.tiles[t["definition_id"]]["room_ids"]) > 1)
        rooms = [rid for rid, room in self.state["board"]["rooms"].items() if room["tile_instance_id"] == tile_id]
        self.state["card_zones"]["room:" + rooms[-1]] = ["ring"]
        self.deny_unchanged(dict(room_instance_id=rooms[0], confirm=True))
        self.state["card_zones"]["room:" + rooms[-1]] = []
        self.remove(tile_id=tile_id)
        self.assertEqual(self.state["removed_tiles"], [tile["definition_id"]])


if __name__ == "__main__":
    unittest.main()
