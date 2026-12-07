# GlyphSplice

GlyphSplice is a desktop workbench for proofreading a two-master variable type design. Relay Sans is a synthetic specimen drawn from cubic outlines included in this repository. The specimen is laid out from those outlines, advances and kerning values in font units.

## Start

Use Python 3.10 or newer with Tk 8.6. There are no pip packages. On Debian-based environments, install the distribution's `python3-tk` alongside its Python. Run from the repository root.

```sh
python3 -B -m glyphsplice
python3 -B -m glyphsplice /path/to/project.json
python3 -B -m unittest discover -s tests -v
```

## Make a proof

1. Choose **A** and **Light** (or **Heavy** in the Master box; choosing an endpoint moves the weight slider to 0%/100%). Drag a square to move the node. Click a node to show its two control handles. Drag either handle to reshape the adjacent segment. The filled specimen updates when the edit is committed on release.
2. Move the weight slider to an intermediate position, for example **40%**, and choose **O**. The outline canvas draws the actual interpolated 40% contour (the same shape the proof, SVG export and Press room render), with every existing node and control handle draggable. Drag O's inner-counter node to widen or narrow the ring exactly where the proof shows the problem. The drag is written back to the two weight masters through the inverse interpolation, so the 40% contour lands on the dropped position to the unit.
3. Use the **Endpoint locks** checkboxes beside the canvas to control the write-back:
   - **Lock Light** (or **Lock Heavy**): that endpoint master is never changed — its serialized glyph stays byte-for-byte the same shape — while the free endpoint absorbs the full inverse-interpolation delta. The middle contour still reaches the dragged point.
   - **No locks**: the same offset is applied to both endpoint masters, shifting the node's whole weight trajectory.
   - **Both locked**: the drag is refused. The status bar and the selection line state the reason, and the project and outline stay exactly as they were. A target (or the amplified write-back at a near-end weight) outside the supported coordinate range of ±1,000,000 units is refused the same way, atomically.
   At 0%/100% the canvas edits the selected endpoint master directly; dragging its node while that endpoint's lock is on is likewise refused with a reason.
4. Edit **Advance** or the **A / V** pair in **Metrics**. Move the weight slider to see their interpolated effects. Click a letter in the specimen for its actual origin, advance and pair adjustment.
5. Choose **Aacute** and switch to **Anchors**. Move the `top` diamond or enter its coordinates and apply them. The attached accent follows. The **Components** tab edits named references with one anchor on the owner and one on the source.
6. Double-click the `NODE_ORDER` issue for **Q**. On **Heavy**, select the north node of the outside ring, then choose **Set contour start**. Q now renders between the masters. The **circumflex** source lacks an `origin` in Heavy. Add it at (0, 0) in **Anchors** to restore **Â** in the instance.
7. Use **Save** to save your copy and **Export SVG** to write the displayed specimen. An intermediate-shape correction is ordinary master data: save, close and reopen the project, and you continue editing from the (now corrected) masters; the 40% proof, exported SVG and Press room sheets all keep the fix. SVG contains outline paths, actual glyph origins and markers for unavailable slots. Project saves retain both editable masters and the specimen text.

The intermediate drag is also available as a model API (`glyphsplice.design.shape_edit.drag_node` / `drag_handle`, re-exported from `glyphsplice.model`) and as `Studio.edit_intermediate_node(...)` for scripted or automated checks; refusals raise `ShapeEditError` with a stable `code` (`both-locked`, `endpoint-locked`, `range`, `identity`, `instance-unavailable`, …) and never mutate the project.

The editor supports one linear weight axis, Unicode scalar-to-glyph lookup, explicit hard line breaks and directed glyph-pair kerning. Contour and node identities govern interior correspondence. Endpoints can be proofed independently. The issue list covers contour compatibility, degenerate signed area, missing attachment references and component cycles. GlyphSplice exports vector proofs for inspection.

## Press room

Open **Press room** in the main toolbar to set a specimen at several weights on one physical sheet. The page and exported SVG share the same glyph outlines, positions and fit calculation. The tile list reports its actual point size and unresolved slots, and the SVG includes a 20 mm check line. Print at 100% before measuring.

Outline metrics reports the actual cubic bounds at several positions on the weight axis. Characters and pairs lists occurrences in the current editor text and the directed pairs it exercises. Component paths shows which source masters supply an attachment. Ink bands approximates outline coverage using the proof's even–odd fill and can compare resolutions before exporting a reading.

The readiness check evaluates required characters, usable print size, and overhang limits against current specimen settings or a saved press case. Use **Use settings in case** to bind the composed settings to a case. A case saves its settings and observations in a separate local file. It can export a printable handoff. The font masters, original project format and original studio export remain available throughout.
