"""GameStore regressions for shared actors, virtual rooms and private tabletop tools."""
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


class ScenarioIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.reset_table()

    def reset_table(self):
        self.temp = TemporaryDirectory(prefix="scenario-integration-")
        self.addCleanup(self.temp.cleanup)
        self.store = GameStore(CATALOG, self.temp.name, random.Random(11743))
        seed(self.store)

    def go(self, actor, action, **payload):
        return self.store.commit(actor, dict(action_id=uid("a"), game_id=self.state["game_id"],
                                 expected_version=self.state["version"], type=action, payload=payload))

    @property
    def state(self):
        return self.store.state

    def haunt(self, number, ready=True):
        self.go("p0", "force_haunt", number=number, revealer_player_id="p0", confirm=True)
        if ready:
            for pid in self.state["seat_order"]:
                self.go(pid, "ready")

    def view(self, viewer):
        return self.store.snapshot(viewer)["view"]

    def explorer(self, actor):
        return self.state["entities"][self.state["players"][actor]["entity_id"]]

    def room(self, definition):
        return next(rid for rid, room in self.state["board"]["rooms"].items()
                    if room["definition_id"] == definition)

    def denied(self, actor, action, **payload):
        before = deepcopy(self.state)
        with self.assertRaises(GameError):
            self.go(actor, action, **payload)
        self.assertEqual(self.state, before)

    def shared(self):
        return next(e for e in self.state["entities"].values() if e.get("shared_monster"))

    def test_only_1_and_17_automatically_create_one_public_shared_monster(self):
        for number in (1, 17, 14, 28):
            with self.subTest(number=number):
                if number != 1:
                    self.reset_table()
                self.haunt(number, ready=False)
                monsters = [e for e in self.state["entities"].values() if e["kind"] == "monster"]
                if number in (14, 28):
                    self.assertEqual(monsters, [])
                    self.assertFalse(self.state["haunt"].get("shared_monsters"))
                    continue
                self.assertEqual(len(monsters), 1)
                entity = monsters[0]
                self.assertTrue(entity["shared_monster"])
                self.assertEqual(entity["visibility"], "public")
                for prefix in ("monster", "pending_monster", "active_monster"):
                    self.assertEqual(self.state["card_zones"][prefix + ":" + entity["instance_id"]], [])
                for pid in self.state["seat_order"]:
                    self.assertTrue(self.view(pid)["entities"][entity["instance_id"]]["can_control"])
                self.assertIn(entity["instance_id"], self.view(None)["entities"])
                validate_state(self.state, CATALOG)

    def test_shared_monster_stats_inventory_and_events_are_operable_by_all_seated(self):
        self.haunt(1)
        mid = self.shared()["instance_id"]
        self.go("p0", "set_turn", player_id="p0", stage="explorer")
        self.go("p1", "adjust_trait", entity_id=mid, trait="speed", value=5)
        self.go("p2", "edit_entity", entity_id=mid, name="Shared Mummy")
        self.assertEqual(self.state["entities"][mid]["traits"]["speed"], 5)
        item = self.state["card_zones"]["deck:item"][0]
        self.go("p1", "draw_card", deck="item", entity_id=mid)
        self.assertIn(item, self.state["card_zones"]["monster:" + mid])
        self.go("p2", "set_card_state", card_id=item, key="note", value="shared record")
        self.go("p2", "transfer_card", card_id=item, target_zone="player:p1")
        self.go("p0", "transfer_card", card_id=item, target_zone="monster:" + mid)
        self.go("p2", "return_card", card_id=item)
        self.assertIn(item, self.state["card_zones"]["deck:item"])
        omen = self.state["card_zones"]["deck:omen"][0]
        self.go("p2", "draw_card", deck="omen", entity_id=mid)
        self.go("p1", "return_card", card_id=omen)
        self.assertIn(omen, self.state["card_zones"]["deck:omen"])
        event = self.state["card_zones"]["deck:event"][0]
        self.go("p0", "draw_card", deck="event", entity_id=mid)
        self.assertIn(event, self.state["card_zones"]["pending_monster:" + mid])
        for pid in (None, "p0", "p1", "p2"):
            self.assertIn(event, self.view(pid)["card_zones"]["pending_monster:" + mid])
        self.go("p1", "resolve_event", card_id=event, entity_id=mid, keep=True)
        self.assertIn(event, self.state["card_zones"]["active_monster:" + mid])
        self.go("p2", "transfer_card", card_id=event, target_zone="discard:event")
        self.assertNotIn(event, self.state["card_zones"]["deck:event"])
        self.go("p0", "return_card", card_id=event)
        self.assertIn(event, self.state["card_zones"]["deck:event"])
        self.go("watch", "join", nickname="Observer", recovery_code="watch")
        self.denied("watch", "adjust_trait", entity_id=mid, trait="speed", value=99)
        self.denied("watch", "draw_card", entity_id=mid, deck="item")
        validate_state(self.state, CATALOG)

    def test_shared_monster_turn_occurs_once_at_traitor_and_any_seated_can_end_it(self):
        for number in (1, 17):
            with self.subTest(number=number):
                if number == 17:
                    self.reset_table()
                self.haunt(number)
                anchor = self.state["haunt"]["shared_monsters"]["anchor_player_id"]
                other = next(pid for pid in self.state["seat_order"] if pid != anchor)
                self.go("p0", "set_turn", player_id=anchor, stage="explorer")
                self.go(anchor, "next_turn")
                self.assertEqual((self.state["turn"]["player_id"], self.state["turn"]["stage"]), (anchor, "monster"))
                self.go(other, "next_turn")
                self.assertEqual(self.state["turn"]["stage"], "explorer")
                for _ in range(len(self.state["seat_order"]) - 1):
                    current = self.state["turn"]["player_id"]
                    self.assertNotEqual(current, anchor)
                    self.go(current, "next_turn")
                    self.assertEqual(self.state["turn"]["stage"], "explorer")
                self.assertEqual(self.state["turn"]["player_id"], anchor)

    def test_seven_haunts_safe_house_supports_moves_tokens_and_cards_without_leaving_turn_ring(self):
        for number in (4, 6, 16, 18, 31, 35, 46):
            with self.subTest(number=number):
                if number != 4:
                    self.reset_table()
                self.haunt(number)
                virtual = self.state["board"]["virtual_rooms"]
                self.assertEqual(len(virtual), 1)
                rid, room = next(iter(virtual.items()))
                self.assertTrue(world_rooms(self.state, CATALOG)[rid]["virtual"])
                self.assertEqual(self.view("p1")["board"]["rooms"][rid]["definition_id"], "safe_house")
                self.go("p0", "set_turn", player_id="p1", stage="explorer")
                self.go("p1", "move_entity", entity_id=self.explorer("p1")["instance_id"], room_instance_id=rid)
                self.go("p1", "add_token", label="Safe room token", shape="triangle", room_instance_id=rid)
                item = self.state["card_zones"]["deck:item"][0]
                self.go("p0", "draw_card", deck="item")
                self.go("p1", "transfer_card", card_id=item, target_zone="room:" + rid)
                self.assertIn(item, self.state["card_zones"]["room:" + rid])
                self.assertIn("p1", turn_participants(self.state))
                self.assertEqual(self.explorer("p1")["status"], "alive")
                self.go("p1", "next_turn")
                self.assertIn("p1", turn_participants(self.state))
                validate_state(self.state, CATALOG)

    def test_permanent_removal_roundtrip_prevents_retrieval_and_new_game_clears_it(self):
        self.haunt(4)
        self.go("p0", "set_turn", player_id="p0", stage="explorer")
        self.go("p0", "manual_place_tile", definition_id="crypt", floor="basement", x=5, y=5, rotation=0)
        rid = self.room("crypt")
        self.go("p0", "permanently_remove_room", room_instance_id=rid, confirm=True)
        self.assertIn("crypt", self.state["removed_tiles"])
        self.denied("p0", "deck_tool", deck="tile", operation="search_top", tile_id="crypt")
        safe = next(iter(self.state["board"]["virtual_rooms"]))
        for pid in self.state["seat_order"]:
            self.go(pid, "move_entity", entity_id=self.explorer(pid)["instance_id"], room_instance_id=safe)
        tile_id, tile = next((tid, t) for tid, t in self.state["board"]["tiles"].items()
                             if len(CATALOG.tiles[t["definition_id"]]["room_ids"]) > 1)
        room_ids = {rid for rid, r in self.state["board"]["rooms"].items() if r["tile_instance_id"] == tile_id}
        for cid, connection in list(self.state["connections"].items()):
            if any(connection[side]["room_instance_id"] in room_ids for side in ("a", "b")):
                self.go("p0", "remove_connection", connection_id=cid)
        self.go("p0", "permanently_remove_room", room_instance_id=next(iter(room_ids)), confirm=True)
        self.assertTrue(room_ids.isdisjoint(self.state["board"]["rooms"]))
        self.assertNotIn(tile["definition_id"], self.state["tile_deck"])
        validate_state(self.state, CATALOG)
        restored = GameStore(CATALOG, self.temp.name, random.Random(55))
        self.assertEqual(restored.state["removed_tiles"], self.state["removed_tiles"])
        validate_state(restored.state, CATALOG)
        self.go("p0", "new_game", confirm=True)
        self.assertEqual(self.state.get("removed_tiles", []), [])
        self.assertEqual(self.state["board"].get("virtual_rooms", {}), {})
        self.assertIn("crypt", self.state["tile_deck"])

    def test_34_private_view_has_only_own_one_marker_and_is_not_tradable(self):
        self.haunt(34)
        all_numbers = []
        for pid in self.state["seat_order"]:
            view = self.view(pid)["haunt"]
            hand = view["private_markers"]["hand"]
            self.assertEqual(len(hand), 1)
            self.assertFalse(view["private_markers"]["can_trade"])
            self.assertNotIn("secret_tokens", view)
            all_numbers.extend(row["id"] for row in hand)
        self.assertEqual(sorted(all_numbers), [1, 2, 3])
        self.assertEqual(self.view(None)["haunt"]["private_markers"]["hand"], [])
        self.denied("p1", "private_marker", operation="give", token_id=all_numbers[0], other_player_id="p2")

    def test_43_giving_marker_one_keeps_identity_private_logs_and_variable_hands_on_restart(self):
        self.haunt(43)
        original = deepcopy(self.state["haunt"]["identities"])
        owner = next(pid for pid, hand in self.state["haunt"]["secret_tokens"].items() if 1 in hand)
        recipient = next(pid for pid in self.state["seat_order"] if pid != owner)
        outside = next(pid for pid in self.state["seat_order"] if pid not in (owner, recipient))
        versions = []
        for number in list(self.state["haunt"]["secret_tokens"][owner]):
            self.go(owner, "private_marker", operation="give", token_id=number, other_player_id=recipient)
            versions.append(self.state["version"])
        self.assertEqual(self.state["haunt"]["identities"], original)
        self.assertEqual(self.state["haunt"]["secret_tokens"][owner], [])
        self.assertEqual(len(self.state["haunt"]["secret_tokens"][recipient]), 4)
        self.assertIn(1, [row["id"] for row in self.view(recipient)["haunt"]["private_markers"]["hand"]])
        for viewer in (outside, None):
            self.assertFalse(any(entry["version"] in versions for entry in self.view(viewer)["log"]))
        for viewer in (owner, recipient):
            entries = [entry for entry in self.view(viewer)["log"] if entry["version"] in versions]
            self.assertEqual(len(entries), 2)
            self.assertTrue(all("token_id" not in entry and "other_player_id" not in entry for entry in entries))
        restored = GameStore(CATALOG, self.temp.name, random.Random(60))
        self.assertEqual(restored.state["haunt"]["secret_tokens"], self.state["haunt"]["secret_tokens"])
        self.assertEqual(restored.state["haunt"]["identities"], original)
        validate_state(restored.state, CATALOG)

    def test_chapter_three_attachments_are_scoped_and_hidden_entities_are_protected(self):
        self.haunt(3, ready=False)
        eid = self.explorer("p1")["instance_id"]
        before = deepcopy(self.explorer("p1"))
        self.go("p0", "attachment", operation="add", entity_id=eid, kind="frog")
        row = self.view("p2")["attachments"][eid][0]
        self.assertEqual(row["kind"], "frog")
        self.assertEqual(self.explorer("p1"), before)
        self.denied("p0", "attachment", operation="add", entity_id=eid, kind="silver_bullets")
        self.go("p2", "attachment", operation="remove", entity_id=eid, attachment_id=row["id"])
        self.assertNotIn(eid, self.view("p1")["attachments"])
        owner = next(pid for pid, role in self.state["haunt"]["identities"].items() if role == "traitor")
        other = next(pid for pid in self.state["seat_order"] if pid != owner)
        old_ids = set(self.state["entities"])
        self.go(owner, "add_monster", name="Hidden Cat", visibility="controller", count=1,
                room_instance_id=self.room("entrance_hall"), traits={"might": 3})
        hidden = (set(self.state["entities"]) - old_ids).pop()
        self.go(owner, "attachment", operation="add", entity_id=hidden, kind="mandrake_root")
        self.assertNotIn(hidden, self.view(other)["attachments"])
        self.denied(other, "attachment", operation="add", entity_id=hidden, kind="frog")
        self.go("p2", "add_token", label="Knowledge success", shape="triangle", room_instance_id=self.room("entrance_hall"))
        validate_state(self.state, CATALOG)


if __name__ == "__main__":
    unittest.main()
