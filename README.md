# LAN Mic Crosstalk Suppressor

Hai máy Windows đặt sát nhau, cùng mạng LAN, cùng dùng Discord: khi một người nói to, mic của máy bên cạnh thu lọt tiếng. Ứng dụng này chạy trên cả hai máy, trao đổi mức âm lượng mic qua UDP nội bộ, và tự đóng mic của máy đang bị lọt tiếng trước khi âm thanh đi vào Discord qua micro ảo (VB-CABLE).

```text
[PC B] Mic B -> RMS/dB -> UDP (9 byte, 100 gói/giây) --+
                                                        v
[PC A] Mic A -> RMS/dB -> Differential Smart Gate -> CABLE Input -> Discord
```

## Trạng thái

Đủ ba giai đoạn của spec: engine + UDP + gate, giao diện + hiệu chuẩn tự động, system tray + đóng gói `.exe`. **Chưa thử nghiệm với hai máy thật và VB-CABLE**; xem [Hạn chế đã biết](#hạn-chế-đã-biết).

## Cài đặt

Cần [VB-CABLE](https://vb-audio.com/Cable/) trên **cả hai máy**, và Python 3.10 trở lên nếu chạy từ mã nguồn.

```powershell
git clone <repo-url>
cd lan-mic-crosstalk-suppressor
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m lan_mic_suppressor
```

Hoặc tạo một file `.exe` duy nhất, không cần cài Python trên máy chạy:

```powershell
powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1   # ra dist\LanMicSuppressor.exe
```

## Thiết lập lần đầu (làm trên cả hai máy)

1. **Input** chọn mic thật. **Output** chọn `CABLE Input (VB-Audio Virtual Cable)`. Nếu chưa chọn Output và máy không có VB-CABLE, engine sẽ không chạy, vì phát mic ra loa sẽ gây hú.
2. Mục **LAN**: gõ IP của máy kia vào **Peer IP** (IP của máy này hiện ở dòng **This PC**), bấm **Apply**.
3. Bấm **Start Engine**. Khi cả hai máy đã chạy, dòng trạng thái chuyển sang `Connected (Online)`.
4. Trong Discord: **Input Device** chọn `CABLE Output (VB-Audio Virtual Cable)`.
5. Bấm **Auto Calibrate Bleed**: bạn im lặng, người bên cạnh nói to vào mic của họ trong 5 giây. Ứng dụng tự điền **Bleed Offset**. Làm lại bước này trên máy kia.

Mỗi máy cần cho phép UDP vào cổng `50505`. Lần chạy đầu Windows Firewall sẽ hỏi; hoặc tạo rule bằng PowerShell quyền admin:

```powershell
netsh advfirewall firewall add rule name="LAN Mic Suppressor" dir=in action=allow protocol=UDP localport=50505 remoteip=localsubnet
```

Bấm X trên cửa sổ sẽ thu ứng dụng xuống system tray và engine vẫn chạy. Thoát hẳn bằng **Quit** trong menu của biểu tượng tray.

## Đọc giao diện

| Huy hiệu | Nghĩa |
|---|---|
| `MIC OPEN` (xanh) | Mic đang mở |
| `LOCAL GATE` (xám) | Bạn đang im lặng, noise gate đóng |
| `CROSSTALK MUTED` (cam) | Mic đang thu tiếng của người bên cạnh, bị đóng |

Trên thanh **Local Mic**: vạch trắng là ngưỡng noise gate, vạch vàng là mức tiếng lọt dự kiến. Mức mic nằm bên trái vạch vàng trong lúc người kia nói thì bị coi là tiếng lọt. Trên thanh **Remote Peer**: vạch vàng là ngưỡng kích hoạt.

## Tinh chỉnh

| Thanh trượt | Mặc định | Ý nghĩa |
|---|---|---|
| Bleed Offset | 18 dB | Người bên kia nói thì mic của họ to hơn mic của bạn bao nhiêu dB. Nên để Auto Calibrate điền. |
| Safety Margin | 4 dB | Cộng thêm vào mức lọt dự kiến. Tăng nếu vẫn lọt tiếng, giảm nếu mic bạn bị cắt khi hai người cùng nói. |
| Remote Trigger Threshold | -35 dB | Người bên kia phải to hơn mức này mới xét là có thể gây lọt. |
| Local Noise Gate | bật, -45 dB | Noise gate thường cho mic của bạn. |
| Suppression Mode / Ducking Level | Full Mute / -30 dB | Tắt hẳn, hoặc chỉ giảm âm lượng. |
| Hold Time | 150 ms | Giữ đóng thêm sau khi tiếng lọt dứt, để chặn tiếng vang trong phòng. |
| Lookahead | 10 ms | Trễ tín hiệu ra để gate đóng trước khi tiếng lọt đi qua. Cộng thẳng vào độ trễ tổng. |

Quy tắc quyết định, với `expected = peer - bleed_offset + safety_margin`:

1. `peer > remote_threshold` và `local <= expected`: tiếng lọt, đóng mic.
2. `peer > remote_threshold` và `local > expected`: hai người cùng nói, giữ mic mở.
3. `peer <= remote_threshold`: noise gate thường.

Nếu máy bên kia tắt app hoặc mất mạng quá 0,2 giây, mức `peer` được coi là im lặng và mic hoạt động như bình thường.

Cấu hình tự lưu ở `%APPDATA%\lan-mic-crosstalk-suppressor\config.json`. File này còn có `attack_ms` (3), `release_ms` (50), `local_hold_ms` (200), `block_size` (480), `send_rate_hz` (100), `peer_timeout_s` (0,2) không có trên giao diện.

## Dòng lệnh

```powershell
python -m lan_mic_suppressor --list-devices
python -m lan_mic_suppressor --headless --peer 192.168.1.20 --input "Microphone" --save
```

`--headless` chạy engine trong console, không mở giao diện. `--bind IP` chỉ nghe UDP trên một card mạng. `--config PATH` dùng file cấu hình khác.

## Hạn chế đã biết

- Chưa thử nghiệm với hai máy thật và chưa thử với VB-CABLE. Mọi kiểm tra đến giờ dùng một peer giả lập trên loopback và một thiết bị ra ảo khác.
- Độ trễ do PortAudio báo trên máy phát triển (WASAPI, mic laptop tích hợp) là khoảng 22 ms vào + 32 ms ra, cao hơn mục tiêu 20 ms của spec. Con số này phụ thuộc thiết bị.
- Hold Time áp dụng cho mọi lần rời trạng thái đóng. Nếu bạn bắt đầu nói đúng lúc người bên kia đang nói to, đầu câu của bạn có thể bị cắt tối đa bằng Hold Time.
- Chưa có Auto-Discover Peer; phải gõ IP.
- File `.exe` chưa được ký số.

## Phát triển

```powershell
.\.venv\Scripts\python.exe -m pytest           # test, không cần card âm thanh
.\.venv\Scripts\python.exe tools\bench_gate.py  # thời gian xử lý mỗi block
```

| Module | Vai trò |
|---|---|
| `dsp_gate.py` | Quy tắc quyết định, hold, gain ramp, delay line lookahead |
| `network.py` | Gói UDP 9 byte (`version:u8`, `sequence:u32`, `level_db:f32`, little-endian), timeout, bỏ gói sai thứ tự |
| `audio_engine.py` | Stream WASAPI: mic -> gate -> cable |
| `calibration.py` | Tính Bleed Offset từ 5 giây mẫu |
| `config.py` | Mặc định, kiểm tra giá trị, đọc/ghi JSON |
| `app.py` | Nối các phần trên; dùng chung cho GUI và dòng lệnh |
| `gui.py`, `tray.py` | Giao diện customtkinter, biểu tượng tray |
| `main.py` | Điểm vào |

Audio callback không dùng lock, không log, không gọi socket. Nó trao đổi với luồng mạng và GUI qua phép gán tham chiếu và một ring buffer cấp phát sẵn.

## Giấy phép

MIT. Xem [LICENSE](LICENSE).
