"""Haunt 50's authorised finite pool, independently of UI integration."""
from copy import deepcopy
import random
from tempfile import TemporaryDirectory
import unittest

from main.catalog import Catalog
from main.errors import GameError
from main.game_store import GameStore
from main.haunt_tools import initialise_haunt_tools, random_pool_view, apply_random_pool
from main.state import validate_state
from tests.test_feedback import seed


CATALOG = Catalog()


class HauntRandomTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory(prefix="haunt-random-test-")
        self.addCleanup(self.temp.cleanup)
        self.store = GameStore(CATALOG, self.temp.name, random.Random(50))
        self.go = seed(self.store)
        self.go("p0", "force_haunt", number=50, revealer_player_id="p1", confirm=True)
        for pid in self.store.state["seat_order"]:
            self.go(pid, "ready")
        self.go("p0", "set_turn", player_id="p1", stage="explorer")
        self.rng = random.Random(7150)

    @property
    def state(self):
        return self.store.state

    def use(self, actor="p1", **payload):
        return apply_random_pool(self.state, actor, payload, CATALOG, self.rng)

    def deny_unchanged(self, actor="p1", **payload):
        before, rng_before = deepcopy(self.state), self.rng.getstate()
        with self.assertRaises(GameError):
            self.use(actor, **payload)
        self.assertEqual(self.state, before)
        self.assertEqual(self.rng.getstate(), rng_before)

    def remove_pool(self):
        self.state["haunt"].pop("random_pool", None)

    def test_initialisation_has_all_values_and_does_not_shuffle_or_reset(self):
        self.remove_pool()
        initialise_haunt_tools(self.state, CATALOG)
        pool = self.state["haunt"]["random_pool"]
        self.assertEqual(pool, dict(remaining=list(range(1, 21)), drawn=[], excluded=[]))
        self.use(operation="draw", count=2)
        before = deepcopy(self.state)
        initialise_haunt_tools(self.state, CATALOG)
        self.assertEqual(self.state, before)
        validate_state(self.state, CATALOG)

    def test_other_haunts_are_not_initialised_or_exposed(self):
        self.remove_pool()
        self.state["haunt"]["number"] = 49
        before = deepcopy(self.state)
        initialise_haunt_tools(self.state, CATALOG)
        self.assertIsNone(random_pool_view(self.state, CATALOG, "p1"))
        self.assertEqual(self.state, before)
        self.deny_unchanged(operation="draw", count=1)

    def test_legacy_view_is_public_whitelisted_and_has_no_side_effects(self):
        self.remove_pool()
        before = deepcopy(self.state)
        views = [random_pool_view(self.state, CATALOG, viewer) for viewer in (None, "p0", "p1", "observer")]
        self.assertTrue(all(view == views[0] for view in views))
        view = views[0]
        self.assertEqual(set(view), {"label", "remaining_count", "drawn", "excluded"})
        self.assertEqual(view["remaining_count"], 20)
        self.assertIn("首次使用", view["label"])
        self.assertEqual(self.state, before)

    def test_draw_matches_rng_sample_and_records_player_and_turn(self):
        self.remove_pool()
        expected = random.Random(7150).sample(list(range(1, 21)), 2)
        self.state["turn"]["number"] = 7
        result = self.use(operation="draw", count=2)
        self.assertEqual(result["numbers"], expected)
        self.assertEqual(set(result), {"message", "numbers"})
        self.assertEqual(self.state["haunt"]["random_pool"]["drawn"],
                         [dict(number=n, player_id="p1", turn=7) for n in expected])
        self.assertEqual(random_pool_view(self.state, CATALOG, None)["remaining_count"], 18)

    def test_view_mutation_cannot_change_saved_pool(self):
        self.use(operation="draw", count=1)
        self.use("p0", operation="exclude", values=[self.state["haunt"]["random_pool"]["remaining"][0]])
        before = deepcopy(self.state)
        view = random_pool_view(self.state, CATALOG, None)
        view["drawn"][0]["number"] = 999
        view["excluded"].append(999)
        self.assertEqual(self.state, before)

    def test_unique_until_exhaustion_and_no_implicit_reset(self):
        numbers = []
        for _ in range(10):
            numbers.extend(self.use(operation="draw", count=2)["numbers"])
        self.assertEqual(sorted(numbers), list(range(1, 21)))
        self.assertEqual(len(set(numbers)), 20)
        self.assertEqual(random_pool_view(self.state, CATALOG, None)["remaining_count"], 0)
        self.deny_unchanged(operation="draw", count=1)
        initialise_haunt_tools(self.state, CATALOG)
        self.assertEqual(random_pool_view(self.state, CATALOG, None)["remaining_count"], 0)

    def test_two_draws_are_atomic_when_only_one_remains(self):
        self.remove_pool()
        self.use("p0", operation="exclude", values=list(range(1, 20)))
        self.deny_unchanged(operation="draw", count=2)
        self.assertEqual(self.use(operation="draw", count=1)["numbers"], [20])

    def test_denies_preparation_other_turn_monster_turn_and_dead_player(self):
        for subphase, actor, stage, status in [
                ("haunt_setup", "p1", "explorer", "alive"),
                ("active", "p0", "explorer", "alive"),
                ("active", "p1", "monster", "alive"),
                ("active", "p1", "explorer", "dead")]:
            with self.subTest(subphase=subphase, actor=actor, stage=stage, status=status):
                self.state["haunt"]["subphase"] = subphase
                self.state["turn"].update(player_id=actor, stage=stage)
                self.state["entities"][self.state["players"]["p1"]["entity_id"]]["status"] = status
                self.remove_pool()
                self.deny_unchanged(operation="draw", count=1)

    def test_denies_spectators_unknown_players_wrong_phase_and_reset(self):
        self.go("observer", "join", nickname="Observer", recovery_code="observer-code")
        self.assertTrue(self.state["players"]["observer"]["spectator"])
        self.deny_unchanged("observer", operation="draw", count=1)
        self.deny_unchanged("unknown", operation="draw", count=1)
        self.deny_unchanged(operation="reset")
        for phase in ("exploration", "finished", "lobby"):
            self.state["phase"] = phase
            self.deny_unchanged(operation="draw", count=1)

    def test_invalid_count_is_rejected_without_legacy_initialisation(self):
        self.remove_pool()
        for count in (0, 3, -1, True, 1.0, "2", None):
            with self.subTest(count=count):
                self.deny_unchanged(operation="draw", count=count)

    def test_only_host_or_revealer_can_exclude_even_off_turn(self):
        self.remove_pool()
        self.deny_unchanged("p2", operation="exclude", values=[1])
        self.use("p0", operation="exclude", values=[2, 1])
        self.assertEqual(self.state["haunt"]["random_pool"]["excluded"], [1, 2])
        self.state["turn"]["player_id"] = "p2"
        self.use("p1", operation="exclude", values=[3])
        self.assertEqual(self.state["haunt"]["random_pool"]["excluded"], [1, 2, 3])
        self.assertEqual(self.state["haunt"]["random_pool"]["drawn"], [])

    def test_exclusion_can_correct_old_save_before_ready(self):
        self.remove_pool()
        self.state["haunt"]["subphase"] = "haunt_setup"
        self.use("p1", operation="exclude", values=[1, 8, 20])
        self.assertEqual(random_pool_view(self.state, CATALOG, None)["remaining_count"], 17)

    def test_exclusion_validates_whole_list_and_never_returns_values(self):
        self.remove_pool()
        for values in ([], [1, 1], [0], [21], [True], [1.0], ["1"], None, "1"):
            with self.subTest(values=values):
                self.deny_unchanged("p0", operation="exclude", values=values)
        number = self.use(operation="draw", count=1)["numbers"][0]
        self.deny_unchanged("p0", operation="exclude", values=[number])
        self.use("p0", operation="exclude", values=[self.state["haunt"]["random_pool"]["remaining"][0]])
        excluded = self.state["haunt"]["random_pool"]["excluded"][0]
        self.deny_unchanged("p0", operation="exclude", values=[excluded])

    def test_excluding_everything_exhausts_without_drawing(self):
        self.remove_pool()
        result = self.use("p0", operation="exclude", values=list(range(1, 21)))
        self.assertEqual(result["numbers"], list(range(1, 21)))
        self.assertEqual(self.state["haunt"]["random_pool"]["drawn"], [])
        self.deny_unchanged(operation="draw", count=1)

    def test_pool_and_history_survive_disk_restart(self):
        first = self.use(operation="draw", count=2)["numbers"]
        excluded = self.state["haunt"]["random_pool"]["remaining"][:2]
        self.use("p0", operation="exclude", values=excluded)
        before = deepcopy(self.state["haunt"]["random_pool"])
        self.store._save(self.state)
        restored = GameStore(CATALOG, self.temp.name, random.Random(21))
        self.assertEqual(restored.state["haunt"]["random_pool"], before)
        next_numbers = apply_random_pool(restored.state, "p1", dict(operation="draw", count=2),
                                         CATALOG, random.Random(21))["numbers"]
        self.assertTrue(set(next_numbers).isdisjoint(first + excluded))
        validate_state(restored.state, CATALOG)

    def test_legacy_disk_restart_stays_lazy_until_valid_first_use(self):
        self.remove_pool()
        self.store._save(self.state)
        restored = GameStore(CATALOG, self.temp.name, random.Random(12))
        self.assertNotIn("random_pool", restored.state["haunt"])
        random_pool_view(restored.state, CATALOG, None)
        self.assertNotIn("random_pool", restored.state["haunt"])
        apply_random_pool(restored.state, "p1", dict(operation="draw", count=1), CATALOG, self.rng)
        self.assertEqual(len(restored.state["haunt"]["random_pool"]["remaining"]), 19)

    def test_invalid_saved_pool_is_not_silently_rebuilt(self):
        initialise_haunt_tools(self.state, CATALOG)
        self.state["haunt"]["random_pool"]["remaining"][-1] = 1
        self.deny_unchanged(operation="draw", count=1)
        with self.assertRaises(GameError):
            initialise_haunt_tools(self.state, CATALOG)


if __name__ == "__main__":
    unittest.main()
