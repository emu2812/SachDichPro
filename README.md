# 📖 Sách Dịch Pro v1.6.9.5 — Dịch sách mọi ngôn ngữ, OCR cực chuẩn, miễn phí 100%

Phần mềm Windows dịch sách (PDF, ảnh scan) và tài liệu Office (Word, Excel,
PowerPoint) sang tiếng Việt và 90+ ngôn ngữ khác, đọc kỹ từng chữ, từng chi
tiết nhỏ nhất. **Bản dịch giữ nguyên 100% bố cục gốc:** chữ dịch nằm đúng vị
trí cũ, bảng/công thức/hình ảnh ở nguyên chỗ.
Đặc biệt mạnh với **sách chuyên ngành y tế** và **tài liệu logistics**.

## Lịch sử phiên bản

- **v1.6.9.5** — Cấu trúc sách đúng hơn mà không thêm lượt Google/Lens: nhận diện bìa/mục lục/chỉ mục/tài liệu tham khảo/thân sách (chưa chắc thì dịch như thân sách, không bỏ nội dung vì đoán; mục lục/chỉ mục/bảng ký hiệu dịch như trang thường; tài liệu tham khảo chắc chắn giữ nguyên gốc, đếm rõ, không tô vàng lỗi và không gửi Google); kiểm bảng nối trang (tiêu đề lặp, hàng mất/trùng ở ranh giới trang), chú thích nối trang/cột và dấu mồ côi, hộp kiến thức/thanh bên không bị bỏ như trang trí; sau xuất kiểm đích link nội bộ và mục lục PDF, đích sai/mất sửa an toàn theo ánh xạ trang gốc, đích hỏng liệt kê trong danh sách soát của trình sửa (bấm nhảy tới trang/đoạn). Giao diện không thêm điều khiển: mọi dòng soát mới vào cùng hộp thoại Danh sách sẵn có. Vẫn chỉ Lens đọc, chỉ Google dịch, nhịp an toàn giữ nguyên.
- **v1.6.9.4** — Soát chất lượng bản dịch, đúng hơn mà không thêm lượt Google/Lens: phát hiện chữ Anh còn sót (phân biệt tên riêng, thuốc, gen, viết tắt, trích dẫn), kiểm phủ định/điều kiện/phạm vi (mất "không", "trừ khi", "chỉ", "không phải tất cả" đều tô vàng kèm lý do), kiểm ngoặc và cặp số–đơn vị (mg/mcg, mất đơn vị, số trong ngoặc lệch); danh sách soát riêng thuốc/liều xếp lệch nguy hiểm lên đầu kèm gốc/dịch; tại chỗ vàng, gợi ý thuật ngữ từ từ điển cuốn bấm một lần để thay/chèn, sửa tay luôn thắng. Giao diện bỏ nút trùng ở màn hình chính và trình sửa. Vẫn chỉ Lens đọc, chỉ Google dịch, nhịp an toàn giữ nguyên.
- **v1.6.9.3** — Tốc độ và chống chặn, giữ nguyên nhịp an toàn (không gọi Google dày hơn, không song song): app học ngưỡng chặn từ sổ số liệu các lần Google chặn trên chính mạng của bạn (chỉ số liệu, không nội dung sách) và gợi ý ngân sách phiên/ngày thận trọng trong Cài đặt > Nâng cao, chỉ đổi khi bạn bấm "Áp dụng gợi ý". Đoạn Google trả lời hỏng/rỗng được chia riêng theo ranh giới câu gửi lại từng nửa một lần, không gửi lại cả trang. Văn xuôi các trang kế tiếp trong cùng chương gom lô đầy hơn nên ít lượt hơn, thứ tự và bản dịch từng đoạn không đổi. Ảnh rất lớn gửi Lens được thu nhỏ vừa rõ (cạnh dài tối đa 3600 điểm ảnh), khung chữ vẫn khớp ảnh gốc. Google trả lời chậm bất thường 3 lượt liên tiếp thì app nghỉ ngắn 90 giây rồi tự dịch tiếp. Giao diện bỏ mục menu trùng "Nhãn hình còn thiếu…" (vẫn có trong trình sửa).
- **v1.6.9.2** — Office kiểm kỹ sau dịch và không bao giờ chặn file ra: Word đối chiếu đầu/chân trang, bảng, hình, phông cũ hỏng dấu và dấu tiếng Việt hỏng; Excel giữ nguyên văn công thức/số/ngày/giá trị logic và tên/thứ tự sheet, ô lệch báo đúng sheet + địa chỉ và tô vàng; ghi chú/bình luận Word/Excel/PowerPoint (chú thích dưới trang/cuối sách, ghi chú ô, ghi chú thuyết trình) dịch tại chỗ, chỗ còn giữ gốc tô vàng + đếm rõ. PowerPoint kiểm tràn từng khung chữ/bảng/ghi chú: chữ dài tự thu nhỏ (tối đa 50%) và/hoặc xuống dòng trong đúng khung gốc, vẫn tràn thì tô vàng cả khung và liệt kê từng trang chiếu; khung đã tràn sẵn từ gốc chỉ liệt kê, không sửa của người dùng. Dịch ưu tiên một phần (chuột phải file Office → "Dịch ưu tiên một phần…"): chọn sheet/trang chiếu/chương dịch trước, phần còn lại không gửi Google, giữ gốc + tô vàng + đếm từng phần; dịch tiếp phần còn lại lấy phần đã dịch từ bộ nhớ dịch, không gọi Google lại. Tuỳ chọn "Kiểm tra bản dịch Word/Excel bằng Word/Excel thật trên máy" ở Cài đặt > Nâng cao (mặc định tắt; mở ẩn chỉ đọc, máy không có Office thì bỏ qua, lỗi chỉ liệt kê Cần soát). Giao diện gộp hai nút khôi phục trùng vào hộp thoại "Khôi phục sao lưu…"; vẫn chỉ Lens đọc và Google dịch, nhịp an toàn giữ nguyên.
- **v1.6.9.1** — Kiểm bảng đúng ô (giá trị/hàng/cột, số bị đổi chỗ giữa các ô), giữ công thức/ký hiệu Hy Lạp/chỉ số trên dưới, chú thích và số Hình/Bảng khớp toàn sách kèm dẫn chiếu thiếu; ảnh chụp hai trang sách được tách thành hai trang để đọc và dịch riêng khi chắc chắn có rãnh gáy; trang trắng và trang trùng bị bỏ qua trước Lens/Google kèm lý do, trang vẫn giữ trong file kết quả. Giao diện rà bỏ mục trùng lặp, vẫn chỉ Lens đọc và Google dịch, nhịp an toàn giữ nguyên.
- **v1.6.9.0** — Dịch sách cốt lõi tốt hơn: đoạn trùng lặp trong sách dùng lại bản dịch/sửa tay một lần áp mọi chỗ giống hệt (không gửi Google lại); trang quét/Lens kém được xếp hạng kèm lý do tiếng Việt để soát trước; câu bị cắt qua cột/trang được nhận diện và nối đúng thứ tự đọc, chỗ chưa chắc được báo soát thay vì dịch rời trong im lặng; nhãn chữ trong hình được đối chiếu đủ/thiếu từng nhãn kèm trang và khung, nhãn thiếu giữ gốc + tô vàng; trang/ảnh quét nghiêng được chỉnh thẳng trước khi Lens đọc khi góc chắc chắn (bản gốc giữ nguyên, khung chữ đưa về đúng chỗ trên trang gốc; không chắc thì giữ nguyên, không đoán). Giao diện gọn hơn: bỏ mục menu/nút trùng lặp, tính năng vẫn còn đường dùng. Vẫn chỉ Google Lens đọc, chỉ Google dịch, nhịp an toàn giữ nguyên; xuất/sửa từ bản dịch đã lưu không gọi thêm Google/Lens.
- **v1.6.8.9** — Trình sửa học từ chỗ bạn sửa tay (gợi ý thuật ngữ lặp lại), kiểm nhất quán thuật ngữ toàn cuốn, tìm–thay toàn cuốn, dọn khoảng trắng/dấu câu/viết hoa (xem trước, bỏ qua đoạn đã sửa tay), danh sách viết tắt, tên riêng giữ nguyên, đoạn khó ghim để soát trước, nhảy theo trang in/chương, phiên soát tiếp nối kèm ước lượng thời gian còn lại, kiểm dấu tiếng Việt/phông chữ và nguy cơ tràn khung trước khi xuất, sao lưu/hoàn tác cả phiên sửa, ưu tiên chỗ vàng quan trọng, nhắc sao lưu bản sửa. Gộp nhiều PDF chương thành một sách liên tục (trang ngăn + mục lục, không dịch lại trang trùng) và tách sách theo mục lục/khoảng trang; mẫu xuất Đọc trên máy / In giấy / Học-ghi chú / Gửi chia sẻ nhẹ; nén ảnh quét PDF lớn cho nhẹ mà vẫn đọc rõ, giữ lớp chữ và chỗ vàng; nút Chương hiện trang PDF + trang in và nhập khoảng trang in; kiểm Hình/Bảng được nhắc, kiểm liên tục trang in/chương trước khi dịch, kiểm bản xuất so với gốc (trang/đoạn/hình); dấu trang chương trong PDF và Word. Menu bỏ các mục trùng nút Nâng cao. Vẫn chỉ Google Lens đọc, chỉ Google dịch, nhịp an toàn giữ nguyên; xuất/sửa từ bản dịch đã lưu không gọi thêm Google/Lens.
- **v1.6.8.8** — Sửa bản dịch ngay cả khi sách dịch dở: mở trình sửa, soát chỗ vàng bằng bàn phím, nhãn ngắn giống hệt soát một lần áp mọi chỗ, báo cáo chất lượng bấm nhảy tới chỗ sửa, danh sách trang cần soát trước, khoá chương đã soát, cờ nghi thiếu câu, dải trạng thái từng trang, gộp/tách/sắp lại khối đọc sai và đánh dấu tên riêng/công thức không cần dịch (giữ nguyên, không tô vàng, không gửi Google). Sao lưu/khôi phục và ưu tiên hàng đợi có nút thật; thêm lại sách dịch dở tự dịch tiếp không dịch lại; dịch/xuất ưu tiên một chương trước; màn hình chính hiện lượng Google hôm nay/còn lại và ngày dự kiến xong; nút "Dịch tiếp hôm nay" chọn vừa ngân sách còn lại; cảnh báo sắp hết ổ đĩa kèm ước tính dung lượng xuất; dọn bộ nhớ đệm an toàn giữ bản dịch và bản sửa; sao lưu trước khi cập nhật và quay lại bản cũ một nút; lịch nhiều ngày và trạng thái buổi sáng; tự sao lưu bản sửa; bảng trạng thái khi Google chặn/chờ xác minh; màn hình kiểm tra nhanh trước khi dịch. Xuất file đã dịch tái dùng dòng chữ trong hình đã liệt kê (không đọc lại bằng bộ đọc máy khi đã có bản lưu). Nhịp gửi Google an toàn giữ nguyên, không gửi song song.
- **v1.6.8.7** — Bản vá trình sửa bản dịch sau kiểm tra kỹ bản 1.6.8.6 trên sách thật: sửa tay không còn bị mất hay thoái lui khi xuất lại (đoạn giữ gốc đã sửa vào đúng file, danh mục không bị ghi đè), đoạn đã sửa hết vàng thật trong file xuất (không chỉ hết ở danh mục), lưu/bấm trang trong trình sửa không còn xoá trạng thái tối/phông/song ngữ và điều hướng Alt+mũi tên, cửa sổ chính và trình sửa co giãn theo bề ngang màn hình (nút "Chỗ vàng" và các nút công cụ không còn bị cắt ở 125%/màn hình hẹp), xuất lại sau khi sửa vài chỗ và "Xuất file đã dịch" lần đầu nhanh hơn nhiều nhờ tái dùng trang đã kiểm (đo trên sách Roitt thật: xuất lại 2 trang đã sửa 555,9 giây → 3,7 giây; xuất-ngay 16 trang lần đầu 797,6 giây → khoảng 77–90 giây), vẫn 0 lượt Google/Lens khi xuất từ bản dịch đã lưu.
- **v1.6.8.6** — Sửa bản dịch ngay trong app: mở trình sửa từ nút "Chỗ vàng", hộp hoàn thành hoặc chuột phải file; xem trang PDF ngay cạnh danh sách, bấm thẳng vào đoạn trên trang để sửa (chỗ vàng/giữ gốc/bản gần khớp/đoạn đã dịch), lưu là hết vàng, áp cho mọi chỗ giống hệt hoặc chỉ chỗ này, thêm thuật ngữ vào từ điển riêng từng cuốn, hoàn tác/khôi phục lịch sử sửa. Xuất lại file `-da-sua` (không ghi đè bản đã giao) từ bản dịch đã lưu + chỗ đã sửa, không gọi thêm Google/Lens.
- **v1.6.8.5** — Xuất file đã dịch dùng đủ bản dịch đã lưu: đoạn có chỉ số trên/dưới/công thức và đoạn lệch phân đoạn 1–2 ký tự không còn bị giữ nguyên cả đoạn tiếng Anh khi xuất từ bộ nhớ dịch; bản gần khớp được dùng và tô vàng để soát, không gọi thêm Google/Lens. Chạm ngân sách phiên/ngày thì app tự dịch tiếp đúng giờ đã báo, không chờ bấm. Nhanh hơn ở pha ghi file: gom lô xuyên trang/hình, dịch chữ hình và mục lục ngay trong pha dịch, nhớ ảnh đã vẽ lại, kiểm tra lại chỉ khối thay đổi và tái dùng kiểm từng trang cho kiểm cuối; cuối đợt có dòng thời gian từng giai đoạn.
- **v1.6.8.4** — Sách dài không bị Google chặn oan: ngân sách phiên/ngày + ước lượng trước đợt, đóng lô đầy hơn, nhịp chậm cho sách dài (tuỳ chọn), chờ giãn dần khi bị chặn và báo đúng sự thật (không mở cửa sổ thừa). Nút **"Xuất file đã dịch"** bấm được bất cứ lúc nào (đang dịch/tạm dừng/bị chặn/đang ghi/đã xong) — xuất ngay phần đã dịch, không gọi thêm Google/Lens, trang chưa dịch giữ gốc + tô vàng. Đóng app giữa lúc ghi file mở lại ghi tiếp không dịch lại. Danh sách chương, từ điển riêng từng cuốn, danh sách chỗ vàng theo chương, thông báo Windows khi xong/bị chặn, đếm lượng dịch trong ngày.
- **v1.6.8.3** — Gọn và nhanh hơn: chỉ Google Lens đọc chữ, chỉ Google dịch (bộ đọc máy / dịch offline không còn chen vào); xuất file bỏ các lượt đọc lại thừa. Thông báo cụ thể ở từng bước, chỉ báo **"Đã lưu"** khi file đã có trên ổ (kèm tên, dạng, thư mục, nút Mở file / Mở thư mục); dòng **"Sẽ ra:"** trước khi dịch. **Tạm dừng** dừng thật (cả lúc ghi file), **Dừng hẳn** lưu file đã xong và huỷ mọi việc hẹn, **✕** gỡ file sạch (không bao giờ xoá file gốc / bản dịch). Mất mạng: tạm dừng và tự dịch tiếp khi có mạng; tuỳ chọn "Dịch tạm offline khi mất mạng" trong Nâng cao (mặc định tắt). Word giữ ảnh bìa, bìa được dịch; chữ giữ nguyên gốc luôn tô vàng. Menu / Cài đặt gọn lại.
- **v1.6.8.2** — Mới: ô **"Xuất ra:"** cạnh "Trang:" ở màn hình chính — chọn dạng file bản dịch ngay từ đầu (đổi được cả khi đang dịch hoặc sau khi xong, không dịch lại, không xóa file đã có). Sách PDF/scan: **PDF giữ bố cục** (mặc định) / **Word giữ bố cục** / **PDF + Word**. Ảnh: **Ảnh (như gốc)** / **PDF gộp 1 file** (nhiều ảnh → 1 PDF tìm kiếm được, thứ tự theo tên, mỗi ảnh 1 mục lục; mỗi thư mục con 1 file) / **Ảnh + PDF gộp**. Word/Excel/PowerPoint: **Như gốc** / **PDF tìm kiếm được** / **Như gốc + PDF** (in bằng Office trên máy; Excel vừa 1 trang ngang, không cắt cột). Ô **"Kèm bản song ngữ"** làm thêm bản song ngữ. Lựa chọn nhớ riêng cho từng loại file, đồng bộ với Cài đặt. Nâng cấp online (đoạn chờ Google dịch sau) giờ làm lại cả file Word / PDF gộp ảnh, không chỉ PDF.
- **v1.6.8.1** — Bản vá nhỏ cho file Word/Excel: giữ thụt lề đầu dòng bằng dấu cách; điểm kiểu "1,5đ" được giữ nguyên và tô vàng để xem lại (đ có thể là điểm hoặc đồng, app không đoán); hộp chờ xác minh Google ở chế độ "Chỉ online" không còn nhắc nút "Dịch offline ngay". Mới: sau khi ghi file Excel/PowerPoint/Word, app tự kiểm — bản dịch dài hơn ô/khung thì tự "Thu nhỏ cho vừa ô" / tăng chiều cao dòng / thu nhỏ chữ trong khung (dưới 50% thì tô vàng), font thiếu chữ có dấu tiếng Việt thì đổi sang font đủ dấu và tô vàng; mọi chỗ tự sửa đều ghi vào "Cần soát". Mới (R0 "xuất chính dạng mà up lên, không được mới sang PDF"): **file ảnh** (png/jpg/jpeg/bmp/tif/tiff/webp) dịch xong ra **ảnh cùng định dạng** `<tên>-vi.png/.jpg…`, bản dịch vẽ lên ảnh như trang PDF scan (Lens đọc, chỗ nghi ngờ tô vàng); ảnh GIF/nhiều khung hoặc khi không ghi được ảnh thì ra `<tên>-vi.pdf` và báo lý do; **file Word/Excel/PowerPoint** vẫn ra cùng định dạng, có thể bật thêm bản PDF do Office trên máy xuất (Cài đặt → "lưu thêm 1 bản PDF", mặc định tắt). Cập nhật: tải bản mới lỗi (sai mã kiểm tra) thì nút báo "Chưa tải được … — bấm để thử lại" thay vì kẹt ở "Đang tải…". Nhãn biểu đồ (danh mục, tên chuỗi) trong Word/Excel/PowerPoint giờ cũng được dịch; nhãn không dịch được ghi vào "Cần soát". Trang PDF/ảnh: đoạn dịch tràn dòng mà còn nguyên tiếng gốc nay luôn được tô vàng. Quy tắc dịch của app ghi ở `docs/QUY_TAC_DICH_vi.md`.
- **v1.6.8** — Tập trung vào chất lượng dịch online (Google Dịch + Google Lens).
  - **Google Lens là bộ đọc chữ mặc định cho trang scan** (chế độ "Chỉ Lens").
    Còn 2 chế độ khác: "Chỉ máy (offline)" và "Tự động" (Lens khi có mạng,
    bộ đọc trên máy khi mất mạng). App dùng đúng chữ Lens đọc, không đoán chữ;
    chỗ nghi sai được tô vàng.
  - **Chỗ Lens bỏ sót trên trang scan không còn bị mất lặng lẽ:** app tìm chỗ
    còn mực in mà không có chữ dịch, giữ chữ gốc trong khung vàng "không đọc
    được", và cho Lens đọc lại riêng vùng đó (đọc được thì vẫn để vàng để bạn
    đối chiếu).
  - **Chữ trong hình** (Word, Excel, PowerPoint, hình trong PDF) được đọc và
    dịch, vẽ bản dịch lên chính hình. Chỗ không xoá được chữ gốc mà không làm
    hỏng hình thì giữ hình gốc, tô vàng nhãn và đặt bản dịch ngay cạnh hình.
  - **Chia đoạn trang scan theo đúng cách sách viết:** khoảng cách dòng, ô bảng
    và đường kẻ, thụt đầu dòng, chữ hoa đầu câu và dấu kết câu. Câu vắt qua cột
    và qua trang được gửi Google nguyên câu.
  - **Xuất Word giữ bố cục** (chỉ bản dịch hoặc song ngữ): bảng thật, hình nằm
    đúng chỗ, đầu/chân trang trong header/footer thật, giữ chữ vàng; có thanh
    tiến độ và nút Dừng.
  - **Xác minh Google:** cửa sổ Google tự hiện lên trên khi Google hỏi, bạn tick
    xong là app dịch tiếp ngay (không còn chờ tới 10 phút).
  - Trợ giúp › **Kiểm tra bản mới**; biểu tượng ở khay hệ thống; hẹn giờ bắt
    đầu dịch; lịch sử các bản đã dịch; "Khi dịch xong" cho máy ngủ/tắt; phiếu
    soát chữ vàng (mở trên điện thoại); báo cáo liều/đơn vị và thuật ngữ cả sách;
    gói báo lỗi khi app gặp sự cố.
  - Giới hạn đã biết: xem `docs/GIOI_HAN_1.6.8_vi.md`.

- **v1.6.7** — File cài đặt Windows thật (`SachDichPro-Setup.exe`, Inno
  Setup): cài riêng cho bạn không cần quyền quản trị hoặc cài cho mọi người
  dùng; lối tắt Start menu/Desktop; mục gỡ cài đặt trong Settings → Apps;
  trình cài đặt Tiếng Việt/English/Français; cài đè giữ dữ liệu; gỡ cài đặt
  giữ dữ liệu trừ khi bạn chọn xóa; tự chép dữ liệu từ bản ZIP cũ; bản đã
  cài tự cập nhật bằng Setup mới (kiểm tra SHA-256). Bản ZIP di động vẫn có.
  - **Dịch trực tuyến chỉ còn Google** (quyết định 24/11, chất lượng tốt
    hơn): dịch vụ dự phòng cũ đã bỏ hẳn. Cài đặt cũ chọn dịch vụ đó tự chuyển
    sang Google, ô email của nó bị xoá; app không còn gửi yêu cầu nào tới đó.
  - **3 chế độ dịch, mặc định "Chỉ dịch online (Google)"** (quyết định 26/11):
    (1) *Chỉ dịch online (Google)* — chất lượng tốt nhất, **mặc định**: không
    bao giờ dùng bộ dịch offline, Google tạm lỗi thì app chờ rồi tự dịch tiếp;
    (2) *Online, khi Google lỗi thì hỏi dịch offline* — hành vi cũ ("Dịch
    offline ngay" / "Chờ Google", mặc định chờ); (3) *Chỉ dịch offline* —
    dịch hoàn toàn trên máy, không dùng mạng khi đang ở chế độ này. Chọn trong
    Cài đặt › Dịch vụ dịch › Chế độ dịch, hoặc đổi nhanh bằng nút "Chế độ: …"
    ở thanh trạng thái dưới cùng; đổi giữa chừng chỉ áp dụng cho đoạn chưa dịch
    hoặc dịch lỗi — đoạn đã dịch offline ở (3) giữ nguyên (không tự dịch lại
    bằng Google; muốn bản Google thì chọn chế độ online rồi bấm Dịch lại). Chọn (2)/(3) khi chưa có bộ dịch offline →
    app đề nghị tải (nói rõ dung lượng; chất lượng thấp hơn Google; Nhật/
    Trung/Hàn → Việt offline không đáng tin cho sách y khoa). Nâng cấp từ bản
    cũ: đã chọn "Chỉ dịch offline" → giữ (3); đã nhớ "Dịch offline ngay" → (2);
    chưa chọn gì → (1), mô hình offline đã tải vẫn giữ và app báo 1 lần.
- **v1.6.6** — Trình duyệt Google thật + tự chuyển khi lỗi + co chữ tới 10%:
  - **Xác minh Google bằng trình duyệt thật (WebView2):** dịch qua phiên
    trình duyệt như VI-Translate — gặp CAPTCHA thì cửa sổ Google tự hiện,
    bạn tích xong là app tự dịch tiếp, không cần bấm gì thêm; hết 10 phút
    chờ thì tự chuyển nhà cung cấp khác; không có WebView2 thì tự dùng
    trình duyệt hệ thống + hộp thoại báo ngay (không bao giờ mở 2 cửa sổ).
  - **Tự chuyển nhà cung cấp với MỌI loại lỗi:** 429, hết hạn mức, mất
    mạng, trả về rỗng, dữ liệu lạ — lỗi nào cũng tự chuyển ngay, không
    dừng lại báo lỗi; cả đợt không bao giờ báo "xong" khi còn đoạn chưa
    dịch — tự hẹn giờ dịch tiếp sau khi hết thời gian chặn.
  - **LibreTranslate chỉ còn URL do bạn tự cấu hình:** đã gỡ 6 URL công
    khai chết; thêm ô nhập URL ở tab Cài đặt.
  - **Co chữ xuống tới 10% cỡ gốc** (trước đây 55% rồi 30%): bản dịch dài
    vẫn dịch được thay vì giữ nguyên gốc; sửa block xoay/nghiêng bị vỡ
    thành nhiều mảnh, dòng xoay bị gộp sai, mượn khoảng trống không bao
    giờ ăn mất dòng cuối.
  - **Chuẩn hoá toàn bộ chữ trong app:** đủ dấu tiếng Việt, không còn
    chữ không dấu hay từ tiếng Anh lẫn trong thông báo; báo cáo chất
    lượng không còn trích nội dung sách (chỉ mã đoạn như `p0001-b002`).
  - **OCR tự chuyển engine khi lỗi; bản song ngữ tự đổi kiểu khi lỗi.**
- **v1.6.5** — Áp dụng nghiên cứu VI-Translate (P2+P3, 15 mục A-20–A-34)
  + độ tin cậy nhà cung cấp + kiểm chứng xuất file nhiều vòng:
  - **Giao diện tiện lợi hơn:** tab 1 thành 5 vùng (chỉ 2 thao tác: thả
    file + bấm Dịch), kéo-thả file vào cửa sổ (tkinterdnd2 đóng gói kèm),
    hàng đợi hiện số trang + dung lượng từng file, phím tắt Ctrl+O /
    Ctrl+Enter, thả file lên icon exe, tiến độ 3 tầng (từng file / cả đợt
    / % trên tiêu đề) + 11 giai đoạn có tên, nút Dịch hiện số file.
  - **Bản song ngữ 3 kiểu:** cạnh nhau / xen kẽ từng trang / 2 lớp
    bật-tắt — qua Form XObject nên giữ nguyên link + mục lục (bản cũ
    làm lại chữ thì mất hết); chọn kiểu ở tab 1, file `-dual.pdf` xuất
    kèm file dịch thường.
  - **Giữ kiểu chữ:** khối chữ lẫn lộn giữ đúng đậm/nghiêng/màu từng từ;
    khoảng dòng tiếng Việt tối thiểu 1.10em; chữ nghiêng thật (Arial
    Italic) khi máy có font.
  - **Tự cập nhật trong app:** nút báo bản mới ở góc phải header, tải
    về thư mục tạm rồi đổi chỗ bằng PowerShell + lăn lại nếu lỗi.
  - **Google CAPTCHA:** phát hiện trang xác minh, mở trình duyệt cho
    người dùng xác minh tay (không tự giải CAPTCHA), đợi 10 phút rồi
    dịch tiếp; nói thật là sau khi xác minh Google có thể vẫn cần chờ
    hết thời gian chặn, không hứa dịch tiếp ngay.
  - **Dịch vụ dự phòng cũ không còn lọt chữ lỗi vào PDF:** chặn cả cảnh báo hết
    quota lẫn 'PLEASE SELECT TWO DISTINCT LANGUAGES' (xảy ra khi từ
    điển y khoa làm câu bị đoán nhầm ngôn ngữ); hết quota thì báo rõ
    giờ mở lại, không lưu chữ lỗi vào bộ nhớ dịch.
  - **Handoff (thí điểm):** xuất danh sách đoạn dịch ra JSONL để dịch
    dần / dịch tay rồi gộp lại không cần dịch lại đoạn đã xong; kèm
    script tạo tờ liên hệ (ảnh nguồn | ảnh dịch) để kiểm tra bằng mắt.
  - **Đóng gói:** CI chạy đủ bộ test trước khi build, ZIP có exe ở
    top-level, kèm file SHA-256, kiểm tra đủ 21 món trong gói + smoke
    test mở exe thật trước khi phát hành.
- **v1.6.4** — Áp dụng nghiên cứu VI-Translate (P0+P1, 19 mục) để xuất file
  khó lỗi hơn: không bao giờ để trống đoạn dịch (bản dịch không vừa khung
  thì giữ nguyên chữ gốc), kiểm chứng file sau khi xuất, log ra file thật,
  Google bị chặn thì chuyển sang dịch vụ khác ngay trong 0 giây, lỗi nào
  cũng có mã lỗi + cách khắc phục, trạng thái từng file hiện bằng màu.
  - **Xuất file an toàn 4 lớp:** đo vừa mới viết (không vừa thì giữ chữ
    gốc, không để trống), xuất ra file tạm rồi kiểm chứng xong mới ghi đè
    file đích, từ chối giao file rỗng không lý do, kiểm tra số/liều trên
    file dịch sau khi viết.
  - **Trang scan fail-closed:** dòng OCR tin cậy thấp thì không dịch
    (giữ nguyên dòng gốc); quá nửa trang yếu thì giữ nguyên cả trang;
    dịch dòng OCR lỗi thì viết lại chữ gốc làm lớp chữ (test e2e 7/7).
  - **Lỗi có mã + log thật:** 32 mã lỗi (E-NET-01...), hộp Chi tiết lỗi
    có nút sao chép báo cáo/mở log; log ghi ra
    `~/SachDichPro/sachdich.log` (xoay vòng 2 MB) thay vì mất khi đóng app.
  - **Chuyển dịch vụ khi bị chặn:** chỉ chặn riêng provider bị 429 trong
    10 phút (nhớ qua lần chạy sau nhờ file cooldown), các dịch vụ khác
    vẫn chạy; tôn trọng Retry-After.
  - **Chế độ OCR 3 mức:** tắt / tự động / bắt buộc (mặc định tự động:
    OCR khi trang có ít hơn 40 ký tự); GUI xem trước và xuất PDF dùng
    chung một hàm quyết định nên không còn lệch nhau.
- **v1.6.3** — Giao diện tiếng Anh + tiếng Pháp và thiết kế lại toàn bộ
  giao diện (theo phản hồi trực tiếp của người dùng kèm ảnh chụp màn hình):
  - **Giao diện 3 ngôn ngữ:** chọn Tiếng Việt / English / Français trong
    tab Cài đặt (áp dụng sau khi mở lại app); mọi nhãn, nút, thông báo đều
    dịch đủ 3 thứ tiếng (dịch thuật vốn đã có đủ tiếng Anh + tiếng Pháp
    trong 95 ngôn ngữ).
  - **OCR tiếng Pháp:** thêm gói dữ liệu `fra` vào bản đóng gói (trước
    chỉ có vie/eng/chi_sim/jpn/kor nên sách tiếng Pháp scan có thể OCR
    lỗi); OCR tiếng Anh vốn đã đầy đủ (sai ~0,4% ký tự trên sách in rõ).
  - **Thiết kế lại giao diện:** theme sáng hiện đại, nút chính xanh to
    nổi bật, các mục gom nhóm rõ ràng, font Segoe UI, chữ gợi ý mờ khi ô
    trống; sửa tiêu đề cửa sổ từng mất dấu tiếng Việt; sửa mục xuất kết
    quả từng bị cắt mất khỏi cửa sổ (nút xuất giờ luôn thấy đủ 7 nút);
    tiến độ giờ hiện to rõ từng bước ("50% — Đang xử lý ... - trang
    1/2") thay vì thanh xám trống không chữ.
- **v1.6.2** — Kiểm tra sâu lần 3 (3 audit độc lập: lõi dịch/OCR, tài
  liệu/giao diện, đóng gói/build) và sửa thêm 34 lỗi thật, có test hồi quy
  cho từng lỗi:
  - **OCR từng làm mất chữ:** trang thưa bị tách thành cột ảo, từ rơi vào
    khe giữa hai cột thì biến mất khỏi kết quả (đo được mất ~60% từ ở
    trang chữ to) — giờ chỉ tách cột khi khe trống rộng hơn chiều cao dòng
    chữ, đo lại giữ đủ 48/48 từ; trang 2 cột thật vẫn tách đúng.
  - **PDF song ngữ từng cắt mất đoạn dịch dài:** đoạn 12.000 ký tự chỉ còn
    38 ký tự trên trang, mất ngầm không cảnh báo — giờ viết theo từng dòng,
    hết trang sang trang mới; tiêu đề tiếng Việt từng mất dấu do dùng cứng
    font "hebo" — giờ chọn font theo nội dung; gốc tiếng Trung từng đi
    đường ReportLab làm cột gốc toàn ký tự NUL — giờ đi đường fitz khi gốc
    hoặc đích là CJK/Arabic/Indic.
  - **Y khoa:** từ điển Latin từng chẻ đôi từ thường ("hyper sensitive" →
    "hy…nsitive"); viết tắt mở rộng sai nghĩa ("Stage IV" thành "đường
    tĩnh mạch", "OR" trong câu viết hoa thành "phòng mổ"); liều dùng dấu
    gạch ngang dài `10—20 mg` từng chỉ giữ được nửa sau; kiểm tra số từng
    báo sai `1,000` → `1.000`.
  - **Office:** chữ trong content control/field/footnote của DOCX, chữ
    trên slide master của PPTX, comment của ô Excel từng không được dịch —
    giờ dịch đủ; lưu project từng mất trang đang đọc + bookmark và ghi
    trực tiếp vào file đích (crash giữa chừng là hỏng project) — giờ ghi
    file tạm + `fsync` + đổi tên nguyên tử.
  - **Giao diện:** checkbox "Giữ nguyên bố cục" từng là checkbox chết
    (bỏ chọn cũng không có tác dụng); combo ngôn ngữ/chuyên ngành từng về
    mặc định mỗi lần mở app; lựa chọn dịch vụ cũ từng bị reset về
    Google khi lưu.
  - **Đóng gói:** build 1-clic từng chết ngay trên máy mới vì bước kiểm tra
    môi trường đòi đủ thư viện trước khi build cài chúng — giờ chế độ
    `--pre-install` chỉ kiểm tra thứ pip không cài được; `pyproject.toml`
    từng thiếu 3 thư viện (`langdetect`, `arabic-reshaper`,
    `python-bidi`); bản build trên cloud từng chỉ OCR được tiếng Anh vì
    `choco install tesseract` không kèm gói ngôn ngữ — workflow giờ tải
    thêm `vie`/`eng`/`chi_sim`/`jpn`/`kor` trước khi đóng gói.
- **v1.6.1** — Sửa lỗi đóng gói gặp trên máy thật: `build.bat` chết ngay
  ở bước đo độ dài đường dẫn (dùng PowerShell đo `('đường dẫn').Length`
  nên vỡ khi đường dẫn có dấu ngoặc `()` — ví dụ tải ZIP 2 lần thành
  thư mục `SachDichPro (1)` — hoặc ký tự đặc biệt/dấu tiếng Việt; cửa sổ
  đen tự tắt, `build.log` chỉ có đúng 1 dòng, không có thư mục `dist`,
  không có file EXE). Giờ đo độ dài bằng vòng lặp batch thuần, không gọi
  PowerShell ở bước này nữa. Lưu ý: vẫn nên giải nén ra đường dẫn ngắn
  như `C:\SachDichPro` để tránh giới hạn 260 ký tự của Windows.
- **v1.6.0** — Kiểm tra sâu lần 2 (2 audit độc lập: logic dịch/OCR + đóng
  gói EXE) và sửa thêm 29 lỗi thật, có test hồi quy cho từng lỗi:
  - **Logistics từng nuốt cả câu viết hoa:** mã cảng `PORT_RE` và mã theo
    dõi `TRACKING_RE` khớp cả từ tiếng Anh dài (CARGO, SHIPMENT,
    WAREHOUSE) làm chứng từ viết hoa không dịch được — giờ mã cảng chỉ
    khớp sau từ khóa (POL/POD/Port...), tracking bắt buộc có chữ số.
  - **Đoạn sách từng biến mất im lặng:** provider trả chunk rỗng thì kết
    quả bị nuốt mất đoạn, không báo lỗi — giờ chunk rỗng tính là lỗi và
    chuyển sang provider dự phòng ngay.
  - **Đổi chuyên ngành/từ điển vẫn nhận bản dịch cũ:** cache TM không tính
    chuyên ngành + từ điển — giờ key cache gồm cả 2 (cache cũ tự hết hạn).
  - **Y khoa:** đơn vị ghép `10 ml/kg`, `2.5 mg/kg/day`, `5.0 mmol/L` giờ
    được bảo vệ nguyên cụm (trước chỉ giữ `10 ml`); huyết áp `120/80
    mmHg` nguyên cụm; mã ICD-11 (`1A00`), công thức `H2SO4`, `vitamin
    D3`, `COVID-19`, viết tắt `OR/ER/BP` được bảo vệ trước khi dịch; cụm
    Latin (`in vivo`...) bảo vệ cả lần xuất hiện thứ 2 trở đi.
  - **EPUB từng xuất ra file hỏng:** ký tự điều khiển từ OCR làm XML vỡ
    (không mở được) — giờ lọc sạch trước khi ghi; identifier EPUB dùng
    sha256 ổn định (trước dùng `hash()` đổi mỗi lần chạy); xuất 0 trang
    báo lỗi rõ.
  - **DOCX/PPTX:** 1 đoạn dịch lỗi không còn giết cả file (báo cảnh báo
    từng đoạn như Excel); chữ trong hyperlink không còn lặp lại cuối đoạn;
    bảng lồng trong bảng được dịch; header dùng chung 2 section chỉ dịch
    1 lần; ghi chú thuyết trình PowerPoint (notes) được dịch.
  - **Kiểm tra chất lượng:** bản dịch rút gọn 90% giờ bị cảnh báo; số
    thiếu được đếm đúng số lần; placeholder lệch (`__SD1`) bị phát hiện;
    hết báo sai "từ lặp" với tiếng Việt, "thiếu khoảng trắng" với
    URL/`U.S.A`/`...`, "thiếu số" với số viết bằng chữ; độ bao phủ không
    còn vượt 100%.
  - **Bố cục/OCR:** đường OCR cũng xếp đúng tiêu đề toàn trang + chú thích
    cuối trang; `well-known` giữ gạch nối (trước thành `wellknown`);
    tiêu đề chương viết hoa không còn bị xóa nhầm thành header; tách câu
    không cắt `Dr.`/`Mr.`/`U.S.`; tách chunk CJK đúng ranh giới câu và
    không chen khoảng trắng; chế độ "Đọc kỹ" giờ so sánh chéo thật (block
    tin cậy cao nhưng sai vẫn được sửa); từ tiếng Ả Rập xếp đúng phải →
    trái; chống xoay trang (deskew) hoạt động cả khi không có OpenCV
    (projection profile, đã đo: trang lệch 3° sửa đúng 3°) và tọa độ
    block được xoay ngược về đúng vị trí gốc; trang xoay 90°/180°/270°
    được OSD sửa tự động (chỉ tin khi độ tin cậy cao); thử lại PSM 6
    không còn đổi sang bản mất nội dung.
  - **Tốc độ:** dịch PDF 100 trang từ 110 giây xuống còn 29 giây (đo chữ
    theo cách cộng dồn thay vì đo lại cả dòng sau mỗi từ), kết quả từng
    trang giống hệt bản cũ 100%.
  - **Đóng gói EXE:** `build.bat`/`build.ps1` chạy `check_env.py` ngay
    đầu (bắt thiếu Tkinter trước khi build); cảnh báo đường dẫn dài/
    ổ đĩa sắp đầy/ổ mạng; kiểm tra lỗi ở bước nâng cấp pip; tìm cả
    Tesseract cài per-user (scoop/chocolatey/`where`); tắt nén UPX
    (giảm bị Windows Defender báo nhầm); thư viện `langdetect`/
    `arabic-reshaper`/`bidi` được gom thẳng vào spec (không còn phụ
    thuộc hook ngoài — đã kiểm chứng chạy được trong bản đóng băng);
    smoke test giờ phân biệt "app chạy tốt" với "app đang hiện hộp thoại
    lỗi" bằng file đánh dấu khởi động (`.sachdich_started` /
    `.sachdich_error`); thông báo thiếu file EXE nhắc tới Defender.
  - **Tab Dịch nhanh:** OCR chạy ở luồng nền (không đóng băng giao diện);
    copy file trong Explorer báo đúng "bạn copy file, không phải ảnh";
    kéo chuột chọn vùng không còn kẹt lớp phủ đen toàn màn hình.
- **v1.5.0** — Kiểm tra toàn diện (audit code + sách mô phỏng thật) và sửa
  hơn 15 lỗi thật:
  - **PDF song ngữ mất dấu tiếng Việt khi dịch sang Trung/Nhật/Hàn:**
    font CJK và Helvetica đều không có glyph ồ/ế/ữ nên "phổ biến" thành
    "ph bin" (cả cột gốc khi dịch Việt→Trung) — giờ chọn font theo nội
    dung thật của từng đoạn (CJK cho chữ Hán, Arial/DejaVu cho chữ Việt/
    Ả Rập), có test hồi quy cho cả 4 ngôn ngữ đích.
  - **Thứ tự đọc trang 2 cột:** tiêu đề toàn trang từng bị đọc chen giữa
    2 cột, và ranh giới cột không tìm được vì tiêu đề cắt ngang khe cột
    (`_column_split` giờ chỉ xét block hẹp) — đã sửa cả 2, có test hồi quy.
  - **Xuất PDF song ngữ crash 100% khi dịch sang Trung/Nhật/Hàn/Ả Rập:**
    `insert_textbox` trả về float chứ không phải Rect — đã sửa; chữ Ả Rập
    giờ được nối + đảo RTL đúng bằng `arabic-reshaper`/`python-bidi`
    (thư viện mới, vẫn miễn phí), font DejaVu thay Helvetica (không có
    glyph Ả Rập).
  - **PDF mã hóa không còn giết cả đợt dịch:** báo lỗi rõ "PDF bị khóa
    bằng mật khẩu"; file hỏng/mã hóa/bị xóa trong danh sách được bỏ qua
    + ghi log, các file tốt vẫn chạy hết.
  - **Cài đặt không còn mất dịch vụ đã chọn:** tab Cài đặt giờ nạp đúng
    provider đã lưu (trước đây mỗi lần Lưu là reset về Google); nút
    "Trang sau" ở tab Đọc sách không còn kẹt ở trang 2; mở project giờ
    khôi phục cả chuyên ngành + danh sách file gốc.
  - **Hiệu chỉnh OCR không còn IndexError** khi đổi đợt dịch; dịch lại
    trang chạy ở luồng nền (không đóng băng giao diện); xuất file báo lỗi
    rõ khi thư mục xuất không ghi được; lưu project có bắt lỗi; xóa từ
    vựng dùng đúng cặp ngôn ngữ của từ đó; text chứa `<tag` chưa đóng
    không còn làm crash PDF song ngữ; font trên Linux được tìm đúng chỗ
    (PDF song ngữ tiếng Việt hết mất dấu); `check_env.py` kiểm tra thật
    Tkinter/font/quyền ghi/Python 3.10+; `run.py` báo lỗi khởi động bằng
    hộp thoại thay vì im lặng không mở app (quan trọng với file EXE).
  - **Test sách mô phỏng thật** (`tests/test_real_world.py`, 11/11):
    trang xoay 3°, trang nhiễu hạt, trang 2 cột học thuật, sách 2 trang
    (2 cột + liều thuốc + mã ICD + công thức + trang scan) — dịch giữ
    nguyên bố cục, liều 500 mg và ICD I50.9 còn nguyên, trang scan OCR
    ra chữ. Đã kiểm chứng bằng đo bbox: các dòng dịch không chồng lên nhau.
- **v1.4.0** — Tối ưu OCR + dịch bằng đo đạc thật (không đoán):
  - **Đo OCR thật bằng Tesseract 5.3.4** trên trang sách render thật
    (`tests/test_ocr_real.py`, đo bằng CER - tỷ lệ ký tự sai): tiếng Anh
    **0,4%**, tiếng Việt có dấu **0,2%**, trang scan 150 DPI **0,0–0,4%**,
    tiếng Trung **10,4%** (giới hạn của Tesseract; app tự chọn PaddleOCR
    ~95% cho tiếng Trung khi máy có cài).
  - **Sửa 3 lỗi thật do đo mà ra:** (1) trang ít chữ (cuối chương, 3 dòng)
    bị tách cột ảo, cắt đôi câu giữa chừng — do ngưỡng tách cột tính theo
    chiều cao trang; đã đổi sang ngưỡng tương đối theo lượng mực thật;
    (2) bước khử nhiễu MedianFilter ăn mất ~1/3 ký tự tiếng Trung — đã bỏ
    qua khử nhiễu với chữ CJK/Thái/Ả Rập; (3) trang scan DPI thấp bị crash
    `Coordinate 'right' is less than 'left'` — do tọa độ cột của ảnh đã
    phóng không khớp ảnh gốc; đã đưa mọi tọa độ về cùng hệ tọa độ.
  - **Dịch:** tự nhận diện ngôn ngữ gốc khi chọn "Tự động" (thư viện
    `langdetect`, miễn phí) — trước đây dịch vụ dự phòng cũ luôn lỗi với `auto`;
    đoạn văn dài tự cắt nhỏ theo giới hạn từng dịch vụ (dịch vụ dự phòng cũ 500 ký
    tự/request) tại ranh giới câu; thử lại OCR với PSM 6 khi độ tin cậy
    thấp.
  - **Sửa lỗi nghiêm trọng về liều thuốc:** dịch vụ dự phòng cũ bóc mất ký tự
    placeholder cũ (`0` chỉ còn lại số `0`) khiến "amoxicillin
    500 mg" dịch thành "1 viên 0" — đã đổi placeholder sang dạng
    `__SD0__` (đo live: dịch vụ đó giữ nguyên vẹn), khôi phục "khoan dung"
    khi máy dịch chèn khoảng trắng/viết thường hóa placeholder; bộ nhớ
    dịch (Translation Memory) có phiên bản cache để bản dịch hỏng cũ
    không bị dùng lại mãi. Kiểm chứng live: "The patient takes
    amoxicillin 500 mg twice daily." → "Bệnh nhân dùng amoxicillin
    500 mg hai lần mỗi ngày."
- **v1.3.2** — Củng cố đóng gói EXE: `build.bat`/`build.ps1` ghi nhật ký
  `build.log`, dùng `python -m pip`/`python -m PyInstaller` (không phụ
  thuộc PATH), phát hiện Python Microsoft Store và chạy trong ZIP chưa giải
  nén, cài Tesseract có đường dự phòng (winget → tải từ GitHub → tải gói
  ngôn ngữ vie/eng/chi_sim/jpn/kor), kiểm tra chạy thử EXE sau khi build.
- **v1.3.1** — Đóng gói EXE 1 cú nhấp chuột (`build.bat` tự cài Tesseract +
  copy Tesseract portable kèm EXE, file `SachDichPro.spec` đầy đủ). Sửa lỗi
  thật tìm thấy khi kiểm tra bản đóng gói: thanh trượt cỡ chữ ở tab Đọc sách
  gọi callback trước khi ô văn bản được tạo xong (lỗi AttributeError khi mở
  app). Chuyển sang dùng `import pymupdf` (hết cảnh báo deprecated).
- **v1.3.0** — Thêm chuyên ngành **Logistics** (từ điển Incoterms/vận tải/hải
  quan, bảo vệ mã container/số vận đơn/mã HS/mã cảng) và dịch **Office**
  (DOCX/XLSX/PPTX giữ nguyên định dạng, ô số/công thức không đổi). Ảnh
  (PNG/JPG/...) OCR và dịch như trang sách scan. Sửa lỗi placeholder trùng
  key khi bảo vệ nhiều chuyên ngành.
- **v1.2.0** — Sửa lỗi dịch vụ dự phòng (trước đây gửi sai mã ngôn ngữ
  nên toàn bộ chuỗi dự phòng chết), tự thử lại khi bị giới hạn tốc độ (429),
  báo lỗi gộp đủ mọi dịch vụ, trang scan lỗi OCR không còn làm hỏng cả cuốn
  sách, nút "Chạy lại OCR" chạy thật, nhập email để nâng hạn mức miễn phí
  của dịch vụ dự phòng lên 50.000 ký tự/ngày. Code sạch 100% theo ruff.
- **v1.1.0** — Dịch giữ nguyên bố cục gốc (dịch đè lên vị trí cũ, co chữ vừa
  khung, giữ màu/đậm/nghiêng, OCR-overlay cho trang scan).
- **v1.0.0** — Bản đầu tiên: OCR 3 engine, dịch miễn phí, từ điển y khoa,
  đọc sách song ngữ, từ vựng, quét nhanh.

> **Miễn phí hoàn toàn:** OCR chạy ngay trên máy của bạn. Dịch trực tuyến dùng
> Google Translate — **không cần key, không tài khoản,
> không gói trả phí**. LibreTranslate chỉ dùng khi bạn tự chạy máy chủ riêng
> rồi nhập URL trong Cài đặt (các máy chủ công cộng đã chết hẳn nên app không
> còn thử chúng nữa). **Dịch offline ngay trên máy** (từ v1.6.6): mô hình
> VinAI Translate (Anh↔Việt), Argos Translate / OPUS-MT và M2M100 chạy trực
> tiếp bằng ctranslate2 — miễn phí, **không giới hạn**, không cần mạng. Từ
> v1.6.7 mô hình **không nằm sẵn trong bộ cài** mà **tải miễn phí 1 lần ngay
> trong app khi cần** (nút tải rõ ràng, nguồn công khai, kiểm SHA-256, tải
> tiếp khi đứt mạng); mô hình đã có ở bản cũ được giữ lại (thiếu cặp trực
> tiếp thì dịch vòng qua tiếng Anh). Khi Google bị chặn, chờ xác minh quá lâu hoặc
> mất mạng, app **báo cho bạn và chờ Google** (chất lượng tốt nhất). Từ v1.6.7
> có **3 chế độ dịch** (Cài đặt › Dịch vụ dịch › Chế độ dịch, hoặc nút "Chế độ: …"
> ở thanh trạng thái): **Chỉ dịch online (Google)** — *mặc định*, không bao giờ
> dịch offline; **Online, khi Google lỗi thì hỏi dịch offline** — bạn chọn
> **Dịch offline ngay** (thuật ngữ trong từ điển, số liều, mã ICD, tên thuốc vẫn
> giữ đúng) hoặc chờ Google; **Chỉ dịch offline** — dịch hoàn toàn trên máy,
> không dùng mạng khi đang ở chế độ này. Chất lượng offline thấp hơn Google —
> đoạn dịch offline dự phòng (chế độ 2) được đánh dấu và tự dịch lại bằng Google
> khi Google dùng được; đoạn dịch ở chế độ Chỉ dịch offline giữ nguyên (muốn bản
> Google thì chọn chế độ online rồi bấm Dịch lại).
> **Mô hình offline chất lượng cao (tùy chọn, từ v1.6.6):** trong Cài đặt có nút
> tải **M2M100 1.2B** (Meta AI, giấy phép MIT, ~1,25 GB, miễn phí, tải một lần,
> không đóng gói trong EXE). Mô hình này dịch **thẳng** Việt→Anh và Việt↔Pháp,
> đo thật tốt hơn gói đóng sẵn; với Nhật/Trung/Hàn↔Việt nó chỉ là lần thử thêm.
> Mọi câu (mọi mô hình) đều qua bước kiểm tra số liệu, liều, đơn vị, mã ICD,
> thuật ngữ — câu không đạt **không bao giờ** được dùng mà giữ lại để dịch online.
> Không cần key, không trả phí: dịch trực tuyến chỉ dùng Google.

## Vì sao xịn hơn VI-Translate (PDF Translate v0.4.0)?

| | VI-Translate | Sách Dịch Pro |
|---|---|---|
| Dịch PDF có lớp chữ | ✅ | ✅ |
| **Giữ nguyên bố cục gốc (dịch đè vị trí cũ)** | ✅ | ✅ **mạnh hơn: tự co chữ vừa khung, giữ màu/đậm/nghiêng, OCR-overlay cho trang scan** |
| OCR sách scan | Có (model cục bộ) | ✅ **3 engine: Tesseract 5 + PaddleOCR + EasyOCR** |
| Chế độ đọc kỹ (2 engine so sánh chéo) | ❌ | ✅ |
| Độ tin cậy OCR từng từ + sửa tay | ❌ | ✅ |
| Tách 2 cột, bỏ số trang/header | Hạn chế | ✅ |
| Ngôn ngữ đích | 36 (chỉ chữ Latin) | **90+ kể cả Trung/Nhật/Hàn/Ả Rập/Thái/Ấn Độ** |
| Sách y tế chuyên ngành | ❌ | ✅ **từ điển y khoa 287 thuật ngữ (+ 92 viết tắt), bảo vệ liều lượng/ICD/tên thuốc** |
| Xuất EPUB / DOCX / TXT | Chỉ PDF | ✅ PDF song ngữ + DOCX + EPUB + TXT |
| Chế độ đọc sách, đánh dấu trang | ❌ | ✅ |
| Tra từ nhanh + từ vựng + flashcard | ❌ | ✅ |
| Quét màn hình / vùng chọn | ❌ | ✅ |
| Dịch offline (không mạng) | ❌ | ✅ **Tải miễn phí 1 lần ngay trong app (VinAI Anh↔Việt, OPUS-MT, M2M100), không giới hạn, kiểm SHA-256, báo + hỏi khi online bị chặn** |
| Dung lượng | ~336 MB | Nhẹ (chỉ cài thứ bạn cần) |

## Giữ nguyên 100% bố cục gốc — làm bằng cách nào?

Đây là điểm quan trọng nhất của phần mềm (nút **⭐ PDF giữ nguyên bố cục**):

1. **Trích từng block chữ kèm tọa độ, cỡ chữ, đậm/nghiêng, màu chữ** từ PDF gốc.
2. **Phát hiện 2 cột** từ tọa độ block, sắp xếp đúng thứ tự đọc (cột trái trước).
3. **Dịch từng block** (có bảo vệ y khoa / số / liều / ICD như mục dưới).
4. **Xóa chữ gốc bằng redaction — CHỈ xóa chữ**, giữ nguyên hình ảnh, đường kẻ
   bảng và đồ họa vector. Sau đó **viết bản dịch vào đúng ô chữ cũ**,
   **tự co cỡ chữ vừa khung** (nhỏ tối đa 90%, tức còn tối thiểu 10% cỡ
   gốc — nhỏ hơn nữa thì khó đọc, phần mềm báo cảnh báo để bạn biết).
5. **Block nào không được dịch:** ô chỉ có số, công thức toán (`E = mc2`),
   ký hiệu kỹ thuật — giữ nguyên 100%.
6. **Trang scan:** render ảnh nền, OCR lấy tọa độ từng dòng, vẽ hộp trắng lên
   dòng gốc rồi viết bản dịch vào đúng vị trí dòng đó (OCR-overlay).
7. **Font chữ:** bản dịch tiếng Việt dùng font TrueType (Arial trên Windows)
   nên dấu đầy đủ; tiếng Trung/Nhật/Hàn dùng font CJK tích hợp sẵn.

Đã kiểm chứng bằng test tự động (25 kiểm tra): số trang giữ nguyên, vị trí
block dịch trùng vị trí gốc, kẻ bảng và hình ảnh còn nguyên, liều lượng và
công thức không đổi.

## OCR cực chuẩn làm bằng cách nào?

1. **Tiền xử lý ảnh 6 bước:** phóng ảnh nếu chữ nhỏ → chỉnh thẳng trang (deskew)
   → xóa bóng/nền không đều → khử nhiễu → tăng tương phản/làm nét → nhị phân hóa Otsu.
2. **Đa engine:** sách in sạch dùng Tesseract 5 (95–99%); tiếng Trung/Nhật/Hàn
   và bố cục phức tạp dùng PaddleOCR PP-OCRv6 (tiếng Trung 95,2% so với 82,1%
   của Tesseract); chữ viết tay dùng EasyOCR. Chế độ **Tự động** tự chọn engine
   tốt nhất theo ngôn ngữ.
3. **Chế độ ĐỌC KỸ:** chạy 2 engine, so sánh chéo từng khối chữ, lấy bản có độ
   tin cậy cao hơn. Mọi từ dưới ngưỡng đều đưa vào tab **Hiệu chỉnh OCR** để
   bạn sửa tay trước khi dịch.
4. **Hiểu bố cục sách:** tự tách 2 cột (không đọc lẫn cột trái/phải), bỏ số
   trang và header/footer thừa, nối từ bị ngắt dòng bằng gạch nối, gộp dòng
   thành đoạn văn đúng nghĩa.
5. **Báo cáo chất lượng** sau mỗi cuốn: độ tin cậy OCR trung bình, trang yếu,
   đoạn chưa dịch, số liệu không khớp.

## Dịch tài liệu Office (Word / Excel / PowerPoint)

Thêm file bằng nút **Thêm Office** trong tab Dịch sách — bản dịch lưu cạnh
file gốc với hậu tố `-vi` (vd: `HopDong-vi.docx`):

- **Word (.docx):** dịch từng đoạn (kể cả trong bảng, header/footer), viết
  bản dịch vào đúng vị trí cũ, giữ font/cỡ chữ/đậm/nghiêng/màu chữ.
- **Excel (.xlsx):** chỉ dịch ô có chữ; ô số, ngày tháng và **công thức
  giữ nguyên 100%**. Định dạng ô, độ rộng cột không đổi.
- **PowerPoint (.pptx):** dịch từng đoạn trong khung chữ và bảng của mỗi
  slide (kể cả shape gom nhóm), giữ nguyên số slide, layout, vị trí, ảnh.
- Ô/đoạn chỉ có số, mã container, mã HS thì **không gửi dịch** — giữ nguyên.

## Dịch ảnh (PNG / JPG / TIFF / ...)

Thêm ảnh bằng nút **Thêm ảnh** hoặc cả thư mục ảnh: mỗi ảnh được OCR như một
trang sách scan (tiền xử lý 6 bước + đa engine + chế độ ĐỌC KỸ), rồi dịch và
xuất ra TXT/DOCX/EPUB/PDF như sách thường.

## Dịch sách y tế — đọc kỹ từng chi tiết

- **Từ điển y khoa Anh–Việt 287 thuật ngữ** (+ 92 chữ viết tắt) tích hợp sẵn (giải phẫu, bệnh,
  triệu chứng, xét nghiệm, thủ thuật, chuyên khoa…), khớp cụm dài trước
  (vd: *heart failure* → *suy tim*, không phải *tim thất bại*).
- **Bảo vệ tuyệt đối:** liều lượng (*500 mg*, *2.5 mg/kg*), số thập phân
  (*0.62* không bị đổi thành *0,62*), mã ICD-10 (*I10*, *C50.9*), tên thuốc
  (nhận diện theo đuôi *-pril, -sartan, -olol, -statin…*), công thức hóa học,
  chữ viết tắt Latin (*in vivo, in vitro, b.i.d., p.r.n.*).
- **Chữ viết tắt** được mở rộng nghĩa ở lần xuất hiện đầu
  (vd: *ECG (điện tâm đồ)*).
- Bạn có thể **thêm thuật ngữ riêng** trong tab Cài đặt → Từ điển riêng.

## Dịch tài liệu Logistics — đọc kỹ từng chi tiết

Chọn chuyên ngành **Logistics** trong tab Dịch sách:

- **Từ điển logistics Anh–Việt 127 thuật ngữ** (+ 50 chữ viết tắt) (Incoterms 2020: FOB, CIF,
  DDP, EXW…; vận đơn, hải quan, kho bãi, cước phí…), khớp cụm dài trước
  (vd: *bill of lading* → *vận đơn đường biển*, không phải *hóa đơn tải hàng*).
- **Bảo vệ tuyệt đối:** mã container ISO 6346 (*MSKU1234567*), số vận đơn
  đường biển/hàng không (*MSKU123456789*, *123-45678901*), mã HS
  (*8471.30.10*), mã cảng UN/LOCODE (*VNSGN*, *CNSHA*), số chuyến bay
  (*VN123*), trọng lượng/kích thước (*12.5 kg*, *25 CBM*), số thập phân.
- **Chữ viết tắt** được mở rộng nghĩa ở lần xuất hiện đầu
  (vd: *FCL (hàng nguyên container)*, *ETD (thời gian dự kiến khởi hành)*).
- **Không bị từ điển y khoa phá:** chọn Logistics thì chỉ dùng từ điển
  logistics — *delivery* là *giao hàng*, không phải *sinh đẻ*.

## Cài đặt (Windows 10/11)

### Bước 1 — Cài Python
Tải Python 3.10+ tại https://www.python.org/downloads/
> ⚠️ Khi cài, tick **Add python.exe to PATH**. Nên tải bản từ python.org
> (bản Microsoft Store thường thiếu Tkinter làm giao diện).

### Bước 2 — Cài Tesseract OCR (miễn phí, để OCR trang scan)
1. Tải tại: https://github.com/UB-Mannheim/tesseract/wiki
   (chọn `tesseract-ocr-w64-setup-*.exe`).
2. Khi cài, ở mục **Additional language data** hãy tick thêm ngôn ngữ bạn cần
   OCR: `Vietnamese (vie)`, `English (eng)`, `Chinese Simplified (chi_sim)`,
   `Japanese (jpn)`, `Korean (kor)`, `French (fra)`…
   (Quên tick vẫn cài thêm sau được bằng cách chạy lại bộ cài.)
3. Phần mềm tự tìm `C:\Program Files\Tesseract-OCR\tesseract.exe`.
   Nếu cài chỗ khác, vào tab **Cài đặt** → chỉ đường dẫn.

### Bước 3 — Cài thư viện Python
Mở Command Prompt tại thư mục này rồi chạy:
```
pip install -r requirements.txt
```

### Bước 4 — Chạy
```
python run.py
```
Kiểm tra môi trường bất cứ lúc nào:
```
python check_env.py
```

## Đóng gói thành file .EXE (để mang đi máy khác) — 1 cú nhấp chuột

**Bước 0 (quan trọng): giải nén file ZIP ra một thư mục trước** (vd:
`Desktop\SachDichPro`), rồi mới **nháy đúp chuột vào `build.bat`** (hoặc
chạy `build.ps1` bằng PowerShell), đợi 2–5 phút. Script tự làm hết:

1. Kiểm tra thư mục có ghi được không, kiểm tra Python 3.10+ (chưa có thì
   báo link tải; phát hiện cả bản Python Microsoft Store không dùng được).
2. Nâng cấp pip, cài thư viện + PyInstaller (dùng `python -m pip` nên
   không phụ thuộc PATH).
3. Cài **Tesseract OCR tự động** (`install_tesseract.ps1`: thử winget,
   nếu không được thì tải bản cài đặt mới nhất từ GitHub UB-Mannheim,
   rồi tải thêm gói ngôn ngữ vie/eng/chi_sim/jpn/kor/fra nếu thiếu).
4. Đóng gói EXE bằng file `SachDichPro.spec` (đã khai đủ thư viện ẩn).
5. **Copy Tesseract vào cùng thư mục EXE** để mang đi máy khác vẫn OCR được.
6. **Kiểm tra chạy thử:** mở file EXE lên, đợi tối đa 60 giây cho file
   đánh dấu `.sachdich_started` (cửa sổ chính mở xong); hết 60 giây
   không có dấu hiệu, hoặc EXE thoát ngay, thì build DỪNG LẠI báo lỗi
   chứ không báo XONG. Trước đó build cũng kiểm tra đủ 21 món trong
   gói (exe phải là file PE thật, ZIP phải mở được, gói ngôn ngữ
   Tesseract phải đủ lớn — không chỉ đếm file tồn tại).

File chạy nằm ở:
```
dist\SachDichPro\SachDichPro.exe
```
Copy cả thư mục `dist\SachDichPro` đi đâu cũng chạy được — không cần cài
Python, không cần cài Tesseract trên máy đích.

> ⚠️ **Lưu ý quan trọng:** file `.exe` cho Windows **chỉ đóng gói được trên
> máy Windows** (PyInstaller đóng gói theo hệ điều hành đang chạy). Vì vậy
> trong file ZIP này **không có sẵn file .exe** — bạn chạy `build.bat` 1 lần
> trên máy Windows là có ngay. Bản thân script đóng gói đã được kiểm chứng:
> build thử bằng PyInstaller thành công, app đóng gói mở lên chạy sạch,
> không lỗi (kiểm tra bằng máy ảo Linux + màn hình ảo).
>
> EXE mặc định chỉ gồm Tesseract (đủ cho sách in). EasyOCR / PaddleOCR
> chỉ dùng khi chạy từ source (`python run.py`) vì chúng kéo theo torch
> (vài GB) — không đóng gói vào EXE. Dịch offline: EXE gồm thư viện
> ctranslate2 + sentencepiece (không torch); **mô hình dịch (VinAI, Argos/
> OPUS-MT, M2M100) KHÔNG đóng gói** (từ v1.6.7) — người dùng tải trong app
> (`app/model_store.py`). OCR/bố cục (tessdata_best, RapidOCR, DocLayout) vẫn
> đóng gói ở chất lượng cao nhất.

### Đóng gói bị lỗi thì làm sao?

Mọi bước đều ghi vào file **`build.log`** trong cùng thư mục. Hãy gửi file
đó (hoặc chụp ảnh màn hình lỗi) để được sửa chính xác. Các lỗi hay gặp nhất:

| Lỗi | Cách sửa |
|---|---|
| `Khong ghi duoc vao thu muc` | Bạn đang chạy file .bat từ trong file ZIP chưa giải nén — hãy giải nén ra thư mục rồi chạy lại |
| `Khong tim thay Python` / Python Microsoft Store | Cài Python từ https://www.python.org (tick "Add python.exe to PATH" và "tcl/tk and IDLE"), gỡ bản Store đi |
| `Khong cai duoc thu vien` | Kiểm tra mạng, rồi chạy lại `build.bat` (xem chi tiết trong `build.log`) |
| EXE thoát ngay khi vừa mở | Có thể do Windows Defender / phần mềm diệt virus chặn — tắt tạm rồi chạy lại, hoặc mở thử file EXE bằng tay xem báo lỗi gì |
| `Dong goi that bai` | Xem 10 dòng cuối trong `build.log` và gửi file đó |

Muốn OCR mạnh nhất thì cài thêm (vẫn miễn phí):
```
pip install opencv-python-headless easyocr paddleocr
```
- `opencv`: chống thẳng trang + xóa bóng tốt hơn.
- `easyocr` / `paddleocr`: thêm 2 engine OCR (PaddleOCR rất mạnh với CJK).

Dịch offline đã nằm trong `requirements.txt` (ctranslate2 + sentencepiece,
không cần `argostranslate`/torch). Chạy từ source thì tải mô hình một lần
(cùng bộ tải của app: nguồn công khai, kiểm SHA-256, tải tiếp khi đứt):
```
python scripts/fetch_offline_models.py
python scripts/fetch_models.py vinai_en_vi vinai_vi_en
python scripts/fetch_models.py --list
```
- Hoặc bấm tải ngay trong app (Cài đặt → Dịch offline) - tải 1 lần rồi dùng mãi không cần mạng.

### Cài bằng file Setup (khuyên dùng, từ v1.6.7)

Tại mục Releases (https://github.com/nhl00000000/SachDichPro/releases) tải
`SachDichPro-Setup.exe`, bấm đúp rồi làm theo trình cài đặt:

1. Chọn ngôn ngữ trình cài đặt: Tiếng Việt / English / Français.
2. Chọn **Chỉ cài cho tôi** (mặc định, không cần quyền quản trị, cài vào
   `%LOCALAPPDATA%\Programs\SachDichPro`, app tự cập nhật được) hoặc
   **Cài cho mọi người dùng** (vào `Program Files`, cần quyền quản trị;
   dữ liệu của từng người nằm ở `%LOCALAPPDATA%\SachDichPro\data`).
3. Đồng ý giấy phép AGPL-3.0, chọn có tạo lối tắt ngoài Desktop không, bấm
   **Cài đặt**. App có trong Start menu và trong Settings → Apps (tên
   "SachDich Pro", kèm phiên bản và nhà phát hành).

- **Đang dùng bản ZIP cũ?** Trình cài đặt tự tìm bản ZIP đã giải nén (trong
  thư mục người dùng, Desktop, Downloads — kể cả tên kiểu
  `SachDichPro-Windows (5)`) và hỏi có chép cài đặt, bộ nhớ dịch, từ vựng,
  dự án, mô hình offline đã tải sang bản cài không. Bản cũ giữ nguyên.
- **Cập nhật:** bản đã cài tự tải `SachDichPro-Setup.exe` mới, kiểm tra
  SHA-256, đóng app, cài im lặng rồi mở lại; cài lỗi thì bản cũ vẫn nguyên
  (trình cài đặt tự hoàn tác) và app mở lại bản cũ. Chạy Setup mới bằng tay
  đè lên bản cũ cũng được — dữ liệu giữ nguyên.
- **Gỡ cài đặt** (Settings → Apps → SachDich Pro → Gỡ cài đặt): dữ liệu của
  bạn (cài đặt, bộ nhớ dịch, từ vựng, dự án, file đã dịch, mô hình offline)
  được **giữ lại**, trừ khi bạn chọn **Có** ở câu hỏi "Xóa luôn dữ liệu của
  bạn?" (mặc định là Không).
- Đang mở app mà chạy Setup: trình cài đặt yêu cầu đóng app trước.
- **Mô hình dịch offline nằm ở đâu?** Từ v1.6.7 không mô hình dịch nào nằm
  trong bộ cài; bạn tải trong app khi cần (VinAI Anh↔Việt ~386 MB mỗi chiều,
  M2M100 ~1,25 GB, cặp khác 66–777 MB). Bản cũ v1.6.6 có gói Anh↔Việt trong
  `_internal\offline_models` — Setup/cập nhật CHUYỂN chúng sang thư mục dữ
  liệu trước khi thay chương trình, không xóa. Mô hình tải về
  nằm trong thư mục dữ liệu: bản ZIP/portable và
  bản "Chỉ cài cho tôi" → `offline_models` cạnh `SachDichPro.exe`; bản "Cài cho
  mọi người dùng" → `%LOCALAPPDATA%\SachDichPro\data\offline_models`. Cập
  nhật/cài đè chỉ thay `_internal`, nên mô hình đã tải được giữ nguyên.

> ⚠️ **"Windows protected your PC" (Windows đã bảo vệ PC của bạn):** app
> miễn phí nên chưa mua chứng chỉ ký số (tốn phí hằng năm). Vì vậy lần đầu
> chạy `SachDichPro-Setup.exe` (hoặc `SachDichPro.exe` của bản ZIP),
> SmartScreen sẽ hiện cảnh báo này. Làm 2 bước:
>
> 1. Bấm dòng chữ **Thông tin thêm** (bản Windows tiếng Anh: **More info**).
> 2. Bấm nút **Vẫn chạy** (tiếng Anh: **Run anyway**) vừa hiện ra.
>
> Đây là cảnh báo cho mọi phần mềm chưa ký số, không phải phát hiện virus.
>
> **Tự kiểm file tải về đúng bản gốc (SHA-256) trước khi chạy:** mở thư mục
> chứa file vừa tải → bấm vào thanh địa chỉ, gõ `powershell` → Enter, rồi chạy
> MỘT trong hai lệnh:
>
> ```
> Get-FileHash .\SachDichPro-Setup.exe -Algorithm SHA256
> CertUtil -hashfile .\SachDichPro-Setup.exe SHA256
> ```
>
> So chuỗi 64 ký tự hiện ra với mã SHA-256 ghi trên trang Release (mục
> "Mã kiểm tra SHA-256") hoặc trong file `SachDichPro-Setup.exe.sha256` kèm
> theo (không phân biệt hoa/thường). Khớp → file nguyên vẹn, đúng bản đã
> đăng. Không khớp → ĐỪNG chạy, tải lại từ trang Release chính thức.
>
> **Windows Defender báo/cách ly file?** App miễn phí, chưa ký số nên đôi khi
> Defender nghi nhầm (thường với `llama-server.exe` của chế độ OCR "Kỹ nhất").
> Kiểm mã SHA-256 như trên; nếu khớp, mở **Bảo mật Windows → Bảo vệ khỏi vi-rút
> và mối đe dọa → Lịch sử bảo vệ**, chọn mục bị chặn → **Khôi phục** (Allow).
> App tự báo rõ khi thiếu `llama-server.exe` và quay về chế độ "Chuẩn", không
> treo.

Trình cài đặt làm bằng **Inno Setup** (Jordan Russell & Martijn Laan, miễn
phí, giấy phép Inno Setup — `installer/Languages/INNO-SETUP-LICENSE.txt`);
bản dịch tiếng Việt của trình cài đặt là bản dịch không chính thức của
memecoder trong kho `jrsoftware/issrc`, giữ nguyên không sửa.

### Bản di động: tải ZIP đóng gói sẵn từ GitHub Releases

Không muốn tự đóng gói thì tải bản làm sẵn tại mục Releases của repo
(https://github.com/nhl00000000/SachDichPro/releases, tệp
`SachDichPro-Windows-portable.zip`): giải nén ra là thấy ngay file
`SachDichPro.exe` ở top-level, chạy luôn, không cần cài Python hay
Tesseract.

> **Đang dùng bản ZIP v1.6.5 / v1.6.6?** Từ v1.6.7 tệp ZIP đổi tên thành
> `SachDichPro-Windows-portable.zip`, nên nút cập nhật trong app cũ sẽ
> **không** tự cài v1.6.7 — cố ý, vì trình cập nhật của v1.6.5 thay cả
> thư mục và có thể xóa dữ liệu nằm cạnh exe. Hãy tải
> `SachDichPro-Setup.exe`: Setup tự tìm thư mục ZIP cũ và chép cài đặt,
> bộ nhớ dịch, từ vựng, dự án sang (bản cũ giữ nguyên). Muốn tiếp tục
> dùng bản di động: giải nén ZIP mới ra thư mục **mới**, rồi chép
> `settings.json`, `translate_cache.db`, `vocab.db`, thư mục `projects`
> từ thư mục cũ sang.

> ⚠️ **App chưa ký số Windows (chưa mua chứng chỉ code-sign,
> vì mọi thứ phải miễn phí):** lần đầu mở exe, Windows SmartScreen
> có thể hiện cảnh báo "Windows protected your PC" — bấm "More info"
> rồi "Run anyway". Trên máy bật Smart App Control, app chưa ký có
> thể bị chặn hẳn — lúc đó tải bản mã nguồn về tự đóng gói bằng
> `build.bat` (file exe tự build trên máy mình không bị chặn).
>
> **Kiểm tra SHA-256 của file tải về:** mỗi release kèm file
> `SachDichPro-Windows-portable.zip.sha256`. Mở PowerShell tại thư mục tải về
> và chạy `Get-FileHash SachDichPro-Windows-portable.zip -Algorithm SHA256`,
> so chuỗi hash hiện ra với nội dung file `.sha256` — khớp nhau thì
> file nguyên vẹn. (Lệnh `certutil -hashfile
> SachDichPro-Windows-portable.zip SHA256` cũng cho kết quả tương tự.)

## Hướng dẫn sử dụng

### Hướng dẫn nhanh (1 trang)
**Lần đầu mở ứng dụng**, Windows có thể hiện "Windows đã bảo vệ PC của bạn" (SmartScreen): bấm **Thông tin thêm** → **Vẫn chạy**. (ứng dụng miễn phí chưa ký số, không phải virus).

#### 1. Dịch một cuốn sách (4 bước)
1. Tab **📖 Dịch sách** → **Thêm file** (PDF, ảnh trang sách, Word/Excel/PowerPoint).
2. Chọn ngôn ngữ gốc (để *Tự nhận diện* nếu không chắc), ngôn ngữ đích, chuyên ngành (*Y tế* cho sách y khoa).
3. Bấm **▶ BẮT ĐẦU QUÉT & DỊCH**.
4. Nếu Google hỏi xác minh: cửa sổ **Google Dịch** tự hiện — bạn chỉ cần tích ô xác minh, ứng dụng tự dịch tiếp. Xong thì bản dịch **tự mở**.

#### 2. Chữ vàng = chỗ ứng dụng không chắc
Chỗ nghi sai (OCR mờ, số/liều/đơn vị lệch…) được **tô vàng**. Bấm **Chữ vàng tiếp theo (F3) ▶**, **◀ Chữ vàng trước (Shift+F3)** để lùi, rồi sửa tay. Với sách y khoa, **luôn soát hết chữ vàng** trước khi dùng (nhất là liều thuốc).

#### 3. Ba chế độ dịch (bấm nút «Chế độ: …» để đổi)
- **Chỉ dịch online (Google) — tốt nhất** *(mặc định)*: Google tạm lỗi thì ứng dụng dừng chờ rồi tự dịch tiếp.
- **Online, Google lỗi thì hỏi dịch offline**: ứng dụng hỏi «Dịch offline ngay» hay «Chờ Google».
- **Chỉ dịch offline**: không dùng mạng **khi đang ở chế độ này**; chất lượng thấp hơn Google, cần tải bộ dịch offline. Sách y khoa tiếng **Nhật/Trung/Hàn → Việt**: dịch offline **không đáng tin cậy** — hãy dùng Google.

#### 4. "Trang … giữ nguyên bản gốc vì …"
Nếu bản dịch sẽ làm vỡ trang (chữ đè, tràn khung, mất bảng/hình, số không khớp), ứng dụng **giữ nguyên bản gốc** phần đó, báo rõ trang nào và vì sao — **không tính là đã dịch**. Muốn thử lại: dịch lại file đó (**Dịch lại**; nếu file dịch đã có thì bật «Ghi đè file đã dịch» ở Cài đặt › Nâng cao).

#### 5. Tạm dừng và đổi chế độ giữa chừng
Bấm **⏸ Tạm dừng** → ngay trong thẻ tạm dừng chọn chế độ dịch → **▶ Tiếp tục dịch**. Phần đã dịch được giữ, dịch tiếp đúng chỗ dừng (cả sau mất điện).

#### 6. Lưu và mở kết quả (tab ⚙️ Cài đặt)
- **Lưu bản dịch vào:** *Cùng thư mục với file gốc* (mặc định) / *Thư mục cố định* / *Hỏi mỗi lần*. Mặc định ứng dụng **không ghi đè** file đã có: trùng tên thì thêm (2), (3)…
- **Khi dịch xong:** *Mở file bản dịch* (mặc định) / *Mở thư mục chứa bản dịch* / *Không tự mở*. Nút **📄 Mở file đã dịch** và **Mở thư mục kết quả** luôn có sẵn.

#### 7. Cửa sổ Google Dịch
Cửa sổ này **ở mở tới khi bạn tự đóng**. Lỡ đóng thì bấm **Mở cửa sổ Google Dịch**; việc dịch vẫn chạy tiếp.

#### 8. OCR «Kỹ nhất» (Cài đặt › OCR › Chế độ đọc)
**Chuẩn** (mặc định, ~15–25 giây/trang) đủ cho hầu hết sách. **Kỹ nhất** đọc lại cả trang bằng AI, rất chậm (~5 phút/trang, mô hình ~1,9 GB, ≥ 3,3 GB RAM trống); chỗ nghi ngờ được **tô vàng để bạn soát**, số/liều/đường dùng **không bị tự sửa**.

*OCR và dịch không thể hoàn hảo 100%: ứng dụng đánh dấu mọi chỗ chưa chắc — bạn soát chữ vàng và các trang "giữ nguyên bản gốc".*

#### 9. Google dịch sai một thuật ngữ lặp lại? Thêm vào Từ điển riêng
Google đôi khi dịch thuật ngữ chuyên ngành theo nghĩa thường (ví dụ *Route* → "Tuyến đường" thay vì "Đường dùng", *Ward* → "phường" thay vì "khoa/phòng bệnh"). Ứng dụng **không tự đoán** để sửa. Khi thấy một từ bị dịch sai nhiều lần, vào **Cài đặt › Từ điển riêng**, thêm một dòng *từ gốc → bản dịch bạn muốn* (ví dụ `Route` → `Đường dùng`). Từ lần dịch sau, ứng dụng luôn dùng đúng từ của bạn cho cả cuốn sách. Muốn áp dụng cho phần đã dịch thì bấm **Dịch lại** file đó.

### Tab 📖 Dịch sách
1. **Thêm PDF** (sách PDF) / **Thêm ảnh** (ảnh chụp từng trang) / **Thêm thư mục ảnh**.
2. Chọn **ngôn ngữ gốc** (để *Tự nhận diện* nếu không chắc), **dịch sang**,
   **chuyên ngành** (chọn *Y tế* cho sách y khoa).
3. Tick **Chế độ ĐỌC KỸ** nếu muốn chuẩn nhất (chạy 2 engine OCR, chậm hơn).
4. Bấm **▶ BẮT ĐẦU QUÉT & DỊCH**. Tiến độ hiện theo từng trang.
5. Bấm vào từng trang trong bảng để xem bản gốc / bản dịch.
6. Xuất:
   - **⭐ PDF giữ nguyên bố cục** (khuyên dùng): bản dịch đè lên đúng vị trí cũ,
     sách trông như được in bằng tiếng đích ngay từ đầu.
   - **PDF song ngữ** (2 cột gốc|dịch), **DOCX**, **EPUB** (đọc trên điện
     thoại), **TXT**.
   Bấm **Báo cáo chất lượng** để xem trang nào cần xem lại.

### Tab 🔍 Hiệu chỉnh OCR
Chọn trang có độ tin cậy thấp → xem ảnh gốc → sửa trực tiếp văn bản OCR
(từ tô vàng = độ tin cậy thấp) → **Áp dụng sửa & dịch lại** hoặc
**✓ Đánh dấu đã duyệt**.

### Tab 📚 Đọc sách
Mở project (`.sach`) đã lưu → đọc song ngữ từng trang, chuyển trang,
**🔖 đánh dấu trang**, bấm đúp vào từ để tra nghĩa và lưu vào từ vựng.

### Tab ⚡ Quét nhanh
- **Chụp toàn màn hình** / **Chụp vùng chọn** (kéo chuột) / **OCR ảnh trong
  clipboard** → OCR + dịch ngay. Hữu ích khi đọc sách giấy, tài liệu in.
- Dán văn bản vào ô rồi bấm **Dịch đoạn văn bản đã dán**.

### Tab 🗂 Từ vựng
Danh sách từ đã tra/lưu, xuất CSV, **ôn tập flashcard**.

### Tab ⚙️ Cài đặt
Đường dẫn Tesseract, dịch vụ dịch chính, chỉ dùng miễn phí, độ trễ chống
chặn, thư mục xuất, chế độ tối, **từ điển riêng** (thêm thuật ngữ của bạn).

**Mẹo tăng độ bền dịch miễn phí:**
- Khi Google bị giới hạn tốc độ (lỗi 429), cửa sổ Google Dịch hiện để bạn
  xác minh; xong là app tự dịch tiếp — không mất đoạn dịch nào.
- Các máy chủ LibreTranslate công cộng đã chết hẳn (kiểm tra nhiều lần) nên
  app không thử chúng nữa; chỉ khi bạn tự chạy LibreTranslate trên máy mình
  rồi nhập URL trong Cài đặt thì app mới dùng nó.

## Mẹo để OCR chuẩn nhất

- Scan/chụp ở **300 DPI trở lên**, đủ sáng, trang phẳng, không nghiêng quá 15°.
- Sách cũ, giấy vàng: bật chế độ ĐỌC KỸ, phần mềm tự xóa bóng và tăng tương phản.
- Trang 2 cột: để mặc định **Tự tách 2 cột**.
- Sau khi dịch, luôn xem **Báo cáo chất lượng** và sửa các trang <60% ở tab
  Hiệu chỉnh OCR trước khi xuất file cuối.

## Xử lý lỗi thường gặp

| Lỗi | Cách sửa |
|---|---|
| `Không tìm thấy Tesseract` | Cài Tesseract (Bước 2) rồi vào Cài đặt → Tự tìm |
| `tesseract is not installed` | Thêm `C:\Program Files\Tesseract-OCR` vào PATH rồi mở lại CMD |
| Trang scan OCR ra ký tự lạ | Cài thêm gói ngôn ngữ cho Tesseract (chạy lại bộ cài, tick thêm) |
| Dịch báo lỗi 429 / bị chặn | Xác minh trong cửa sổ Google Dịch nếu được hỏi; app chờ Google rồi tự dịch tiếp (chế độ mặc định "Chỉ dịch online"). Muốn dịch offline khi Google lỗi: bấm nút "Chế độ: …" ở thanh trạng thái → "Online, Google lỗi thì hỏi dịch offline" rồi chọn "Dịch offline ngay" — đoạn offline tự được dịch lại bằng Google sau |
| `No module named tkinter` | Cài lại Python từ python.org, tick `tcl/tk and IDLE` |
| Chữ tiếng Việt mất dấu trong PDF | Cài font Arial đầy đủ; hoặc xuất DOCX/EPUB thay vì PDF |
| `No module named fitz` | `pip install PyMuPDF` |
| App báo lỗi khi mở file .sach cũ | File project cũ vẫn mở được (thiếu trường thì lấy mặc định); chỉ file hỏng hoặc sai định dạng mới báo lỗi |

## Cấu trúc mã nguồn

```
run.py                  Chạy app
check_env.py            Kiểm tra môi trường
app/
  config.py             Cài đặt + bảng 90+ ngôn ngữ
  imageprep.py          Tiền xử lý ảnh OCR (6 bước)
  layout.py             Tách cột, thứ tự đọc, bỏ header/footer
  ocr_engine.py         Tesseract + EasyOCR + PaddleOCR + so sánh chéo
  ocr_vlm.py            Mức OCR "Kỹ nhất": bộ đọc lần hai LightOnOCR-3 1B / PaddleOCR-VL qua llama-server (luật S, bảo vệ RAM)
                        Giới hạn luật S: chỉ sửa chữ ở sách tiếng Anh/Pháp/Việt (có từ điển); ngôn ngữ khác (Đức, Tây Ban Nha, Ý, Bồ Đào Nha, Hà Lan, …) hoặc không xác định được ngôn ngữ thì CHỈ tô vàng, không thay. Chữ pha hệ chữ (Cyrillic/Hy Lạp lẫn Latin, ı không chấm…), chữ viết toàn bằng chữ Hy Lạp giống Latin (ΒΜΙ, ΤΒ) ký tự số dạng chữ (ⅿg, Ⅱ), chữ khoanh/ngoặc (ⓜg, ⒨g), chữ Latin lạ giống l/I (Ɩiver, ƚiver) và chữ chứa ký tự vô hình (khoảng trắng rộng 0, gạch nối mềm…) luôn tô vàng ở cả Chuẩn và Kỹ nhất, không bao giờ bị thay; một chữ Hy Lạp ký hiệu đứng riêng (α, β, Δ) và số trên/dưới (m², CO₂) không bị tô. Khi độ tin cậy ≥ 90, các ký hiệu y sinh μg/μmol/μL, IL-1β, TNF-α, γ-GT, β-blocker và phân số/số khoanh đứng riêng (⅓, ①) không bị tô (dưới 90 vẫn tô); chúng vẫn không bao giờ bị thay. Khi OCR đã đổi chữ Hy Lạp của thuật ngữ y sinh thành chữ Latin giống nó (TNF-a, IL-1B, y-GT, B-blocker, NF-kB, a-amylase, f2-agonist…), chữ đó luôn tô vàng ở cả Chuẩn và Kỹ nhất, kể cả khi độ tin cậy cao, và không bao giờ bị thay; thuật ngữ viết bằng chữ Latin thật (B-cell, T-cell, D-dimer, IL-18, PDGF-B) không bị tô; chữ Hy Lạp đứng riêng bị đổi (“thuốc chẹn B”) và IL-1β bị đọc thành IL-18 (một cytokine có thật) thì luật này không bắt được. Chữ có độ tin cậy 0 luôn tô vàng. Chữ viết hoa giữa câu (tên riêng, danh từ tiếng Đức) và từ tiếng Đức hợp lệ (Hirn, Niere) chỉ tô vàng, không thay — vì vậy lỗi OCR ở chữ viết hoa giữa câu (TabIets) cũng chỉ được tô vàng.
  pdf_tools.py          Đọc/render PDF (PyMuPDF)
  pdf_translate.py      DỊCH GIỮ NGUYÊN BỐ CỤC: trích block, redaction,
                        co chữ vừa khung, OCR-overlay cho trang scan
  translator.py         Dịch miễn phí + Translation Memory
  offline_mt.py         Dịch OFFLINE trên máy (VinAI en↔vi + Argos/OPUS-MT + M2M100 tùy chọn, ctranslate2)
  model_store.py        Kho mô hình dịch offline: danh sách/tải khi cần (tải tiếp, SHA-256, cài nguyên tử)/xóa/giữ mô hình cũ
  model_pins.py         Ghim SHA-256 asset mô hình trên kho công khai (sinh bằng scripts/pin_models.py)
  asset_parts.py        Chia/ghép file mô hình > 2 GB thành phần (kiểm SHA-256 từng phần + cả file)
  size_policy.py        Chính sách "dung lượng không bao giờ giới hạn chất lượng" (N6)
  warn_i18n.py          Cảnh báo theo mã + tham số, hiển thị đúng ngôn ngữ vi/en/fr
  ocr_inpaint.py        Xóa chữ gốc trên trang scan theo nét chữ (inpaint, chuyển từ VI-Translate)
  scan_rules.py         Đường kẻ bảng trên trang scan: tìm, bảo vệ khi xóa chữ, tách dòng OCR theo ô
  profile_lock.py       Khóa hồ sơ trình duyệt: 2 cửa sổ app không tranh 1 cửa sổ Google (chuyển từ VI-Translate)
  online_policy.py      Mất Google giữa chừng: hỏi "Dịch offline ngay" / "Chờ Google", tự nâng cấp đoạn offline lên bản online
  vi_lexicon.py         Từ điển âm tiết tiếng Việt (từ mô hình Tesseract vie) để phân xử dấu thanh OCR
  en_lexicon.py         Từ điển tiếng Anh (từ mô hình Tesseract eng) để kiểm chữ OCR
  word_lexicon.py       Từ tiếng Anh 1–3 chữ + từ điển tiếng Pháp (từ mô hình Tesseract eng/fra) cho luật S
  de_lexicon.py         Từ điển tiếng Đức (từ mô hình Tesseract deu) cho luật S: chữ OCR là từ Đức hợp lệ thì không thay
  vi_syllable.py        Kiểm âm tiết tiếng Việt đúng chính tả (luật S Kỹ nhất: chữ OCR hợp lệ thì không thay)
  doclayout.py          Nạp + chạy mô hình bố cục DocLayout-YOLO (chuyển từ VI-Translate)
  layout_hybrid.py      Dùng vùng bố cục: bảo vệ hình/công thức, thứ tự đọc, khôi phục kẻ bảng
  vi_formula_rules.py   Nhận diện công thức trên trang có lớp chữ (chuyển từ VI-Translate)
  google_batch.py       Gộp cả trang vào ít lượt gọi Google (chuyển từ VI-Translate)
  offline_quality.py    Cổng kiểm tra bản dịch offline (số, liều, đơn vị, ICD, thuật ngữ)
  medical.py            Từ điển y khoa + bảo vệ liều/ICD/tên thuốc
  logistics.py          Từ điển logistics + bảo vệ container/BL/HS/cảng
  office.py             Dịch DOCX/XLSX/PPTX giữ nguyên định dạng
  quality.py            Kiểm tra chất lượng dịch
  exporter.py           Xuất PDF song ngữ / DOCX / EPUB / TXT
  fontfix.py            Sửa font Windows trước khi nhúng PDF (dấu cách/gạch nối trích xuất đúng)
  vocab.py              Từ vựng + flashcard (SQLite)
  project.py            Lưu/mở project sách (.sach)
  gui.py                Giao diện Windows (Tkinter)
  error_codes.py        Mã lỗi (E-NET-01...) + ghi log sự kiện
  i18n.py               Chuỗi giao diện 3 ngôn ngữ (vi/en/fr)
  rtl.py                Nối chữ Ả Rập + đảo chiều RTL
  output_audit.py       Kiểm chứng file PDF sau khi xuất
  update.py             Tự cập nhật trong app (tải/staging/swap)
  handoff.py            Chế độ Handoff: dịch dần + tờ liên hệ kiểm tra
  google_browser.py     Xác minh Google bằng trình duyệt thật (WebView2/pywebview)
  system_browser.py     Mở Google Dịch trong trình duyệt của máy (Chrome/Edge…, hồ sơ riêng, CDP)
  crash_guard.py        Bắt lỗi toàn cục: lưu tiến độ, tạm dừng đợt, báo rõ — không treo im lặng
  single_instance.py    Chặn mở 2 bản app; bản thứ 2 đưa cửa sổ đang chạy lên rồi thoát
  pdf_password.py       Mở PDF có mật khẩu (hỏi trong hộp thoại, không lưu/không gửi đi)
  longpath.py           Đường dẫn dài >260 ký tự: tự rút tên file kết quả + báo
  outdest.py            Kiểm nơi ghi bản dịch trước khi ghi (thiết bị, thư mục, CON/NUL, tên kết thúc bằng dấu chấm/khoảng trắng) + kiểm sau khi ghi
  disk_budget.py        Kiểm chỗ trống trước đợt dịch, dọn file tạm khi xong
  harden_msgs.py        Câu báo lỗi phòng ngừa (mật khẩu, ổ đĩa, đường dẫn) vi/en/fr
  save_open.py          Lưu & mở kết quả: chỗ lưu, khi xong mở gì, mở bằng chương trình nào
  pdf_outline.py        Giữ mục lục (bookmarks) + liên kết nội bộ của PDF trong bản dịch
  page_range.py         Dịch theo khoảng trang ("1-50", "1,3,5-9"), kiểm hợp lệ trước khi dịch
  attention.py          Giữ máy thức khi đang dịch + báo xong (tiếng, nháy taskbar, thông báo)
  review_nav.py         Soát nhanh chữ vàng: F3 / Shift+F3 / F4, nhớ tiến độ
  perf_policy.py        Số luồng OCR/dịch dùng chung (min(4, CPU)), trần luồng khi Nhường máy
  speed_mode.py         Nhường máy / Toàn lực theo giờ (mặc định 00:00–05:30) / khi rời máy
  auto_resume.py        Tự dịch tiếp sau mất điện/khởi động lại (HKCU Run, đếm ngược 60 s)
  lazy_mod.py           Nạp trễ thư viện nặng để mở app nhanh
  e2e_selftest.py       Tự kiểm đầu-cuối (OCR + dịch mạng thật + báo cáo) cho CI: --e2e-selftest
```

## Giấy phép

Sách Dịch Pro được phát hành theo giấy phép **GNU Affero General Public
License v3.0 (AGPL-3.0)** — xem toàn văn trong file [LICENSE](LICENSE).
Tóm lại: bạn được dùng, sửa và chia sẻ tự do, kể cả cho mục đích thương
mại; ai phát hành bản sửa đổi (kể cả chạy trên máy chủ cho người khác dùng
qua mạng) đều phải mở mã nguồn theo cùng giấy phép AGPL-3.0.

Các thư viện bên thứ ba (Tesseract, PyMuPDF, deep-translator, PaddleOCR,
EasyOCR, CTranslate2 (MIT), SentencePiece (Apache-2.0)…) giữ giấy phép gốc
của chúng (đều là mã nguồn mở miễn phí).

**Mã chuyển từ VI-Translate:** một số hàm (xóa chữ trên trang scan theo đúng
nét chữ, nhận kết quả Google Dịch đúng câu đang hỏi) lấy từ VI-Translate
(AGPL-3.0, bản fork của PDFMathTranslate 1.9.11) — xem
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

**Mô hình dịch offline:** gói Argos Translate đóng gói lại từ mô hình
**OPUS-MT** của Jörg Tiedemann và Santhosh Thottingal (Đại học Helsinki),
giấy phép **CC-BY 4.0** (https://creativecommons.org/licenses/by/4.0/) —
ghi công theo yêu cầu giấy phép; file `README.md` gốc của từng gói được giữ
nguyên trong `offline_models/<cặp>/`. Mô hình chỉ được chạy, không bị sửa.

**Mô hình offline chất lượng cao (tùy chọn):** **M2M100 1.2B** của Meta AI
(Fan et al., 2020, "Beyond English-Centric Multilingual Machine Translation",
fairseq), giấy phép **MIT**; bản chuyển đổi CTranslate2 int8
`jncraton/m2m100_1.2B-ct2-int8` trên Hugging Face (ứng dụng ghim đúng commit
và mã SHA-256 từng file). Người dùng tự bấm tải trong Cài đặt; `README.md` gốc
của mô hình được giữ trong `offline_models/m2m100_1.2b/`.
