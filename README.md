**Tiếng Việt** | [English](README.en.md)

# LAN Mic Crosstalk Suppressor

Hai máy Windows đặt sát nhau, cùng mạng LAN, cùng dùng Discord: khi một người nói to, mic của máy bên cạnh thu lọt tiếng. Ứng dụng này chạy trên cả hai máy, trao đổi mức âm lượng mic qua UDP nội bộ, và tự đóng mic của máy đang bị lọt tiếng trước khi âm thanh đi vào Discord qua micro ảo (VB-CABLE).

```text
[PC B] Mic B -> RMS/dB -> UDP (9 byte, 100 gói/giây) --+
                                                        v
[PC A] Mic A -> RMS/dB -> Differential Smart Gate -> CABLE Input -> Discord
```

Giới thiệu nhanh, có ảnh: [docs/GIOI-THIEU.md](docs/GIOI-THIEU.md). Chỉ muốn dùng, không cần đọc mã nguồn: xem [Hướng dẫn sử dụng](docs/HUONG-DAN-SU-DUNG.md) và tải `LanMicSuppressor.exe` ở trang [Releases](https://github.com/pdkladykillah/lan-mic-crosstalk-suppressor/releases).

## Trạng thái

Đủ ba giai đoạn của spec, cộng thêm ở 0.3.0: giao diện tiếng Việt và tiếng Anh, tự tìm máy kia trong LAN, tự điều chỉnh thông số, hướng dẫn trong ứng dụng và tự cập nhật. Bản 0.2.0 đã được thử nhanh trên hai máy thật với VB-CABLE; các phần mới của 0.3.0 mới thử trên một máy với peer giả lập. Xem [Hạn chế đã biết](#hạn-chế-đã-biết).

## Cài đặt

Cần [VB-CABLE](https://vb-audio.com/Cable/) trên **cả hai máy**. Chạy từ mã nguồn cần Python 3.12 trở lên (bộ phiên bản ghim trong `requirements.txt` đã thử trên Python 3.14).

```powershell
git clone https://github.com/pdkladykillah/lan-mic-crosstalk-suppressor.git
cd lan-mic-crosstalk-suppressor
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m lan_mic_suppressor
```

Hoặc tạo một file `.exe` duy nhất, không cần cài Python trên máy chạy. Script build không tự cài gì; PyInstaller phải được cài trước:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
powershell -ExecutionPolicy Bypass -File tools\build_exe.ps1   # ra dist\LanMicSuppressor.exe
```

## Thiết lập lần đầu (làm trên cả hai máy)

Hướng dẫn từng bước cho người dùng (tiếng Việt, có ảnh): [docs/HUONG-DAN-SU-DUNG.md](docs/HUONG-DAN-SU-DUNG.md). Tóm tắt, với tên nút tiếng Anh:

1. **Output** chọn `CABLE Input (VB-Audio Virtual Cable)`, **Input** chọn mic thật. Máy đã cài VB-CABLE thì Output được chọn sẵn.
2. Mở app trên cả hai máy: hai máy tự tìm nhau trong LAN. Thấy nhiều máy thì chọn trong ô **Peer IP**; không thấy thì gõ IP rồi bấm **Apply**.
3. Bấm **Start Engine** trên cả hai máy.
4. Trong Discord: **Input Device** chọn `CABLE Output (VB-Audio Virtual Cable)`.
5. Khi app mời, bấm **Calibrate now**: bạn im lặng, người bên cạnh nói to trong 5 giây. Đổi vai trên máy kia. Sau đó để **Adjust automatically** bật.

Lần chạy đầu Windows Firewall sẽ hỏi; hoặc tạo rule bằng PowerShell quyền admin:

```powershell
netsh advfirewall firewall add rule name="LAN Mic Suppressor" dir=in action=allow protocol=UDP localport=45505,45506,47505,47506,50505,50506 remoteip=localsubnet
```

Bấm X trên cửa sổ sẽ thu ứng dụng xuống system tray và engine vẫn chạy; lần đầu có thông báo nhắc. Thoát hẳn bằng **Quit** trong menu của biểu tượng tray.

Mỗi phiên Windows chỉ chạy một bản: mở ứng dụng khi đã có bản đang chạy (kể cả đang ở tray) thì cửa sổ của bản đó hiện lên, không mở bản thứ hai. Hai bản cùng chạy sẽ cùng phát vào VB-CABLE và Windows trộn hai luồng lại. `--headless` và `--list-devices` không bị giới hạn.

Bản `.exe` tự tạo shortcut trong menu Start để Windows Search tìm thấy, và có thể khởi động cùng Windows: chạy ngầm ở khay và tự Bắt đầu (`--background`). Hai tùy chọn nằm trong cửa sổ Hướng dẫn; shortcut ở `%APPDATA%\Microsoft\Windows\Start Menu\Programs`, mục khởi động ở `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`, đều chỉ cho người dùng hiện tại.

## Đọc giao diện

| Huy hiệu | Nghĩa |
|---|---|
| `MIC OPEN` (xanh) | Mic đang mở |
| `LOCAL GATE` (xám) | Bạn đang im lặng, noise gate đóng |
| `CROSSTALK MUTED` (cam) | Mic đang thu tiếng của người bên cạnh, bị đóng |

Trên hai thanh mức âm lượng, vạch trắng là ngưỡng do bạn đặt (noise gate ở thanh **Local Mic**, ngưỡng kích hoạt ở thanh **Remote Peer**). Vạch vàng trên thanh **Local Mic** là mức tiếng lọt dự kiến: mức mic nằm bên trái vạch vàng trong lúc người kia nói thì bị coi là tiếng lọt.

Lỗi hiện ngay cạnh chỗ gây ra nó: lỗi thiết bị âm thanh nằm dưới ô Output, lỗi mạng nằm cuối mục LAN.

### Bàn phím

`Tab` đi qua mọi nút, thanh trượt, menu và ô nhập; control đang được chọn đổi màu sáng.

| Phím | Tác dụng |
|---|---|
| `Space` / `Enter` | Bấm nút, mở menu, bật tắt ô tick |
| `←` `→` | Chỉnh thanh trượt một bước; đổi Suppression Mode |
| `PageUp` `PageDown` | Chỉnh thanh trượt mười bước |
| `Home` `End` | Thanh trượt về nhỏ nhất, lớn nhất |
| `Enter` / `Esc` trong cửa sổ Calibrate | Bắt đầu đo / đóng |

## Tinh chỉnh

Mặc định **Adjust automatically** bật: app tự đặt Bleed Offset, Local Noise Gate và Remote Trigger Threshold (xem [Tự động](#tự-động)), ba thanh đó bị khóa. Các thanh trượt nằm sau **Show all settings**; rê chuột lên tên để xem giải thích. Hai cổng UDP, Shared Key và công tắc tự tìm máy nằm sau **Show advanced** của mục LAN.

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

## Tự động

| Phần | Cách làm | Module |
|---|---|---|
| Tìm máy kia | Mỗi giây gửi beacon broadcast (`LMCS`, phiên bản, cổng nhận mức âm lượng, id ngẫu nhiên, tên máy) tới cổng 45506, 47506 và 50506; nghe ở cổng đầu tiên mở được. Thấy đúng một máy trong 2 giây thì tự ghép; máy đã ghép đổi IP thì đi theo tên. | `discovery.py` |
| Cổng bị chặn | Lúc mở app, nếu cổng nhận (mặc định 50505) đang bận hoặc bị Windows giữ riêng, app thử 45505 rồi 47505 và báo lại. Máy kia biết cổng mới qua beacon. | `app.py` |
| Thông số | Ngưỡng chặn ồn = phân vị 10 % mức mic trong 60 giây + 8 dB; ngưỡng máy kia = phân vị 10 % mức của máy kia + 12 dB; Bleed Offset = phân vị 75 % của `peer - local` trong các cửa sổ 100 ms mà máy kia nói to và mic này vượt ngưỡng chặn ồn. Mỗi 10 giây đi tối đa một bước (0,5 dB hoặc 1 dB). | `auto_tune.py` |
| Cập nhật | Bản `.exe` hỏi `api.github.com/repos/.../releases/latest` khi mở; có bản mới thì hiện banner, bấm **Update** thì tải `LanMicSuppressor.exe` và `SHA256SUMS.txt`, kiểm hash, đổi tên file đang chạy thành `.old`, đặt file mới vào và mở lại. | `updater.py` |

Hằng số của phần tự chỉnh là thiết kế ban đầu, mới thử bằng dữ liệu giả lập (`tests/test_auto_tune.py`), chưa đối chiếu với ghi âm thật. Beacon gửi tên máy tới mọi máy trong LAN; bỏ tick **Find the other PC automatically** để tắt.

## Shared Key (tùy chọn)

Mặc định gói UDP không được ký: máy nào trong LAN giả được địa chỉ IP của máy kia thì gửi được mức âm lượng giả và làm mic của bạn bị đóng. Gõ cùng một chuỗi vào **Shared Key** trên cả hai máy (LAN, Show advanced) để mỗi gói mang chữ ký HMAC-SHA256.

- Hai máy phải cùng có key hoặc cùng để trống. Lệch nhau thì dòng trạng thái báo Shared Key khác nhau và mic hoạt động như khi máy kia offline.
- Có key thì gói dài 17 byte (9 byte của spec + 8 byte chữ ký); không có key thì đúng 9 byte như spec.
- Key lưu dạng văn bản thường trong `config.json`.
- Key không chống được phát lại: gói đã bắt được trên mạng có thể được gửi lại trong lúc máy kia im lặng hoặc offline quá 0,2 giây.

## Thử nghiệm: khử bằng âm thanh máy kia

Tắt sẵn; bật bằng ô cuối panel Gate (`reference_cancel` trong `config.json`), phải bật trên cả hai máy.

- `audio_link.py`: mỗi 10 ms gửi micro gốc dạng PCM 16-bit 48 kHz trên cùng socket UDP (`version` 3, hoặc 4 kèm HMAC khi có Shared Key), khoảng 97 KB/s mỗi chiều. Bản cũ coi các gói này là gói hỏng và bỏ qua. Bộ đệm chống giật giữ khoảng 20 ms, bù lệch đồng hồ hai card âm thanh bằng cách bỏ hoặc lặp một mẫu.
- `crosstalk_cancel.py`: bộ lọc thích nghi NLMS miền tần số, chia khối (300 ms, 30 khối 10 ms). Chỉ học khi gate ở trạng thái CROSSTALK (người kia nói một mình) và micro (đã trễ) không to hơn mức tham chiếu to nhất trong 60 ms trừ đi Độ chênh tiếng lọt cộng biên an toàn; lúc hai người cùng nói chỉ trừ. Riêng trạng thái CROSSTALK chưa đủ: nó trễ vài khối so với giọng mình, và bộ lọc học theo nó ở 0.5.0–0.5.1 thì học cả giọng mình (mô phỏng: tiếng người kia to thêm 5,8 dB thay vì nhỏ đi). Micro được làm trễ để tham chiếu đến trước; độ trễ đo bằng GCC-PHAT mỗi 5 giây trên các khối người kia nói một mình, rồi đặt bằng tuổi tham chiếu + 10 ms (20–150 ms). Chỉ nhận kết quả khi hai lần đo liên tiếp lệch nhau không quá 2 ms; không có tiếng lọt (tai nghe) thì đỉnh tương quan nhảy lung tung và độ trễ giữ nguyên.
- "Đã học xong" (`ReferencePath.learned`): đã đo được độ trễ, học ít nhất 3 giây từ lần đặt lại gần nhất và khử ít nhất 6 dB; mất khi xuống dưới 3 dB.
- Mức âm lượng gửi cho máy kia vẫn đo trên micro gốc, không trễ.
- Mô phỏng cả chuỗi như app (`tools\cancel_sim.py`: gate thật, micro trễ, giọng nhấp nhô 10 dB, 60 giây): giọng người kia giảm 16,5 dB khi họ nói một mình, tiếng lọt qua gate 4,5 % thời gian (tắt tính năng: 6,0 %), "Đã học xong" sau khoảng 20 giây; nếu biết trước chính xác lúc nào người kia nói một mình thì đạt 22,6 dB. Tai nghe (không có tiếng lọt): không báo đã học, độ trễ giữ nguyên. Mô phỏng riêng bộ lọc (`--rooms`, được báo trước lúc nào người kia nói): 21,7 dB khi họ nói một mình, 16,9 dB khi hai người cùng nói; phòng vang 0,6 s: 18,7 / 16,4 dB; lệch đồng hồ 50 ppm: 14,7 / 13,1 dB; mất 2 % gói: 14,5 / 13,5 dB. Chưa thử trên hai máy thật.
- Chi phí: luồng âm thanh khoảng 0,15 ms mỗi khối 10 ms khi đo riêng (`tools\bench_cancel.py`), khoảng 0,8 ms khi chạy cùng giao diện.

## Dòng lệnh

```powershell
python -m lan_mic_suppressor --list-devices
python -m lan_mic_suppressor --headless --peer 192.168.1.20 --input "Microphone" --save
```

`--headless` chạy engine trong console, không mở giao diện. `--bind IP` chỉ nghe UDP trên một card mạng. `--key TEXT` đặt Shared Key. `--lang vi|en|auto` chọn ngôn ngữ. `--update` (chỉ bản `.exe`) cài bản mới nếu có rồi thoát. `--background` mở ẩn ở khay và tự Bắt đầu. `--config PATH` dùng file cấu hình khác.

## Hạn chế đã biết

- Bản 0.2.0 đã thử nhanh trên hai máy thật. Tự tìm máy, tự chỉnh thông số và tự cập nhật của 0.3.0 mới thử trên một máy với peer giả lập trên loopback; tự cập nhật đã thử đầu cuối bằng file `.exe` thật với một release giả trên server cục bộ.
- Cách tự chỉnh Bleed Offset chưa được đối chiếu với giọng thật.
- Tự tìm máy dùng broadcast; router hoặc mạng công ty chặn broadcast thì phải gõ IP.
- Mã SHA-256 của bản cập nhật chỉ chống file tải hỏng, không chống người chiếm được tài khoản GitHub (mã nằm cùng release).
- Mở mọi mục cùng lúc thì cửa sổ cao khoảng 750 px; màn hình thấp hơn thì cửa sổ dừng ở chiều cao màn hình, cần đóng bớt một mục.
- Độ trễ do PortAudio báo trên máy phát triển (WASAPI, mic laptop tích hợp) là khoảng 22 ms vào + 32 ms ra, cao hơn mục tiêu 20 ms của spec. Con số này phụ thuộc thiết bị.
- Hold Time chỉ giữ micro đóng khi chưa có dấu hiệu bạn đang nói. Dấu hiệu là giọng bạn to hơn mức tiếng lọt dự kiến ít nhất 2 dB trong 2 block liền (20 ms), so với mức to nhất của người bên kia trong 60 ms gần nhất. Bản 0.4.1–0.5.0 chỉ cần 1 block và so với mức tức thời, nên các đỉnh nhô của tiếng lọt bị coi là giọng bạn và micro mở cho tiếng lọt đi qua. Mô phỏng có độ nhấp nhô 10 dB của giọng thật (`tools\conversation_sim.py`): tiếng lọt đi qua giảm từ 25 % (0.5.0) xuống khoảng 3 %; khi hai người nói chen, giọng bạn bị cắt khoảng 8 %, nói nhỏ hơn người kia 6 dB thì khoảng 28 %. Các con số này chỉ là mô phỏng, chưa đo trên hai máy thật.
- Trình đọc màn hình không đọc được giao diện (giới hạn của Tk); bàn phím thì dùng được.
- File `.exe` chưa được ký số.

## Phát triển

```powershell
.\.venv\Scripts\python.exe -m pytest           # test, không cần card âm thanh
.\.venv\Scripts\python.exe tools\bench_gate.py  # thời gian xử lý mỗi block
.\.venv\Scripts\python.exe tools\replay_levels.py levels-....csv  # chạy lại bản ghi mức âm lượng qua các phiên bản bộ lọc
.\.venv\Scripts\python.exe tools\ui_shots.py    # chụp mọi trạng thái giao diện vào build\ui-shots
```

`tools\ui_shots.py` cần một thiết bị ra không phát tiếng (mặc định "Steam Streaming Speakers", đổi bằng `--output`). Nó in thêm tỉ lệ tương phản của màu chữ, thứ tự Tab và kết quả điều khiển bằng phím. `tools\doc_shots.py` tạo lại ảnh trong `docs\images` cho file hướng dẫn, với địa chỉ IP và tên thiết bị ví dụ.

| Module | Vai trò |
|---|---|
| `dsp_gate.py` | Quy tắc quyết định, hold, gain ramp, delay line lookahead |
| `network.py` | Gói UDP (`version:u8`, `sequence:u32`, `level_db:f32`, little-endian; thêm 8 byte HMAC khi có Shared Key), timeout, bỏ gói sai thứ tự |
| `audio_engine.py` | Stream WASAPI: mic -> gate -> cable |
| `calibration.py` | Tính Bleed Offset từ 5 giây mẫu |
| `config.py` | Mặc định, kiểm tra giá trị, đọc/ghi JSON |
| `app.py` | Nối các phần trên; dùng chung cho GUI và dòng lệnh |
| `discovery.py`, `auto_tune.py`, `updater.py` | Tự tìm máy, tự chỉnh thông số, tự cập nhật (xem [Tự động](#tự-động)) |
| `audio_link.py`, `crosstalk_cancel.py` | Thử nghiệm: gửi micro gốc qua LAN, khử giọng người bên cạnh bằng bộ lọc thích nghi (xem [Thử nghiệm](#thử-nghiệm-khử-bằng-âm-thanh-máy-kia)) |
| `i18n.py` | Mọi chữ trên giao diện, tiếng Anh và tiếng Việt; lỗi ở lõi mang mã để giao diện dịch |
| `ui_logic.py` | Kiểm tra ô nhập, các bước thiết lập (không dùng Tk, có test) |
| `ui_theme.py`, `ui_widgets.py` | Bảng màu; thanh mức âm lượng, tooltip, hỗ trợ bàn phím, hàng thanh trượt |
| `gui.py`, `calibration_dialog.py`, `help_window.py`, `tray.py` | Cửa sổ chính, hiệu chuẩn, hướng dẫn, biểu tượng tray |
| `troubleshoot.py`, `troubleshoot_dialog.py` | Kiểm tra sự cố: 3 bước có dẫn (kết nối, người bên cạnh nói một mình, bạn nói một mình), phân tích mức âm ghi được, đề xuất cách sửa |
| `level_recorder.py` | Ghi mức âm, trạng thái và gain từng khối 10 ms (không ghi âm thanh) cho chẩn đoán |
| `icon.py`, `single_instance.py`, `shell_integration.py` | Icon vẽ bằng mã; chỉ cho chạy một cửa sổ mỗi phiên Windows; shortcut menu Start và khởi động cùng Windows |
| `main.py` | Điểm vào |

Audio callback không dùng lock, không log, không gọi socket. Nó trao đổi với luồng mạng và GUI qua phép gán tham chiếu và một ring buffer cấp phát sẵn.

`ui_widgets.py` dùng thuộc tính nội bộ `_canvas` của customtkinter để nhận focus bàn phím, nên `requirements.txt` ghim đúng phiên bản; chạy lại `tools\ui_shots.py` trước khi nâng customtkinter.

### Phát hành file `.exe`

1. `.\.venv\Scripts\python.exe -m pytest` và `tools\ui_shots.py` chạy sạch.
2. Tăng `__version__` trong `lan_mic_suppressor/__init__.py` và `version` trong `pyproject.toml`.
3. `tools\build_exe.ps1`; thư mục `dist\` có `LanMicSuppressor.exe`, `SHA256SUMS.txt`, `LICENSE.txt`, `THIRD_PARTY_LICENSES.md`.
4. Tạo release với tag `vX.Y.Z` và đưa cả bốn file lên. **Không đánh dấu pre-release**: updater chỉ thấy release thường, và chỉ cài khi release có cả `LanMicSuppressor.exe` lẫn `SHA256SUMS.txt`. File thông báo license phải đi kèm `.exe` vì trong đó có pystray (LGPL-3.0).

`tools\ui_shots.py --lang en --out <thư mục>` chụp giao diện tiếng Anh. Thử updater với server cục bộ: đặt biến môi trường `LMCS_UPDATE_URL` trỏ tới một JSON giống API của GitHub (chỉ khi có biến này mới cho tải qua `http`).

## Giấy phép

MIT. Xem [LICENSE](LICENSE). Phần mềm của bên thứ ba nằm trong file `.exe`: [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).
