# CHANGELOG — desk-proxy

## [Unreleased] - 2026-10-27

### Fixed

- Replace process-randomized AT-SPI window hashes with deterministic opaque numeric ids derived from D-Bus owner and accessible object path. Ids survive title/geometry changes for the live object, occupy a namespace outside X11 and fit JSON's exact integer range. They are not persistent across app/session restarts.
- Resolve title/app substrings uniquely or fail closed; add exact `match` filters (AND) to window references, including geometry for identically titled windows. Empty/unknown filters and mixed selector modes fail validation.
- Route AT-SPI focus to native `grab_focus`, with identity/title/geometry revalidation immediately before dispatch. Never pass AT-SPI ids to xdotool or wmctrl. X11-only operations reject AT-SPI records.
- Preserve all HITL gates. Native frame activation is not guaranteed: on the tested GNOME session both Edge and the Nautilus Open file dialog refuse AT-SPI focus. Report an error and require manual focus, without clicks, default actions or permission workarounds. `focus_accepted` reports only the native API return value, not independent keyboard-focus verification.
- Add offline regressions for separate-process id stability, exact owned-window selection, ambiguity refusal, changed/stale targets, native refusal and X11 compatibility. Editable install confirmed at the canonical repository; no reinstall required.

### Native focus verification follow-up

- Expose freshly queried AT-SPI `active`, `focused` and `focusable` flags in window-list/get. Unavailable state returns null, not false; frame FOCUSED is distinct from descendant focus and toolkit ACTIVE is not an independent compositor oracle.
- Tighten AT-SPI focus success: the API must accept focus and the exact target must report native ACTIVE or FOCUSED within a bounded one-second postcondition check. Accepted-but-unverified focus is an error; no hidden fallback.
- Owned-dialog investigation: the nonfocusable Nautilus Open file frame and an exact focusable scroll-pane child both reject Component.grab_focus. GNOME Shell FocusApp and Introspect.GetWindows return AccessDenied. No permissions/settings changed. GTK reports zero screen origins for the dialog and child controls, so an unverified titlebar click would not safely identify this window; none was attempted.

## [0.1.2] — 2026-09-10

### Fixed

- **Wayland window-list root cause:** AT-SPI frames via system `/usr/bin/python3` (PyGObject) — no more XWayland-only stubs. Records include `app`, `role`, `backend`.
- **Screenshot portal denied:** auto-grant PermissionStore `screenshot` for host/`desk-proxy` (same root cause as waveterm-only `yes`); reject near-black ffmpeg X11grab frames instead of returning junk ~37KB blacks.
- **Geometry / session:** prefer GNOME Introspect `ScreenSize`; `display_env()` always injects DISPLAY/XAUTHORITY so agents need **zero** manual `export`; `session_type` reports `wayland` when WAYLAND_DISPLAY is injected.
- `admin setup` now also grants Screenshot portal permission.

### Changed

- Version bump 0.1.1 → 0.1.2.

## [0.1.1] — 2026-09-10


### Changed

- Removed useless `.env.example` — desk-proxy has **zero secrets**; settings are non-secret desktop preferences.
- Config contract clarified: source of truth = `config.py` defaults + durable `~/.config/desk-proxy/config.json` (kept); optional `DESK_*` process env overrides only — never a `.env` file.
- Docs updated: CONTRACT / README / AGENTS / `.gitignore` no longer advertise `.env.example`.
- Dual remotes live: `github` `kpihx-labs/desk-proxy` + `gitlab` `kpihx-labs/proxies/desk-proxy` (topics `proxy,desktop,cli`); `make push` wired.

## [0.1.0] — 2026-09-10

### Added

- Initial production release: **24** flat kebab `do` actions on tick/mail ADN (`meta`+`data`, HITL, autosave, docstring `--help`).
- Screen: `screen-info`, `screen-shot`, `screen-ocr`, `screen-find` (tesseract TSV centers).
- Windows: list/get/focus/activate/close/move/resize/minimize (xdotool + wmctrl).
- Mouse: get/move/click/drag/scroll with xdotool → ydotool fallback.
- Keyboard: type/key with wtype → xdotool → ydotool.
- Clipboard: get/set (wl-clipboard / xclip); set is HITL-gated.
- Control: `wait`, HITL `chain`, HITL `raw` escape hatch.
- Admin: `doctor`, `status`, `setup`, `purge` (always JSON).
- Screenshot backend chain beyond desk-mcp: XDG portal → gnome-screenshot → grim → ffmpeg x11grab.
- Display env recovery for agent shells (DISPLAY/WAYLAND/DBUS + Mutter `XAUTHORITY`).
- `make check` green: smoke (REGISTRY==24) + ruff + pyright + 16 pytest.
- Live-verified on kpihx-ubuntu Wayland: screen-info/shot/ocr/find(path), mouse move/click/drag, keyboard-key, clipboard-get, window-list, admin doctor/status/setup.
- Hardening: `screen-find`/`screen-ocr` honor `path` (no spurious recapture); xdotool moves drop hanging `--sync`; drag uses a single argv chain.

### Refonte from desk-mcp

- Dropped FastMCP stdio transport; agents call the CLI via bash.
- Renamed MCP verbs to domain-first kebab (`screenshot` → `screen-shot`, …).
- Added OCR, drag, window management, clipboard, chain, raw, HITL, admin ADN.
