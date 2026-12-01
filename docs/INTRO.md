[Tiếng Việt](GIOI-THIEU.md) | **English**

# LAN Mic Crosstalk Suppressor

An app that stops your microphone from picking up the person sitting next to you and sending their voice into Discord.

## When to use it

- Two people sit right next to each other, each on their own Windows PC, in the same Discord channel.
- When the other person talks, your microphone picks up their voice, so Discord hears their voice twice, or there is an echo.
- Both PCs are on the same LAN (same router), and VB-CABLE is installed on each of them.
- You don't need it if you wear headphones in a room on your own, or if the two people sit far apart.

![The interface while blocking bleed](images/en/04-dang-chay.png)

## Basics: these are the only steps you need

1. **Input**: choose your real microphone.
2. **Output**: choose `CABLE Input (VB-Audio Virtual Cable)`.
3. **Peer IP**: usually the app finds it automatically. If not, type the other PC's IP into this box and press **Apply**.
4. **Start Engine**: press it on both PCs. When the green dot *Connected to…* appears, you're done.
5. **Discord** → Voice → Input Device: choose `CABLE Output (VB-Audio Virtual Cable)`.
6. **Auto Calibrate Bleed**: you stay silent while the other person talks loudly for 5 seconds. Then swap roles and do it on the other PC.
7. Leave **Adjust automatically** on. From here on, you don't need to adjust anything else.

The badge at the top shows the microphone status:

- **MIC OPEN** (green): you are talking, the microphone is on.
- **LOCAL GATE** (grey): you are silent, the microphone is closed.
- **CROSSTALK MUTED** (orange): only the person next to you is talking, and your microphone is closed so their voice doesn't leak through.

Pressing X minimizes the app to the tray by the clock, and it keeps running. To quit completely: right-click the icon → Quit.
Opening the app again while it runs brings up the same window, not a second copy.

To find the app: press the Windows key and type `LAN Mic`. To have it start when the PC starts: **Help** → tick **Start with Windows**.

## Advanced

Press **Show all settings** (Gate section) and **Show advanced** (LAN section) to see the sliders below. Hover over a slider's name to see an explanation.

![The interface with all settings](images/en/05-tat-ca-thong-so.png)

### Gate

When **Adjust automatically** is on, the first three sliders are locked and the app sets their values itself. Only when you turn it off can you adjust them by hand.

| Setting | Default | Meaning and when to change it |
|---|---|---|
| Bleed Offset | 18 dB | How much louder the other person is on their microphone than on yours. Let **Auto Calibrate Bleed** measure it; don't adjust it by hand. |
| Remote Trigger Threshold | -35 dB | The other person must talk louder than this before the app considers blocking. If they talk quietly and still leak through: lower it. |
| Local Noise Gate | on, -45 dB | Closes the microphone while you are silent, so fan or keyboard noise doesn't get through. If the start of your sentences is lost: lower it. If there is still noise: raise it. |
| Safety Margin | 4 dB | How aggressively to block. Bleed still gets through: raise it. You get cut off when both of you talk: lower it. |
| Suppression Mode | Full Mute | **Full Mute** means complete silence. **Ducking** only turns the volume down, which sounds smoother but may still let a little bleed through. |
| Ducking Level | -30 dB | Only used with Ducking: how much to turn it down (-30 dB leaves about 3% of the volume). |
| Hold Time | 150 ms | Keeps the microphone closed a little longer after the other person stops talking, to block room echo. If you can still hear the tail of their voice: raise it. |
| Lookahead | 10 ms | Delays the audio slightly so the microphone can close before the bleed gets through. This value is added directly to the latency, so usually leave it as is. |

### LAN

| Setting | Default | Meaning |
|---|---|---|
| UDP ports | 50505 / 50505 | Left: the port this PC listens on. Right: the port of the other PC. Change only if the port is taken; the app reports it and switches ports by itself. |
| Shared Key | empty | Type the same string on both PCs to sign packets, so that unknown machines can't spoof them. Both PCs must match. |
| Find the other PC automatically | on | Broadcasts a signal on the LAN so the two PCs can find each other. Turn it off if you don't want to send your PC's name out on the network. |

### Status line at the bottom

- **latency 22+32+10 ms**: latency in + out + lookahead. About 60–70 ms is normal.
- **xruns**: the number of times the audio stuttered. Should be 0.
- **UDP sent / received**: these two numbers should keep increasing. If the received number stays at 0, check the firewall and the other PC's IP.

Full guide: [USER-GUIDE.md](USER-GUIDE.md)
