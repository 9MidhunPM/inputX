"""Use a moving Survival fixture with the exact same oak throughout harvest."""
import unittest

from ix.desktop import Fault
from ix.harvest import collect
from tests.test_harvest import Grove


class GrassAtTrunk(unittest.TestCase):
    def test_diagonal_crown_approach_lines_up_before_testing_protected_leaves(self):
        game = Grove()
        game.x, game.z = -2.5, 3.5
        game.tree.update(crown=True, aim=66.5, aimX=-1.5, aimZ=5.5)
        game.session.harvest_limit = 1
        def blocked_corner(view):
            if "safeBreak" in view and abs(game.x - .5) > .4:
                view.update(safeBreak=False, naturalLeaf=True, breakReason="attachment",
                            hit=dict(id="oak_leaves", x=-1, y=65, z=5, face="west"))
        game.disturb = blocked_corner
        collect(game.session, game, selector="nearest")
        self.assertEqual(game.session.plan_target, ("tree", (0, 64, 7)))
        self.assertEqual(game.broken, [("oak_log", 65)])
        self.assertFalse(game.held)

    def test_dry_grass_in_the_first_ray_does_not_block_the_wood_goal(self):
        for grass in ("short_dry_grass", "tall_dry_grass"):
            with self.subTest(grass=grass):
                game = Grove()
                game.session.harvest_limit = 1
                game.obstruction = dict(x=0, y=64, z=6, id=grass, face="north")
                collect(game.session, game, selector="nearest")
                self.assertEqual(game.broken, [(grass, 64), ("oak_log", 65)])
                self.assertEqual(game.counts[0], 1)
                self.assertFalse(game.held)

    def blocked_base(self, name="tall_grass", *, z=6, safe=True):
        game = Grove()
        game.session.harvest_limit = 3
        # The eye-level ray was clear. Looking down for the second log
        # exposes a plant between the player and the bottom of the trunk.
        def plant(view):
            if "safeBreak" in view and game.broken == [("oak_log", 65)]:
                view.update(hit=dict(x=0, y=64, z=z, id=name, face="north"), safeBreak=safe)
        game.disturb = plant
        return game

    def test_grass_occluding_only_the_lower_ray_preserves_the_selected_trunk(self):
        game = self.blocked_base()
        collect(game.session, game, selector="nearest")
        self.assertEqual(game.broken, [("oak_log", 65), ("tall_grass", 64),
                                       ("oak_log", 64), ("oak_log", 66)])
        self.assertEqual(game.session.plan_target, ("tree", (0, 64, 7)))
        self.assertEqual(game.counts[0], 3)
        self.assertFalse(game.held)

    def test_grass_clearance_cannot_break_other_blocks_or_skip_rechecks(self):
        for problem in ("sapling", "distant", "behind", "protected", "changed", "removed"):
            with self.subTest(problem=problem):
                game = self.blocked_base("oak_sapling" if problem == "sapling" else "fern",
                                         z={"distant": 4, "behind": 8}.get(problem, 6),
                                         safe=problem != "protected")
                if problem in ("changed", "removed"):
                    prior = game.disturb
                    samples = []
                    def change(view):
                        prior(view)
                        if "safeBreak" not in view or not game.broken:
                            return
                        samples.append(view["tick"])
                        if problem == "removed":
                            game.trunk.discard(64)
                        elif len(samples) == 2:
                            view["hit"]["id"] = "oak_sapling"
                    game.disturb = change
                with self.assertRaises(Fault):
                    collect(game.session, game, selector="nearest")
                self.assertEqual(game.broken, [("oak_log", 65)])
                game.session.report.assert_not_called()
                self.assertFalse(game.held)
