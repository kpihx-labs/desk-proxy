"""
AT-SPI helper script source — executed by system ``/usr/bin/python3``.

desk-proxy's uv venv has no PyGObject; GNOME a11y lives in system Python.
This module only exports the script text — never import ``gi`` here.
"""

from __future__ import annotations

# Printed as JSON list of window/frame records on stdout.
ATSPI_LIST_WINDOWS_SCRIPT = r"""
import json
import sys
import hashlib
import time

try:
    import gi
    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi
except Exception as exc:
    print(json.dumps({"ok": False, "error": f"Atspi unavailable: {exc}"}))
    sys.exit(0)

Atspi.init()
desktop = Atspi.get_desktop(0)
windows = []
apps = []
targets = []
request = json.loads(sys.argv[1]) if len(sys.argv) > 1 else None

def state_flags(obj):
    try:
        obj.clear_cache()
        states = obj.get_state_set()
        return {
            "active": bool(states.contains(Atspi.StateType.ACTIVE)),
            "focused": bool(states.contains(Atspi.StateType.FOCUSED)),
            "focusable": bool(states.contains(Atspi.StateType.FOCUSABLE)),
        }
    except Exception:
        return {"active": None, "focused": None, "focusable": None}

for i in range(desktop.get_child_count()):
    app = desktop.get_child_at_index(i)
    if app is None:
        continue
    app_name = app.get_name() or f"app-{i}"
    apps.append(app_name)
    n = app.get_child_count()
    for j in range(n):
        child = app.get_child_at_index(j)
        if child is None:
            continue
        try:
            role = child.get_role_name() or ""
        except Exception:
            role = ""
        try:
            name = child.get_name() or ""
        except Exception:
            name = ""
        extents = None
        try:
            comp = child.get_component_iface()
            if comp is not None:
                e = comp.get_extents(Atspi.CoordType.SCREEN)
                extents = {
                    "x": int(e.x),
                    "y": int(e.y),
                    "width": int(e.width),
                    "height": int(e.height),
                }
        except Exception:
            extents = None
        if role not in ("frame", "window", "dialog"):
            if not (extents and extents["width"] > 80 and extents["height"] > 80):
                continue
        if extents is None:
            extents = {"x": 0, "y": 0, "width": 0, "height": 0}
        # D-Bus owner + accessible path identify the object, not its mutable title
        # or geometry. Reserve a namespace outside the 32-bit XID range.
        key = f"{child.app.bus_name}|{child.path}"
        wid = (1 << 48) + int.from_bytes(hashlib.sha256(key.encode()).digest()[:6], "big")
        windows.append(
            {
                "id": wid,
                "name": name or app_name,
                "app": app_name,
                "role": role,
                "x": extents["x"],
                "y": extents["y"],
                "width": extents["width"],
                "height": extents["height"],
                "backend": "atspi",
                **state_flags(child),
            }
        )
        if request and wid == request["id"]:
            targets.append((child, windows[-1]))

if request:
    if len(targets) != 1:
        print(json.dumps({"ok": False, "error": "AT-SPI target missing or ambiguous"}))
    elif any(targets[0][1].get(k) != v for k, v in request["guard"].items()):
        print(json.dumps({"ok": False, "error": "AT-SPI target changed before focus"}))
    else:
        try:
            focused = bool(targets[0][0].get_component_iface().grab_focus())
            flags = state_flags(targets[0][0])
            deadline = time.monotonic() + 1.0
            while focused and not (flags["active"] is True or flags["focused"] is True) and time.monotonic() < deadline:
                time.sleep(0.05)
                flags = state_flags(targets[0][0])
            verified = focused and (flags["active"] is True or flags["focused"] is True)
            print(json.dumps({
                "ok": verified, "focus_accepted": focused,
                "focus_verified": verified, **flags,
                "error": "" if verified else (
                    "AT-SPI focus accepted but target active/focused state unverified"
                    if focused else "AT-SPI focus refused"
                ),
            }))
        except Exception as exc:
            print(json.dumps({"ok": False, "error": str(exc)}))
else:
    print(json.dumps({"ok": True, "windows": windows, "apps": apps}))
"""

GNOME_SCREEN_SIZE_SCRIPT = r"""
import json
import sys

try:
    import dbus
except Exception as exc:
    print(json.dumps({"ok": False, "error": str(exc)}))
    sys.exit(0)

try:
    bus = dbus.SessionBus()
    obj = bus.get_object(
        "org.gnome.Shell.Introspect", "/org/gnome/Shell/Introspect"
    )
    props = dbus.Interface(obj, "org.freedesktop.DBus.Properties")
    size = props.Get("org.gnome.Shell.Introspect", "ScreenSize")
    w, h = int(size[0]), int(size[1])
    print(json.dumps({"ok": True, "width": w, "height": h, "backend": "gnome-introspect"}))
except Exception as exc:
    print(json.dumps({"ok": False, "error": str(exc)}))
"""

PORTAL_PERMISSION_SCRIPT = r"""
import json
import sys

try:
    import dbus
except Exception as exc:
    print(json.dumps({"ok": False, "error": str(exc)}))
    sys.exit(0)

try:
    bus = dbus.SessionBus()
    obj = bus.get_object(
        "org.freedesktop.impl.portal.PermissionStore",
        "/org/freedesktop/impl/portal/PermissionStore",
    )
    store = dbus.Interface(obj, "org.freedesktop.impl.portal.PermissionStore")
    # Ensure non-interactive Screenshot portal works for host/agent callers.
    for app in ("", "desk-proxy"):
        store.SetPermission("screenshot", True, "screenshot", app, ["yes"])
    print(json.dumps({"ok": True, "granted": ["", "desk-proxy"]}))
except Exception as exc:
    print(json.dumps({"ok": False, "error": str(exc)}))
"""
