# LAN Mic Crosstalk Suppressor

Hai máy Windows đặt sát nhau, cùng mạng LAN, cùng dùng Discord: khi một người nói to, mic của máy bên cạnh thu lọt tiếng. Ứng dụng này chạy trên cả hai máy, trao đổi mức âm lượng mic qua UDP nội bộ, và tự đóng mic của máy đang bị lọt tiếng trước khi âm thanh đi vào Discord qua micro ảo (VB-CABLE).

```text
[PC B] Mic B -> RMS/dB -> UDP (9 byte, 100 gói/giây) --+
                                                        v
[PC A] Mic A -> RMS/dB -> Differential Smart Gate -> CABLE Input -> Discord
```

## Trạng thái

| Giai đoạn | Nội dung | Trạng thái |
|---|---|---|
| 1 | Engine âm thanh, giao thức UDP, thuật toán gate, chạy bằng dòng lệnh | Xong |
| 2 | Giao diện (VU meter, thanh trượt), hiệu chuẩn tự động Bleed Offset | Chưa làm |
| 3 | System tray, đóng gói `.exe` | Chưa làm |

## Cài đặt

Cần Python 3.10 trở lên và [VB-CABLE](https://vb-audio.com/Cable/) trên **cả hai máy**.

```powershell
git clone <repo-url>
cd lan-mic-crosstalk-suppressor
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Chạy

```powershell
# Xem tên thiết bị âm thanh
.\.venv\Scripts\python.exe -m lan_mic_suppressor --list-devices

# Máy A (IP máy B là 192.168.1.20). --save ghi lại lựa chọn cho lần sau.
.\.venv\Scripts\python.exe -m lan_mic_suppressor --peer 192.168.1.20 --input "Microphone" --save
```

Chạy lệnh tương tự trên máy B với `--peer` là IP máy A. Chương trình in IP của máy đang chạy khi khởi động.

- Bỏ `--output` thì chương trình tự tìm thiết bị có tên `CABLE Input`. Nếu không có, chương trình dừng chứ không phát ra loa (phát mic ra loa sẽ gây hú).
- Trong Discord: **Input Device** chọn `CABLE Output (VB-Audio Virtual Cable)`.
- Mỗi máy cần cho phép UDP vào cổng `50505`. Lần chạy đầu Windows Firewall sẽ hỏi; hoặc tạo rule bằng PowerShell quyền admin:

  ```powershell
  netsh advfirewall firewall add rule name="LAN Mic Suppressor" dir=in action=allow protocol=UDP localport=50505 remoteip=localsubnet
  ```

Dòng trạng thái khi chạy:

```text
CROSSTALK MUTED | local  -31.2 dB | peer  -12.4 dB (online ) | bleed<=  -26.4 dB | xruns 0
```

## Tinh chỉnh

Cấu hình nằm ở `%APPDATA%\lan-mic-crosstalk-suppressor\config.json` (tạo ra khi chạy với `--save`). Giá trị ngoài khoảng cho phép sẽ được kéo về giới hạn.

| Khóa | Mặc định | Ý nghĩa |
|---|---|---|
| `bleed_offset_db` | 18 | Người bên kia nói thì mic bên kia to hơn mic này bao nhiêu dB. Đo bằng cách để người bên kia nói to, mình im lặng, lấy `peer` trừ `local` trên dòng trạng thái. |
| `safety_margin_db` | 4 | Cộng thêm vào mức lọt dự kiến. Tăng nếu vẫn lọt tiếng, giảm nếu mic mình bị cắt khi hai người cùng nói. |
| `remote_threshold_db` | -35 | Người bên kia phải to hơn mức này mới xét là có thể gây lọt. |
| `local_gate_enabled`, `local_threshold_db` | true, -45 | Noise gate thường cho mic của mình. |
| `suppression_mode`, `duck_gain_db` | `mute`, -30 | `mute` tắt hẳn; `duck` chỉ giảm âm lượng. |
| `attack_ms` / `hold_ms` / `release_ms` | 3 / 150 / 50 | Thời gian đóng, giữ đóng, mở lại. |
| `lookahead_ms` | 10 | Trễ tín hiệu ra để gate đóng trước khi tiếng lọt đi qua. Cộng thẳng vào độ trễ tổng. |

Quy tắc quyết định, với `expected = peer - bleed_offset + safety_margin`:

1. `peer > remote_threshold` và `local <= expected`: tiếng lọt, đóng mic.
2. `peer > remote_threshold` và `local > expected`: hai người cùng nói, giữ mic mở.
3. `peer <= remote_threshold`: noise gate thường.

Nếu máy bên kia tắt app hoặc mất mạng quá 0,2 giây, mức `peer` được coi là im lặng và mic hoạt động như bình thường.

## Hạn chế đã biết

- Độ trễ do PortAudio báo trên máy phát triển (WASAPI shared, mic laptop tích hợp) là khoảng 22 ms vào + 32 ms ra, cao hơn mục tiêu 20 ms. Con số này phụ thuộc thiết bị và chưa được đo với VB-CABLE.
- `hold_ms` áp dụng cho mọi lần rời trạng thái đóng. Nếu bạn bắt đầu nói đúng lúc người bên kia đang nói to, đầu câu của bạn có thể bị cắt tối đa `hold_ms`.
- Chưa thử nghiệm với hai máy thật.

## Phát triển

```powershell
.\.venv\Scripts\python.exe -m pytest          # test (không cần card âm thanh)
.\.venv\Scripts\python.exe tools\bench_gate.py # thời gian xử lý mỗi block
```

| Module | Vai trò |
|---|---|
| `dsp_gate.py` | Quy tắc quyết định, hold, gain ramp, delay line lookahead |
| `network.py` | Gói UDP 9 byte (`version:u8`, `sequence:u32`, `level_db:f32`, little-endian), timeout, bỏ gói sai thứ tự |
| `audio_engine.py` | Stream WASAPI: mic -> gate -> cable |
| `config.py` | Mặc định, kiểm tra giá trị, đọc/ghi JSON |
| `main.py` | Dòng lệnh |

## Giấy phép

MIT. Xem [LICENSE](LICENSE).
