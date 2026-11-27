# UX hardening, UDP authentication, build hygiene: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Fix the five UX issues and the minor points from the 2026-11-28 critique (score 22/40), authenticate the UDP level packets, stop the build script from installing packages on its own, pin dependency versions, and ship a third-party license notice.

**Architecture:** Logic that can be tested without Tk moves into `ui_logic.py` (field validation, setup steps, hint texts). Widgets and keyboard helpers move into `ui_widgets.py`, colours into `ui_theme.py`, the calibration wizard into `calibration_dialog.py`; `gui.py` keeps only the main window. Packet authentication is an optional second packet format selected by a shared key, so the spec's 9-byte packet stays the default.

**Tech Stack:** Python 3.12+, customtkinter 6.0.0, pystray, numpy, sounddevice, pytest, `hmac` + `hashlib` from the standard library (no new dependency).

**Run mode:** the user is away and asked for an unattended run. Deviations from the skill template: tasks list interfaces, test cases and commands rather than full code (the author executes inline in the same session); there are no commit steps because the user's rule is "commit only when asked". Nothing is committed or pushed.

---

## Decisions

| Topic | Decision | Reason |
|---|---|---|
| Packet auth | Key empty: v1, 9 bytes, as in the spec. Key set: v2 = v1 body with version 2 + first 8 bytes of HMAC-SHA256 (17 bytes). | Backward compatible; 1.7 kB/s stays under the 10 kB/s budget. |
| Replay | Not solved. A captured packet can be replayed only while the real peer has been silent longer than the timeout. | A timestamp would make the feature depend on both PCs' clocks agreeing. Documented in README. |
| Key storage | Plain text in `config.json` under `%APPDATA%`. | Same trust level as the rest of the config; documented. |
| Spec names | Slider names stay as in the spec; meaning goes into tooltips. | Keeps README, spec and UI aligned. |
| Advanced | Hold Time, Lookahead, both ports and the shared key sit behind "Show advanced" toggles whose label carries the current values. | Rarely changed; values stay visible. |
| Setup strip | Three one-time steps (Output, Peer IP, Calibrate); hidden once all are done. Needs a new `calibrated` config flag. | First run currently leads straight into an error. |
| Pins | `requirements.txt` pins exact tested versions (needs Python 3.12+ because of numpy 2.5.5); `pyproject.toml` keeps minimum ranges. | Reproducible build without changing the package metadata. |

## File structure

| File | Responsibility |
|---|---|
| `lan_mic_suppressor/network.py` (modify) | `derive_key`, v2 encode/decode, `is_auth_mismatch`, `PeerLink.set_key`, `PeerLink.auth_mismatch` |
| `lan_mic_suppressor/config.py` (modify) | `shared_key`, `calibrated` |
| `lan_mic_suppressor/app.py` (modify) | pass key to the link, `describe_bind_error` |
| `lan_mic_suppressor/audio_engine.py` (modify) | `is_virtual_cable`, clearer error sentences |
| `lan_mic_suppressor/calibration.py` (modify) | `capped` flag and message |
| `lan_mic_suppressor/main.py` (modify) | `--key` |
| `lan_mic_suppressor/ui_logic.py` (create) | `parse_network_fields`, `setup_steps`, `HINTS` (no Tk import) |
| `lan_mic_suppressor/ui_theme.py` (create) | palette with contrast-checked text colours |
| `lan_mic_suppressor/ui_widgets.py` (create) | `VuMeter`, `Tooltip`, keyboard focus helpers |
| `lan_mic_suppressor/calibration_dialog.py` (create) | wizard moved out of `gui.py`, plus live levels, Undo, Esc/Enter |
| `lan_mic_suppressor/gui.py` (rewrite) | main window only |
| `lan_mic_suppressor/tray.py` (modify) | `notify` |
| `tests/test_network.py`, `tests/test_calibration_and_app.py`, `tests/test_config_and_engine.py` (modify), `tests/test_ui_logic.py` (create) | tests |
| `tools/ui_shots.py` (create) | drives every GUI state, saves screenshots to `build/ui-shots/`, prints tab order and panel widths |
| `tools/build_exe.ps1` (modify), `requirements.txt` (modify), `requirements-build.txt` (create) | build hygiene |
| `THIRD_PARTY_LICENSES.md` (create), `README.md` (modify) | docs |

---

### Task 1: UDP packet authentication

**Files:** `network.py`, `config.py`, `app.py`, `main.py`, `tests/test_network.py`, `tests/test_calibration_and_app.py`

- [x] Write failing tests in `tests/test_network.py`:
  - `test_v2_round_trip`: `decode_packet(encode_packet(7, -12.5, key), key) == (7, -12.5)` and the packet is 17 bytes with first byte 2.
  - `test_v2_rejects_wrong_key_and_tampering`: other key, flipped level byte, flipped tag byte all give `None`.
  - `test_modes_do_not_mix`: v1 packet with a key gives `None`; v2 packet without a key gives `None`.
  - `test_derive_key`: empty and whitespace give `None`; same text gives same 32 bytes; different text differs.
  - `test_link_counts_auth_mismatch`: a link with key "a" receiving packets made with key "b" from the peer IP stays offline, `packets_rejected_auth` grows, `auth_mismatch(now)` is true, and false 2 s later.
  - `test_link_with_matching_keys_over_loopback`: two real links with the same key see each other online.
- [x] Run `.\.venv\Scripts\python.exe -m pytest tests/test_network.py -q`; expect the new tests to fail on missing names.
- [x] Implement: `AUTH_VERSION = 2`, `TAG_SIZE = 8`, `AUTH_PACKET_SIZE = 17`, `derive_key(shared_key) -> bytes | None` (SHA-256 of a fixed context string + key), `encode_packet(sequence, level_db, key=None)`, `decode_packet(data, key=None)` using `hmac.compare_digest`, `is_auth_mismatch(data, key)`, `PeerLink(shared_key="")`, `PeerLink.set_key(shared_key)`, counter `packets_rejected_auth`, `PeerLink.auth_mismatch(now=None)` (true for 1 s after the last rejected packet from the peer address).
- [x] `config.py`: `shared_key: str = ""` (stripped, at most 128 characters), `calibrated: bool = False`. `app.py`: pass the key, call `link.set_key` in `update()`. `main.py`: `--key`.
- [x] Add `test_update_changes_shared_key` to `tests/test_calibration_and_app.py`; run the whole suite; expect all green.

### Task 2: Error sentences and input rules

**Files:** `app.py`, `audio_engine.py`, `calibration.py`, `ui_logic.py`, tests

- [x] Failing tests:
  - `test_port_in_use_message_names_the_fix` (existing port-in-use test, new assertion): message contains "already" and "Local Port", and no "WinError".
  - `test_calibration_reports_cap`: samples with a 70 dB difference give `ok`, `bleed_offset_db == 50.0`, `capped is True`, "maximum" in the message.
  - `tests/test_ui_logic.py`: `parse_network_fields` accepts a valid set; rejects a bad IP, a port of 0, a non-numeric port, and the PC's own address, each with its own sentence; `setup_steps` marks Output done when a device is chosen or a cable exists, Peer done when `peer_ip` is set, Calibrate done when `calibrated`.
  - `test_is_virtual_cable`: "CABLE Input (VB-Audio Virtual Cable)" true, "Speakers (Realtek)" false.
- [x] Implement `describe_bind_error(port, exc)` in `app.py`, `is_virtual_cable(name)` and reworded errors in `audio_engine.py` (keep the substrings "VB-CABLE" and "not found" that existing tests match), `capped` in `calibration.py`, and `ui_logic.py`.
- [x] Run the suite; expect all green.

### Task 3: GUI rewrite

**Files:** `ui_theme.py`, `ui_widgets.py`, `calibration_dialog.py`, `gui.py`, `tray.py`, `tools/ui_shots.py`

Each bullet maps to a critique finding.

- [x] First run (P1): setup strip under the header; audio errors and the "not a virtual cable" warning appear under the Output menu; starting without an output explains what to do there.
- [x] Keyboard (P1): every button, slider, menu, checkbox and the mode switch is a tab stop with a visible focus state; Space/Enter activate; arrows, PageUp/PageDown, Home/End move sliders; arrows switch the mode; Esc closes and Enter starts the calibration dialog.
- [x] Disabled controls (P1): the Ducking Level row dims in Full Mute; the Local Noise Gate slider and value dim when unticked.
- [x] Messages (P2): info messages clear after 5 s; errors wrap; errors sit next to their source; bind errors use the Task 2 sentence.
- [x] Density and jargon (P2): tooltips on every gate label; "Show advanced" toggles in the Gate and LAN panels.
- [x] Minor: fixed left column width; text colours at 4.5:1 or better; meter end labels, white for user thresholds and yellow only for expected bleed; "—" when there is no reading; calibration shows live levels, warns at the cap, offers Undo; Apply turns blue only when fields differ from the applied settings; the PC's own address is rejected as Peer IP; first hide to the tray shows a notification.
- [x] `tools/ui_shots.py`: capture all states with `PrintWindow`, print the tab order, the left panel width in each state, and the requested window height.
- [x] Run `.\.venv\Scripts\python.exe tools\ui_shots.py`; look at the screenshots; fix what they show; set `minsize` from the measured requested height.

### Task 4: Build hygiene and licences

**Files:** `tools/build_exe.ps1`, `requirements.txt`, `requirements-build.txt`, `THIRD_PARTY_LICENSES.md`, `README.md`

- [x] `build_exe.ps1`: remove `pip install`; fail with the install command when PyInstaller is missing.
- [x] Pin `requirements.txt` to the tested versions; `requirements-build.txt` pins PyInstaller.
- [x] `THIRD_PARTY_LICENSES.md`: every package that ends up in the `.exe`, its version, licence and project URL; pystray's LGPLv3 obligations in plain words.
- [x] README: real clone URL, Python 3.12+ for the pinned set, shared key, keyboard, advanced sections, release checklist, replay limitation.

### Task 5: Verification

- [x] `.\.venv\Scripts\python.exe -m pytest -q`: all tests pass.
- [x] `.\.venv\Scripts\python.exe tools\ui_shots.py`: no traceback, 0 xruns, tab order covers every control.
- [x] `powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1`: builds; the `.exe` opens its window; no process left running.
- [x] `git status --short`: nothing committed, nothing pushed; the user's staged `.claude/` and `CLAUDE.md` untouched.

## Self-review

- Coverage: critique P1 ×3 and P2 ×2 map to Task 3 bullets 1 to 5; minor points to bullet 6; the three non-UI choices map to Tasks 1 and 4. "Reset to defaults" was mentioned in the score table but is not in the chosen scope and is left out.
- Names used across tasks: `derive_key`, `encode_packet`, `decode_packet`, `is_auth_mismatch`, `set_key`, `auth_mismatch`, `packets_rejected_auth`, `describe_bind_error`, `is_virtual_cable`, `parse_network_fields`, `setup_steps`, `HINTS`, `capped`.
