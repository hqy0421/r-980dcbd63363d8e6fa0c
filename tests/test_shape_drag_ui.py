"""Studio-level coverage for the intermediate drag gesture.

The model contract lives in test_shape_edit.py; these tests drive the real
Tk editor through its canvas handlers.  They skip on machines without a
display (the press-room walkthrough is run under Xvfb in CI).
"""

from types import SimpleNamespace
import unittest

try:
    import tkinter as tk
except ImportError:  # pragma: no cover
    tk = None

from glyphsplice.design.project import SAMPLE, load
from glyphsplice.desktop.studio import Studio
from glyphsplice.instance import Instance


@unittest.skipIf(tk is None, "Tkinter is unavailable")
class ShapeDragUiTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError:
            self.skipTest("No Tk display available")
        self.root.report_callback_exception = lambda _, exc, __: (_ for _ in ()).throw(exc)
        self.studio = Studio(self.root, load(SAMPLE), None)
        self.root.update_idletasks()
        self.root.update()
        self.studio.glyph_key.set("O")
        self.studio.select_glyph()
        self.studio.set_weight(0.4)
        self.root.update()

    def tearDown(self):
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def _drag(self, identity, target_design):
        ox, oy, scale = self.studio.transform()
        px, py = self.studio.handles[identity]
        tx = ox + target_design[0] * scale
        ty = oy - target_design[1] * scale
        self.studio.pick_point(SimpleNamespace(x=px, y=py))
        self.studio.finish_drag(SimpleNamespace(x=tx, y=ty))
        self.root.update()

    def test_canvas_drag_with_one_lock_writes_back_and_refreshes_proof(self):
        current = Instance(self.studio.project, 0.4).resolve("O").contours[1].nodes[1].point
        target = (120.0, current[1])
        self.studio.set_endpoint_lock("Light", True)
        self._drag(("node", 1, 1), target)
        west = Instance(self.studio.project, 0.4).resolve("O").contours[1].nodes[1].point
        self.assertAlmostEqual(west[0], target[0], places=9)
        self.assertEqual(
            self.studio.project.glyphs["O"].masters["Light"].contours[1].nodes[1].point,
            (129.0, 354.0))
        self.assertIn("stayed locked", self.studio.status.get())
        # The live proof canvas state used by Export SVG follows the edit.
        self.studio.refresh_proof()
        proof_o = next(p for p in self.studio.proof.placements if p.key == "O")
        self.assertAlmostEqual(proof_o.shape.contours[1].nodes[1].point[0], 120.0, places=9)

    def test_both_locks_refuse_through_the_canvas_and_keep_original(self):
        before = self.studio.project.to_data()
        self.studio.set_endpoint_lock("Light", True)
        self.studio.set_endpoint_lock("Heavy", True)
        self._drag(("node", 1, 1), (108.0, 356.8))
        self.assertEqual(self.studio.project.to_data(), before)
        self.assertIn("Both weight endpoints", self.studio.status.get())
        self.assertTrue(self.studio.selection.cget("text").startswith("Not applied:"))

    def test_scriptable_hook_applies_correction_without_canvas(self):
        outcome = self.studio.edit_intermediate_node(
            "O", "counter", "west", 0.4, (132.0, 356.8), locks=("Heavy",))
        self.assertEqual(outcome.writes[0].master, "Light")
        west = Instance(self.studio.project, 0.4).resolve("O").contours[1].nodes[1].point
        self.assertAlmostEqual(west[0], 132.0, places=9)
        self.assertTrue(self.studio.dirty)


if __name__ == "__main__":
    unittest.main()
