**Tiếng Việt** | [English](INTRO.md)

# LAN Mic Crosstalk Suppressor

Ứng dụng giúp mic của bạn không thu tiếng người ngồi cạnh rồi phát vào Discord.

## Khi nào dùng

- Hai người ngồi sát nhau, mỗi người một máy Windows, cùng vào một kênh Discord.
- Người kia nói thì mic của bạn thu lọt tiếng họ, nên Discord nghe thấy giọng họ hai lần, hoặc bị vọng.
- Hai máy cùng mạng LAN (cùng router), máy nào cũng cài VB-CABLE.
- Không cần dùng nếu bạn đeo tai nghe trong phòng chỉ có một mình, hoặc hai người ngồi xa nhau.

![Giao diện khi đang chặn tiếng lọt](images/04-dang-chay.png)

## Cơ bản: chỉ cần làm những bước này

1. **Micro**: chọn mic thật của bạn.
2. **Đầu ra**: chọn `CABLE Input (VB-Audio Virtual Cable)`.
3. **IP máy kia**: thường app tự tìm. Không thấy thì gõ IP máy kia vào ô này rồi bấm **Áp dụng**.
4. **Bắt đầu**: bấm trên cả hai máy. Khi hiện chấm xanh *Đã kết nối với…* là được.
5. **Discord** → Voice → Input Device: chọn `CABLE Output (VB-Audio Virtual Cable)`.
6. **Hiệu chuẩn**: bạn im lặng, người kia nói to trong 5 giây. Sau đó đổi vai và làm trên máy kia.
7. Để **Tự động điều chỉnh** bật. Từ đây không cần chỉnh gì thêm.

Huy hiệu trên cùng cho biết trạng thái mic:

- **MIC ĐANG MỞ** (xanh): bạn đang nói, mic bật.
- **ĐANG CHẶN ỒN** (xám): bạn im lặng, mic đóng.
- **ĐANG CHẶN TIẾNG LỌT** (cam): chỉ người bên cạnh nói, mic của bạn bị đóng để không lọt tiếng họ.

Bấm X thì app thu xuống khay đồng hồ và vẫn chạy. Muốn thoát hẳn: chuột phải icon → Thoát.
Mở lại app khi nó đang chạy thì cửa sổ cũ hiện lên, không mở bản thứ hai.

Tìm app: bấm phím Windows, gõ `LAN Mic`. Muốn app tự chạy khi bật máy: **Hướng dẫn** → tick **Khởi động cùng Windows**.

## Nâng cao

Bấm **Hiện tất cả thông số** (mục Chặn tiếng lọt) và **Nâng cao** (mục Mạng LAN) để thấy các thanh bên dưới. Rê chuột lên tên thanh để xem giải thích.

![Giao diện với tất cả thông số](images/05-tat-ca-thong-so.png)

### Chặn tiếng lọt

Khi **Tự động điều chỉnh** bật, ba thanh đầu bị khóa và app tự đặt giá trị cho chúng. Tắt nó đi thì mới chỉnh tay được.

| Thông số | Mặc định | Ý nghĩa và khi nào chỉnh |
|---|---|---|
| Độ chênh tiếng lọt | 18 dB | Tiếng người kia vào mic họ to hơn vào mic bạn bao nhiêu. Để **Hiệu chuẩn** tự đo, đừng chỉnh tay. |
| Ngưỡng máy kia | -35 dB | Người kia phải nói to hơn mức này thì app mới xét chặn. Họ nói nhỏ mà vẫn lọt: hạ xuống. |
| Chặn ồn nền | bật, -45 dB | Bạn im lặng thì đóng mic, để không lọt tiếng quạt hay phím. Bị mất đầu câu: hạ xuống. Còn ồn: nâng lên. |
| Biên an toàn | 4 dB | Chặn mạnh tay hơn bao nhiêu. Vẫn lọt tiếng: tăng. Hai người cùng nói mà tiếng bạn bị cắt: giảm. |
| Cách chặn | Tắt hẳn | **Tắt hẳn** thì im hoàn toàn. **Giảm âm** thì chỉ vặn nhỏ, nghe mượt hơn nhưng có thể còn lọt một chút. |
| Mức giảm âm | -30 dB | Chỉ dùng với Giảm âm: giảm bao nhiêu (-30 dB là còn khoảng 3% âm lượng). |
| Thời gian giữ | 150 ms | Giữ mic đóng thêm sau khi người kia dừng nói, để chặn tiếng vang trong phòng. Còn nghe đuôi tiếng họ: tăng. |
| Đón trước | 10 ms | Trễ âm thanh một chút để kịp đóng mic trước khi tiếng lọt đi qua. Giá trị này cộng thẳng vào độ trễ, nên thường để nguyên. |

### Mạng LAN

| Thông số | Mặc định | Ý nghĩa |
|---|---|---|
| Cổng UDP | 50505 / 50505 | Trái: cổng máy này nghe. Phải: cổng của máy kia. Chỉ đổi khi cổng bị chiếm; app tự báo và tự chuyển cổng. |
| Khóa chung | trống | Gõ cùng một chuỗi ở hai máy để ký gói tin, chống máy lạ giả mạo. Hai máy phải giống nhau. |
| Tự tìm máy kia | bật | Phát tín hiệu trong LAN để hai máy tự thấy nhau. Tắt nếu không muốn gửi tên máy ra mạng. |

### Dòng trạng thái dưới cùng

- **trễ 22+32+10 ms**: độ trễ vào + ra + đón trước. Khoảng 60–70 ms là bình thường.
- **hụt tiếng**: số lần âm thanh bị giật. Nên là 0.
- **UDP gửi / nhận**: hai số này phải tăng liên tục. Nếu số nhận đứng ở 0, kiểm tra firewall và IP máy kia.

Hướng dẫn đầy đủ: [HUONG-DAN-SU-DUNG.md](HUONG-DAN-SU-DUNG.md)
