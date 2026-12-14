**Tiếng Việt** | [English](USER-GUIDE.md)

# Hướng dẫn sử dụng LAN Mic Crosstalk Suppressor

Hai người ngồi cạnh nhau cùng nói chuyện trên Discord thì micro của người này thu lọt giọng người kia. Ứng dụng này chạy trên **cả hai máy**: hai máy báo cho nhau mức âm lượng micro qua mạng LAN, và máy nào đang chỉ thu tiếng lọt thì tự đóng micro của mình.

Hướng dẫn này viết cho bản **0.3.0**. Bản 0.2.0 đã được thử nhanh trên hai máy thật với VB-CABLE. Các phần mới của 0.3.0 (tự tìm máy, tự điều chỉnh, tự cập nhật) mới chỉ được thử trên một máy với một "máy bên kia" giả lập. Gặp chỗ nào không khớp, hãy báo lại theo mục [Báo lại kết quả](#báo-lại-kết-quả).

Ảnh trong tài liệu là ảnh dàn dựng: địa chỉ IP, tên máy và tên thiết bị là ví dụ.

Ứng dụng có sẵn hướng dẫn ngắn: bấm nút **Hướng dẫn** ở góc trên bên phải. Nút **VI / EN** bên dưới đổi ngôn ngữ; lần đầu ứng dụng tự chọn tiếng Việt nếu Windows đang dùng tiếng Việt.

## Cần chuẩn bị trên mỗi máy

| Thứ cần có | Ghi chú |
|---|---|
| Windows 10 hoặc 11, có micro | |
| Hai máy cùng mạng LAN | Cùng router hoặc cùng switch |
| VB-CABLE | Tải ở https://vb-audio.com/Cable/. Giải nén, chạy file cài đặt bằng quyền Administrator, rồi khởi động lại máy. |
| `LanMicSuppressor.exe` | Tải ở trang [Releases](https://github.com/pdkladykillah/lan-mic-crosstalk-suppressor/releases). Không cần cài Python. |

File `.exe` chưa được ký số, nên Windows có thể hiện cảnh báo SmartScreen khi mở lần đầu.

**Đang dùng bản 0.2.0?** Bản 0.2.0 không tự cập nhật được, nên hãy tải 0.3.0 bằng tay một lần và chép đè lên file cũ. Cài đặt của bạn được giữ nguyên. Từ 0.3.0 trở đi ứng dụng tự báo khi có bản mới.

## Thiết lập lần đầu

Làm trên **cả hai máy**. Dải **Thiết lập lần đầu** ngay dưới thanh trạng thái cho biết còn thiếu bước nào và tự ẩn khi xong cả ba.

![Lần mở đầu tiên: đang tìm máy kia](images/01-mo-lan-dau.png)

### 1. Chọn thiết bị âm thanh

- **Micro**: micro thật của bạn.
- **Đầu ra**: `CABLE Input (VB-Audio Virtual Cable)`. Máy đã cài VB-CABLE thì ô này được chọn sẵn.

Nếu ô Đầu ra ghi `Chọn đầu ra (chưa có VB-CABLE)` thì máy chưa có VB-CABLE: cài xong, bấm **Quét lại thiết bị**. Đừng chọn loa hay tai nghe làm Đầu ra, vì giọng bạn sẽ phát ra đó; ứng dụng hiện dòng cảnh báo màu vàng khi bạn làm vậy.

### 2. Kết nối với máy kia

Mở ứng dụng trên cả hai máy. Hai máy **tự tìm thấy nhau** trong mạng LAN:

- Chỉ có một máy kia: ứng dụng tự kết nối, dòng cuối mục Mạng LAN ghi `Đã kết nối với <tên máy kia>`.
- Có nhiều máy đang chạy ứng dụng: bấm mũi tên ở ô **IP máy kia** rồi chọn đúng tên máy.
- Không tìm thấy (một số router hoặc mạng công ty chặn kiểu tìm này): gõ địa chỉ ở dòng **Máy này** của máy kia vào ô **IP máy kia**, rồi bấm **Áp dụng**.

### 3. Cho phép qua Windows Firewall

Lần đầu chạy, Windows Firewall hỏi có cho ứng dụng dùng mạng không. Hãy cho phép trên mạng riêng (Private). Nếu lỡ bấm từ chối, mở PowerShell bằng quyền Administrator và chạy:

```powershell
netsh advfirewall firewall add rule name="LAN Mic Suppressor" dir=in action=allow protocol=UDP localport=45505,45506,47505,47506,50505,50506 remoteip=localsubnet
```

Ứng dụng dùng cổng 50505 để gửi mức âm lượng và 45506 để tìm máy. Nếu Windows đã giữ riêng một cổng (thường do Hyper-V hoặc WSL), ứng dụng tự chuyển sang cổng dự phòng và báo ở dòng dưới cùng.

### 4. Bấm Bắt đầu

Bấm **Bắt đầu** trên cả hai máy. Thanh **Mic máy kia** bắt đầu nhảy theo giọng người bên cạnh.

### 5. Chọn micro trong Discord

Trong Discord, mở phần cài đặt giọng nói và chọn **Input Device** là `CABLE Output (VB-Audio Virtual Cable)`. Từ lúc này Discord nghe giọng bạn qua ứng dụng, không lấy thẳng từ micro nữa.

### 6. Hiệu chuẩn

Khi hai máy đã kết nối và đang chạy, dải thiết lập hiện nút **Hiệu chuẩn ngay**.

![Ứng dụng mời hiệu chuẩn](images/02-moi-hieu-chuan.png)

![Cửa sổ hiệu chuẩn](images/03-hieu-chuan.png)

1. Bạn im lặng.
2. Người bên cạnh nói to vào micro của họ, liên tục trong 5 giây.
3. Bấm **Bắt đầu (5 giây)** ngay trước khi họ nói.

Ứng dụng đo xem giọng họ trên micro của họ to hơn trên micro của bạn bao nhiêu dB, rồi đặt con số đó làm **Độ chênh tiếng lọt**. Nút **Hoàn tác** trả lại giá trị cũ. Sau đó đổi vai và làm lại trên máy kia.

Không muốn hiệu chuẩn thì bấm **Bỏ qua**: chế độ tự động vẫn học dần trong lúc bạn dùng, chỉ là chậm hơn.

Nếu kết quả báo `mức tối đa`, micro của bạn gần như không nghe thấy người kia: kiểm tra lại ô Micro có đúng thiết bị không và micro có đang bị tắt không.

## Sau khi thiết lập: để ứng dụng tự lo

Công tắc **Tự động điều chỉnh** bật sẵn. Trong lúc hai người nói chuyện, ứng dụng tự đo:

- mức ồn nền của từng micro, để đặt **Chặn ồn nền** và **Ngưỡng máy kia**;
- giọng người bên cạnh lọt sang micro của bạn bao nhiêu, để chỉnh dần **Độ chênh tiếng lọt**.

Mỗi lần ứng dụng chỉ đổi một bước nhỏ, nhiều nhất mỗi 10 giây một lần, nên không có thay đổi đột ngột. Bấm **Hiện tất cả thông số** để xem giá trị đang dùng; khi chế độ tự động bật, ba thanh này mờ đi và không kéo được. Tắt công tắc nếu muốn tự chỉnh.

Cách ứng dụng tự đoán Độ chênh tiếng lọt mới được thử bằng dữ liệu giả lập, chưa thử với giọng thật. Nếu thấy vẫn lọt tiếng sau vài phút nói chuyện, hãy bấm **Hiệu chuẩn** lại và báo kết quả.

## Thử nhanh

| Việc làm | Kết quả mong đợi trên máy của bạn |
|---|---|
| Cả hai im lặng | `ĐANG CHẶN ỒN` (xám) |
| Chỉ bạn nói | `MIC ĐANG MỞ` (xanh); người trong Discord nghe rõ bạn |
| Chỉ người bên cạnh nói | `ĐANG CHẶN TIẾNG LỌT` (cam); người trong Discord **không** nghe giọng họ qua micro của bạn |
| Cả hai cùng nói | `MIC ĐANG MỞ`; người trong Discord nghe được cả hai |
| Người bên cạnh tắt ứng dụng | Sau khoảng 0,2 giây dòng LAN thành `Máy kia không phản hồi`; micro của bạn hoạt động như bình thường |

## Đọc màn hình

![Đang chạy, người bên cạnh đang nói](images/04-dang-chay.png)

- **Thanh trạng thái** trên cùng: `MIC ĐANG MỞ`, `ĐANG CHẶN ỒN`, `ĐANG CHẶN TIẾNG LỌT` hoặc `ĐÃ DỪNG`.
- **Mic máy này**: mức micro của bạn. Vạch trắng là ngưỡng chặn ồn. Vạch vàng là mức tiếng lọt dự kiến; khi người kia đang nói mà mức micro của bạn nằm bên trái vạch vàng, ứng dụng coi đó là tiếng lọt và đóng micro.
- **Mic máy kia**: mức micro của người bên cạnh. Vạch trắng là ngưỡng: họ phải to hơn mức này thì mới bị coi là có thể gây lọt.
- **Dòng dưới cùng**: độ trễ (`trễ`), số lần âm thanh bị hụt (`hụt tiếng`), số gói tin đã gửi và nhận.

Lỗi hiện ngay cạnh chỗ gây ra nó: lỗi thiết bị âm thanh nằm dưới ô Đầu ra, lỗi mạng nằm cuối mục Mạng LAN.

## Khi có vấn đề

Cách nhanh nhất: mở **Hướng dẫn → Kiểm tra sự cố** trên máy đang có vấn đề, bấm **Bắt đầu kiểm tra**, rồi làm theo chữ vàng trên hộp thoại (khoảng 30 giây, cần cả hai người):

1. Ứng dụng tự kiểm tra kết nối, Shared Key, đầu ra và ô thử nghiệm.
2. **Người bên cạnh nói một mình** 10 giây, bạn im lặng.
3. **Bạn nói một mình** 10 giây, người bên cạnh im lặng.

Kết quả là danh sách ✓ / ⚠. Mỗi dòng ⚠ nói nguyên nhân; dòng nào sửa được bằng thông số thì có nút xanh (ví dụ **Đặt Độ chênh tiếng lọt 15,5 dB**). Bấm nút rồi **Kiểm tra lại**. Mức âm lượng của lần kiểm tra được lưu thành file `check-….csv` trong `Documents\LanMicSuppressor` để gửi kèm khi báo lỗi.

Ứng dụng không xem được Discord: nếu mọi dòng đều ✓ mà người nghe vẫn thấy lọt, kiểm tra Discord đang chọn micro **CABLE Output**.

Các ngưỡng báo ⚠ (ví dụ "micro mở quá 10 % thời gian lúc người bên cạnh nói") là ước đoán ban đầu, chưa đối chiếu với dữ liệu thật.

Nếu muốn tự xử lý:

| Hiện tượng | Cách xử lý |
|---|---|
| Vẫn nghe lọt giọng người bên cạnh | Bấm **Hiệu chuẩn** lại. Nếu vẫn lọt, tắt **Tự động điều chỉnh** rồi tăng **Biên an toàn** từng 1 dB. |
| Bạn bị cắt tiếng khi cả hai cùng nói | Giảm **Biên an toàn**. |
| Đầu câu của bạn bị mất khi người kia vừa nói xong | Giảm **Thời gian giữ**. |
| Lọt một tiếng "tách" ngắn lúc người kia bắt đầu nói | Tăng **Đón trước** (đổi lại, giọng bạn trễ thêm đúng bằng số đó). |
| Dòng LAN mãi là `Đang tìm máy kia` | Máy kia đã mở ứng dụng chưa? Nếu rồi, mạng có thể chặn kiểu tìm tự động: gõ IP như ở bước 2. |
| Dòng LAN mãi là `Máy kia không phản hồi` | Máy kia đã bấm Bắt đầu chưa; IP máy kia có đúng không; Windows Firewall trên cả hai máy (bước 3). |
| Dòng LAN báo cổng UDP đang bị dùng | Ứng dụng đang mở hai lần, hoặc chương trình khác dùng cổng đó. Đóng bản thừa, hoặc mở **Nâng cao** ở mục Mạng LAN và đổi cổng. |
| Dòng LAN báo Khóa chung khác nhau | Gõ cùng một chuỗi vào **Khóa chung** trên cả hai máy, hoặc để trống cả hai. |
| Người trong Discord không nghe thấy bạn | Input Device trong Discord phải là `CABLE Output`, và thanh trạng thái không phải `ĐÃ DỪNG`. |
| Tiếng rè, đứt quãng, `hụt tiếng` tăng dần | Đóng bớt chương trình nặng. Nếu vẫn bị, ghi lại con số và báo lại. |
| Hiệu chuẩn báo `Máy kia nói quá nhỏ (to nhất -90 dB…)` | Con số dưới khoảng -85 dB nghĩa là micro **bên máy kia** không thu được gì: nút tắt mic trên tai nghe hoặc dây đang bật, hay Windows đang tắt tiếng micro đó. Thanh **Mic máy này** trên máy kia phải nhảy khi họ nói. |
| Windows báo `An Application Control policy has blocked this file`, hoặc cập nhật báo Windows đã chặn bản mới | **Smart App Control** của Windows 11 chặn file `.exe` chưa được ký số. Không phải do thiếu quyền admin. Mở **Windows Security → App & browser control → Smart App Control** để xem trạng thái. Tắt Smart App Control thì app chạy được, nhưng trên một số bản Windows muốn bật lại phải cài lại Windows, nên hãy cân nhắc trước khi tắt. |

Rê chuột lên tên mỗi thông số để xem giải thích ngắn.

## Các tùy chọn khác

![Tất cả thông số và phần nâng cao của mạng](images/05-tat-ca-thong-so.png)

- **Cách chặn**: `Tắt hẳn` tắt micro khi phát hiện tiếng lọt; `Giảm âm` chỉ vặn nhỏ theo **Mức giảm âm**.
- **Cổng UDP**: mặc định `50505 / 50505`. Chỉ đổi khi cổng bị trùng.
- **Khóa chung**: không bắt buộc. Gõ cùng một chuỗi trên cả hai máy để mỗi gói tin mang chữ ký, khi đó máy khác trong mạng không giả được mức âm lượng của người bên cạnh. Hai máy phải cùng có khóa hoặc cùng để trống.
- **Tự tìm máy kia**: để hai máy tìm nhau, ứng dụng gửi **tên máy tính** của bạn tới mọi máy trong cùng mạng LAN, mỗi giây một lần. Bỏ tick nếu không muốn điều đó; khi ấy phải gõ IP.

Hai tùy chọn sau nằm trong cửa sổ **Hướng dẫn** (nút góc trên bên phải), chỉ có ở bản `.exe`:

- **Hiện trong menu Start và Windows Search** (bật sẵn): ứng dụng tạo shortcut trong menu Start, nên bấm phím Windows rồi gõ `LAN Mic` là thấy. Dời file `.exe` sang chỗ khác thì lần mở sau shortcut tự trỏ theo.
- **Khởi động cùng Windows** (tắt sẵn): khi đăng nhập Windows, ứng dụng chạy ngầm ở khay đồng hồ và tự bấm **Bắt đầu**, nên Discord có tiếng micro ngay. Nếu micro hay đầu ra chưa sẵn sàng sau khoảng 30 giây (ví dụ tai nghe USB chưa cắm), cửa sổ hiện ra kèm lỗi.

## Cập nhật

Mỗi lần mở, ứng dụng hỏi GitHub xem có bản mới không. Yêu cầu này chỉ chứa tên và phiên bản ứng dụng. Khi có bản mới, một dải thông báo hiện ra với nút **Cập nhật**:

1. Ứng dụng tải bản mới về cùng thư mục và kiểm tra mã SHA-256.
2. Đổi tên file đang chạy thành `LanMicSuppressor.exe.old`, đặt file mới vào chỗ cũ.
3. Đóng lại và tự mở bản mới; bản mới xóa file `.old`.

Nếu file `.exe` nằm trong thư mục chỉ đọc (ví dụ `C:\Program Files`), ứng dụng không tự thay được và sẽ bảo bạn tải ở trang Releases. Muốn tắt việc kiểm tra, bỏ tick **Kiểm tra cập nhật khi mở ứng dụng** trong cửa sổ Hướng dẫn.

## Dùng bằng bàn phím

`Tab` đi qua các nút, công tắc, menu và ô nhập; nút đang được chọn có viền sáng.

| Phím | Tác dụng |
|---|---|
| `Space` hoặc `Enter` | Bấm nút, bật tắt công tắc hay ô tick, mở menu |
| `←` `→` | Chỉnh thanh trượt một bước; đổi Cách chặn và ngôn ngữ |
| `PageUp` `PageDown` | Chỉnh thanh trượt mười bước |
| `Home` `End` | Thanh trượt về nhỏ nhất, lớn nhất |
| `↓` trong ô IP máy kia | Mở danh sách máy tìm thấy |
| `Enter` / `Esc` trong cửa sổ hiệu chuẩn | Bắt đầu đo / đóng cửa sổ |

## Thu nhỏ, thoát, gỡ bỏ

- Bấm **X**: ứng dụng thu xuống khay hệ thống (cạnh đồng hồ) và **vẫn xử lý micro**. Bấm vào biểu tượng để mở lại.
- Mở lại ứng dụng (từ Desktop hay menu Start) khi nó đang chạy: cửa sổ đang có sẽ hiện lên, không mở thêm bản thứ hai.
- Thoát hẳn: chuột phải vào biểu tượng ở khay hệ thống, chọn **Thoát**. Sau khi thoát, Discord không còn nhận được tiếng từ `CABLE Output`; muốn dùng micro bình thường thì đổi Input Device trong Discord về micro thật.
- Cài đặt được lưu tự động ở `%APPDATA%\lan-mic-crosstalk-suppressor\config.json`. Xóa file này để trở về mặc định.
- Gỡ bỏ: mở **Hướng dẫn**, bỏ tick **Khởi động cùng Windows** và **Hiện trong menu Start và Windows Search**, thoát ứng dụng, rồi xóa file `.exe` và thư mục `%APPDATA%\lan-mic-crosstalk-suppressor`.

## Thử nghiệm: khử giọng người bên cạnh bằng âm thanh máy của họ

Ô **Khử giọng người bên cạnh bằng âm thanh máy của họ (thử nghiệm)** nằm cuối panel **Chặn tiếng lọt** và tắt sẵn. Khi tick:

- Hai máy gửi âm thanh micro gốc cho nhau qua mạng LAN, khoảng 100 KB/s mỗi chiều. **Phải tick trên cả hai máy.**
- Máy bạn học xem giọng người bên cạnh đi từ micro của họ sang micro của bạn thế nào, rồi trừ phần đó đi. Cách này bỏ được giọng họ **cả khi hai người cùng nói**, lúc bộ chặn thông thường phải để micro mở.
- Ứng dụng chỉ học khi người bên cạnh nói một mình, nên lúc đầu cần họ nói vài giây trong khi bạn im lặng.
- Giọng bạn đến Discord trễ thêm khoảng 30–60 ms. Ứng dụng tự đo độ trễ này mỗi 5 giây.

Dòng chữ dưới ô cho biết tình trạng:

| Dòng chữ | Nghĩa |
|---|---|
| Chưa nhận được âm thanh từ máy kia | Máy kia chưa tick ô này, hoặc tường lửa chặn |
| Đang học… Chưa đo được độ trễ giữa hai máy | Đã nhận âm thanh, chờ người bên cạnh nói một mình |
| Đang học… tạm thời khử được X dB | Đã đo được độ trễ, đang học tiếp |
| **✓ Đã học xong** (ô nền xanh) | Đang khử khoảng X dB giọng người bên cạnh; X càng lớn càng sạch (10 dB nghe đã giảm rõ) |
| Đã học … giây nhưng chưa khử được (chữ cam) | Sau 60 giây vẫn chưa học xong. Phần chặn tiếng lọt vẫn chạy như khi không tick; nên bỏ tick để giọng bạn không bị trễ thêm |

Thường cần khoảng 20 giây trò chuyện để hiện **Đã học xong**. Dùng tai nghe (không có tiếng lọt) thì ô này không bao giờ hiện, đó là đúng.

Tính năng mới chỉ được thử trên mô phỏng (giảm khoảng 16 dB giọng người bên cạnh), chưa thử trên hai máy thật. Nếu thấy giọng mình bị méo hay vọng, bỏ tick là trở lại như cũ. Khi báo lại, hãy ghi con số X và dòng `trễ` ở cuối cửa sổ.

## Báo lại kết quả

Khi thử, những thông tin sau giúp sửa lỗi nhanh nhất:

1. Bước nào trong tài liệu này không khớp với thực tế.
2. Hai máy có tự tìm thấy nhau không.
3. Kết quả của năm dòng trong bảng [Thử nhanh](#thử-nhanh) trên từng máy.
4. Giá trị **Độ chênh tiếng lọt** ngay sau khi hiệu chuẩn, và sau khoảng 10 phút dùng với chế độ tự động.
5. Dòng dưới cùng của cửa sổ: `trễ`, `hụt tiếng`, `UDP gửi / nhận`.
6. Ảnh chụp cửa sổ lúc xảy ra lỗi.
7. Bản ghi mức âm lượng: mở **Hướng dẫn**, bấm **Ghi mức âm lượng 60 giây** trên cả hai máy cùng lúc, rồi nói chuyện bình thường, có lúc nói chen nhau. Sau 60 giây, dòng dưới cùng cửa sổ hiện đường dẫn file `.csv` trong `Documents\LanMicSuppressor`. File chỉ có mức âm lượng (dB) và trạng thái micro, không có âm thanh.

Gửi qua mục [Issues](https://github.com/pdkladykillah/lan-mic-crosstalk-suppressor/issues) của dự án.
