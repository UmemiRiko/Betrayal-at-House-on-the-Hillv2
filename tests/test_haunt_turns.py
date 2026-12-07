"""Chapter turn exceptions, using a real seeded table without identity actions."""
import random
from tempfile import TemporaryDirectory
import unittest

from main.catalog import Catalog
from main.game_store import GameStore
from main.seats import advance, has_monster_turn, retains_explorer_turn, turn_participants
from tests.test_feedback import seed


CATALOG = Catalog()


class HauntTurnsTest(unittest.TestCase):
    def table(self, number=26, count=3):
        temp = TemporaryDirectory(prefix="haunt-turns-test-")
        self.addCleanup(temp.cleanup)
        store = GameStore(CATALOG, temp.name, random.Random(33))
        seed(store, count)
        state = store.state
        # Lobby seating is shuffled; use a fixed ring to make turn assertions explicit.
        state["seat_order"] = [f"p{i}" for i in range(count)]
        for index, pid in enumerate(state["seat_order"], 1):
            state["players"][pid]["seat_no"] = index
        state["phase"] = "haunt"
        state["haunt"].update(number=number, subphase="active", revealer_player_id="p0",
                              identities={pid: "traitor" if pid == "p0" else "survivor"
                                          for pid in state["seat_order"]},
                              revealed=["p0"], death_turns={})
        state["turn"].update(player_id="p0", stage="explorer", number=1,
                             monster_anchor_player_id=None, round_number=1, round_completed=[])
        return state

    def kill(self, state, pid):
        state["entities"][state["players"][pid]["entity_id"]]["status"] = "dead"

    def monster(self, state, owner, source="traitor_monster", status="alive"):
        key = "test-monster-" + str(len(state["entities"]))
        state["entities"][key] = dict(kind="monster", status=status,
                                      controller_player_ids=[owner], source=source)
        return state["entities"][key]

    def assert_turn(self, state, pid, stage, number=None):
        self.assertEqual((state["turn"]["player_id"], state["turn"]["stage"]), (pid, stage))
        if number is not None:
            self.assertEqual(state["turn"]["number"], number)

    def test_ordinary_three_and_eight_player_rounds(self):
        for count in (3, 8):
            for phase in ("exploration", "haunt"):
                with self.subTest(count=count, phase=phase):
                    state = self.table(count=count)
                    state["phase"] = phase
                    self.assertEqual(turn_participants(state), state["seat_order"])
                    for step in range(2 * count):
                        self.assert_turn(state, f"p{step % count}", "explorer", step + 1)
                        self.assertEqual(state["turn"]["round_number"], step // count + 1)
                        advance(state)
                    self.assert_turn(state, "p0", "explorer", 2 * count + 1)
                    self.assertEqual(state["turn"]["round_number"], 3)

    def test_ordinary_dead_seats_skip_but_living_monsters_keep_owner(self):
        state = self.table()
        self.kill(state, "p1")
        self.assertEqual(turn_participants(state), ["p0", "p2"])
        advance(state)
        self.assert_turn(state, "p2", "explorer", 2)
        advance(state)
        self.assertEqual(state["turn"]["round_number"], 2)
        creature = self.monster(state, "p1", status="stunned")
        advance(state)
        self.assert_turn(state, "p1", "monster", 4)
        creature["status"] = "dead"
        self.assertNotIn("p1", turn_participants(state))

    def test_monster_stage_counts_once_per_player_round(self):
        for count in (3, 8):
            with self.subTest(count=count):
                state = self.table(count=count)
                self.monster(state, "p0")
                advance(state)
                self.assert_turn(state, "p0", "monster", 1)
                self.assertEqual(state["turn"]["round_completed"], [])
                advance(state)
                self.assert_turn(state, "p1", "explorer", 2)
                self.assertEqual(state["turn"]["round_completed"], ["p0"])
                for _ in range(count - 1):
                    advance(state)
                self.assert_turn(state, "p0", "explorer", count + 1)
                self.assertEqual(state["turn"]["round_number"], 2)

    def test_21_dead_hero_keeps_explorer_until_converted(self):
        state = self.table(21)
        self.kill(state, "p1")
        self.assertTrue(retains_explorer_turn(state, "p1"))
        advance(state)
        self.assert_turn(state, "p1", "explorer", 2)
        state["haunt"]["identities"]["p1"] = "traitor"
        self.assertNotIn("p1", turn_participants(state))
        self.monster(state, "p1")
        self.assertIn("p1", turn_participants(state))
        advance(state)
        self.assert_turn(state, "p1", "monster", 2)

    def test_22_and_44_dead_traitor_still_resolves_each_explorer_turn(self):
        for number in (22, 44):
            with self.subTest(number=number):
                state = self.table(number)
                self.kill(state, "p0")
                self.kill(state, "p2")
                self.assertEqual(turn_participants(state), ["p0", "p1"])
                advance(state)
                self.assert_turn(state, "p1", "explorer", 2)
                advance(state)
                self.assert_turn(state, "p0", "explorer", 3)
                self.assertEqual(state["turn"]["round_number"], 2)

    def test_special_retention_does_not_apply_outside_haunt(self):
        for number in (21, 22, 33, 44):
            with self.subTest(number=number):
                state = self.table(number)
                state["phase"] = "exploration"
                self.kill(state, "p0")
                self.kill(state, "p1")
                self.assertEqual(turn_participants(state), ["p2"])

    def test_33_summoner_waits_until_next_own_turn_after_dying(self):
        state = self.table(33)
        self.monster(state, "p0")
        self.kill(state, "p0")
        state["haunt"]["death_turns"]["p0"] = 1
        advance(state)
        self.assert_turn(state, "p1", "explorer", 2)
        advance(state)
        advance(state)
        self.assert_turn(state, "p0", "explorer", 4)
        self.assertEqual(state["turn"]["round_number"], 2)
        advance(state)
        self.assert_turn(state, "p0", "monster", 4)
        advance(state)
        self.assert_turn(state, "p1", "explorer", 5)

    def test_33_dead_traitor_retained_before_elder_creation(self):
        state = self.table(33)
        self.kill(state, "p0")
        state["haunt"]["death_turns"]["p0"] = 1
        for _ in range(3):
            advance(state)
        self.assert_turn(state, "p0", "explorer", 4)
        self.monster(state, "p0")
        advance(state)
        self.assert_turn(state, "p0", "monster", 4)

    def test_33_only_current_death_suppresses_monsters(self):
        state = self.table(33)
        self.kill(state, "p0")
        self.monster(state, "p0")
        state["turn"]["number"] = 5
        state["haunt"]["death_turns"]["p0"] = 2
        advance(state)
        self.assert_turn(state, "p0", "monster", 5)

    def test_27_original_traitor_gets_empty_monster_stage_not_converts(self):
        state = self.table(27)
        state["haunt"].update(initial_traitor_player_id="p0", revealed=["p0", "p1"])
        state["haunt"]["identities"]["p1"] = "traitor"
        self.assertTrue(has_monster_turn(state, "p0"))
        self.assertFalse(has_monster_turn(state, "p1"))
        advance(state)
        self.assert_turn(state, "p0", "monster", 1)
        advance(state)
        self.assert_turn(state, "p1", "explorer", 2)
        advance(state)
        self.assert_turn(state, "p2", "explorer", 3)
        advance(state)
        self.assertEqual(state["turn"]["round_number"], 2)

    def test_27_legacy_fallback_and_explicit_original_precedence(self):
        state = self.table(27)
        state["haunt"]["revealed"] = ["p1", "p0"]
        self.assertTrue(has_monster_turn(state, "p1"))
        self.assertFalse(has_monster_turn(state, "p0"))
        state["haunt"]["initial_traitor_player_id"] = "p0"
        self.assertTrue(has_monster_turn(state, "p0"))
        self.assertFalse(has_monster_turn(state, "p1"))
        self.kill(state, "p0")
        self.assertIn("p0", turn_participants(state))
        advance(state)
        self.assert_turn(state, "p0", "monster", 1)

    def test_12_twins_share_revealer_stage_not_controller_seat(self):
        state = self.table(12)
        self.monster(state, "p1", source="twin")
        self.assertTrue(has_monster_turn(state, "p0"))
        self.assertFalse(has_monster_turn(state, "p1"))
        advance(state)
        self.assert_turn(state, "p0", "monster", 1)
        advance(state)
        self.assert_turn(state, "p1", "explorer", 2)
        advance(state)
        self.assert_turn(state, "p2", "explorer", 3)

    def test_12_dead_revealer_keeps_stage_dead_twin_owner_does_not(self):
        state = self.table(12)
        self.kill(state, "p0")
        self.kill(state, "p1")
        twin = self.monster(state, "p1", source="twin")
        self.assertEqual(turn_participants(state), ["p0", "p2"])
        advance(state)
        self.assert_turn(state, "p0", "monster", 1)
        advance(state)
        self.assert_turn(state, "p2", "explorer", 2)
        advance(state)
        self.assert_turn(state, "p0", "monster", 3)
        self.assertEqual(state["turn"]["round_number"], 2)
        twin["status"] = "dead"
        self.assertTrue(has_monster_turn(state, "p0"))

    def test_12_non_twin_monsters_and_other_chapter_twins_still_use_owner(self):
        for number, source in ((12, "traitor_monster"), (26, "twin")):
            with self.subTest(number=number, source=source):
                state = self.table(number)
                self.kill(state, "p1")
                self.monster(state, "p1", source=source)
                self.assertTrue(has_monster_turn(state, "p1"))
                self.assertIn("p1", turn_participants(state))

    def test_43_pending_dead_player_skips_once_then_can_run_created_alien(self):
        state = self.table(43)
        self.kill(state, "p1")
        transition = dict(skipped_turn=None, completed=False, cancelled=False)
        state["haunt"]["alien_transitions"] = {"p1": transition}
        advance(state)
        self.assert_turn(state, "p1", "explorer", 2)
        self.monster(state, "p1")
        advance(state)
        self.assertEqual(transition["skipped_turn"], 2)
        self.assertFalse(transition["completed"])
        self.assert_turn(state, "p2", "explorer", 3)
        advance(state)
        self.assertEqual(state["turn"]["round_number"], 2)
        advance(state)
        self.assert_turn(state, "p1", "explorer", 5)
        transition["completed"] = True
        advance(state)
        self.assert_turn(state, "p1", "monster", 5)
        self.assertEqual(transition["skipped_turn"], 2)

    def test_43_second_pending_turn_does_not_complete_or_create_alien(self):
        state = self.table(43)
        self.kill(state, "p1")
        transition = dict(skipped_turn=1, completed=False, cancelled=False)
        state["haunt"]["alien_transitions"] = {"p1": transition}
        advance(state)
        self.assert_turn(state, "p1", "explorer", 2)
        advance(state)
        self.assert_turn(state, "p2", "explorer", 3)
        self.assertFalse(transition["completed"])
        self.assertEqual(transition["skipped_turn"], 1)
        self.assertEqual(len(state["entities"]), 3)
        self.assertIn("p1", turn_participants(state))

    def test_43_completed_cancelled_and_missing_pending_do_not_retain_dead(self):
        for transition in (None, dict(skipped_turn=None, completed=True, cancelled=False),
                           dict(skipped_turn=None, completed=False, cancelled=True)):
            with self.subTest(transition=transition):
                state = self.table(43)
                self.kill(state, "p1")
                state["haunt"]["alien_transitions"] = {} if transition is None else {"p1": transition}
                self.assertNotIn("p1", turn_participants(state))
                advance(state)
                self.assert_turn(state, "p2", "explorer", 2)

    def test_43_live_player_does_not_consume_pending_skip(self):
        state = self.table(43)
        transition = dict(skipped_turn=None, completed=False, cancelled=False)
        state["haunt"]["alien_transitions"] = {"p0": transition}
        self.monster(state, "p0")
        advance(state)
        self.assert_turn(state, "p0", "monster", 1)
        self.assertIsNone(transition["skipped_turn"])


if __name__ == "__main__":
    unittest.main()
