"""Labels and private marker trades have no automatic gameplay side effects."""
from copy import deepcopy
import random
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from main.catalog import Catalog
from main.errors import GameError
from main.game_store import GameStore
from main.scenario_markers import (attachment_options, attachments_view, apply_attachment,
                                   private_markers_view, apply_private_marker)
from tests.test_feedback import seed


CATALOG = Catalog()


class ScenarioMarkersTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="scenario-markers-test-")
        self.addCleanup(temp.cleanup)
        self.store = GameStore(CATALOG, temp.name, random.Random(43))
        self.go = seed(self.store)
        self.go("p0", "force_haunt", number=43, revealer_player_id="p1", confirm=True)
        self.state["haunt"]["subphase"] = "active"
        self.state["haunt"]["secret_tokens"] = {"p0": [1, 2], "p1": [3, 4], "p2": [5, 6]}
        self.rng = random.Random(7143)

    @property
    def state(self):
        return self.store.state

    def eid(self, pid="p0"):
        return self.state["players"][pid]["entity_id"]

    def badge(self, actor="p0", **p):
        return apply_attachment(self.state, actor, p, CATALOG, self.rng)

    def trade(self, actor="p0", **p):
        return apply_private_marker(self.state, actor, p, CATALOG, self.rng)

    def deny_unchanged(self, method, actor="p0", **p):
        before, rng_before = deepcopy(self.state), self.rng.getstate()
        with self.assertRaises(GameError):
            method(actor, **p)
        self.assertEqual(self.state, before)
        self.assertEqual(self.rng.getstate(), rng_before)

    def test_menus_cover_requested_chapters_and_are_not_global(self):
        expected = {2: {"bones"}, 3: {"frog"}, 7: {"creeper_tip"}, 14: {"corpse"},
                    20: {"groom_corpse"}, 23: {"sucker"}, 24: {"bat"},
                    35: {"aboard_plane", "cat_captured"}, 36: {"rowboat"},
                    42: {"corpse"}, 43: {"herbs", "serum"}}
        for number, required in expected.items():
            with self.subTest(number=number):
                self.state["haunt"]["number"] = number
                menu = attachment_options(self.state)
                self.assertTrue(required <= {row["id"] for row in menu})
                self.assertTrue(all(set(row) == {"id", "label"} for row in menu))
                self.assertLess(len(menu), 5)
        self.state["haunt"]["number"] = 20
        self.assertEqual({row["id"] for row in attachment_options(self.state)}, {"groom_corpse"})
        self.state["haunt"]["number"] = 49
        self.assertEqual(attachment_options(self.state), [])
        self.deny_unchanged(self.badge, operation="add", entity_id=self.eid(), kind="soul")

    def test_add_multiple_and_remove_exact_instance_without_gameplay_changes(self):
        self.state["haunt"]["number"] = 24
        before, rng_before = deepcopy(self.state), self.rng.getstate()
        results = [self.badge(operation="add", entity_id=self.eid(), kind="bat") for _ in range(2)]
        records = self.state["haunt"]["attachments"][self.eid()]
        self.assertEqual(len(records), 2)
        self.assertNotEqual(records[0]["id"], records[1]["id"])
        self.assertTrue(all(set(row) == {"id", "kind", "label"} for row in records))
        remaining_id = records[1]["id"]
        result = self.badge(operation="remove", entity_id=self.eid(), attachment_id=records[0]["id"])
        self.assertEqual(self.state["haunt"]["attachments"][self.eid()][0]["id"], remaining_id)
        self.badge(operation="remove", entity_id=self.eid(), attachment_id=remaining_id)
        self.assertEqual(self.state["haunt"].pop("attachments"), {})
        self.assertEqual(self.state, before)
        self.assertEqual(self.rng.getstate(), rng_before)
        self.assertEqual(set(result), {"message"})
        self.assertEqual(results[0], results[1])

    def test_any_seated_player_can_label_another_public_dead_or_live_entity_off_turn(self):
        self.state["haunt"]["number"] = 14
        self.state["turn"]["player_id"] = "p2"
        self.state["entities"][self.eid("p1")]["status"] = "dead"
        self.badge(operation="add", entity_id=self.eid("p1"), kind="corpse")
        records = attachments_view(self.state, "p2")[self.eid("p1")]
        self.badge("p2", operation="remove", entity_id=self.eid("p1"), attachment_id=records[0]["id"])

    def test_hidden_entity_badges_are_only_visible_and_editable_to_its_controller(self):
        hidden = self.state["entities"][self.eid("p1")]
        hidden["visibility"] = "controller"
        self.badge("p1", operation="add", entity_id=self.eid("p1"), kind="herbs")
        record = attachments_view(self.state, "p1")[self.eid("p1")][0]
        for viewer in (None, "p0", "observer"):
            self.assertNotIn(self.eid("p1"), attachments_view(self.state, viewer))
        self.deny_unchanged(self.badge, operation="add", entity_id=self.eid("p1"), kind="serum")
        self.deny_unchanged(self.badge, operation="remove", entity_id=self.eid("p1"),
                            attachment_id=record["id"])
        self.badge("p1", operation="remove", entity_id=self.eid("p1"), attachment_id=record["id"])

    def test_public_views_and_menus_are_copies_and_whitelist_saved_fields(self):
        self.badge(operation="add", entity_id=self.eid(), kind="serum")
        stored = self.state["haunt"]["attachments"][self.eid()][0]
        stored["private_extra"] = "do not serialize"
        before = deepcopy(self.state)
        view = attachments_view(self.state, None)
        self.assertEqual(set(view[self.eid()][0]), {"id", "kind", "label"})
        view[self.eid()][0]["label"] = "changed"
        menu = attachment_options(self.state)
        menu[0]["label"] = "changed"
        self.assertEqual(self.state, before)

    def test_deleted_entities_and_other_chapter_kinds_are_not_exposed(self):
        self.badge(operation="add", entity_id=self.eid(), kind="herbs")
        self.state["haunt"]["attachments"]["deleted-piece"] = [
            dict(id="orphan", kind="serum", label="old")]
        self.assertNotIn("deleted-piece", attachments_view(self.state, None))
        self.state["haunt"]["number"] = 24
        self.assertEqual(attachments_view(self.state, None), {})

    def test_preparation_allows_badges_and_finished_keeps_readonly_views(self):
        self.state["haunt"]["subphase"] = "haunt_setup"
        self.badge(operation="add", entity_id=self.eid(), kind="serum")
        self.state["phase"] = "finished"
        self.assertIn(self.eid(), attachments_view(self.state, "p0"))
        self.assertEqual(len(private_markers_view(self.state, "p0")["hand"]), 2)
        self.assertFalse(private_markers_view(self.state, "p0")["can_trade"])
        self.deny_unchanged(self.badge, operation="add", entity_id=self.eid(), kind="serum")

    def test_badge_rejects_cross_chapter_custom_fields_wrong_entity_and_invalid_types(self):
        for payload in (
                dict(operation="add", entity_id=self.eid(), kind="bat"),
                dict(operation="add", entity_id=self.eid(), kind="serum", label="custom"),
                dict(operation="add", entity_id=self.eid(), kind="serum", attachment_id="chosen"),
                dict(operation="add", entity_id="missing", kind="serum"),
                dict(operation="add", entity_id=[], kind="serum"),
                dict(operation="add", entity_id=self.eid(), kind=[]),
                dict(operation="remove", entity_id=self.eid(), attachment_id="missing"),
                dict(operation="move", entity_id=self.eid(), kind="serum")):
            with self.subTest(payload=payload):
                self.deny_unchanged(self.badge, **payload)

    def test_badge_instance_cannot_be_removed_via_another_entity(self):
        self.badge(operation="add", entity_id=self.eid(), kind="herbs")
        aid = self.state["haunt"]["attachments"][self.eid()][0]["id"]
        self.deny_unchanged(self.badge, operation="remove", entity_id=self.eid("p1"), attachment_id=aid)

    def test_badge_per_entity_and_table_caps_are_atomic(self):
        with patch("main.scenario_markers.MAX_ATTACHMENTS_PER_ENTITY", 2), \
                patch("main.scenario_markers.MAX_ATTACHMENTS_TOTAL", 4):
            for pid in ("p0", "p1"):
                for _ in range(2):
                    self.badge(operation="add", entity_id=self.eid(pid), kind="herbs")
            self.deny_unchanged(self.badge, operation="add", entity_id=self.eid(), kind="herbs")
            self.deny_unchanged(self.badge, operation="add", entity_id=self.eid("p2"), kind="serum")

    def test_spectators_unknown_actors_and_wrong_phases_cannot_mutate(self):
        self.go("observer", "join", nickname="Observer", recovery_code="observer-code")
        for actor in (None, "observer", "unknown"):
            self.deny_unchanged(self.badge, actor=actor, operation="add", entity_id=self.eid(), kind="serum")
            self.deny_unchanged(self.trade, actor=actor, operation="give", token_id=1, other_player_id="p1")
            self.assertEqual(private_markers_view(self.state, actor), dict(hand=[], can_trade=False))
        for phase, subphase in (("exploration", "active"), ("finished", "active"), ("haunt", "invalid")):
            with self.subTest(phase=phase, subphase=subphase):
                self.state["phase"] = phase
                self.state["haunt"]["subphase"] = subphase
                self.deny_unchanged(self.badge, operation="add", entity_id=self.eid(), kind="serum")
                self.deny_unchanged(self.trade, operation="give", token_id=1, other_player_id="p1")

    def test_private_view_exposes_only_own_hand_and_copy(self):
        before = deepcopy(self.state)
        view = private_markers_view(self.state, "p0")
        self.assertEqual(set(view), {"hand", "can_trade"})
        self.assertEqual(view["hand"], [dict(id=1, label="暗标记 1"), dict(id=2, label="暗标记 2")])
        self.assertTrue(view["can_trade"])
        self.assertTrue(all(set(row) == {"id", "label"} for row in view["hand"]))
        view["hand"][0]["id"] = 99
        self.assertEqual(self.state, before)

    def test_34_legacy_readonly_hand_is_stable_unique_and_does_not_initialise(self):
        self.state["haunt"]["number"] = 34
        self.state["haunt"]["identities"] = {"p0": "survivor", "p1": "traitor", "p2": "survivor"}
        self.state["haunt"]["secret_tokens"] = {}
        before = deepcopy(self.state)
        views = {pid: private_markers_view(self.state, pid) for pid in self.state["seat_order"]}
        self.assertEqual(views["p1"]["hand"][0]["id"], 1)
        self.assertEqual(sorted(v["hand"][0]["id"] for v in views.values()), [1, 2, 3])
        self.assertTrue(all(len(v["hand"]) == 1 and not v["can_trade"] for v in views.values()))
        self.assertEqual(views, {pid: private_markers_view(self.state, pid) for pid in self.state["seat_order"]})
        self.assertEqual(self.state, before)
        for operation in ("exchange", "give", "transfer"):
            self.deny_unchanged(self.trade, operation=operation, token_id=1, other_player_id="p1")

    def test_34_explicit_hand_is_readonly_and_other_chapters_have_no_private_hand(self):
        self.state["haunt"].update(number=34, secret_tokens={"p0": [3], "p1": [1], "p2": [2]})
        self.assertEqual(private_markers_view(self.state, "p0"),
                         dict(hand=[dict(id=3, label="暗标记 3")], can_trade=False))
        self.state["haunt"]["number"] = 20
        self.assertEqual(private_markers_view(self.state, "p0"), dict(hand=[], can_trade=False))

    def test_random_exchange_matches_rng_and_only_changes_two_hands(self):
        expected = random.Random(7143)
        own_index, other_index = expected.randrange(2), expected.randrange(2)
        hands = deepcopy(self.state["haunt"]["secret_tokens"])
        hands["p0"][own_index], hands["p1"][other_index] = hands["p1"][other_index], hands["p0"][own_index]
        before = deepcopy(self.state)
        result = self.trade(operation="exchange", other_player_id="p1")
        self.assertEqual(self.state["haunt"]["secret_tokens"], hands)
        self.assertEqual(self.rng.getstate(), expected.getstate())
        self.assertEqual(set(result), {"message"})
        self.state["haunt"]["secret_tokens"] = before["haunt"]["secret_tokens"]
        self.assertEqual(self.state, before)

    def test_exchange_may_select_only_own_contribution_other_is_random(self):
        expected = random.Random(7143)
        incoming = [3, 4][expected.randrange(2)]
        identities = deepcopy(self.state["haunt"]["identities"])
        entities = deepcopy(self.state["entities"])
        result = self.trade(operation="exchange", token_id=1, other_player_id="p1")
        self.assertIn(incoming, self.state["haunt"]["secret_tokens"]["p0"])
        self.assertIn(1, self.state["haunt"]["secret_tokens"]["p1"])
        self.assertEqual(self.rng.getstate(), expected.getstate())
        self.assertEqual(self.state["haunt"]["identities"], identities)
        self.assertEqual(self.state["entities"], entities)
        self.assertEqual(result, dict(message="已完成私密暗标记交易"))

    def test_give_and_transfer_allow_unequal_and_empty_hands_without_rng(self):
        before, rng_before = deepcopy(self.state), self.rng.getstate()
        a = self.trade(operation="give", token_id=1, other_player_id="p1")
        b = self.trade(operation="transfer", token_id=2, other_player_id="p1")
        self.assertEqual(self.state["haunt"]["secret_tokens"]["p0"], [])
        self.assertEqual(self.state["haunt"]["secret_tokens"]["p1"], [3, 4, 1, 2])
        self.assertEqual(private_markers_view(self.state, "p0"), dict(hand=[], can_trade=False))
        self.assertEqual(self.rng.getstate(), rng_before)
        self.assertEqual(a, b)
        self.state["haunt"]["secret_tokens"] = before["haunt"]["secret_tokens"]
        self.assertEqual(self.state, before)

    def test_trade_allows_preparation_off_turn_and_any_identity_without_changing_it(self):
        self.state["haunt"]["subphase"] = "haunt_setup"
        self.state["turn"]["player_id"] = "p2"
        self.state["haunt"]["identities"] = {pid: "survivor" for pid in self.state["seat_order"]}
        identities = deepcopy(self.state["haunt"]["identities"])
        self.trade(operation="give", token_id=1, other_player_id="p1")
        self.assertEqual(self.state["haunt"]["identities"], identities)

    def test_other_hands_cannot_be_targeted_or_probed_by_number(self):
        for payload in (
                dict(operation="give", token_id=3, other_player_id="p1"),
                dict(operation="exchange", token_id=3, other_player_id="p1"),
                dict(operation="exchange", token_id=1, other_player_id="p1", other_token_id=3),
                dict(operation="exchange", other_player_id="p1", target_token_id=3),
                dict(operation="give", token_id=True, other_player_id="p1"),
                dict(operation="give", token_id="1", other_player_id="p1"),
                dict(operation="give", other_player_id="p1"),
                dict(operation="exchange", token_id=None, other_player_id="p1")):
            with self.subTest(payload=payload):
                self.deny_unchanged(self.trade, **payload)

    def test_reject_self_unknown_spectator_and_empty_trade_atomically(self):
        self.go("observer", "join", nickname="Observer", recovery_code="observer-code")
        for target in ("p0", None, "missing", "observer", []):
            self.deny_unchanged(self.trade, operation="exchange", other_player_id=target)
        self.state["haunt"]["secret_tokens"] = {"p0": [1, 2, 3, 4], "p1": [], "p2": [5, 6]}
        self.deny_unchanged(self.trade, operation="exchange", other_player_id="p1")
        self.deny_unchanged(self.trade, actor="p1", operation="exchange", other_player_id="p0")

    def test_malformed_private_pool_fails_without_rng_or_state_changes(self):
        self.state["haunt"]["secret_tokens"]["p2"] = [5, 5]
        self.deny_unchanged(self.trade, operation="exchange", other_player_id="p1")

    def test_op_alias_and_conflicting_alias_rejection(self):
        self.badge(op="add", entity_id=self.eid(), kind="serum")
        self.trade(op="give", token_id=1, other_player_id="p1")
        self.deny_unchanged(self.trade, operation="give", op="exchange", token_id=2, other_player_id="p1")


if __name__ == "__main__":
    unittest.main()
