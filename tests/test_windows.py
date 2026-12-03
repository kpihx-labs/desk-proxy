"""Window targeting regressions; all desktop operations are mocked."""

import json
import os
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from desk_proxy.actions.windows import WindowRefPayload, _ref
from desk_proxy.api import windows
from desk_proxy.api.atspi_script import ATSPI_LIST_WINDOWS_SCRIPT
from desk_proxy.exceptions import DeskProxyError


@pytest.fixture
def catalog(monkeypatch):
    owned = {
        "id": 1 << 48,
        "name": "Example - Edge",
        "app": "Edge",
        "backend": "atspi",
        "x": 0,
        "y": 0,
        "width": 788,
        "height": 930,
    }
    operator = {**owned, "id": (1 << 48) + 1, "width": 1920, "height": 1168}
    monkeypatch.setattr(windows, "list_windows", lambda: [operator, owned])
    return owned, operator


def test_ambiguous_name_never_dispatches(catalog, monkeypatch):
    run = Mock()
    monkeypatch.setattr(windows, "run_cmd", run)
    with pytest.raises(DeskProxyError, match="Ambiguous"):
        windows.focus_window("Example")
    run.assert_not_called()


def test_exact_geometry_targets_owned_only(catalog, monkeypatch):
    owned, _ = catalog
    run = Mock(
        return_value=SimpleNamespace(
            stdout='{"ok":true,"focus_verified":true,"active":true}'
        )
    )
    monkeypatch.setattr(windows, "run_cmd", run)
    selector = _ref(
        WindowRefPayload(match={"name": owned["name"], "width": 788, "height": 930})
    )
    result = windows.focus_window(selector)
    assert result["id"] == owned["id"]
    assert result["focus_accepted"] is True
    assert result["focus_verified"] is True
    assert result["active"] is True
    argv = run.call_args.args[0]
    assert "xdotool" not in argv
    request = json.loads(argv[-1])
    assert request["id"] == owned["id"]
    assert request["guard"]["width"] == 788


@pytest.mark.parametrize(
    "response",
    [
        '{"ok":false,"error":"focus refused"}',
        "invalid",
        '{"ok":true,"focus_accepted":true,"focus_verified":false}',
        '{"ok":true}',
    ],
)
def test_atspi_failure_never_falls_back(catalog, monkeypatch, response):
    run = Mock(return_value=SimpleNamespace(stdout=response))
    monkeypatch.setattr(windows, "run_cmd", run)
    with pytest.raises(DeskProxyError):
        windows.focus_window(catalog[0]["id"])
    assert run.call_count == 1


def test_stale_atspi_id_never_sent_to_x11(catalog, monkeypatch):
    run = Mock()
    monkeypatch.setattr(windows, "run_cmd", run)
    assert windows.get_window((1 << 48) + 99) is None
    run.assert_not_called()


def test_ambiguous_exact_match_refused(catalog):
    with pytest.raises(DeskProxyError, match="Ambiguous"):
        windows.get_window({"name": catalog[0]["name"]})
    assert windows.get_window({"width": 789}) is None


@pytest.mark.parametrize(
    "payload", [{"match": {}}, {"match": {"widht": 788}}, {"id": 1, "name": "Edge"}]
)
def test_invalid_selectors_refused(payload):
    with pytest.raises(ValidationError):
        WindowRefPayload(**payload)


def test_x11_focus_still_uses_xdotool(monkeypatch):
    monkeypatch.setattr(
        windows, "list_windows", lambda: [{"id": 42, "backend": "xdotool"}]
    )
    run = Mock()
    monkeypatch.setattr(windows, "run_cmd", run)
    windows.focus_window(42)
    run.assert_called_once_with(
        ["xdotool", "windowactivate", "--sync", "42"], check=True
    )


@pytest.mark.parametrize("operation", [windows.close_window, windows.minimize_window])
def test_x11_only_operations_reject_atspi(catalog, monkeypatch, operation):
    run = Mock()
    monkeypatch.setattr(windows, "run_cmd", run)
    with pytest.raises(DeskProxyError, match="not XIDs"):
        operation(catalog[0]["id"])
    run.assert_not_called()


# Run the actual helper in isolated uv-managed Python processes with a fake GI
# module. Never loads system GI, connects to the desktop or changes real focus.
FAKE_GI = """
import sys, types
from types import SimpleNamespace as NS
state = {"active": False, "focused": False, "focusable": False}
def grab_focus():
    state.update(active=True)
    return True
child = NS(app=NS(bus_name=":1.123"), path="/accessible/42",
    clear_cache=lambda: None, get_state_set=lambda: NS(contains=lambda flag: state[flag]),
    get_role_name=lambda: "frame", get_name=lambda: "Example",
    get_component_iface=lambda: NS(get_extents=lambda _: NS(x=0,y=0,width=788,height=930),
                                  grab_focus=grab_focus))
app = NS(get_name=lambda: "Edge", get_child_count=lambda: 1,
         get_child_at_index=lambda _: child)
desktop = NS(get_child_count=lambda: 1, get_child_at_index=lambda _: app)
gi = types.ModuleType("gi")
gi.require_version = lambda *args: None
repo = types.ModuleType("gi.repository")
repo.Atspi = NS(init=lambda: None, get_desktop=lambda _: desktop, CoordType=NS(SCREEN=0),
               StateType=NS(ACTIVE="active", FOCUSED="focused", FOCUSABLE="focusable"))
sys.modules.update({"gi": gi, "gi.repository": repo})
"""


def helper(seed, request=None, *, activate=True, unknown_state=False):
    fake = (
        FAKE_GI
        if activate
        else FAKE_GI.replace("state.update(active=True)", "state.update(active=False)")
    )
    if unknown_state:
        fake += "\nchild.get_state_set = lambda: None\n"
    code = fake + "\nexec(" + repr(ATSPI_LIST_WINDOWS_SCRIPT) + ")"
    args = [sys.executable, "-c", code]
    if request is not None:
        args.append(json.dumps(request))
    result = subprocess.run(
        args,
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONHASHSEED": str(seed)},
    )
    return json.loads(result.stdout)


def test_id_stable_across_process_hash_seeds():
    first = helper(1)["windows"][0]["id"]
    assert first == helper(2)["windows"][0]["id"]
    assert 0xFFFFFFFF < first < 2**53


def test_helper_focus_rechecks_identity_and_geometry():
    wid = helper(1)["windows"][0]["id"]
    assert helper(2, {"id": wid, "guard": {"width": 788}})["ok"]
    assert not helper(2, {"id": wid, "guard": {"width": 1920}})["ok"]
    assert not helper(2, {"id": wid + 1, "guard": {}})["ok"]


def test_helper_raw_states_and_unavailable_states():
    win = helper(1)["windows"][0]
    assert win["active"] is False
    assert win["focused"] is False
    assert win["focusable"] is False
    unknown = helper(1, unknown_state=True)["windows"][0]
    assert all(unknown[k] is None for k in ("active", "focused", "focusable"))


def test_helper_accepted_focus_without_native_state_is_error():
    wid = helper(1)["windows"][0]["id"]
    result = helper(1, {"id": wid, "guard": {}}, activate=False)
    assert result["focus_accepted"] is True
    assert result["focus_verified"] is False
    assert result["ok"] is False


def test_api_preserves_native_state_flags(monkeypatch):
    payload = {
        "ok": True,
        "windows": [
            {
                "id": 1 << 48,
                "name": "Open file",
                "width": 890,
                "height": 550,
                "active": True,
                "focused": False,
                "focusable": False,
            }
        ],
    }
    monkeypatch.setattr(
        windows,
        "run_cmd",
        Mock(return_value=SimpleNamespace(stdout=json.dumps(payload))),
    )
    win = windows._list_windows_atspi()[0]
    assert win["active"] is True
    assert win["focused"] is False
    assert win["focusable"] is False
