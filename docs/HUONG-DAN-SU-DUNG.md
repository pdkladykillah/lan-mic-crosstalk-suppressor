# Hướng dẫn sử dụng LAN Mic Crosstalk Suppressor

Hai người ngồi cạnh nhau cùng nói chuyện trên Discord thì mic của người này thu lọt tiếng của người kia. Ứng dụng này chạy trên **cả hai máy**: hai máy báo cho nhau mức âm lượng mic qua mạng LAN, và máy nào đang chỉ thu tiếng lọt thì tự đóng mic của mình.

> **Bản 0.2.0 chưa từng được thử trên hai máy thật với VB-CABLE.** Mọi kiểm tra đến nay dùng một máy và một "máy bên kia" giả lập. Ba chỗ trong tài liệu này viết theo hiểu biết chung, chưa được kiểm lại: các bước cài VB-CABLE, tên menu trong Discord, và hộp thoại của Windows Firewall. Nếu bước nào không khớp với thực tế, hãy ghi lại theo mục [Báo lại kết quả](#báo-lại-kết-quả).

Ảnh trong tài liệu là ảnh dàn dựng: địa chỉ IP và tên thiết bị là ví dụ.

## Cần chuẩn bị trên mỗi máy

| Thứ cần có | Ghi chú |
|---|---|
| Windows 10 hoặc 11, có micro | |
| Hai máy cùng mạng LAN | Cùng router hoặc cùng switch |
| VB-CABLE | Tải ở https://vb-audio.com/Cable/. Giải nén, chạy file cài đặt bằng quyền Administrator, rồi khởi động lại máy. |
| `LanMicSuppressor.exe` | Tải ở trang [Releases](https://github.com/pdkladykillah/lan-mic-crosstalk-suppressor/releases). Không cần cài Python. |

File `.exe` chưa được ký số, nên Windows có thể hiện cảnh báo SmartScreen khi mở lần đầu.

## Thiết lập lần đầu

Làm lần lượt trên **cả hai máy**. Dải **First-time setup** ngay dưới thanh trạng thái cho biết còn thiếu bước nào và tự ẩn khi xong cả ba.

![Lần mở đầu tiên](images/01-lan-dau.png)

### 1. Chọn thiết bị âm thanh

- **Input**: micro thật của bạn.
- **Output**: `CABLE Input (VB-Audio Virtual Cable)`. Máy đã cài VB-CABLE thì ô này được chọn sẵn.

Nếu ô Output ghi `Select output (VB-CABLE not found)`, máy chưa có VB-CABLE: cài xong thì bấm **Refresh Devices**. Đừng chọn loa hay tai nghe làm Output, vì giọng bạn sẽ phát ra đó; ứng dụng hiện dòng cảnh báo màu vàng khi bạn làm vậy.

### 2. Nhập địa chỉ máy kia

Dòng **This PC** là địa chỉ của máy bạn đang ngồi. Đọc địa chỉ đó cho người bên cạnh; họ gõ vào ô **Peer IP** trên máy họ rồi bấm **Apply**. Bạn làm ngược lại với địa chỉ của họ.

Nút **Apply** có màu xanh khi còn thay đổi chưa áp dụng.

### 3. Cho phép qua Windows Firewall

Lần đầu chạy, Windows Firewall hỏi có cho ứng dụng dùng mạng không. Hãy cho phép trên mạng riêng (Private). Nếu lỡ bấm từ chối, mở PowerShell bằng quyền Administrator và chạy:

```powershell
netsh advfirewall firewall add rule name="LAN Mic Suppressor" dir=in action=allow protocol=UDP localport=50505 remoteip=localsubnet
```

### 4. Bấm Start Engine

Khi cả hai máy đã bấm **Start Engine**, dòng cuối mục LAN chuyển thành `Connected (Online)` màu xanh. Thanh **Remote Peer** bắt đầu nhảy theo giọng của người bên kia.

### 5. Chọn micro trong Discord

Trong Discord, mở phần cài đặt giọng nói và chọn **Input Device** là `CABLE Output (VB-Audio Virtual Cable)`. Từ lúc này Discord nghe giọng bạn qua ứng dụng, không lấy thẳng từ micro nữa.

### 6. Hiệu chuẩn

Bấm **Auto Calibrate Bleed**.

![Cửa sổ hiệu chuẩn](images/04-calibrate.png)

1. Bạn im lặng.
2. Người bên cạnh nói to vào micro của họ, liên tục trong 5 giây.
3. Bấm **Start** ngay trước khi họ bắt đầu nói.

Ứng dụng đo xem giọng họ trên micro của họ to hơn trên micro của bạn bao nhiêu dB, rồi điền con số đó vào **Bleed Offset**. Nút **Undo** trả lại giá trị cũ. Sau đó đổi vai và làm lại trên máy kia.

Nếu kết quả là `50.0 dB, the maximum`, micro của bạn gần như không thu được tiếng người kia: kiểm tra lại ô Input có đúng micro không và micro có đang bị tắt không.

## Thử nhanh sau khi thiết lập

| Việc làm | Kết quả mong đợi trên máy của bạn |
|---|---|
| Cả hai im lặng | Thanh trạng thái `LOCAL GATE` (xám) |
| Chỉ bạn nói | `MIC OPEN` (xanh); người trong Discord nghe rõ bạn |
| Chỉ người bên cạnh nói | `CROSSTALK MUTED` (cam); người trong Discord **không** nghe giọng họ qua micro của bạn |
| Cả hai cùng nói | `MIC OPEN`; người trong Discord nghe được cả hai |
| Người bên cạnh tắt ứng dụng | Sau khoảng 0,2 giây dòng LAN thành `Peer Offline (Timeout)`; micro của bạn hoạt động như bình thường |

## Đọc màn hình

![Đang chạy, người bên cạnh đang nói](images/02-dang-chay.png)

- **Thanh trạng thái** trên cùng: `MIC OPEN`, `LOCAL GATE`, `CROSSTALK MUTED` hoặc `ENGINE STOPPED`.
- **Local Mic**: mức micro của bạn. Vạch trắng là ngưỡng noise gate. Vạch vàng là mức tiếng lọt dự kiến; khi người kia đang nói mà mức micro của bạn nằm bên trái vạch vàng, ứng dụng coi đó là tiếng lọt và đóng micro.
- **Remote Peer**: mức micro của người bên kia. Vạch trắng là ngưỡng kích hoạt: họ phải to hơn mức này thì mới bị coi là có thể gây lọt.
- **Dòng dưới cùng**: độ trễ (`latency`), số lần âm thanh bị hụt (`xruns`), số gói UDP đã gửi và nhận.

Lỗi hiện ngay cạnh chỗ gây ra nó: lỗi thiết bị âm thanh nằm dưới ô Output, lỗi mạng nằm cuối mục LAN.

## Khi có vấn đề

| Hiện tượng | Cách xử lý |
|---|---|
| Vẫn nghe lọt giọng người bên cạnh | Chạy lại **Auto Calibrate Bleed**. Nếu vẫn lọt, tăng **Safety Margin** từng 1 dB. |
| Bạn bị cắt tiếng khi cả hai cùng nói | Giảm **Safety Margin**. |
| Đầu câu của bạn bị mất khi người kia vừa nói xong | Mở **Show advanced** ở mục Gate, giảm **Hold Time**. |
| Lọt một tiếng "tách" ngắn lúc người kia bắt đầu nói | Mở **Show advanced** ở mục Gate, tăng **Lookahead** (đổi lại, giọng bạn trễ thêm đúng bằng số đó). |
| Micro đóng cả khi người kia nói rất nhỏ | Tăng **Remote Trigger Threshold** (kéo sang phải). |
| Dòng LAN mãi là `Peer Offline (Timeout)` | Kiểm tra theo thứ tự: máy kia đã bấm Start Engine chưa; Peer IP có đúng dòng This PC của máy kia không; Windows Firewall trên cả hai máy. |
| Dòng LAN báo `UDP port … is already in use` | Ứng dụng đang mở hai lần, hoặc chương trình khác dùng cổng đó. Đóng bản thừa, hoặc mở **Show advanced** ở mục LAN và đổi **Local Port** (máy kia phải đổi **Peer Port** theo). |
| Dòng LAN báo Shared Key khác nhau | Gõ cùng một chuỗi vào **Shared Key** trên cả hai máy, hoặc để trống cả hai. |
| Người trong Discord không nghe thấy bạn | Kiểm tra Input Device trong Discord là `CABLE Output`, và thanh trạng thái không phải `ENGINE STOPPED`. |
| Tiếng rè, đứt quãng, `xruns` tăng dần | Đóng bớt chương trình nặng. Nếu vẫn bị, ghi lại con số `xruns` và báo lại. |

Rê chuột lên tên mỗi thanh trượt để xem giải thích ngắn.

## Các tùy chọn nâng cao

![Các dòng nâng cao](images/03-advanced.png)

- **Suppression Mode**: `Full Mute` tắt hẳn micro khi phát hiện tiếng lọt; `Ducking` chỉ giảm âm lượng theo **Ducking Level**.
- **Local Port / Peer Port**: mặc định `50505`. Chỉ đổi khi cổng bị trùng.
- **Shared Key**: không bắt buộc. Gõ cùng một chuỗi trên cả hai máy để mỗi gói tin mang chữ ký, khi đó máy khác trong mạng không giả được mức âm lượng của người bên cạnh. Hai máy phải cùng có key hoặc cùng để trống.

## Dùng bằng bàn phím

`Tab` đi qua mọi nút, thanh trượt và ô nhập; control đang được chọn đổi sang màu sáng.

| Phím | Tác dụng |
|---|---|
| `Space` hoặc `Enter` | Bấm nút, mở menu, bật tắt ô tick |
| `←` `→` | Chỉnh thanh trượt một bước; đổi Suppression Mode |
| `PageUp` `PageDown` | Chỉnh thanh trượt mười bước |
| `Home` `End` | Thanh trượt về nhỏ nhất, lớn nhất |
| `Enter` / `Esc` trong cửa sổ hiệu chuẩn | Bắt đầu đo / đóng cửa sổ |

## Thu nhỏ, thoát, gỡ bỏ

- Bấm **X** trên cửa sổ: ứng dụng thu xuống khay hệ thống (cạnh đồng hồ) và **vẫn xử lý micro**. Bấm vào biểu tượng để mở lại.
- Thoát hẳn: chuột phải vào biểu tượng ở khay hệ thống, chọn **Quit**. Sau khi thoát, Discord không còn nhận được tiếng từ `CABLE Output`; muốn dùng micro bình thường thì đổi Input Device trong Discord về micro thật.
- Cài đặt được lưu tự động ở `%APPDATA%\lan-mic-crosstalk-suppressor\config.json`. Xóa file này để trở về mặc định.
- Gỡ bỏ: xóa file `.exe` và thư mục `%APPDATA%\lan-mic-crosstalk-suppressor`.

## Báo lại kết quả

Khi thử, những thông tin sau giúp sửa lỗi nhanh nhất:

1. Bước nào trong tài liệu này không khớp với thực tế.
2. Kết quả của năm dòng trong bảng [Thử nhanh](#thử-nhanh-sau-khi-thiết-lập) trên từng máy.
3. Giá trị **Bleed Offset** sau khi hiệu chuẩn trên từng máy.
4. Dòng dưới cùng của cửa sổ: `latency`, `xruns`, `UDP sent / received`.
5. Ảnh chụp cửa sổ lúc xảy ra lỗi.

Gửi qua mục [Issues](https://github.com/pdkladykillah/lan-mic-crosstalk-suppressor/issues) của dự án.
