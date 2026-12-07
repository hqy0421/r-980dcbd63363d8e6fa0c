"""Write intermediate-weight node drags back to the two weight masters.

GlyphSplice interpolates every outline linearly between the two project
masters, which sit at weights ``0`` and ``1`` on the single weight axis.
Proofing an intermediate weight -- for example O's counter at 40% -- can
reveal a contour that neither master shows in the proof.  Dragging one of
that instance's existing nodes is turned into a constrained write-back:

* a locked endpoint master is never modified;
* with exactly one endpoint locked, the free endpoint's corresponding
  node (or control vector) absorbs the inverse-interpolation delta, so
  the interpolated value at the edit weight lands exactly on the dragged
  target;
* with neither endpoint locked the matching offset is written to both
  masters, which moves the whole node trajectory by the drag delta;
* with both endpoints locked, or when the target / write-back would leave
  the supported coordinate range, the request is refused and the project
  is left exactly as it was.

The edit produces ordinary master data, so the standard project save
round-trips it and every :class:`~glyphsplice.instances.renderer.Instance`
-- the studio proof, exported SVG and press-room sheets -- shows the
corrected shape.
"""

from dataclasses import dataclass, replace
from math import isfinite

from glyphsplice.outlines.curves import Contour, Point, mix, sub
from .project import COORD_LIMIT, Project, number

NODE = "point"
HANDLE_FIELDS = ("incoming", "outgoing")
EDIT_FIELDS = (NODE, *HANDLE_FIELDS)


class ShapeEditError(ValueError):
    """An intermediate shape drag cannot be applied.

    The project is guaranteed to be unchanged when this is raised.
    ``code`` is a stable machine-readable refusal reason.
    """

    def __init__(self, message: str, code: str = "shape-edit-refused"):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class NodeWrite:
    """One master node field changed by a drag write-back."""

    master: str
    contour_index: int
    node_index: int
    field: str
    before: Point
    after: Point


@dataclass(frozen=True)
class DragOutcome:
    """The applied write-back for one dragged node or control handle."""

    kind: str
    glyph: str
    contour: str
    node: str
    weight: float
    target: Point
    locks: tuple[str, ...]
    writes: tuple[NodeWrite, ...]

    @property
    def message(self) -> str:
        what = "node" if self.kind == NODE else f"{self.kind} handle"
        where = f"{self.glyph} {self.contour}/{self.node}"
        percent = f"{self.weight:.0%}"
        if self.weight == 0.0 or self.weight == 1.0:
            label = self.writes[0].master if self.writes else "endpoint"
            return f"Moved {what} {where} in the {label} master."
        if len(self.writes) == 1 and len(self.locks) == 1:
            locked = self.locks[0]
            free = self.writes[0].master
            return (f"Shape fixed at {percent}: {what} {where} reached the drag; "
                    f"{locked} stayed locked and {free} wrote back the difference.")
        return (f"Shape fixed at {percent}: {what} {where} reached the drag; "
                f"the matching offset was written to both endpoint masters.")


def _target_point(value) -> Point:
    if not isinstance(value, (tuple, list)) or len(value) != 2:
        raise ShapeEditError("The drag target needs exactly two coordinates.", "bad-target")
    try:
        return number(value[0]), number(value[1])
    except ValueError as error:
        raise ShapeEditError(
            f"The drag target exceeds the editable coordinate range: {error}", "range"
        ) from error


def _within_range(point: Point, master_label: str) -> None:
    for axis, coordinate in zip(("x", "y"), point):
        if not isfinite(coordinate) or abs(coordinate) > COORD_LIMIT:
            raise ShapeEditError(
                f"The dragged target exceeds the editable coordinate range "
                f"(finite coordinates within +/-{COORD_LIMIT:g}); writing the "
                f"{master_label} endpoint back would place a node at "
                f"({point[0]:g}, {point[1]:g}). The outline was kept unchanged.",
                "range",
            )


def _normalize_locks(project: Project, locks) -> tuple[str, ...]:
    if locks is None:
        return ()
    try:
        candidates = tuple(locks)
    except TypeError as error:
        raise ShapeEditError("Endpoint locks must be master names.", "bad-locks") from error
    normalized: list[str] = []
    for label in candidates:
        if label not in project.masters:
            raise ShapeEditError(
                f"Unknown endpoint lock {label!r}; the weight endpoints are "
                f"{project.masters[0]!r} and {project.masters[1]!r}.",
                "bad-locks",
            )
        if label not in normalized:
            normalized.append(label)
    return tuple(normalized)


def _locate_node(glyph, contour_key: str, node_key: str) -> dict[str, tuple[int, int, object]]:
    """Find the same contour/node identity in every master."""
    located: dict[str, tuple[int, int, object]] = {}
    for label, master in glyph.masters.items():
        for contour_index, contour in enumerate(master.contours):
            if contour.key != contour_key:
                continue
            for node_index, node in enumerate(contour.nodes):
                if node.key == node_key:
                    located[label] = (contour_index, node_index, node)
                    break
            else:
                raise ShapeEditError(
                    f"Glyph {glyph.key} contour {contour_key!r} has no node named {node_key!r}.",
                    "identity",
                )
            break
        else:
            raise ShapeEditError(
                f"Glyph {glyph.key} has no contour named {contour_key!r}.", "identity"
            )
    missing = [label for label in glyph.masters if label not in located]
    if missing:
        raise ShapeEditError(
            f"Contour/node identity {contour_key!r}/{node_key!r} is missing in master(s) "
            f"{', '.join(missing)}; align the masters before dragging the instance.",
            "identity",
        )
    return located


def drag(project: Project, glyph_key: str, contour_key: str, node_key: str,
         weight: float, target: Point, locks=(), *, kind: str = NODE) -> DragOutcome:
    """Drag an existing node/handle of the instance at ``weight`` to ``target``.

    ``target`` is an absolute design point for ``kind="point"`` (a node
    square) or a handle *vector* (delta from the node) for
    ``kind="incoming"``/``"outgoing"``.  The project is mutated only after
    every constraint and range check has passed.
    """
    if kind not in EDIT_FIELDS:
        raise ShapeEditError(f"Unknown editable field {kind!r}.", "bad-field")
    if type(weight) not in (int, float) or isinstance(weight, bool):
        raise ShapeEditError("The edit weight must be a number between 0 and 1.", "bad-weight")
    weight_value = float(weight)
    if not (0.0 <= weight_value <= 1.0) or weight_value != weight_value:
        raise ShapeEditError("The edit weight must be between 0 and 1.", "bad-weight")

    target_point = _target_point(target)
    if glyph_key not in project.glyphs:
        raise ShapeEditError(f"The project has no glyph named {glyph_key!r}.", "identity")
    glyph = project.glyphs[glyph_key]
    lock_labels = _normalize_locks(project, locks)
    first_label, last_label = project.masters
    located = _locate_node(glyph, contour_key, node_key)

    first_index, first_node_index, first_node = located[first_label]
    last_index, last_node_index, last_node = located[last_label]
    first_value: Point = getattr(first_node, kind)
    last_value: Point = getattr(last_node, kind)
    current = mix(first_value, last_value, weight_value)
    delta = sub(target_point, current)

    first_locked = first_label in lock_labels
    last_locked = last_label in lock_labels

    if weight_value == 0.0:
        if first_locked:
            raise ShapeEditError(
                f"The {first_label} endpoint is locked, so {glyph_key} "
                f"{contour_key}/{node_key} cannot move at 0%. Unlock {first_label} "
                f"or choose an intermediate weight.",
                "endpoint-locked",
            )
        plan: dict[str, Point] = {first_label: target_point}
    elif weight_value == 1.0:
        if last_locked:
            raise ShapeEditError(
                f"The {last_label} endpoint is locked, so {glyph_key} "
                f"{contour_key}/{node_key} cannot move at 100%. Unlock {last_label} "
                f"or choose an intermediate weight.",
                "endpoint-locked",
            )
        plan = {last_label: target_point}
    elif first_locked and last_locked:
        raise ShapeEditError(
            f"Both weight endpoints ({first_label} and {last_label}) are locked. "
            f"Unlock at least one endpoint before dragging the {weight_value:.0%} "
            f"contour; the original outline was kept.",
            "both-locked",
        )
    elif first_locked:
        # First endpoint fixed: the last master absorbs delta / w.
        plan = {last_label: (last_value[0] + delta[0] / weight_value,
                             last_value[1] + delta[1] / weight_value)}
    elif last_locked:
        # Last endpoint fixed: the first master absorbs delta / (1 - w).
        factor = 1.0 - weight_value
        plan = {first_label: (first_value[0] + delta[0] / factor,
                              first_value[1] + delta[1] / factor)}
    else:
        # Under-determined otherwise; the conservative, trajectory-preserving
        # choice is the same offset on both endpoints.
        plan = {
            first_label: (first_value[0] + delta[0], first_value[1] + delta[1]),
            last_label: (last_value[0] + delta[0], last_value[1] + delta[1]),
        }

    writes: list[NodeWrite] = []
    for label, after in plan.items():
        _within_range(after, label)
        contour_index, node_index, node = located[label]
        writes.append(NodeWrite(label, contour_index, node_index, kind,
                                 getattr(node, kind), after))

    # All checks passed -- apply the write-back atomically.
    for write in writes:
        master = glyph.masters[write.master]
        contour = master.contours[write.contour_index]
        nodes = list(contour.nodes)
        nodes[write.node_index] = replace(nodes[write.node_index],
                                         **{write.field: write.after})
        master.contours[write.contour_index] = Contour(contour.key, tuple(nodes))

    return DragOutcome(kind, glyph_key, contour_key, node_key, weight_value,
                       target_point, lock_labels, tuple(writes))


def drag_node(project: Project, glyph_key: str, contour_key: str, node_key: str,
              weight: float, target: Point, locks=()) -> DragOutcome:
    """Drag a node square of the instance at ``weight`` to absolute ``target``."""
    return drag(project, glyph_key, contour_key, node_key, weight, target, locks, kind=NODE)


def drag_handle(project: Project, glyph_key: str, contour_key: str, node_key: str,
                side: str, weight: float, handle_vector: Point, locks=()) -> DragOutcome:
    """Drag a control handle; ``handle_vector`` is the desired node-relative vector."""
    if side not in HANDLE_FIELDS:
        raise ShapeEditError(
            f"A control handle must be {HANDLE_FIELDS[0]!r} or {HANDLE_FIELDS[1]!r}.",
            "bad-field",
        )
    return drag(project, glyph_key, contour_key, node_key, weight, handle_vector, locks, kind=side)
