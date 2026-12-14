"""Interface text in English and Vietnamese.

Core modules raise errors and return results with a message *code* plus
parameters; `t()` turns a code into text in the current language. English is
the fallback for a missing key and the language of the command line.
"""

from __future__ import annotations

import string
import sys

LANGUAGES = ("vi", "en")
_VIETNAMESE_PRIMARY_LANGID = 0x2A

_current = "en"


def detect_language() -> str:
    """Vietnamese when Windows' display language is Vietnamese, else English."""
    if sys.platform != "win32":
        return "en"
    try:
        import ctypes

        langid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
    except (AttributeError, OSError):
        return "en"
    return language_for_langid(langid)


def language_for_langid(langid: int) -> str:
    return "vi" if langid & 0x3FF == _VIETNAMESE_PRIMARY_LANGID else "en"


def resolve(setting: str) -> str:
    """Config value ("auto", "vi", "en") to a language code."""
    return setting if setting in LANGUAGES else detect_language()


def set_language(language: str) -> None:
    global _current
    _current = language if language in LANGUAGES else "en"


def get_language() -> str:
    return _current


def text(language: str, key: str, **params) -> str:
    template = STRINGS.get(language, {}).get(key) or STRINGS["en"].get(key, key)
    return template.format(**params) if params else template


def t(key: str, **params) -> str:
    return text(_current, key, **params)


def variants(key: str) -> set[str]:
    """The text of `key` in every language (to recognise placeholder values)."""
    return {text(language, key) for language in LANGUAGES}


def placeholders(template: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(template) if name}


STRINGS: dict[str, dict[str, str]] = {
    "en": {
        # ---- header and setup
        "badge.open": "MIC OPEN",
        "badge.local_gate": "LOCAL GATE",
        "badge.crosstalk": "CROSSTALK MUTED",
        "badge.stopped": "ENGINE STOPPED",
        "badge.open.sub": "Your microphone is on.",
        "badge.local_gate.sub": "You are quiet, so your microphone is closed.",
        "badge.crosstalk.sub": "Only the other person is talking: your microphone is closed.",
        "badge.stopped.sub": "Press Start Engine to begin.",
        "engine.start": "Start Engine",
        "engine.stop": "Stop Engine",
        "help.button": "Help",
        "setup.title": "First-time setup",
        "setup.output": "Choose the Output",
        "setup.peer": "Connect to the other PC",
        "setup.calibrate": "Calibrate",
        "setup.calibrate_now": "Calibrate now",
        "setup.skip": "Skip",
        # ---- meters
        "meter.local": "Local Mic",
        "meter.remote": "Remote Peer",
        "legend.thresholds": "| thresholds",
        "legend.bleed": "| bleed expected from the peer",
        # ---- devices
        "panel.devices": "Audio devices",
        "device.input": "Input",
        "device.output": "Output",
        "device.refresh": "Refresh Devices",
        "device.get_cable": "Open the VB-CABLE download page",
        "device.none": "(no devices)",
        "device.select_output": "Select output (VB-CABLE not found)",
        "device.speaker_warning": "This Output is not a virtual cable: your microphone will be played out loud on it.",
        "device.found": "Found {inputs} input and {outputs} output devices.",
        "device.list_failed": "Windows did not return the list of audio devices. ({reason})",
        "device.stream_stopped": "The audio stream stopped. Was a device unplugged? Press Refresh Devices, then Start Engine.",
        "device.callback_failed": "Audio processing failed and the output is silent. Stop and start the engine. ({reason})",
        # ---- LAN
        "panel.lan": "LAN",
        "lan.this_pc": "This PC",
        "lan.peer_ip": "Peer IP",
        "lan.peer_placeholder": "type an IP or pick a PC",
        "lan.local_port": "The first UDP port",
        "lan.peer_port": "The second UDP port",
        "lan.ports": "UDP ports",
        "lan.ports_hint": "Left: the port this PC listens on. Right: the port of the other PC. Both are 50505 unless that port is taken.",
        "lan.shared_key": "Shared Key",
        "lan.key_placeholder": "optional, same on both PCs",
        "lan.discovery": "Find the other PC automatically",
        "lan.apply": "Apply",
        "lan.show_advanced": "Show advanced (ports {local} / {peer}, {keystate})",
        "lan.key_set": "key set",
        "lan.no_key": "no key",
        "common.hide_advanced": "Hide advanced",
        "status.enter_peer": "●  Enter the other PC's IP and press Apply",
        "status.searching": "●  Looking for the other PC. Open the app on it too.",
        "status.choose_peer": "●  {count} PCs found. Pick one in Peer IP.",
        "status.online": "●  Connected (Online)",
        "status.online_named": "●  Connected to {name}",
        "status.offline": "●  Peer Offline (Timeout)",
        "status.key_mismatch": "●  The other PC is sending, but its Shared Key differs. Enter the same Shared Key on both PCs.",
        "msg.applied": "Network settings applied.",
        "msg.paired": "Connected automatically to {name} ({ip}).",
        "msg.peer_moved": "{name} now uses {ip}; following it.",
        "msg.port_changed": "Port {old} could not be opened, so this PC now uses port {new}. The other PC picks it up through Find automatically.",
        "msg.engine_running": "Engine running.",
        "msg.engine_stopped": "Engine stopped.",
        "msg.save_failed": "Settings could not be saved: {reason}",
        "form.peer_ip_invalid": "Peer IP must be an IPv4 address such as 192.168.1.20.",
        "form.own_ip": "That is the address of this PC. Enter the address shown on the other PC.",
        "form.port_invalid": "{field} must be a number from 1 to 65535.",
        "form.key_too_long": "Shared Key can be at most {max} characters.",
        "net.port_in_use": "UDP port {port} is already in use (is this app already running?). Change the first number under UDP ports and press Apply.",
        "net.port_denied": "Windows refused access to UDP port {port}. Change the first number under UDP ports and press Apply.",
        "net.port_error": "Cannot open UDP port {port}: {reason}",
        # ---- gate
        "panel.gate": "Gate",
        "gate.auto": "Adjust automatically",
        "gate.calibrate": "Auto Calibrate Bleed",
        "gate.show_settings": "Show all settings",
        "gate.hide_settings": "Hide settings",
        "gate.auto_note": "The app sets Bleed Offset and both thresholds while you talk.",
        "slider.bleed_offset_db": "Bleed Offset",
        "slider.safety_margin_db": "Safety Margin",
        "slider.remote_threshold_db": "Remote Trigger Threshold",
        "slider.local_threshold_db": "Local Noise Gate",
        "slider.duck_gain_db": "Ducking Level",
        "slider.hold_ms": "Hold Time",
        "slider.lookahead_ms": "Lookahead",
        "mode.label": "Suppression Mode",
        "mode.mute": "Full Mute",
        "mode.duck": "Ducking",
        "hint.auto_tune": "While this is on, the app measures your room as you talk and sets Bleed Offset, Local Noise Gate and Remote Trigger Threshold. Turn it off to set them yourself.",
        "hint.bleed_offset_db": "How much louder the other person is on their own microphone than on yours. Auto Calibrate measures it.",
        "hint.safety_margin_db": "Added on top of the expected bleed. Raise it if their voice still leaks through; lower it if you are cut off when both of you talk.",
        "hint.remote_threshold_db": "The other person must be louder than this before their voice can count as bleed.",
        "hint.local_threshold_db": "Ordinary noise gate: your microphone closes while you are quieter than this.",
        "hint.suppression_mode": "Full Mute silences your microphone while it only hears the other person. Ducking turns it down instead.",
        "hint.duck_gain_db": "How far Ducking turns your microphone down. Used only in Ducking mode.",
        "hint.hold_ms": "Keeps the microphone closed this long after the bleed ends, to cover room echo.",
        "hint.lookahead_ms": "Delays your audio so the gate closes before the bleed gets through. Adds the same amount of latency.",
        "gate.reference": "Remove the other person's voice using their PC's audio (experimental)",
        "hint.reference": "Both PCs send their raw microphone audio to each other over the LAN (about 100 KB/s each way). This PC learns how the other person's voice reaches its microphone and subtracts it, also while you both talk. Tick it on both PCs. Your voice reaches Discord about 50 ms later.",
        "reference.waiting": "No audio from the other PC yet. Tick this option on both PCs.",
        "reference.learning": "Learning: let the other person talk alone for a few seconds ({seconds} s so far). The delay between the two PCs is not measured yet.",
        "reference.learning_erle": "Learning ({seconds} s so far): removing about {erle} dB of the other person's voice for now.",
        "reference.learned": "✓ Learned: removing about {erle} dB of the other person's voice. Extra delay {delay} ms.",
        "reference.not_working": "Learned for {seconds} s but not removing the other person's voice yet. The gate still works as without this option; untick it to drop the extra delay.",
        "reference.stopped": "Works while the engine runs.",
        "reference.unsupported": "Needs 48000 Hz and 480-sample blocks (sample_rate and block_size in config.json).",
        "diag.record": "Record levels for 60 s",
        "diag.started": "Recording the levels the gate sees for 60 s (no audio). Talk as usual, both at once too.",
        "diag.needs_engine": "Press Start Engine first: the recording needs the engine running.",
        "diag.saved": "Levels saved to {path}. Attach this file to your report.",
        "diag.failed": "The level recording could not be saved: {reason}",
        # ---- footer
        "stats.latency": "latency {inp}+{out}+{look} ms   ",
        "stats.counters": "xruns {xruns}   UDP sent {sent} / received {received}",
        # ---- tray
        "tray.show": "Show window",
        "tray.toggle": "Start / Stop engine",
        "tray.quit": "Quit",
        "tray.notice": "Still running. Your microphone is still being processed. Right-click this icon to quit.",
        # ---- calibration
        "cal.title": "Auto Calibrate Bleed",
        "cal.instructions": (
            "1. Stay silent at this PC.\n"
            "2. Ask the person next to you to talk loudly into their microphone for 5 seconds.\n"
            "3. Press Start just before they begin.\n\n"
            "The app compares how loud they are on their microphone with how loud they are "
            "on yours, and sets Bleed Offset to the difference."
        ),
        "cal.start": "Start (5 s)",
        "cal.again": "Run again",
        "cal.close": "Close",
        "cal.undo": "Undo",
        "cal.engine_stopped": "The engine is stopped. Close this window and press Start Engine first.",
        "cal.peer_offline": "The peer is offline. Start the app and the engine on the other PC.",
        "cal.listening": "Listening, {left} s left. Stay silent.\nPeer {remote} dB, this microphone {local} dB",
        "cal.result_extra": "Peer peaked at {peak} dB ({windows} loud segments). It was {previous} dB before.",
        "cal.undone": "Bleed Offset is back at {value} dB.",
        "calib.no_audio": "No audio was captured. Is the engine running?",
        "calib.nothing_received": "Nothing received from the peer. Is it connected and running?",
        "calib.too_quiet": "The peer was too quiet (peak {peak} dB, needs more than {threshold} dB). Ask them to speak loudly.",
        "calib.not_enough": "Not enough loud speech from the peer. Ask them to keep talking for the whole 5 seconds.",
        "calib.stay_silent": "This microphone was as loud as the peer's. Stay silent during calibration and try again.",
        "calib.ok": "Bleed Offset set to {offset} dB.",
        "calib.ok_capped": "Bleed Offset set to {offset} dB, the maximum. This microphone heard almost nothing of the peer: check that it is the right input and not muted.",
        # ---- audio errors
        "audio.input_not_found": "Input device not found: '{name}'. Press Refresh Devices and choose it again.",
        "audio.no_input": "No microphone found. Plug one in and press Refresh Devices.",
        "audio.output_not_found": "Output device not found: '{name}'. Press Refresh Devices and choose it again.",
        "audio.no_cable": "No '{hint}' device on this PC. Install VB-CABLE and press Refresh Devices, or choose an Output yourself.",
        "audio.open_failed": "Windows could not start audio between '{input}' and '{output}'. Press Refresh Devices or choose another device. ({reason})",
        # ---- update
        "update.available": "Version {version} is available.",
        "update.install": "Update",
        "update.later": "Later",
        "update.downloading": "Downloading the update: {percent} %",
        "update.restarting": "Update installed. Restarting...",
        "update.failed": "The update failed: {reason}. Download it from the Releases page.",
        "update.not_writable": "This folder is read-only, so the app cannot replace itself. Download the new version from the Releases page.",
        "update.verify_failed": "the download did not match its checksum and was deleted",
        "update.blocked": "Windows blocked the new version (Smart App Control or another app control policy), so the current version was kept. Download it from the Releases page, or see the user guide.",
        "update.restart_blocked": "Windows blocked the new version from starting (Smart App Control or another app control policy). The previous version was put back: open the app again to keep using it.",
        "update.check_now": "Check for updates",
        "update.checking": "Checking for updates...",
        "update.up_to_date": "You have the latest version ({version}).",
        "update.source": "Running from source: update with git pull.",
        "update.auto_check": "Check for updates when the app starts",
        "shell.start_with_windows": "Start with Windows (in the tray, engine started)",
        "shell.start_menu": "Show in the Start menu and Windows Search",
        "shell.exe_only": "Start with Windows and the Start menu entry are only available in the .exe.",
        "shell.failed": "Could not update the Start menu shortcut or the startup entry: {reason}",
        "update.check_failed": "Could not reach GitHub ({reason}).",
        # ---- help
        "help.title": "Help",
        "help.version": "Version {version}",
        "help.open_guide": "Full guide on GitHub",
        "help.report": "Report a problem",
        "help.body": (
            "WHAT IT DOES\n"
            "Two people sit next to each other on Discord. When one talks, the other's microphone picks it up. "
            "This app runs on both PCs, tells the other PC how loud your microphone is, and closes the "
            "microphone that only hears the neighbour.\n\n"
            "SETUP, ON BOTH PCS\n"
            "1. Install VB-CABLE and restart the PC.\n"
            "2. Input: your real microphone. Output: CABLE Input (VB-Audio Virtual Cable).\n"
            "3. Open the app on both PCs. They find each other on the LAN; if several PCs show up, pick the "
            "other one in Peer IP. You can also type its address (shown as This PC on that machine).\n"
            "4. Press Start Engine on both PCs. Allow the app through Windows Firewall when asked.\n"
            "5. In Discord, set Input Device to CABLE Output (VB-Audio Virtual Cable).\n"
            "6. Press Calibrate when the app asks: stay silent while the other person talks loudly for 5 seconds. "
            "Then swap.\n\n"
            "AFTER THAT\n"
            "Leave 'Adjust automatically' on: the app keeps tuning itself while you talk. Turn it off only if "
            "you want to set the values yourself (hover over a name to see what it does).\n\n"
            "READING THE WINDOW\n"
            "MIC OPEN: your microphone is on. LOCAL GATE: you are silent, so it is closed. CROSSTALK MUTED: "
            "it only hears the other person, so it is closed.\n"
            "On the meters, white lines are thresholds and the yellow line is the bleed expected from the "
            "other PC.\n\n"
            "PROBLEMS\n"
            "Their voice still leaks: run Calibrate again, or raise Safety Margin.\n"
            "You are cut off when both talk: lower Safety Margin.\n"
            "Peer Offline: is the app running on the other PC with the engine started? Is the firewall "
            "allowing it?\n"
            "Discord hears nothing: check that its Input Device is CABLE Output and that the engine runs.\n\n"
            "Closing the window keeps the app running in the tray next to the clock. Quit from the tray icon."
        ),
    },
    "vi": {
        # ---- header and setup
        "badge.open": "MIC ĐANG MỞ",
        "badge.local_gate": "ĐANG CHẶN ỒN",
        "badge.crosstalk": "ĐANG CHẶN TIẾNG LỌT",
        "badge.stopped": "ĐÃ DỪNG",
        "badge.open.sub": "Micro của bạn đang bật.",
        "badge.local_gate.sub": "Bạn đang im lặng nên micro đóng.",
        "badge.crosstalk.sub": "Chỉ người bên cạnh đang nói: micro của bạn đang đóng.",
        "badge.stopped.sub": "Bấm Bắt đầu để chạy.",
        "engine.start": "Bắt đầu",
        "engine.stop": "Dừng",
        "help.button": "Hướng dẫn",
        "setup.title": "Thiết lập lần đầu",
        "setup.output": "Chọn đầu ra",
        "setup.peer": "Kết nối máy kia",
        "setup.calibrate": "Hiệu chuẩn",
        "setup.calibrate_now": "Hiệu chuẩn ngay",
        "setup.skip": "Bỏ qua",
        # ---- meters
        "meter.local": "Mic máy này",
        "meter.remote": "Mic máy kia",
        "legend.thresholds": "| ngưỡng",
        "legend.bleed": "| mức tiếng lọt dự kiến từ máy kia",
        # ---- devices
        "panel.devices": "Thiết bị âm thanh",
        "device.input": "Micro",
        "device.output": "Đầu ra",
        "device.refresh": "Quét lại thiết bị",
        "device.get_cable": "Mở trang tải VB-CABLE",
        "device.none": "(không có thiết bị)",
        "device.select_output": "Chọn đầu ra (chưa có VB-CABLE)",
        "device.speaker_warning": "Đầu ra này không phải cáp ảo: giọng của bạn sẽ phát ra thiết bị này.",
        "device.found": "Tìm thấy {inputs} thiết bị vào và {outputs} thiết bị ra.",
        "device.list_failed": "Windows không trả về danh sách thiết bị âm thanh. ({reason})",
        "device.stream_stopped": "Luồng âm thanh đã dừng. Có thiết bị nào vừa bị rút ra? Bấm Quét lại thiết bị rồi Bắt đầu.",
        "device.callback_failed": "Xử lý âm thanh bị lỗi, đầu ra đang im lặng. Bấm Dừng rồi Bắt đầu lại. ({reason})",
        # ---- LAN
        "panel.lan": "Mạng LAN",
        "lan.this_pc": "Máy này",
        "lan.peer_ip": "IP máy kia",
        "lan.peer_placeholder": "gõ IP hoặc chọn máy",
        "lan.local_port": "Cổng UDP thứ nhất",
        "lan.peer_port": "Cổng UDP thứ hai",
        "lan.ports": "Cổng UDP",
        "lan.ports_hint": "Trái: cổng máy này nghe. Phải: cổng của máy kia. Cả hai là 50505 trừ khi cổng đó đã bị dùng.",
        "lan.shared_key": "Khóa chung",
        "lan.key_placeholder": "không bắt buộc, giống ở hai máy",
        "lan.discovery": "Tự tìm máy kia",
        "lan.apply": "Áp dụng",
        "lan.show_advanced": "Nâng cao (cổng {local} / {peer}, {keystate})",
        "lan.key_set": "có khóa",
        "lan.no_key": "không khóa",
        "common.hide_advanced": "Ẩn nâng cao",
        "status.enter_peer": "●  Nhập IP máy kia rồi bấm Áp dụng",
        "status.searching": "●  Đang tìm máy kia. Hãy mở ứng dụng trên máy đó.",
        "status.choose_peer": "●  Tìm thấy {count} máy. Chọn một máy ở ô IP máy kia.",
        "status.online": "●  Đã kết nối",
        "status.online_named": "●  Đã kết nối với {name}",
        "status.offline": "●  Máy kia không phản hồi",
        "status.key_mismatch": "●  Máy kia đang gửi nhưng Khóa chung khác. Nhập cùng một Khóa chung ở hai máy.",
        "msg.applied": "Đã áp dụng cài đặt mạng.",
        "msg.paired": "Đã tự kết nối với {name} ({ip}).",
        "msg.peer_moved": "{name} đổi sang địa chỉ {ip}; đã cập nhật theo.",
        "msg.port_changed": "Không mở được cổng {old} nên máy này chuyển sang cổng {new}. Máy kia tự nhận cổng mới nhờ Tự tìm máy kia.",
        "msg.engine_running": "Đang chạy.",
        "msg.engine_stopped": "Đã dừng.",
        "msg.save_failed": "Không lưu được cài đặt: {reason}",
        "form.peer_ip_invalid": "IP máy kia phải là địa chỉ IPv4, ví dụ 192.168.1.20.",
        "form.own_ip": "Đó là địa chỉ của máy này. Nhập địa chỉ hiện trên máy kia.",
        "form.port_invalid": "{field} phải là số từ 1 đến 65535.",
        "form.key_too_long": "Khóa chung dài tối đa {max} ký tự.",
        "net.port_in_use": "Cổng UDP {port} đang bị dùng (ứng dụng đã mở sẵn?). Đổi số thứ nhất ở Cổng UDP rồi bấm Áp dụng.",
        "net.port_denied": "Windows không cho dùng cổng UDP {port}. Đổi số thứ nhất ở Cổng UDP rồi bấm Áp dụng.",
        "net.port_error": "Không mở được cổng UDP {port}: {reason}",
        # ---- gate
        "panel.gate": "Chặn tiếng lọt",
        "gate.auto": "Tự động điều chỉnh",
        "gate.calibrate": "Hiệu chuẩn",
        "gate.show_settings": "Hiện tất cả thông số",
        "gate.hide_settings": "Ẩn thông số",
        "gate.auto_note": "Ứng dụng tự đặt Độ chênh tiếng lọt và hai ngưỡng trong lúc bạn nói.",
        "slider.bleed_offset_db": "Độ chênh tiếng lọt",
        "slider.safety_margin_db": "Biên an toàn",
        "slider.remote_threshold_db": "Ngưỡng máy kia",
        "slider.local_threshold_db": "Chặn ồn nền",
        "slider.duck_gain_db": "Mức giảm âm",
        "slider.hold_ms": "Thời gian giữ",
        "slider.lookahead_ms": "Đón trước",
        "mode.label": "Cách chặn",
        "mode.mute": "Tắt hẳn",
        "mode.duck": "Giảm âm",
        "hint.auto_tune": "Khi bật, ứng dụng đo phòng của bạn trong lúc nói và tự đặt Độ chênh tiếng lọt, Chặn ồn nền và Ngưỡng máy kia. Tắt đi nếu muốn tự chỉnh.",
        "hint.bleed_offset_db": "Giọng người bên cạnh trên micro của họ to hơn trên micro của bạn bao nhiêu dB. Nút Hiệu chuẩn đo con số này.",
        "hint.safety_margin_db": "Cộng thêm vào mức tiếng lọt dự kiến. Tăng nếu vẫn nghe lọt giọng họ; giảm nếu bạn bị cắt tiếng khi hai người cùng nói.",
        "hint.remote_threshold_db": "Người bên cạnh phải to hơn mức này thì giọng họ mới bị coi là có thể lọt sang.",
        "hint.local_threshold_db": "Chặn ồn thông thường: micro của bạn đóng khi bạn nhỏ hơn mức này.",
        "hint.suppression_mode": "Tắt hẳn: micro im hoàn toàn khi chỉ thu tiếng người bên cạnh. Giảm âm: chỉ vặn nhỏ micro.",
        "hint.duck_gain_db": "Giảm âm vặn nhỏ micro bao nhiêu. Chỉ dùng ở chế độ Giảm âm.",
        "hint.hold_ms": "Giữ micro đóng thêm chừng này sau khi hết tiếng lọt, để chặn tiếng vang trong phòng.",
        "hint.lookahead_ms": "Làm trễ âm thanh để micro kịp đóng trước khi tiếng lọt đi qua. Giọng bạn trễ thêm đúng bằng số này.",
        "gate.reference": "Khử giọng người bên cạnh bằng âm thanh máy của họ (thử nghiệm)",
        "hint.reference": "Hai máy gửi âm thanh micro gốc cho nhau qua mạng LAN (khoảng 100 KB/s mỗi chiều). Máy này học xem giọng người bên cạnh lọt vào micro của bạn thế nào rồi trừ đi, kể cả lúc hai người cùng nói. Phải tick trên cả hai máy. Giọng bạn đến Discord trễ thêm khoảng 50 ms.",
        "reference.waiting": "Chưa nhận được âm thanh từ máy kia. Hãy tick ô này trên cả hai máy.",
        "reference.learning": "Đang học: để người bên cạnh nói một mình vài giây (đã học {seconds} giây). Chưa đo được độ trễ giữa hai máy.",
        "reference.learning_erle": "Đang học (đã học {seconds} giây): tạm thời khử được khoảng {erle} dB giọng người bên cạnh.",
        "reference.learned": "✓ Đã học xong: đang khử khoảng {erle} dB giọng người bên cạnh. Trễ thêm {delay} ms.",
        "reference.not_working": "Đã học {seconds} giây nhưng chưa khử được giọng người bên cạnh. Phần chặn tiếng lọt vẫn chạy như khi không tick; bỏ tick để giọng bạn không bị trễ thêm.",
        "reference.stopped": "Hoạt động khi ứng dụng đang chạy.",
        "reference.unsupported": "Cần 48000 Hz và khối 480 mẫu (sample_rate và block_size trong config.json).",
        "diag.record": "Ghi mức âm lượng 60 giây",
        "diag.started": "Đang ghi các mức âm lượng ứng dụng thấy trong 60 giây (không ghi âm thanh). Cứ nói chuyện bình thường, có lúc cả hai cùng nói.",
        "diag.needs_engine": "Hãy bấm Bắt đầu trước: cần ứng dụng đang chạy mới ghi được.",
        "diag.saved": "Đã lưu mức âm lượng vào {path}. Gửi kèm file này khi báo lỗi.",
        "diag.failed": "Không lưu được bản ghi mức âm lượng: {reason}",
        # ---- footer
        "stats.latency": "trễ {inp}+{out}+{look} ms   ",
        "stats.counters": "hụt tiếng {xruns}   UDP gửi {sent} / nhận {received}",
        # ---- tray
        "tray.show": "Mở cửa sổ",
        "tray.toggle": "Bắt đầu / Dừng",
        "tray.quit": "Thoát",
        "tray.notice": "Ứng dụng vẫn chạy và vẫn xử lý micro của bạn. Chuột phải vào biểu tượng này để thoát.",
        # ---- calibration
        "cal.title": "Hiệu chuẩn",
        "cal.instructions": (
            "1. Bạn im lặng.\n"
            "2. Người bên cạnh nói to vào micro của họ, liên tục trong 5 giây.\n"
            "3. Bấm Bắt đầu ngay trước khi họ nói.\n\n"
            "Ứng dụng so giọng họ trên micro của họ với trên micro của bạn, rồi đặt Độ chênh tiếng "
            "lọt bằng phần chênh lệch đó."
        ),
        "cal.start": "Bắt đầu (5 giây)",
        "cal.again": "Đo lại",
        "cal.close": "Đóng",
        "cal.undo": "Hoàn tác",
        "cal.engine_stopped": "Ứng dụng đang dừng. Đóng cửa sổ này và bấm Bắt đầu trước.",
        "cal.peer_offline": "Máy kia không phản hồi. Mở ứng dụng và bấm Bắt đầu trên máy đó.",
        "cal.listening": "Đang nghe, còn {left} giây. Hãy im lặng.\nMáy kia {remote} dB, micro này {local} dB",
        "cal.result_extra": "Máy kia to nhất {peak} dB ({windows} đoạn nói to). Giá trị cũ là {previous} dB.",
        "cal.undone": "Đã trả Độ chênh tiếng lọt về {value} dB.",
        "calib.no_audio": "Không thu được âm thanh. Ứng dụng có đang chạy không?",
        "calib.nothing_received": "Không nhận được gì từ máy kia. Máy đó đã kết nối và đang chạy chưa?",
        "calib.too_quiet": "Máy kia nói quá nhỏ (to nhất {peak} dB, cần trên {threshold} dB). Nhờ họ nói to hơn.",
        "calib.not_enough": "Máy kia nói to chưa đủ lâu. Nhờ họ nói liên tục suốt 5 giây.",
        "calib.stay_silent": "Micro này to ngang micro máy kia. Hãy im lặng khi hiệu chuẩn rồi thử lại.",
        "calib.ok": "Đã đặt Độ chênh tiếng lọt là {offset} dB.",
        "calib.ok_capped": "Đã đặt Độ chênh tiếng lọt là {offset} dB, mức tối đa. Micro này gần như không nghe thấy máy kia: kiểm tra xem có chọn đúng micro và micro có bị tắt không.",
        # ---- audio errors
        "audio.input_not_found": "Không thấy micro '{name}'. Bấm Quét lại thiết bị rồi chọn lại.",
        "audio.no_input": "Không có micro nào. Cắm micro rồi bấm Quét lại thiết bị.",
        "audio.output_not_found": "Không thấy đầu ra '{name}'. Bấm Quét lại thiết bị rồi chọn lại.",
        "audio.no_cable": "Máy này chưa có thiết bị '{hint}'. Cài VB-CABLE rồi bấm Quét lại thiết bị, hoặc tự chọn đầu ra.",
        "audio.open_failed": "Windows không mở được âm thanh giữa '{input}' và '{output}'. Bấm Quét lại thiết bị hoặc chọn thiết bị khác. ({reason})",
        # ---- update
        "update.available": "Có bản {version}.",
        "update.install": "Cập nhật",
        "update.later": "Để sau",
        "update.downloading": "Đang tải bản cập nhật: {percent} %",
        "update.restarting": "Đã cài bản mới. Đang mở lại...",
        "update.failed": "Cập nhật không thành công: {reason}. Hãy tải ở trang Releases.",
        "update.not_writable": "Thư mục này chỉ đọc nên ứng dụng không tự thay được. Hãy tải bản mới ở trang Releases.",
        "update.verify_failed": "file tải về không khớp mã kiểm tra nên đã bị xóa",
        "update.blocked": "Windows đã chặn bản mới (Smart App Control hoặc chính sách kiểm soát ứng dụng), nên vẫn giữ bản hiện tại. Hãy tải ở trang Releases hoặc xem hướng dẫn sử dụng.",
        "update.restart_blocked": "Windows đã chặn mở bản mới (Smart App Control hoặc chính sách kiểm soát ứng dụng). Bản cũ đã được đặt lại: mở lại ứng dụng để tiếp tục dùng.",
        "update.check_now": "Kiểm tra cập nhật",
        "update.checking": "Đang kiểm tra cập nhật...",
        "update.up_to_date": "Bạn đang dùng bản mới nhất ({version}).",
        "update.source": "Đang chạy từ mã nguồn: cập nhật bằng git pull.",
        "update.auto_check": "Kiểm tra cập nhật khi mở ứng dụng",
        "shell.start_with_windows": "Khởi động cùng Windows (chạy ngầm ở khay và tự Bắt đầu)",
        "shell.start_menu": "Hiện trong menu Start và Windows Search",
        "shell.exe_only": "Khởi động cùng Windows và mục trong menu Start chỉ có ở bản .exe.",
        "shell.failed": "Không cập nhật được shortcut menu Start hoặc mục khởi động: {reason}",
        "update.check_failed": "Không kết nối được GitHub ({reason}).",
        # ---- help
        "help.title": "Hướng dẫn",
        "help.version": "Phiên bản {version}",
        "help.open_guide": "Hướng dẫn đầy đủ trên GitHub",
        "help.report": "Báo lỗi",
        "help.body": (
            "ỨNG DỤNG LÀM GÌ\n"
            "Hai người ngồi cạnh nhau cùng nói trên Discord thì micro người này thu lọt giọng người kia. "
            "Ứng dụng chạy trên cả hai máy, báo cho máy kia biết micro của bạn đang to bao nhiêu, và đóng "
            "micro nào đang chỉ thu tiếng người bên cạnh.\n\n"
            "THIẾT LẬP, LÀM TRÊN CẢ HAI MÁY\n"
            "1. Cài VB-CABLE rồi khởi động lại máy.\n"
            "2. Micro: micro thật của bạn. Đầu ra: CABLE Input (VB-Audio Virtual Cable).\n"
            "3. Mở ứng dụng trên cả hai máy. Hai máy tự tìm nhau trong mạng LAN; nếu thấy nhiều máy, chọn "
            "máy kia ở ô IP máy kia. Cũng có thể gõ địa chỉ của máy kia (dòng Máy này trên máy đó).\n"
            "4. Bấm Bắt đầu trên cả hai máy. Khi Windows Firewall hỏi, chọn cho phép.\n"
            "5. Trong Discord, chọn Input Device là CABLE Output (VB-Audio Virtual Cable).\n"
            "6. Khi ứng dụng mời Hiệu chuẩn: bạn im lặng, người kia nói to trong 5 giây. Sau đó đổi vai.\n\n"
            "SAU ĐÓ\n"
            "Cứ để bật 'Tự động điều chỉnh': ứng dụng tự chỉnh tiếp trong lúc bạn nói. Chỉ tắt khi muốn tự "
            "đặt thông số (rê chuột lên tên thông số để xem giải thích).\n\n"
            "ĐỌC CỬA SỔ\n"
            "MIC ĐANG MỞ: micro của bạn đang bật. ĐANG CHẶN ỒN: bạn im lặng nên micro đóng. ĐANG CHẶN "
            "TIẾNG LỌT: micro chỉ thu giọng người bên cạnh nên bị đóng.\n"
            "Trên hai thanh mức âm, vạch trắng là ngưỡng, vạch vàng là mức tiếng lọt dự kiến từ máy kia.\n\n"
            "KHI CÓ VẤN ĐỀ\n"
            "Vẫn lọt giọng người kia: Hiệu chuẩn lại, hoặc tăng Biên an toàn.\n"
            "Bạn bị cắt tiếng khi hai người cùng nói: giảm Biên an toàn.\n"
            "Máy kia không phản hồi: máy đó đã mở ứng dụng và bấm Bắt đầu chưa? Firewall có cho phép không?\n"
            "Discord không nghe thấy bạn: Input Device của Discord phải là CABLE Output, và ứng dụng phải "
            "đang chạy.\n\n"
            "Bấm X thì ứng dụng thu xuống khay hệ thống cạnh đồng hồ và vẫn chạy. Thoát bằng biểu tượng ở khay."
        ),
    },
}
