"""Public compatibility entry for the intermediate-node drag write-back."""

from glyphsplice.design.shape_edit import (
    EDIT_FIELDS,
    HANDLE_FIELDS,
    NODE,
    DragOutcome,
    NodeWrite,
    ShapeEditError,
    drag,
    drag_handle,
    drag_node,
)

__all__ = [
    "NODE",
    "HANDLE_FIELDS",
    "EDIT_FIELDS",
    "ShapeEditError",
    "NodeWrite",
    "DragOutcome",
    "drag",
    "drag_node",
    "drag_handle",
]
