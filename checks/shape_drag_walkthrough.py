"""Exercise the intermediate-weight node drag with endpoint locks in the real Studio.

Run with a display (or xvfb-run):
    xvfb-run -a python3 -B checks/shape_drag_walkthrough.py
"""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import tkinter as tk
from xml.etree import ElementTree as ET

from glyphsplice.design.project import SAMPLE, load, save
from glyphsplice.desktop.studio import Studio
from glyphsplice.instance import Instance
from glyphsplice.proofing import vector as export


def event_xy(canvas, studio, design):
    ox, oy, scale = studio.transform()
    x, y = design
    return ox + x * scale, oy - y * scale


def drag_via_handlers(studio, identity, target_design):
    """Press the stored node pixel and release at the design target (precise)."""
    px, py = studio.handles[identity]
    tx, ty = event_xy(studio.outline, studio, target_design)
    studio.pick_point(SimpleNamespace(x=px, y=py))
    studio.finish_drag(SimpleNamespace(x=tx, y=ty))


def node_point(project, weight, contour=1, node=1, glyph="O"):
    return Instance(project, weight).resolve(glyph).contours[contour].nodes[node].point


def main():
    root = tk.Tk()
    root.report_callback_exception = lambda _, exception, __: (_ for _ in ()).throw(exception)
    try:
        studio = Studio(root, load(SAMPLE), None)
        root.update_idletasks()
        root.update()

        studio.glyph_key.set("O")
        studio.select_glyph()
        studio.set_weight(0.4)
        root.update()
        assert studio.weight.get() == 0.4
        assert studio.view_error is None, studio.view_error
        context_items = [studio.outline.itemcget(item, "text")
                         for item in studio.outline.find_all()
                         if studio.outline.type(item) == "text"]
        assert any("40%" in text and "O" in text for text in context_items), context_items

        west_identity = ("node", 1, 1)  # O / counter / west
        assert west_identity in studio.handles
        current = node_point(studio.project, 0.4)
        target = (120.0, current[1])

        # --- One endpoint locked (Light): Light must stay, Heavy writes back.
        studio.set_endpoint_lock("Light", True)
        assert studio.endpoint_locks() == ("Light",)
        snapshot = studio.project.to_data()
        drag_via_handlers(studio, west_identity, target)
        root.update()
        light_west = studio.project.glyphs["O"].masters["Light"].contours[1].nodes[1].point
        heavy_west = studio.project.glyphs["O"].masters["Heavy"].contours[1].nodes[1].point
        assert light_west == (129.0, 354.0), light_west
        assert abs(heavy_west[0] - 106.5) < 1e-9, heavy_west
        reached = node_point(studio.project, 0.4)
        assert abs(reached[0] - target[0]) < 1e-9 and abs(reached[1] - target[1]) < 1e-9, reached
        assert "stayed locked" in studio.status.get(), studio.status.get()
        assert studio.dirty
        context_text = studio.edit_hint.get()
        assert "Light locked" in context_text, context_text
        print("one-lock write-back OK:", light_west, "->", heavy_west, "->", reached)

        # --- Both endpoints locked: refuse with a reason and keep everything.
        studio.set_endpoint_lock("Heavy", True)
        before = studio.project.to_data()
        drag_via_handlers(studio, west_identity, (108.0, current[1]))
        root.update()
        assert studio.project.to_data() == before, "project changed despite both locks"
        assert studio.status.get().startswith("Both weight endpoints"), studio.status.get()
        assert studio.selection.cget("text").startswith("Not applied:"), studio.selection.cget("text")
        assert abs(node_point(studio.project, 0.4)[0] - 120.0) < 1e-9
        print("both-locked refusal OK:", studio.status.get())

        # --- Unlock and drive a real Tk event drag on the east node.
        studio.set_endpoint_lock("Light", False)
        studio.set_endpoint_lock("Heavy", False)
        root.update()
        east_identity = ("node", 1, 3)  # O / counter / east
        assert east_identity in studio.handles
        east_now = node_point(studio.project, 0.4, node=3)
        east_target = (590.0, east_now[1])
        px, py = studio.handles[east_identity]
        tx, ty = event_xy(studio.outline, studio, east_target)
        studio.outline.event_generate("<Button-1>", x=int(round(px)), y=int(round(py)))
        root.update()
        studio.outline.event_generate("<B1-Motion>", x=int(round(tx)), y=int(round(ty)))
        root.update()
        studio.outline.event_generate("<ButtonRelease-1>", x=int(round(tx)), y=int(round(ty)))
        root.update()
        east_after = node_point(studio.project, 0.4, node=3)
        assert abs(east_after[0] - east_target[0]) < 3.0, east_after
        assert studio.dirty
        print("real event drag OK: counter east", east_now, "->", east_after)

        with TemporaryDirectory() as directory:
            path = Path(directory) / "o-fix.json"
            assert studio._save(path)
            reloaded = load(path)
            saved_west = node_point(reloaded, 0.4)
            assert abs(saved_west[0] - 120.0) < 1e-9, saved_west
            raw = path.read_text(encoding="utf-8")
            assert "106.5" in raw and '"west"' in raw

            # --- Reopen through a fresh Studio: master editing continues and
            # the proof/SVG keep the correction.
            root.destroy()
            root = tk.Tk()
            root.report_callback_exception = lambda _, exception, __: (_ for _ in ()).throw(exception)
            studio2 = Studio(root, reloaded, path)
            root.update_idletasks()
            root.update()
            studio2.glyph_key.set("O")
            studio2.select_glyph()
            studio2.set_weight(0)
            root.update()
            assert studio2.master_key.get() == "Light"
            identity = ("node", 1, 1)
            drag_via_handlers(studio2, identity, (130.0, 354.0))
            root.update()
            light_after = studio2.project.glyphs["O"].masters["Light"].contours[1].nodes[1].point
            assert light_after == (130.0, 354.0), light_after
            studio2.set_weight(0.4)
            root.update()
            proof_o = next(p for p in studio2.proof.placements if p.key == "O")
            proof_west = proof_o.shape.contours[1].nodes[1].point
            assert abs(proof_west[0] - 120.6) < 1e-6, proof_west
            svg_path = Path(directory) / "o-proof.svg"
            export.write(svg_path, studio2.proof)
            svg = ET.parse(svg_path).getroot()
            assert svg.get("data-weight") == "0.4"
            o_group = next(g for g in svg.findall(".//{http://www.w3.org/2000/svg}g")
                           if g.get("data-glyph") == "O")
            path_d = o_group.find("{http://www.w3.org/2000/svg}path").get("d")
            assert "120.6" in path_d and path_d.count("Z") == 2, path_d[:200]
            print("reopen + proof + SVG OK: proof west", proof_west, "svg bytes", svg_path.stat().st_size)
        print("Tk shape-drag verified: one-lock write-back, both-lock refusal, real event drag, "
              "save/reopen master editing and corrected proof/SVG.")
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass


if __name__ == "__main__":
    main()
