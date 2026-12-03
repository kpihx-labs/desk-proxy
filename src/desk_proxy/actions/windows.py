"""Windows group — list, resolve, focus, move, resize, minimize, close."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, model_validator

from desk_proxy.api import windows as win_api
from desk_proxy.exceptions import DeskProxyError

from .base import action_def, require_approval


class WindowMatch(BaseModel):
    """Exact catalog fields, combined with AND; never select the first match."""

    model_config = {"extra": "forbid"}
    id: int | None = None
    name: str | None = None
    app: str | None = None
    backend: str | None = None
    x: int | None = None
    y: int | None = None
    width: int | None = Field(None, ge=1)
    height: int | None = Field(None, ge=1)


class WindowRefPayload(BaseModel):
    """Select a window by numeric id or partial name/class."""

    model_config = {"extra": "forbid"}

    name: str | None = Field(None, description="Partial window title or WM_CLASS")
    id: int | None = Field(None, description="Opaque catalog id (not always an XID)")
    match: WindowMatch | None = Field(
        None, description="Exact catalog field filters (AND)"
    )

    @model_validator(mode="after")
    def _require_one(self) -> WindowRefPayload:
        selectors = sum(
            (
                self.id is not None,
                bool(self.name and self.name.strip()),
                self.match is not None,
            )
        )
        if selectors != 1:
            raise ValueError("Provide exactly one of name, id, or match")
        if self.match is not None and not self.match.model_dump(exclude_none=True):
            raise ValueError("match must contain at least one exact field")
        return self


class WindowMovePayload(WindowRefPayload):
    """Move a window to absolute screen coordinates."""

    x: int = Field(..., description="Destination X in pixels")
    y: int = Field(..., description="Destination Y in pixels")


class WindowResizePayload(WindowRefPayload):
    """Resize a window to width × height."""

    width: int = Field(..., description="New width in pixels", ge=1)
    height: int = Field(..., description="New height in pixels", ge=1)


def _ref(p: WindowRefPayload) -> str | int | dict[str, Any]:
    """Resolve name/id payload to the API selector.

    Args:
        p (WindowRefPayload): Validated window reference.

    Returns:
        str | int: Numeric id when set, otherwise the name string.

    Examples:
        >>> _ref(WindowRefPayload(id=42))
        42
        >>> _ref(WindowRefPayload(name="Firefox"))
        'Firefox'
    """
    if p.id is not None:
        return p.id
    if p.match is not None:
        return p.match.model_dump(exclude_none=True)
    if p.name and str(p.name).strip():
        return str(p.name).strip()
    raise DeskProxyError("Provide name or id")


def window_list(_payload: Any = None) -> dict[str, Any]:
    """List visible windows with geometry (AT-SPI on Wayland, else X11).

    Parameters:
        - (none): Payload may be null or ``{}``.

    Examples:
        - List everything visible:
            `desk-proxy do window-list '{}'`
            → {"windows": [{"id": 12345678, "name": "Terminal", "app": "org.gnome.Terminal", "x": 10, "y": 40, "width": 900, "height": 600, "backend": "atspi"}]}

        - Empty desktop:
            `desk-proxy do window-list`
            → {"windows": []}

        - Multiple clients:
            `desk-proxy do window-list '{}'`
            → {"windows": [{"id": 1, "name": "Edge", "app": "Microsoft Edge", "x": 0, "y": 0, "width": 1920, "height": 1080, "backend": "atspi"}, {"id": 2, "name": "Bitwarden", "app": "bitwarden-app", "x": 5, "y": 134, "width": 950, "height": 790, "backend": "atspi"}]}
    """
    return {"windows": win_api.list_windows()}


def window_get(p: WindowRefPayload) -> dict[str, Any]:
    """Resolve one window by id or partial name/class.

    Parameters:
        - name (str|null): Partial title / WM_CLASS substring.
        - id (int|null): Opaque id from window-list, stable for the live accessible object.
        - match (object|null): Exact catalog fields combined with AND (name, app, backend, id, x, y, width, height). Ambiguity is an error.
        - AT-SPI state: active, focused and focusable are freshly queried native flags (bool, or null if unavailable). Frame focused=false does not exclude a focused child. Some toolkits omit ACTIVE; false is not a compositor-level inactivity guarantee. X11 records do not expose these native flags.

    Examples:
        - By name:
            `desk-proxy do window-get '{"name":"Firefox"}'`
            → {"id": 8388614, "name": "Mozilla Firefox", "x": 120, "y": 80, "width": 1280, "height": 800}

        - By id:
            `desk-proxy do window-get '{"id":8388614}'`
            → {"id": 8388614, "name": "Mozilla Firefox", "x": 120, "y": 80, "width": 1280, "height": 800}

        - Missing window:
            `desk-proxy do window-get '{"name":"no-such-window-zzz"}'`
            → {"window": null}
    """
    win = win_api.get_window(_ref(p))
    return win if win is not None else {"window": None}


def window_focus(p: WindowRefPayload) -> dict[str, Any]:
    """Request focus on one unique window (native AT-SPI or X11 activation).

    Parameters:
        - name (str|null): Partial title / WM_CLASS substring.
        - id (int|null): Opaque catalog id; AT-SPI uses native grab_focus, not xdotool.
        - match (object|null): Exact catalog fields combined with AND; zero or multiple matches fail without focusing. Use exactly one of name, id, match.
        - Safety: name substrings must resolve uniquely. AT-SPI identity, title and geometry are rechecked immediately before focus. No click or X11 fallback on failure.
        - Verification: AT-SPI success requires grab_focus=true AND a fresh target ACTIVE or FOCUSED flag within one second. Returns focus_accepted=true and focus_verified=true. Unknown/missing native state fails closed; frame FOCUSED is not descendant focus. This is native accessibility verification, not an independent compositor check.
        - Limitation: native frame focus may be unsupported. Never type after an error. No implicit child activation, titlebar click, Shell permission workaround or X11 fallback.

    Examples:
        - Focus one exact sized window among duplicate titles:
            `desk-proxy do window-focus '{"match":{"name":"Example - Microsoft Edge","app":"Microsoft Edge","width":788,"height":930}}'`
            → {"id": 12345678, "name": "Example - Microsoft Edge", "width": 788, "height": 930, "active": true, "focus_accepted": true, "focus_verified": true}

        - Focus by id:
            `desk-proxy do window-focus '{"id":12345678}'`
            → {"id": 12345678, "name": "Terminal", "x": 10, "y": 40, "width": 900, "height": 600}

        - Unknown target fails:
            `desk-proxy do window-focus '{"name":"missing-xyz"}'`
            → {"meta": {"status": "error"}, "data": null}
    """
    return win_api.focus_window(_ref(p))


def window_activate(p: WindowRefPayload) -> dict[str, Any]:
    """Alias of ``window-focus`` — activate a window.

    Parameters:
        - name (str|null): Partial title / WM_CLASS substring.
        - id (int|null): Opaque catalog id, not necessarily an XID.
        - match (object|null): Exact catalog fields as in window-focus. Ambiguous targets fail.

    Examples:
        - Activate by name:
            `desk-proxy do window-activate '{"name":"Cursor"}'`
            → {"id": 999, "name": "Cursor", "x": 0, "y": 0, "width": 1920, "height": 1080}

        - Activate by id:
            `desk-proxy do window-activate '{"id":999}'`
            → {"id": 999, "name": "Cursor", "x": 0, "y": 0, "width": 1920, "height": 1080}

        - Same result as window-focus:
            `desk-proxy do window-activate '{"name":"Firefox"}'`
            → {"id": 8388614, "name": "Mozilla Firefox", "x": 120, "y": 80, "width": 1280, "height": 800}
    """
    return win_api.focus_window(_ref(p))


@require_approval()
def window_close(p: WindowRefPayload) -> dict[str, Any]:
    """Close a window (wmctrl preferred, else xdotool). HITL required.

    Parameters:
        - name (str|null): Partial title / WM_CLASS substring.
        - id (int|null): Absolute X window id.

    Examples:
        - Close by name:
            `desk-proxy do window-close '{"name":"Untitled Document"}'`
            → {"id": 555, "name": "Untitled Document", "x": 200, "y": 200, "width": 640, "height": 480}

        - Close by id:
            `desk-proxy do window-close '{"id":555}'`
            → {"id": 555, "name": "Untitled Document", "x": 200, "y": 200, "width": 640, "height": 480}

        - HITL rejection:
            `desk-proxy do window-close '{"name":"Firefox"}'`
            → {"meta": {"status": "rejected", "comment": "not now"}, "data": null}
    """
    return win_api.close_window(_ref(p))


def window_move(p: WindowMovePayload) -> dict[str, Any]:
    """Move a window to absolute ``(x, y)`` screen coordinates.

    Parameters:
        - name (str|null): Partial title / WM_CLASS substring.
        - id (int|null): Absolute X window id.
        - x (int): Destination X in pixels.
        - y (int): Destination Y in pixels.

    Examples:
        - Move by name:
            `desk-proxy do window-move '{"name":"Terminal","x":50,"y":50}'`
            → {"id": 12345678, "name": "Terminal", "x": 50, "y": 50, "width": 900, "height": 600}

        - Move by id:
            `desk-proxy do window-move '{"id":12345678,"x":0,"y":0}'`
            → {"id": 12345678, "name": "Terminal", "x": 0, "y": 0, "width": 900, "height": 600}

        - Corner snap:
            `desk-proxy do window-move '{"name":"Firefox","x":100,"y":80}'`
            → {"id": 8388614, "name": "Mozilla Firefox", "x": 100, "y": 80, "width": 1280, "height": 800}
    """
    return win_api.move_window(_ref(p), p.x, p.y)


def window_resize(p: WindowResizePayload) -> dict[str, Any]:
    """Resize a window to ``width`` × ``height`` pixels.

    Parameters:
        - name (str|null): Partial title / WM_CLASS substring.
        - id (int|null): Absolute X window id.
        - width (int): New width (>= 1).
        - height (int): New height (>= 1).

    Examples:
        - Resize by name:
            `desk-proxy do window-resize '{"name":"Terminal","width":800,"height":600}'`
            → {"id": 12345678, "name": "Terminal", "x": 10, "y": 40, "width": 800, "height": 600}

        - Resize by id:
            `desk-proxy do window-resize '{"id":12345678,"width":640,"height":480}'`
            → {"id": 12345678, "name": "Terminal", "x": 10, "y": 40, "width": 640, "height": 480}

        - Half-screen width:
            `desk-proxy do window-resize '{"name":"Firefox","width":960,"height":1080}'`
            → {"id": 8388614, "name": "Mozilla Firefox", "x": 0, "y": 0, "width": 960, "height": 1080}
    """
    return win_api.resize_window(_ref(p), p.width, p.height)


def window_minimize(p: WindowRefPayload) -> dict[str, Any]:
    """Minimize (iconify) a window.

    Parameters:
        - name (str|null): Partial title / WM_CLASS substring.
        - id (int|null): Absolute X window id.

    Examples:
        - Minimize by name:
            `desk-proxy do window-minimize '{"name":"Calculator"}'`
            → {"id": 777, "name": "Calculator", "x": 400, "y": 300, "width": 320, "height": 240}

        - Minimize by id:
            `desk-proxy do window-minimize '{"id":777}'`
            → {"id": 777, "name": "Calculator", "x": 400, "y": 300, "width": 320, "height": 240}

        - Unknown target fails:
            `desk-proxy do window-minimize '{"name":"nope"}'`
            → {"meta": {"status": "error"}, "data": null}
    """
    return win_api.minimize_window(_ref(p))


ACTIONS = [
    action_def("window-list", None, window_list, group="Windows"),
    action_def("window-get", WindowRefPayload, window_get, group="Windows"),
    action_def("window-focus", WindowRefPayload, window_focus, group="Windows"),
    action_def("window-activate", WindowRefPayload, window_activate, group="Windows"),
    action_def("window-close", WindowRefPayload, window_close, group="Windows"),
    action_def("window-move", WindowMovePayload, window_move, group="Windows"),
    action_def("window-resize", WindowResizePayload, window_resize, group="Windows"),
    action_def("window-minimize", WindowRefPayload, window_minimize, group="Windows"),
]
