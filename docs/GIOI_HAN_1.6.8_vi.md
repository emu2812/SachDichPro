# Sách Dịch Pro v1.6.8 — Giới hạn đã biết

Nguyên tắc của app: chỗ nào app không chắc thì **tô vàng**, hoặc **giữ nguyên bản gốc đúng chỗ đó** và nói rõ lý do. Các con số dưới đây đều đo thật trên sách của người dùng, trên máy Windows thật. Mỗi mục ghi rõ đo bằng gì.

App dùng hai dịch vụ của Google: **Google Lens** để đọc chữ trên trang scan và trong hình, **Google Dịch** để dịch. Đây là dịch vụ bên ngoài, app không sửa được cách chúng đọc hay dịch. App chỉ làm được hai việc: không tự gây thêm lỗi, và tô vàng những lỗi của Google mà máy dò ra được.

## 1. Google Lens (đọc chữ trang scan và chữ trong hình)

1. **Lens rất chính xác nhưng không hoàn hảo.** Đo trên 14 trang scan sách tiếng Việt có đáp án:
   - 0,54% chữ đọc sai (32/5.916 chữ);
   - không mất dòng nào;
   - thiếu 13 con số.

   Trên cùng bộ đo, bộ đọc trên máy (Tesseract) sai 4,69%.
2. **Lens đọc sai dấu tiếng Việt thành một chữ có thật** (ví dụ "phổi" thành "phối"). App không tô vàng được những chữ này vì chúng là chữ đúng chính tả. Muốn bắt được thì phải đoán chữ theo ngữ cảnh, và bạn đã quyết định không dùng cách đoán chữ (01/12). Trong 167 hình đã đo, còn 67 chữ sai kiểu này không được tô vàng.
3. **Lens không cho biết độ chắc chắn của từng chữ.** Vì vậy app chỉ tô vàng theo các luật dò được, ví dụ:
   - ký hiệu Hy Lạp bị đọc thành chữ Latin ("α2" thành "a2", "γ" thành "y");
   - số, liều, đơn vị lạ;
   - chữ lẫn nhiều hệ chữ.
4. **Chữ Lens bỏ sót trên trang scan:** app tìm chỗ còn vết mực in mà không có chữ dịch, giữ nguyên chữ gốc ở đó trong khung vàng "không đọc được", rồi cho Lens đọc lại riêng vùng đó. Đo: Lens đọc lại được 2 trong 3 chỗ sót thật ("8." và ",2"). Chỗ đọc lại được vẫn để vàng để bạn đối chiếu. Chỗ Lens vẫn không đọc được (ví dụ chữ "O" một mình trong ô bảng) giữ nguyên chữ gốc và tô vàng.
5. **Chữ trong hình mà Lens bỏ sót có thể còn nguyên chữ gốc mà không tô vàng.** Đo trên 167 hình: Lens bỏ sót 6,5% số chữ trong hình (bộ đọc trên máy bỏ sót 26,7%). Phần lớn chỗ sót là ký hiệu hoặc đơn vị, vẫn giữ đúng điểm ảnh gốc. Còn khoảng 10 chữ thật trong 5/167 hình (~0,2%) để nguyên chữ gốc mà không có khung vàng. App đã thử dò những chỗ này bằng vết mực nhưng báo nhầm quá nhiều vào nét vẽ của hình, nên không dùng (bạn chấp nhận giới hạn này ngày 06/12).
6. **Chữ trong hình không phải lúc nào cũng vẽ lại được ngay trên hình.** Chỗ nào xoá chữ gốc sẽ làm hỏng nét vẽ thì app giữ hình gốc, tô vàng các nhãn, rồi đặt bản dịch ngay cạnh hình. Cụ thể:
   - Word: ngay dưới hình;
   - PowerPoint: hộp chữ vàng dưới hình, hoặc ghi chú trang chiếu nếu không đủ chỗ;
   - Excel: một trang tính riêng.

   Lượt chạy thật: 1 trong 6 hình được vẽ lại ngay trên hình, 5 hình còn lại dùng cách dự phòng này.
7. Chưa kiểm được việc Lens có thu nhỏ ảnh trang trước khi đọc hay không.

## 2. Google Dịch

8. **Google đôi khi chọn nghĩa thường thay cho thuật ngữ chuyên ngành.** Ví dụ:
   - Route → "Tuyến đường" (đúng là "Đường dùng");
   - Ward → "phường" (đúng là "khoa/phòng bệnh");
   - Primary/Secondary → "Chính/Trung học";
   - Oral → "Bằng miệng".

   App không tự đoán để sửa. **Cách khắc phục:** thêm thuật ngữ đó vào **Cài đặt › Từ điển riêng** (xem mục 9 của Hướng dẫn nhanh trong README). Từ lần dịch sau, app luôn dùng đúng từ của bạn.
9. **Google đôi khi làm rơi một chữ cái** ("endonuclease" thành "endnuclease", "neuramini-dase" thành "neuramin-dase", "late-oncet" thành "late-once"). Nếu từ đó cũng có trong bản gốc (tên riêng, thuật ngữ giữ nguyên), app phát hiện được và tô vàng cả khối kèm ghi chú "từ giữ nguyên bị máy dịch làm mất chữ". Chỗ rơi chữ trong từ đã được dịch sang tiếng Việt thì không dò được.
10. **Google có thể viết số bằng chữ** hoặc đổi cách viết số ("80 000" thành "80.000"). App kiểm từng số, liều, đơn vị. Câu nào lệch số thì giữ nguyên câu gốc và tô vàng, kể cả khi đó là báo nhầm.
11. **Google viết câu theo cách của Google.** Câu dịch có thể đúng ý mà chưa thật sát chữ. App không kiểm soát được phần này (bạn chấp nhận ngày 01/12). Số, liều, đơn vị và tên thuốc thì luôn phải khớp.
12. **Google đôi khi bắt xác minh "Tôi không phải người máy".** App không bao giờ tự bấm thay bạn. Khi Google hỏi, app tạm dừng, đưa cửa sổ Google lên trên cùng và chờ bạn tích. Tích xong, app tự dịch tiếp.
13. **Chưa tìm ra nguyên nhân gốc của một lỗi treo hiếm gặp:** khi gửi lại y hệt một đoạn cho Google ngay sau lần trước, đã có lần phải chờ tới 600 giây. Trường hợp hay gặp nhất là đoạn chỉ gồm số/liều (ví dụ nhãn hình chỉ có số); trường hợp này đã được chặn: app không gửi những đoạn đó cho Google nữa mà giữ nguyên. Lượt chạy thật sau khi sửa: 71 yêu cầu Google + 6 yêu cầu Lens, 0 lỗi, không treo. Nguyên nhân gốc vẫn chưa được chứng minh.
14. Giữ chữ đậm/nghiêng khi gửi câu cho Google vẫn tắt, vì lượt thử thật làm dính chữ ("truyền tín hiệuc").

## 3. Bố cục và chữ vàng

15. **Tỷ lệ chữ vàng** (phần diện tích chữ nằm dưới tô vàng, đo trên 8 trang kiểm của bản này):

    | Trang | Tỷ lệ vàng | Lý do chính |
    |---|---|---|
    | G4 tr.3 | 4,9% | ít |
    | G2 tr.3 | 21,9% | chỗ Lens nghi sai |
    | G2 tr.5 | 22,8% | chỗ Lens nghi sai |
    | G1 tr.2 | 24% | chỗ Lens nghi sai |
    | G5 tr.3 | 28,2% | chỗ Lens nghi sai |
    | G5 tr.2 | 63,1% | nhãn ngắn, câu vắt cột |
    | G5 tr.4 | 71,1% | khối "For example…" giữ vàng theo quyết định |
    | G4 tr.2 | 82,3% | xem dưới bảng |

    Ở G4 tr.2, chú thích hình 9.8 dài bị tô vàng cả khối vì Google làm rơi chữ "endonuclease"; hai câu vắt qua cột cũng được đặt chung một chỗ và tô vàng.

    Tô vàng thừa (báo nhầm) không làm mất chữ. Chúng chỉ làm bạn phải xem thêm.
16. **Câu vắt qua trang:** app dịch cả câu ở trang trước, trang sau chỉ dịch phần còn lại. Nếu phần còn lại không tách được, trang sau dịch cả khối hoặc giữ gốc kèm tô vàng. Khi đó đầu câu có thể hiện hai lần, nhưng có đánh dấu và không mất chữ.
17. **Chữ nhỏ trong ô chật:** app thu nhỏ chữ cho vừa ô (bạn chọn giữ cách này). Chữ nhỏ không phải lỗi, miễn là đủ chữ.
18. **Trang "Tài liệu tham khảo"** giữ nguyên toàn trang, vì dịch tên tác giả hay tên bài báo sẽ làm sai chúng.

## 4. Chế độ đọc chữ và mạng

19. **Ở chế độ mặc định "Chỉ Lens", app vẫn cần bộ đọc trên máy (Tesseract)** để xoay trang và tách cột trước khi gửi Lens. Bộ cài đã kèm sẵn Tesseract.
20. Ở "Chỉ Lens", nếu mất mạng thì app chờ mạng rồi đọc tiếp. Muốn đọc không cần mạng thì chọn "Chỉ máy (offline)"; độ chính xác thấp hơn Lens (xem mục 1).
21. Bản này tập trung vào dịch online. Chất lượng dịch offline giữ như bản 1.6.7.

## 5. Lưu ý khi dùng (rủi ro)

22. **Thuật ngữ:** Google không phải từ điển y khoa. Với sách y khoa, luôn soát chữ vàng, nhất là liều thuốc, và dùng Từ điển riêng cho thuật ngữ hay gặp.
23. **Bản quyền sách:** app gửi ảnh trang và câu chữ trong sách lên Google Lens và Google Dịch để đọc và dịch. Bản dịch chỉ nên dùng cho mục đích cá nhân hoặc học tập, theo quyền của bạn với cuốn sách gốc. Ở chế độ "Chỉ dịch offline" kết hợp "Chỉ máy", app không gửi gì lên mạng.
24. App chưa ký số (chứng chỉ ký số mất phí hằng năm), nên lần đầu mở, Windows SmartScreen sẽ cảnh báo. Bấm **Thông tin thêm → Vẫn chạy**. Cách tự kiểm mã SHA-256 có trên trang Release.

## 6. Bản vá 1.6.8.1 — file Word / Excel / PowerPoint

25. Đã sửa: thụt lề bằng dấu cách đầu dòng trong Word được giữ; điểm kiểu "1,5đ" được giữ nguyên và **tô vàng** (chữ "đ" có thể là điểm hoặc đồng, app không đoán).
26. **Nhãn đậm đầu đoạn** (vd "Câu 1:" đậm, phần sau thường): bản dịch của cả đoạn được ghi theo kiểu chữ của phần dài nhất, nên nhãn có thể mất đậm. Chữ vẫn đủ.
27. **Cột điểm bên cạnh:** khi bản dịch dài hơn và xuống dòng, các số ở ô bên cạnh (đoạn riêng) có thể lệch dòng so với mục tương ứng. Chữ vẫn đủ.
28. **Excel:** ô đã bật "Wrap Text" tự xuống dòng; dòng đặt chiều cao cố định mà không đủ chỗ thì app **tự tăng chiều cao dòng** (tối đa 409). Ô không bật Wrap Text mà bản dịch dài hơn và bị ô bên cạnh che thì app **tự bật "Thu nhỏ cho vừa ô"** cho riêng ô đó; nếu phải thu nhỏ dưới 50% thì ô được **tô vàng** để xem lại. Mọi chỗ tự sửa đều ghi vào "Cần soát". Độ rộng chữ là ước lượng bằng file font trên máy (không phải bộ dàn trang của Excel), nên app chỉ sửa khi bản dịch vượt rõ (từ 8%) mà bản gốc vốn vừa; ô gộp nhiều dòng không tự đổi.
29. **PowerPoint:** khung chữ cố định mà bản dịch tràn ra thì app **tự thu nhỏ chữ cho vừa khung** (tối thiểu 50%; vẫn chưa vừa thì **tô vàng**). Khung "tự giãn theo chữ" để PowerPoint tự lo. Font không có chữ có dấu tiếng Việt (vd Georgia, Trebuchet MS, Book Antiqua) → chỗ đó đổi sang font cùng kiểu đủ dấu (Times New Roman / Arial) và **tô vàng** — áp dụng cho cả Word, Excel, PowerPoint. Nếu bước tự kiểm gặp lỗi, file vẫn được lưu như trước và app báo "Không tự kiểm được… hãy soát bằng mắt".
30. **Ảnh và PDF (R0 cuối, user 2026-12-07 11:09):** từ 1.6.8.1 file ảnh (png/jpg/jpeg/bmp/tif/tiff/webp) dịch xong được lưu thành **ảnh cùng định dạng** `<tên>-vi.<đuôi gốc>` (đúng số điểm ảnh; bản dịch vẽ lên ảnh như trang PDF scan: Lens đọc, chỗ nghi ngờ tô vàng). Chỉ ảnh **GIF / nhiều khung** hoặc khi không ghi được ảnh mới ra `<tên>-vi.pdf` (app báo 1 dòng lý do). Ảnh: tùy chọn "song ngữ" chưa áp dụng (chỉ PDF có bản song ngữ). Chữ vẽ lên ảnh là điểm ảnh (không chọn/tìm được như chữ trong PDF). File Word/Excel/PowerPoint chỉ ra cùng định dạng; "lưu thêm 1 bản PDF" bằng Office trên máy là tùy chọn **mặc định tắt** (bật ở Cài đặt; máy không có Office thì bỏ qua + báo 1 dòng). File .doc/.xls/.ppt (định dạng cũ) vẫn chưa nhận.
31. **Nhãn biểu đồ (1.6.8.1):** nhãn danh mục (vd "Week 1") và tên chuỗi số liệu trong biểu đồ Word/Excel/PowerPoint giờ được dịch tại chỗ; số liệu giữ nguyên. Bên trong biểu đồ không tô vàng được, nên nhãn nào không dịch được / cần xem lại được liệt kê trong "Cần soát". Biểu đồ trong Word/PowerPoint còn một bảng dữ liệu nhúng ("Sửa dữ liệu") vẫn bằng tiếng gốc — nếu bấm "Sửa dữ liệu" rồi làm mới, Office có thể vẽ lại nhãn theo bảng đó (app ghi 1 dòng nhắc trong "Cần soát").
32. **Đoạn dịch dài hơn khung (trang PDF/scan/ảnh):** từ 1.6.8.1 phần chữ tràn sang dòng thêm cũng được tính khi kiểm "chưa dịch" — đoạn còn nguyên tiếng gốc luôn được tô vàng (trước đây có thể sót vàng khi đoạn tràn dòng).

## 7. Bản 1.6.8.2 — ô "Xuất ra:" (chọn dạng file bản dịch)

33. **"Xuất ra:" cạnh "Trang:"** ở màn hình chính: chọn trước khi bấm Dịch hoặc đổi trong lúc/sau khi dịch. Sách PDF/scan: PDF giữ bố cục (mặc định) / Word giữ bố cục / PDF + Word. Ảnh: Ảnh (như gốc) (mặc định) / PDF gộp 1 file / Ảnh + PDF gộp. Word/Excel/PowerPoint: Như gốc (mặc định) / PDF tìm kiếm được / Như gốc + PDF. Ô "Kèm bản song ngữ" làm thêm bản song ngữ, không thay bản chỉ-dịch. Mục 30 ở trên ("lưu thêm 1 bản PDF" ở Cài đặt) nay là lựa chọn "Như gốc + PDF"; cài đặt cũ được giữ nghĩa khi cập nhật.
34. **PDF của file Word/Excel/PowerPoint cần Microsoft Office trên máy** (in bằng chính Office). Không có Office hoặc Office báo lỗi → app vẫn giao file Office đã dịch và báo 1 dòng lý do. PDF theo cách in của Office: Excel được ép vừa 1 trang ngang (bảng rất rộng → chữ nhỏ, không cắt cột), in cả trang tính ẩn và trang tính bản dịch chữ-trong-ảnh; PowerPoint: trang chiếu có bản dịch nằm trong ghi chú → ngay sau trang đó có thêm 1 trang "Ghi chú trang chiếu N" (nền vàng) để PDF không mất chữ.
35. **PDF gộp ảnh:** lớp chữ tìm kiếm được là bản dịch; chữ vẽ trên ảnh vẫn là điểm ảnh. Ảnh lấy từ nhiều thư mục con → mỗi thư mục 1 file `<tên thư mục>-vi.pdf`.
36. **Đổi lựa chọn sau khi xong** chỉ làm thêm dạng mới cho các file trong danh sách hiện tại (từ bản dịch đã lưu, không gọi Google/Lens). File đã giao không bao giờ bị xóa khi bỏ bớt một dạng.
37. **Bộ dịch offline và bộ đọc chữ trên máy (Tesseract) là bên thứ 3, giống Google Dịch và Google Lens** (user 2026-12-08): câu chữ offline có thể chưa sát, Tesseract có thể đọc sai/sót — đó là giới hạn được nói rõ, app không cố "sửa" chất lượng của chúng. Đoạn nào bộ dịch offline không dịch được (bản dịch không qua kiểm tra của app) → **giữ nguyên bản gốc, tô vàng đặc, 1 dòng báo**, file vẫn được giao ngay; app **không thử lại và không hẹn dịch lại** ở chế độ "Chỉ dịch offline" (trước 1.6.8.2: một đoạn như vậy chặn mọi file của đợt, app hẹn dịch lại mãi, không ra file nào). Muốn dịch đoạn đó bằng Google: chọn "Chỉ dịch online" rồi dịch lại file. Trong một phiên, đoạn đã bị từ chối không bị đưa lại cho bộ dịch offline lần nữa (tiết kiệm thời gian, kết quả như nhau) — kể cả câu ghép từ hai nửa cắt qua cột khi cả hai nửa đã bị từ chối (hiếm khi câu ghép dịch được mà từng nửa không dịch được; theo quy tắc bên thứ 3, app không thử thêm). Chữ Tesseract đọc còn phân vân vẫn được tô vàng như trước.
38. **Tự thử lại có giới hạn (1.6.8.2):** app chỉ tự thử lại lỗi tạm thời (mạng, Google bận, chờ xác minh). Đoạn vẫn lỗi sau 3 lần tự dịch tiếp mà Google vẫn dùng được → giữ bản gốc, tô vàng, 1 dòng báo (bấm Dịch lại file đó nếu muốn thử nữa). Nâng cấp bản offline lên Google không tiến triển sau 3 lần → ngừng tự nâng cấp, bản offline (tô vàng) giữ nguyên. Chờ Google bị chặn / CAPTCHA / mất mạng vẫn chờ như cũ (trạng thái hiện rõ, bấm Dừng để hủy).
