"""Contract tests for dragging an intermediate-weight node with endpoint locks."""

import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from glyphsplice.design.project import COORD_LIMIT, SAMPLE, load, save
from glyphsplice.design.shape_edit import ShapeEditError, drag_handle, drag_node
from glyphsplice.instance import Instance
from glyphsplice.proof import layout
from glyphsplice.proofing import vector as export


def counter_west(project, master=None):
    glyph = project.glyphs["O"]
    if master is None:
        return (glyph, glyph.masters["Light"].contours[1].nodes[1].point,
                glyph.masters["Heavy"].contours[1].nodes[1].point)
    return glyph.masters[master].contours[1].nodes[1].point


def glyph_data(data, key):
    return next(glyph for glyph in data["glyphs"] if glyph["key"] == key)


class IntermediateDragTests(unittest.TestCase):
    def setUp(self):
        self.project = load(SAMPLE)
        self.weight = 0.4
        self.current = Instance(self.project, self.weight).resolve("O").contours[1].nodes[1].point
        self.target = (120.0, self.current[1])  # widen the 40% counter to the left

    def instance_west(self, project, weight=0.4):
        return Instance(project, weight).resolve("O").contours[1].nodes[1].point

    def test_drag_without_locks_matches_offset_on_both_endpoints(self):
        light_before, heavy_before = counter_west(self.project)[1:]
        outcome = drag_node(self.project, "O", "counter", "west", self.weight, self.target)
        self.assertEqual(outcome.kind, "point")
        light_after, heavy_after = counter_west(self.project)[1:]
        delta = (self.target[0] - self.current[0], self.target[1] - self.current[1])
        self.assertAlmostEqual(light_after[0], light_before[0] + delta[0], places=9)
        self.assertAlmostEqual(light_after[1], light_before[1] + delta[1], places=9)
        self.assertAlmostEqual(heavy_after[0], heavy_before[0] + delta[0], places=9)
        self.assertAlmostEqual(heavy_after[1], heavy_before[1] + delta[1], places=9)
        reached = self.instance_west(self.project)
        self.assertAlmostEqual(reached[0], self.target[0], places=9)
        self.assertAlmostEqual(reached[1], self.target[1], places=9)
        self.assertIn("both endpoint masters", outcome.message)

    def test_light_locked_keeps_light_and_heavy_absorbs_delta(self):
        snapshot = copy.deepcopy(self.project.to_data())
        light_before = counter_west(self.project, "Light")
        outcome = drag_node(self.project, "O", "counter", "west", self.weight,
                            self.target, locks=("Light",))
        self.assertEqual(outcome.locks, ("Light",))
        self.assertEqual(len(outcome.writes), 1)
        self.assertEqual(outcome.writes[0].master, "Heavy")
        # The locked endpoint glyph is unchanged in the serialized document.
        self.assertEqual(counter_west(self.project, "Light"), light_before)
        self.assertEqual(glyph_data(self.project.to_data(), "O")["masters"]["Light"],
                         glyph_data(snapshot, "O")["masters"]["Light"])
        heavy_after = counter_west(self.project, "Heavy")
        delta_x = self.target[0] - self.current[0]
        self.assertAlmostEqual(heavy_after[0], 175.0 + delta_x / self.weight, places=9)
        self.assertAlmostEqual(self.instance_west(self.project)[0], self.target[0], places=9)
        self.assertIn("Light stayed locked", outcome.message)

    def test_heavy_locked_keeps_heavy_and_light_absorbs_delta(self):
        heavy_before = counter_west(self.project, "Heavy")
        drag_node(self.project, "O", "counter", "west", self.weight,
                  self.target, locks=("Heavy",))
        self.assertEqual(counter_west(self.project, "Heavy"), heavy_before)
        light_after = counter_west(self.project, "Light")
        delta_x = self.target[0] - self.current[0]
        self.assertAlmostEqual(light_after[0], 129.0 + delta_x / (1 - self.weight), places=9)
        self.assertAlmostEqual(self.instance_west(self.project)[0], self.target[0], places=9)

    def test_both_endpoints_locked_refuses_and_preserves_project(self):
        before = self.project.to_data()
        with self.assertRaises(ShapeEditError) as caught:
            drag_node(self.project, "O", "counter", "west", self.weight,
                      self.target, locks=("Light", "Heavy"))
        self.assertEqual(caught.exception.code, "both-locked")
        self.assertIn("locked", str(caught.exception))
        self.assertEqual(self.project.to_data(), before)
        self.assertAlmostEqual(self.instance_west(self.project)[0], self.current[0], places=9)

    def test_target_outside_editable_range_refuses_atomically(self):
        before = self.project.to_data()
        with self.assertRaises(ShapeEditError) as caught:
            drag_node(self.project, "O", "counter", "west", self.weight,
                      (COORD_LIMIT + 1, 356.8), locks=("Light",))
        self.assertEqual(caught.exception.code, "range")
        self.assertIn("range", str(caught.exception).lower())
        self.assertEqual(self.project.to_data(), before)

    def test_amplified_writeback_outside_range_refuses_atomically(self):
        # Target itself is legal, but the inverse solve at a near-end weight
        # pushes the free endpoint past COORD_LIMIT.
        before = self.project.to_data()
        with self.assertRaises(ShapeEditError) as caught:
            drag_node(self.project, "O", "counter", "west", 0.001,
                      (2_000.0, 354.0), locks=("Light",))
        self.assertEqual(caught.exception.code, "range")
        self.assertEqual(self.project.to_data(), before)

    def test_bad_arguments_are_reported_without_mutation(self):
        before = self.project.to_data()
        for kwargs in (
            dict(glyph_key="Missing", contour_key="counter", node_key="west",
                 weight=0.4, target=self.target),
            dict(glyph_key="O", contour_key="missing", node_key="west",
                 weight=0.4, target=self.target),
            dict(glyph_key="O", contour_key="counter", node_key="missing",
                 weight=0.4, target=self.target),
            dict(glyph_key="O", contour_key="counter", node_key="west",
                 weight=1.4, target=self.target),
            dict(glyph_key="O", contour_key="counter", node_key="west",
                 weight=0.4, target=(1,)),
            dict(glyph_key="O", contour_key="counter", node_key="west",
                 weight=0.4, target=self.target, locks=("Middle",)),
        ):
            with self.assertRaises(ShapeEditError):
                drag_node(self.project, **kwargs)
        self.assertEqual(self.project.to_data(), before)

    def test_endpoint_weight_direct_edit_honours_lock(self):
        # At weight 0 the instance IS the Light master.
        drag_node(self.project, "O", "counter", "west", 0.0, (133.0, 354.0))
        self.assertEqual(counter_west(self.project, "Light"), (133.0, 354.0))
        with self.assertRaises(ShapeEditError) as caught:
            drag_node(self.project, "O", "counter", "west", 0.0, (134.0, 354.0),
                      locks=("Light",))
        self.assertEqual(caught.exception.code, "endpoint-locked")
        self.assertEqual(counter_west(self.project, "Light"), (133.0, 354.0))
        with self.assertRaises(ShapeEditError):
            drag_node(self.project, "O", "counter", "west", 1.0, (0, 0), locks=("Heavy",))

    def test_handle_drag_write_backs_control_vectors(self):
        # Drag the west node's outgoing handle vector with Light locked.
        node = self.project.glyphs["O"].masters["Heavy"].contours[1].nodes[1]
        original_vector = node.outgoing
        desired_vector = (original_vector[0] - 40.0, original_vector[1])
        outcome = drag_handle(self.project, "O", "counter", "west", "outgoing",
                              0.4, desired_vector, locks=("Light",))
        self.assertEqual(outcome.kind, "outgoing")
        heavy_node = self.project.glyphs["O"].masters["Heavy"].contours[1].nodes[1]
        light_node = self.project.glyphs["O"].masters["Light"].contours[1].nodes[1]
        self.assertEqual(light_node.outgoing, (0.0, -157.0))  # Light untouched
        delta = (desired_vector[0] - (0.6 * light_node.outgoing[0]
                                      + 0.4 * original_vector[0]), 0.0)
        self.assertAlmostEqual(heavy_node.outgoing[0],
                               original_vector[0] + delta[0] / 0.4, places=9)
        with self.assertRaises(ShapeEditError):
            drag_handle(self.project, "O", "counter", "west", "sideways", 0.4,
                        desired_vector)

    def test_correction_survives_save_reopen_and_feeds_proof_and_svg(self):
        drag_node(self.project, "O", "counter", "west", 0.4, self.target,
                  locks=("Light",))
        with TemporaryDirectory() as directory:
            path = Path(directory) / "o-corrected.json"
            save(self.project, path)
            raw = json.loads(path.read_text(encoding="utf-8"))
            # Standard format 1 with both masters retained; the fix is master data.
            self.assertEqual(raw["format"], 1)
            self.assertEqual(raw["masters"], ["Light", "Heavy"])
            self.assertIn("106.5", path.read_text(encoding="utf-8"))

            reopened = load(path)
            reached = self.instance_west(reopened)
            self.assertAlmostEqual(reached[0], self.target[0], places=9)
            proof = layout(Instance(reopened, 0.4), "O")
            placement = proof.placements[0]
            self.assertIsNone(placement.problem)
            self.assertAlmostEqual(placement.shape.contours[1].nodes[1].point[0],
                                   self.target[0], places=9)
            svg = export.svg(proof)
            self.assertIn('data-weight="0.4"', svg)
            # The dragged west node is a cubic endpoint at x=120 in glyph units.
            self.assertIn("120 -356.8", svg)

    def test_unrelated_glyphs_are_untouched_by_writeback(self):
        before = self.project.to_data()
        drag_node(self.project, "O", "counter", "west", 0.4, self.target,
                  locks=("Light",))
        after = self.project.to_data()
        self.assertNotEqual(before, after)
        self.assertEqual([g for g in before["glyphs"] if g["key"] != "O"],
                         [g for g in after["glyphs"] if g["key"] != "O"])


if __name__ == "__main__":
    unittest.main()
