[Tiếng Việt](README.md) | **English**

# LAN Mic Crosstalk Suppressor

Two Windows PCs placed right next to each other, on the same LAN, both using Discord: when one person talks loudly, the microphone of the PC next to them picks up their voice. This app runs on both PCs, exchanges microphone levels over local UDP, and closes the microphone of the PC that is picking up the bleed before the audio reaches Discord through a virtual microphone (VB-CABLE).

```text
[PC B] Mic B -> RMS/dB -> UDP (9 bytes, 100 packets/s) --+
                                                          v
[PC A] Mic A -> RMS/dB -> Differential Smart Gate -> CABLE Input -> Discord
```

Quick introduction, with screenshots: [docs/INTRO.md](docs/INTRO.md). If you only want to use the app and don't need to read the source code: see the [User guide](docs/USER-GUIDE.md) and download `LanMicSuppressor.exe` from the [Releases](https://github.com/pdkladykillah/lan-mic-crosstalk-suppressor/releases) page. The English docs are [docs/INTRO.md](docs/INTRO.md) and [docs/USER-GUIDE.md](docs/USER-GUIDE.md) (Vietnamese originals: [docs/GIOI-THIEU.md](docs/GIOI-THIEU.md) and [docs/HUONG-DAN-SU-DUNG.md](docs/HUONG-DAN-SU-DUNG.md)).

## Status

All three phases of the spec are done, plus, in 0.3.0: a Vietnamese and English interface, automatic discovery of the other PC on the LAN, automatic tuning of the settings, in-app help and self-update. Version 0.2.0 has been briefly tested on two real PCs with VB-CABLE; the new parts of 0.3.0 have only been tested on one PC with a simulated peer. See [Known limitations](#known-limitations).

## Installation

[VB-CABLE](https://vb-audio.com/Cable/) is required on **both PCs**. Running from source requires Python 3.12 or later (the versions pinned in `requirements.txt` have been tested on Python 3.14).

```powershell
git clone https://github.com/pdkladykillah/lan-mic-crosstalk-suppressor.git
cd lan-mic-crosstalk-suppressor
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m lan_mic_suppressor
```

Or build a single `.exe` file that does not need Python installed on the PC that runs it. The build script does not install anything by itself; PyInstaller must be installed first:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1   # outputs dist\LanMicSuppressor.exe
```

## First-time setup (do this on both PCs)

Step-by-step guide for users (in English, with screenshots): [docs/USER-GUIDE.md](docs/USER-GUIDE.md). Summary, with the English button names:

1. **Output**: choose `CABLE Input (VB-Audio Virtual Cable)`; **Input**: choose the real microphone. On a PC with VB-CABLE installed, Output is preselected.
2. Open the app on both PCs: the two PCs find each other on the LAN. If several PCs show up, pick one in the **Peer IP** box; if none shows up, type the IP and press **Apply**.
3. Press **Start Engine** on both PCs.
4. In Discord: set **Input Device** to `CABLE Output (VB-Audio Virtual Cable)`.
5. When the app invites you, press **Calibrate now**: you stay silent while the person next to you talks loudly for 5 seconds. Swap roles on the other PC. After that, leave **Adjust automatically** on.

On the first run Windows Firewall will ask; or create a rule in PowerShell with admin rights:

```powershell
netsh advfirewall firewall add rule name="LAN Mic Suppressor" dir=in action=allow protocol=UDP localport=45505,45506,47505,47506,50505,50506 remoteip=localsubnet
```

Pressing X on the window minimizes the app to the system tray and the engine keeps running; the first time, a notification reminds you. Quit completely with **Quit** in the tray icon's menu.

Only one copy runs per Windows session: opening the app while it is already running (even hidden in the tray) brings that window to the front instead of starting a second copy. Two copies would both play into VB-CABLE and Windows would mix the two streams. `--headless` and `--list-devices` are not limited.

The `.exe` adds a Start menu shortcut so Windows Search finds it, and can start with Windows: hidden in the tray with the engine started (`--background`). Both options are in the Help window; the shortcut lives in `%APPDATA%\Microsoft\Windows\Start Menu\Programs` and the startup entry in `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`, both for the current user only.

## Reading the interface

| Badge | Meaning |
|---|---|
| `MIC OPEN` (green) | The microphone is open |
| `LOCAL GATE` (grey) | You are silent, the noise gate is closed |
| `CROSSTALK MUTED` (orange) | The microphone is picking up the person next to you and is closed |

On the two level meters, the white line is the threshold you set (the noise gate on the **Local Mic** meter, the trigger threshold on the **Remote Peer** meter). The yellow line on the **Local Mic** meter is the expected bleed level: a microphone level to the left of the yellow line while the other person is talking is treated as bleed.

Errors appear right next to what caused them: audio device errors below the Output box, network errors at the bottom of the LAN section.

### Keyboard

`Tab` moves through every button, slider, menu and input box; the focused control turns a bright colour.

| Key | Action |
|---|---|
| `Space` / `Enter` | Press a button, open a menu, toggle a checkbox |
| `←` `→` | Move a slider one step; change Suppression Mode |
| `PageUp` `PageDown` | Move a slider ten steps |
| `Home` `End` | Slider to minimum, maximum |
| `Enter` / `Esc` in the Calibrate window | Start measuring / close |

## Tuning

By default **Adjust automatically** is on: the app sets Bleed Offset, Local Noise Gate and Remote Trigger Threshold itself (see [Automation](#automation)), and those three sliders are locked. The sliders are behind **Show all settings**; hover over a name to see an explanation. The two UDP ports, Shared Key and the automatic discovery switch are behind **Show advanced** in the LAN section.

| Slider | Default | Meaning |
|---|---|---|
| Bleed Offset | 18 dB | When the other person talks, how many dB louder their microphone is than yours. Best left for Auto Calibrate to fill in. |
| Safety Margin | 4 dB | Added on top of the expected bleed level. Raise it if bleed still gets through, lower it if your microphone is cut off when both of you talk. |
| Remote Trigger Threshold | -35 dB | The other person must be louder than this before they are considered able to cause bleed. |
| Local Noise Gate | on, -45 dB | An ordinary noise gate for your microphone. |
| Suppression Mode / Ducking Level | Full Mute / -30 dB | Mute completely, or only lower the volume. |
| Hold Time | 150 ms | Stays closed a little longer after the bleed ends, to block room echo. |
| Lookahead | 10 ms | Delays the output signal so the gate closes before the bleed gets through. Added directly to the total latency. |

Decision rule, with `expected = peer - bleed_offset + safety_margin`:

1. `peer > remote_threshold` and `local <= expected`: bleed, close the microphone.
2. `peer > remote_threshold` and `local > expected`: both people are talking, keep the microphone open.
3. `peer <= remote_threshold`: ordinary noise gate.

If the other PC closes the app or loses the network for more than 0.2 seconds, the `peer` level is treated as silence and the microphone works as normal.

The configuration is saved automatically to `%APPDATA%\lan-mic-crosstalk-suppressor\config.json`. This file also has `attack_ms` (3), `release_ms` (50), `local_hold_ms` (200), `block_size` (480), `send_rate_hz` (100), `peer_timeout_s` (0.2), which are not in the interface.

## Automation

| Part | How it works | Module |
|---|---|---|
| Finding the other PC | Every second, sends a broadcast beacon (`LMCS`, version, level receive port, random id, PC name) to ports 45506, 47506 and 50506; listens on the first port that can be opened. If exactly one PC is seen within 2 seconds, pairs automatically; if the paired PC changes IP, follows it by name. | `discovery.py` |
| Blocked port | When the app opens, if the receive port (default 50505) is busy or reserved by Windows, the app tries 45505 then 47505 and reports it. The other PC learns the new port through the beacon. | `app.py` |
| Settings | Noise gate threshold = 10th percentile of the microphone level over 60 seconds + 8 dB; other PC's threshold = 10th percentile of the other PC's level + 12 dB; Bleed Offset = 75th percentile of `peer - local` over the 100 ms windows in which the other PC is loud and this microphone is above the noise gate threshold. At most one step (0.5 dB or 1 dB) every 10 seconds. | `auto_tune.py` |
| Updates | The `.exe` build queries `api.github.com/repos/.../releases/latest` on startup; if there is a new version it shows a banner, and pressing **Update** downloads `LanMicSuppressor.exe` and `SHA256SUMS.txt`, checks the hash, renames the running file to `.old`, puts the new file in place and restarts. | `updater.py` |

The auto-tuning constants are an initial design, tested only with simulated data (`tests/test_auto_tune.py`), not yet checked against real recordings. The beacon sends the PC name to every machine on the LAN; untick **Find the other PC automatically** to turn it off.

## Shared Key (optional)

By default UDP packets are not signed: any machine on the LAN that can spoof the other PC's IP address can send fake levels and make your microphone close. Type the same string into **Shared Key** on both PCs (LAN, Show advanced) so that every packet carries an HMAC-SHA256 signature.

- Both PCs must have the key, or both must leave it empty. If they differ, the status line reports that the Shared Key differs and the microphone behaves as if the other PC were offline.
- With a key, packets are 17 bytes (the spec's 9 bytes + 8 bytes of signature); without a key, exactly 9 bytes as in the spec.
- The key is stored as plain text in `config.json`.
- The key does not protect against replay: a packet captured on the network can be sent again while the other PC is silent or has been offline for more than 0.2 seconds.

## Experimental: cancelling with the other PC's audio

Off by default; turned on with the box at the bottom of the Gate panel (`reference_cancel` in `config.json`), on both PCs.

- `audio_link.py`: every 10 ms the raw microphone goes out as 16-bit 48 kHz PCM on the same UDP socket (`version` 3, or 4 with an HMAC when a Shared Key is set), about 97 KB/s each way. Older versions drop these datagrams as malformed. A jitter buffer holds about 20 ms and absorbs the drift between the two sound cards by skipping or repeating one sample.
- `crosstalk_cancel.py`: partitioned-block frequency-domain NLMS (300 ms, 30 blocks of 10 ms). It learns only while the gate is in CROSSTALK (the other person alone) and the (delayed) microphone is no louder than the reference's loudest level over 60 ms minus Bleed Offset plus the safety margin; during double-talk it only subtracts. The CROSSTALK state alone is not enough: it lags the local voice by a few blocks, and in 0.5.0–0.5.1 the filter learning from it also learned the local voice (simulation: the other voice 5.8 dB louder instead of quieter). The microphone is delayed so the reference arrives first; the delay is measured with GCC-PHAT every 5 s on the blocks where the other person talks alone and set to the reference's age + 10 ms (20–150 ms). A result counts only when two measurements in a row agree within 2 ms; without bleed (headphones) the correlation peak jumps around and the delay stays as it is.
- "Learned" (`ReferencePath.learned`): the delay is measured, the filter has learned for at least 3 s since its last reset and removes at least 6 dB; it is dropped below 3 dB.
- The level sent to the other PC is still measured on the raw, undelayed microphone.
- Simulation of the whole chain as the app runs it (`tools\cancel_sim.py`: real gate, delayed microphone, 10 dB speech flutter, 60 s): the other voice 16.5 dB quieter while they talk alone, bleed through the gate 4.5 % of the time (feature off: 6.0 %), "Learned" after about 20 s; knowing exactly when the other person talks alone would give 22.6 dB. Headphones (no bleed): never learned, delay unchanged. The filter alone (`--rooms`, told when the other person talks): 21.7 dB while they talk alone and 16.9 dB while both talk; 0.6 s reverberation: 18.7 / 16.4 dB; 50 ppm clock drift: 14.7 / 13.1 dB; 2 % packets lost: 14.5 / 13.5 dB. Not yet tried on two real PCs.
- Cost: about 0.15 ms of the audio callback per 10 ms block measured alone (`tools\bench_cancel.py`), about 0.8 ms with the window running.

## Command line

```powershell
python -m lan_mic_suppressor --list-devices
python -m lan_mic_suppressor --headless --peer 192.168.1.20 --input "Microphone" --save
```

`--headless` runs the engine in the console without opening the interface. `--bind IP` listens for UDP on one network adapter only. `--key TEXT` sets the Shared Key. `--lang vi|en|auto` chooses the language. `--background` starts hidden in the tray with the engine started. `--update` (`.exe` build only) installs a new version if there is one, then exits. `--config PATH` uses a different configuration file.

## Known limitations

- Version 0.2.0 has been briefly tested on two real PCs. Automatic discovery, automatic tuning and self-update in 0.3.0 have only been tested on one PC with a simulated peer on loopback; self-update has been tested end to end with a real `.exe` file and a fake release on a local server.
- The automatic tuning of Bleed Offset has not yet been checked against real voices.
- Automatic discovery uses broadcast; if the router or company network blocks broadcast, you have to type the IP.
- The SHA-256 hash of an update only protects against a corrupted download, not against someone who takes over the GitHub account (the hash is in the same release).
- With every section open at once, the window is about 750 px tall; on a shorter screen the window stops at the screen height and you need to close a section.
- The latency reported by PortAudio on the development machine (WASAPI, built-in laptop microphone) is about 22 ms in + 32 ms out, higher than the spec's 20 ms target. This number depends on the device.
- Hold Time keeps the microphone closed only while nothing suggests you are talking. The sign is your voice at least 2 dB above the expected bleed for 2 blocks in a row (20 ms), compared with the other person's loudest level over the last 60 ms. Versions 0.4.1–0.5.0 needed only 1 block and compared with the current level, so peaks in the bleed were taken for your voice and the microphone let the bleed through. In the simulation with 10 dB of real-speech flutter (`tools\conversation_sim.py`) the bleed let through fell from 25 % (0.5.0) to about 3 %; when both people talk at once, about 8 % of your speech is cut, about 28 % if you talk 6 dB quieter than the other person. These numbers are from simulation only and have not been measured on two real PCs.
- Screen readers cannot read the interface (a Tk limitation); the keyboard does work.
- The `.exe` file is not digitally signed.

## Development

```powershell
.\.venv\Scripts\python.exe -m pytest           # tests, no sound card needed
.\.venv\Scripts\python.exe tools\bench_gate.py  # processing time per block
.\.venv\Scripts\python.exe tools\replay_levels.py levels-....csv  # replay a level recording through gate versions
.\.venv\Scripts\python.exe tools\ui_shots.py    # captures every UI state into build\ui-shots
```

`tools\ui_shots.py` needs an output device that does not play sound (default "Steam Streaming Speakers", change it with `--output`). It also prints the contrast ratio of the text colours, the Tab order and the results of keyboard control. `tools\doc_shots.py` regenerates the images in `docs\images` for the guide, with example IP addresses and device names.

| Module | Role |
|---|---|
| `dsp_gate.py` | Decision rule, hold, gain ramp, lookahead delay line |
| `network.py` | UDP packet (`version:u8`, `sequence:u32`, `level_db:f32`, little-endian; plus 8 bytes of HMAC when a Shared Key is set), timeout, dropping out-of-order packets |
| `audio_engine.py` | WASAPI stream: mic -> gate -> cable |
| `calibration.py` | Computes Bleed Offset from a 5-second sample |
| `config.py` | Defaults, value validation, JSON read/write |
| `app.py` | Ties the parts above together; shared by the GUI and the command line |
| `discovery.py`, `auto_tune.py`, `updater.py` | Automatic discovery, automatic tuning, self-update (see [Automation](#automation)) |
| `audio_link.py`, `crosstalk_cancel.py` | Experimental: raw microphone over the LAN, adaptive cancellation of the other voice (see [Experimental](#experimental-cancelling-with-the-other-pcs-audio)) |
| `i18n.py` | All interface text, in English and Vietnamese; errors in the core carry a code for the interface to translate |
| `ui_logic.py` | Input validation, setup steps (no Tk, tested) |
| `ui_theme.py`, `ui_widgets.py` | Colour palette; level meter, tooltip, keyboard support, slider row |
| `gui.py`, `calibration_dialog.py`, `help_window.py`, `tray.py` | Main window, calibration, help, tray icon |
| `troubleshoot.py`, `troubleshoot_dialog.py` | Troubleshooting: 3 guided steps (connection, the other person alone, you alone), analysis of the recorded levels, suggested fixes |
| `level_recorder.py` | Records levels, state and gain per 10 ms block (no audio) for diagnostics |
| `icon.py`, `single_instance.py`, `shell_integration.py` | Icon drawn in code; one window per Windows session; Start menu shortcut and start with Windows |
| `main.py` | Entry point |

The audio callback uses no locks, no logging and no socket calls. It exchanges data with the network and GUI threads through reference assignment and a preallocated ring buffer.

`ui_widgets.py` uses customtkinter's internal `_canvas` attribute to receive keyboard focus, so `requirements.txt` pins the exact version; run `tools\ui_shots.py` again before upgrading customtkinter.

### Releasing the `.exe` file

1. `.\.venv\Scripts\python.exe -m pytest` and `tools\ui_shots.py` run clean.
2. Bump `__version__` in `lan_mic_suppressor/__init__.py` and `version` in `pyproject.toml`.
3. `tools\build_exe.ps1`; the `dist\` folder contains `LanMicSuppressor.exe`, `SHA256SUMS.txt`, `LICENSE.txt`, `THIRD_PARTY_LICENSES.md`.
4. Create a release with the tag `vX.Y.Z` and upload all four files. **Do not mark it as a pre-release**: the updater only sees regular releases, and only installs when the release has both `LanMicSuppressor.exe` and `SHA256SUMS.txt`. The license notice files must ship with the `.exe` because it contains pystray (LGPL-3.0).

`tools\ui_shots.py --lang en --out <folder>` captures the English interface. To test the updater with a local server: set the environment variable `LMCS_UPDATE_URL` to point to a JSON that looks like the GitHub API (downloading over `http` is only allowed when this variable is set).

## License

MIT. See [LICENSE](LICENSE). Third-party software included in the `.exe` file: [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).
