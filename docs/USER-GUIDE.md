[Tiếng Việt](HUONG-DAN-SU-DUNG.md) | **English**

# LAN Mic Crosstalk Suppressor user guide

When two people sit next to each other and both talk on Discord, one person's microphone picks up the other person's voice. This app runs on **both PCs**: the two PCs tell each other their microphone level over the LAN, and the PC that is only picking up bleed closes its own microphone.

This guide is written for version **0.3.0**. Version 0.2.0 has been briefly tested on two real PCs with VB-CABLE. The new parts of 0.3.0 (automatic discovery, automatic tuning, self-update) have only been tested on one PC with a simulated "other PC". If anything doesn't match, please report it as described in [Reporting results](#reporting-results).

The images in this document are staged: IP addresses, PC names and device names are examples.

The app has a short built-in guide: press the **Help** button in the top right corner. The **VI / EN** button below it changes the language; the first time, the app picks Vietnamese automatically if Windows is set to Vietnamese.

## What you need on each PC

| What you need | Notes |
|---|---|
| Windows 10 or 11, with a microphone | |
| Both PCs on the same LAN | Same router or same switch |
| VB-CABLE | Download from https://vb-audio.com/Cable/. Unzip it, run the installer as Administrator, then restart the PC. |
| `LanMicSuppressor.exe` | Download from the [Releases](https://github.com/pdkladykillah/lan-mic-crosstalk-suppressor/releases) page. No need to install Python. |

The `.exe` file is not digitally signed, so Windows may show a SmartScreen warning the first time you open it.

**Using version 0.2.0?** Version 0.2.0 cannot update itself, so download 0.3.0 by hand once and copy it over the old file. Your settings are kept. From 0.3.0 on, the app tells you itself when a new version is available.

## First-time setup

Do this on **both PCs**. The **First-time setup** strip just below the status bar shows which steps are still missing and hides itself once all three are done.

![First launch: looking for the other PC](images/en/01-mo-lan-dau.png)

### 1. Choose the audio devices

- **Input**: your real microphone.
- **Output**: `CABLE Input (VB-Audio Virtual Cable)`. On a PC with VB-CABLE installed, this box is preselected.

If the Output box says `Select output (VB-CABLE not found)`, the PC does not have VB-CABLE yet: install it, then press **Refresh Devices**. Don't choose speakers or headphones as the Output, because your voice will be played on them; the app shows a yellow warning line if you do.

### 2. Connect to the other PC

Open the app on both PCs. The two PCs **find each other automatically** on the LAN:

- Only one other PC: the app connects automatically, and the last line of the LAN section reads `Connected to <name of the other PC>`.
- Several PCs running the app: click the arrow in the **Peer IP** box and choose the right PC name.
- Nothing found (some routers or company networks block this kind of discovery): type the address shown on the **This PC** line of the other PC into the **Peer IP** box, then press **Apply**.

### 3. Allow it through Windows Firewall

On the first run, Windows Firewall asks whether to let the app use the network. Allow it on private networks (Private). If you clicked deny by mistake, open PowerShell as Administrator and run:

```powershell
netsh advfirewall firewall add rule name="LAN Mic Suppressor" dir=in action=allow protocol=UDP localport=45505,45506,47505,47506,50505,50506 remoteip=localsubnet
```

The app uses port 50505 to send microphone levels and 45506 to find the other PC. If Windows has reserved a port (usually because of Hyper-V or WSL), the app switches to a backup port automatically and reports it on the bottom line.

### 4. Press Start Engine

Press **Start Engine** on both PCs. The **Remote Peer** meter starts moving with the voice of the person next to you.

### 5. Choose the microphone in Discord

In Discord, open the voice settings and set **Input Device** to `CABLE Output (VB-Audio Virtual Cable)`. From now on Discord hears your voice through the app, not directly from the microphone.

### 6. Calibrate

When the two PCs are connected and running, the setup strip shows the **Calibrate now** button.

![The app invites you to calibrate](images/en/02-moi-hieu-chuan.png)

![The calibration window](images/en/03-hieu-chuan.png)

1. You stay silent.
2. The person next to you talks loudly into their own microphone, continuously for 5 seconds.
3. Press **Start (5 s)** just before they start talking.

The app measures how many dB louder their voice is on their microphone than on yours, and sets that number as the **Bleed Offset**. The **Undo** button restores the old value. Then swap roles and do it again on the other PC.

If you don't want to calibrate, press **Skip**: automatic mode still learns gradually while you use the app, just more slowly.

If the result says `the maximum`, your microphone hears almost nothing of the other person: check that the Input box is the right device and that the microphone is not muted.

## After setup: let the app take care of it

The **Adjust automatically** switch is on by default. While the two of you talk, the app measures:

- the background noise level of each microphone, to set **Local Noise Gate** and **Remote Trigger Threshold**;
- how much of the neighbour's voice leaks into your microphone, to gradually adjust **Bleed Offset**.

Each time, the app changes only one small step, at most once every 10 seconds, so there are no sudden changes. Press **Show all settings** to see the values in use; while automatic mode is on, these three sliders are greyed out and cannot be dragged. Turn the switch off if you want to adjust them yourself.

The way the app estimates Bleed Offset has only been tested with simulated data, not yet with real voices. If bleed still gets through after a few minutes of talking, press **Auto Calibrate Bleed** again and report the result.

## Quick test

| What you do | Expected result on your PC |
|---|---|
| Both silent | `LOCAL GATE` (grey) |
| Only you talk | `MIC OPEN` (green); people in Discord hear you clearly |
| Only the person next to you talks | `CROSSTALK MUTED` (orange); people in Discord do **not** hear their voice through your microphone |
| Both talk at once | `MIC OPEN`; people in Discord hear both of you |
| The person next to you closes the app | After about 0.2 seconds the LAN line changes to `Peer Offline (Timeout)`; your microphone works as normal |

## Reading the screen

![Running, the person next to you is talking](images/en/04-dang-chay.png)

- **Status bar** at the top: `MIC OPEN`, `LOCAL GATE`, `CROSSTALK MUTED` or `ENGINE STOPPED`.
- **Local Mic**: your microphone level. The white line is the noise gate threshold. The yellow line is the expected bleed level; when the other person is talking and your microphone level is to the left of the yellow line, the app treats it as bleed and closes the microphone.
- **Remote Peer**: the microphone level of the person next to you. The white line is the threshold: they must be louder than this before they are considered able to cause bleed.
- **Bottom line**: latency (`latency`), the number of audio dropouts (`xruns`), the number of packets sent and received.

Errors appear right next to what caused them: audio device errors below the Output box, network errors at the bottom of the LAN section.

## Troubleshooting

The quickest way: open **Help → Troubleshoot** on the PC with the problem, press **Start the check** and follow the yellow text in the dialog (about 30 seconds, both people needed):

1. The app checks the connection, the Shared Key, the output and the experimental option by itself.
2. **The other person talks alone** for 10 seconds while you stay silent.
3. **You talk alone** for 10 seconds while the other person stays silent.

The result is a list of ✓ / ⚠. Each ⚠ line names the cause; where a setting fixes it there is a blue button (for example **Set Bleed Offset to 15.5 dB**). Press it, then **Check again**. The levels of the check are saved as `check-….csv` in `Documents\LanMicSuppressor`, to attach to a report.

The app cannot see Discord: if every line is ✓ and listeners still hear the other person, check that Discord uses the **CABLE Output** microphone.

The ⚠ thresholds (for example "microphone open more than 10 % of the time while the other person talks") are a first guess, not yet checked against real data.

To handle it yourself:

| Symptom | What to do |
|---|---|
| You still hear the neighbour's voice leaking through | Press **Auto Calibrate Bleed** again. If it still leaks, turn off **Adjust automatically** and raise **Safety Margin** 1 dB at a time. |
| You are cut off when both of you talk | Lower **Safety Margin**. |
| The start of your sentence is lost right after the other person stops talking | Lower **Hold Time**. |
| A short "click" leaks through when the other person starts talking | Raise **Lookahead** (in exchange, your voice is delayed by exactly that amount). |
| The LAN line stays at `Looking for the other PC` | Has the app been opened on the other PC? If so, the network may block automatic discovery: type the IP as in step 2. |
| The LAN line stays at `Peer Offline (Timeout)` | Has the other PC pressed Start Engine; is the Peer IP correct; Windows Firewall on both PCs (step 3). |
| The LAN line says the UDP port is already in use | The app is open twice, or another program uses that port. Close the extra copy, or open **Show advanced** in the LAN section and change the port. |
| The LAN line says the Shared Key differs | Type the same string into **Shared Key** on both PCs, or leave both empty. |
| People in Discord can't hear you | The Input Device in Discord must be `CABLE Output`, and the status bar must not be `ENGINE STOPPED`. |
| Crackling, choppy audio, `xruns` keeps rising | Close some heavy programs. If it still happens, write down the number and report it. |
| Calibration says `The peer was too quiet (peak -90 dB…)` | A number below about -85 dB means the microphone **on the other PC** picks up nothing: the mute switch on its headset or cable is on, or Windows has muted that microphone. The **Local Mic** bar on the other PC must move when they talk. |
| Windows says `An Application Control policy has blocked this file`, or the update says Windows blocked the new version | Windows 11 **Smart App Control** blocks `.exe` files that are not code-signed. It is not about admin rights. Open **Windows Security → App & browser control → Smart App Control** to see its state. Turning Smart App Control off lets the app run, but on some Windows versions turning it back on requires reinstalling Windows, so think before you turn it off. |

Hover over the name of each setting to see a short explanation.

## Other options

![All settings and the advanced network section](images/en/05-tat-ca-thong-so.png)

- **Suppression Mode**: `Full Mute` turns the microphone off when bleed is detected; `Ducking` only turns it down by the **Ducking Level**.
- **UDP ports**: default `50505 / 50505`. Change them only if the port is taken.
- **Shared Key**: optional. Type the same string on both PCs so that every packet carries a signature; then other machines on the network cannot fake the microphone level of the person next to you. Both PCs must have the key, or both must leave it empty.
- **Find the other PC automatically**: so that the two PCs can find each other, the app sends your **computer name** to every machine on the same LAN, once a second. Untick it if you don't want that; you then have to type the IP.

These two options are in the **Help** window (top-right button), in the `.exe` only:

- **Show in the Start menu and Windows Search** (on by default): the app adds a Start menu shortcut, so pressing the Windows key and typing `LAN Mic` finds it. If you move the `.exe`, the shortcut follows it the next time the app opens.
- **Start with Windows (in the tray, engine started)** (off by default): when you sign in to Windows, the app starts hidden in the tray and presses **Start Engine** by itself, so Discord gets your microphone right away. If the microphone or the output is still not available after about 30 seconds (a USB headset not plugged in, for example), the window opens with the error.

## Updates

Each time it opens, the app asks GitHub whether there is a new version. This request contains only the app's name and version. When a new version is available, a notification strip appears with an **Update** button:

1. The app downloads the new version to the same folder and checks its SHA-256 hash.
2. It renames the running file to `LanMicSuppressor.exe.old` and puts the new file in its place.
3. It closes and opens the new version by itself; the new version deletes the `.old` file.

If the `.exe` file is in a read-only folder (for example `C:\Program Files`), the app cannot replace itself and will tell you to download from the Releases page. To turn off the check, untick **Check for updates when the app starts** in the Help window.

## Using the keyboard

`Tab` moves through buttons, switches, menus and input boxes; the focused button has a bright border.

| Key | Action |
|---|---|
| `Space` or `Enter` | Press a button, toggle a switch or checkbox, open a menu |
| `←` `→` | Move a slider one step; change Suppression Mode and the language |
| `PageUp` `PageDown` | Move a slider ten steps |
| `Home` `End` | Slider to minimum, maximum |
| `↓` in the Peer IP box | Open the list of PCs found |
| `Enter` / `Esc` in the calibration window | Start measuring / close the window |

## Minimize, quit, uninstall

- Press **X**: the app minimizes to the system tray (next to the clock) and **keeps processing the microphone**. Click the icon to open it again.
- Opening the app again (from the Desktop or Start menu) while it is running brings up the existing window instead of a second copy.
- Quit completely: right-click the icon in the system tray and choose **Quit**. After quitting, Discord no longer receives sound from `CABLE Output`; to use the microphone normally, change the Input Device in Discord back to the real microphone.
- Settings are saved automatically to `%APPDATA%\lan-mic-crosstalk-suppressor\config.json`. Delete this file to return to the defaults.
- Uninstall: open **Help**, untick **Start with Windows** and **Show in the Start menu and Windows Search**, quit the app, then delete the `.exe` file and the `%APPDATA%\lan-mic-crosstalk-suppressor` folder.

## Experimental: remove the other person's voice using their PC's audio

The box **Remove the other person's voice using their PC's audio (experimental)** is at the bottom of the **Gate** panel and is off. When ticked:

- Both PCs send their raw microphone audio to each other over the LAN, about 100 KB/s each way. **Tick it on both PCs.**
- Your PC learns how the other person's voice travels from their microphone to yours and subtracts it. This removes their voice **even while you both talk**, when the ordinary gate has to keep your microphone open.
- It learns only while the other person talks alone, so at first they need to talk for a few seconds while you stay silent.
- Your voice reaches Discord about 30–60 ms later. The app measures this delay every 5 seconds.

The line under the box says what is happening:

| Text | Meaning |
|---|---|
| No audio from the other PC yet | The other PC has not ticked the box, or a firewall blocks it |
| Learning… The delay between the two PCs is not measured yet | Audio arrives; waiting for the other person to talk alone |
| Learning… removing about X dB for now | The delay is measured; still learning |
| **✓ Learned** (green box) | Removing about X dB of the other person's voice; the larger X, the cleaner (10 dB is clearly quieter) |
| Learned for … s but not removing (orange text) | Still not learned after 60 seconds. The gate works as without this option; untick it to drop the extra delay |

**Learned** usually appears after about 20 seconds of conversation. With headphones (no bleed) it never appears, which is correct.

The feature has only been tried in a simulation (the other voice about 16 dB quieter), not yet on two real PCs. If your own voice sounds distorted or echoey, untick the box to go back. When you report, include X and the `latency` line at the bottom of the window.

## Reporting results

When testing, the following information helps fix problems fastest:

1. Which step in this document did not match what actually happened.
2. Whether the two PCs found each other automatically.
3. The results of the five rows in the [Quick test](#quick-test) table on each PC.
4. The **Bleed Offset** value right after calibration, and after about 10 minutes of use in automatic mode.
5. The bottom line of the window: `latency`, `xruns`, `UDP sent / received`.
6. A screenshot of the window when the problem happened.
7. A level recording: open **Help**, click **Record levels for 60 s** on both PCs at the same time, then talk normally, sometimes over each other. After 60 seconds the bottom line of the window shows the path of the `.csv` file in `Documents\LanMicSuppressor`. The file holds only levels (dB) and the microphone state, no audio.

Send it through the project's [Issues](https://github.com/pdkladykillah/lan-mic-crosstalk-suppressor/issues) page.
