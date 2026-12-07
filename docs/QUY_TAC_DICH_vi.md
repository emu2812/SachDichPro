# QUY TẮC DỊCH CỦA SACHDICH PRO (R0–R7)

## Mục đích

SachDich Pro là **người dịch sách và dàn trang chuyên nghiệp chạy trên máy của bạn**: đưa vào một tài liệu tiếng nước
ngoài, nhận về một tài liệu tiếng Việt **dùng được ngay như bản gốc** — đủ chữ, đúng chỗ, cùng loại file, số liệu/liều
lượng chính xác, đọc như một bản dịch tốt bình thường. Việc của người dùng chỉ là bấm xác minh của Google (khi Google hỏi)
và sửa tay những chỗ tô vàng.

Google chỉ dịch từng câu. **Hiểu tài liệu, giữ hình thức và tự kiểm chất lượng là việc của ứng dụng.** Các quy tắc dưới
đây là những gì ứng dụng phải làm với MỌI file, và bảng ở cuối ghi rõ quy tắc nào đã nằm trong code, quy tắc nào được
ứng dụng tự kiểm sau khi ghi file, và chỗ nào chưa làm (kèm lý do).

Hai nguyên tắc nền:
- **Không làm hại:** "Thà giữ lại không sửa còn hơn sửa sai và làm mất." Chỗ nào không chắc làm đúng → giữ nguyên bản
  gốc đúng chỗ đó và tô vàng, không đoán chữ, không bỏ đi.
- **Không im lặng:** mọi chỗ ứng dụng đã tự sửa hoặc không làm được đều được nói ra (tô vàng + danh sách "Cần soát" /
  cảnh báo trong báo cáo).

---

## R0 — Vào dạng nào, ra đúng dạng đó; chỉ khi không làm được đúng dạng đó mới ra PDF
(USER 2026-12-07 11:09 — quy tắc CUỐI, thay cách hiểu 07:41/09:28: "Thật ra tốt nhất thì sẽ xuất chính dạng mà up lên
còn nếu không được mới sang pdf cơ mà".)
- **Word (.docx) → Word (.docx); Excel (.xlsx) → Excel (.xlsx); PowerPoint (.pptx) → PowerPoint (.pptx).** Tên file:
  `<tên>-vi.<đuôi gốc>`. Hình trong file giữ trong chính file đó (chữ trong hình được dịch/tô vàng tại chỗ).
  **Không kèm PDF mặc định.** Cài đặt "lưu thêm 1 bản PDF" (dùng Office trên máy) là tùy chọn, mặc định TẮT. Không có
  "PDF dự phòng" cho Office: PDF của Office in từ chính file đã dịch, nên khi file cùng dạng không đúng thì PDF cũng không
  đúng; chỗ không dịch đúng được giữ gốc + tô vàng ngay trong file cùng dạng.
- **Ảnh (png/jpg/jpeg/bmp/tif/tiff/webp) → ảnh cùng định dạng** `<tên>-vi.<đuôi gốc>`, đúng số điểm ảnh gốc: bản dịch
  được vẽ lên ảnh đúng chỗ chữ gốc (đi qua cùng đường trang PDF scan: Lens đọc, gửi cả câu, bảng/ô, chỗ nghi ngờ và chỗ
  mực chưa dịch tô vàng; hình nằm trong ảnh thì nhãn chữ được vẽ lại như chữ trong hình). PDF trung gian nằm trong dữ
  liệu của app, không giao.
- **PDF chỉ là dự phòng:** ảnh GIF, ảnh nhiều khung (TIFF nhiều trang) hoặc không vẽ ra được ảnh cùng dạng (lỗi khi ghi)
  → giao `<tên>-vi.pdf` giữ bố cục + 1 dòng nói rõ vì sao. Xuất tay mà người dùng tự chọn đuôi .pdf → PDF.
- **PDF** → PDF (mặc định) **hoặc** "Word giữ bố cục" (tùy chọn) — cả hai đều đúng cho PDF.
- Mọi dạng vào mới về sau: cùng dạng nếu có bộ xuất đúng; không có → PDF giữ bố cục. Không bao giờ ghi đè, theo
  "Lưu bản dịch vào".
- Các kiểu xuất thêm (txt, epub, Word văn bản, PDF song ngữ…) chỉ là tùy chọn thêm, không bao giờ thay bản chính.

## R1 — Hiểu cấu trúc trước
Trước khi dịch, xác định thứ tự đọc (cột, khung, chú thích ảnh, bảng, đầu/chân trang, câu vắt cột/vắt trang) và vai trò
từng phần: tiêu đề, thân bài, ô bảng, nhãn, đầu trang, chân trang. Đầu/chân trang và số trang luôn được dịch và giữ.

## R2 — Gửi dịch cả câu, có ngữ cảnh
Không cắt câu giữa chừng; câu vắt dòng/cột/trang được ghép lại trước khi gửi Google. Ô bảng, nhãn ngắn được gửi riêng
đúng vai trò của chúng.

## R3 — Đặt lại đúng chỗ, đúng vai trò
Bản dịch nằm đúng đoạn/ô/khung/trang như bản gốc; giữ thụt đầu dòng (kể cả thụt bằng dấu cách và tab), nhãn, gạch đầu
dòng, xuống dòng, chỉ số trên/dưới; giữ đậm/nghiêng khi làm được mà không tách chữ.

## R4 — Độ dài thay đổi phải được thích ứng
- **Bản dịch dài hơn:** xuống dòng thêm hoặc thu nhỏ chữ cho vừa — **không bao giờ** bị cắt, bị che, bị ẩn hay tràn
  ra ngoài khung/ô/trang.
- **Bản dịch ngắn hơn:** chữ phía dưới dồn lên, không để khoảng trống vô lý; trong khung cố định giữ cỡ chữ gốc —
  **không phóng to hơn bản gốc** (cỡ chữ không đều trong một khối là lỗi).

## R5 — Font đọc được
Mọi chữ tiếng Việt hiển thị đủ dấu, không ô vuông, không ký tự rác, không lẫn font lạ. Font gốc thiếu chữ có dấu → dùng
font cùng kiểu (có chân/không chân) có đủ dấu và báo "Cần soát".

## R6 — Số, liều, đơn vị, tên thuốc chính xác
Không được đổi, mất hay thêm số/liều/đơn vị/tên thuốc. Bản dịch làm sai số → không dùng bản dịch đó (giữ gốc + vàng).

## R7 — Không làm đúng được → giữ gốc nhỏ nhất + vàng + Cần soát
Đơn vị nhỏ nhất: chữ → khối/ô → vùng; chỉ giữ cả trang khi chính trang gốc hỏng/không đọc được (nói rõ lý do). Mỗi chỗ giữ
gốc được đếm, giải thích và tô vàng đặc. Giới hạn của Google/Lens (chọn từ chưa sát, Lens đọc sót) là giới hạn được nói
rõ; lỗi do ứng dụng gây ra phải sửa.

---

## Bảng đối chiếu: quy tắc × định dạng (v1.6.8.1)

Ký hiệu: **Có** = có trong code; **Tự kiểm** = sau khi ghi file ứng dụng tự mở/đo lại và báo; **chưa** = chưa làm (lý do).
Vị trí code tính trong thư mục `app/`.

| Quy tắc | PDF chữ (có lớp chữ) | PDF scan / ảnh | Word (.docx) | Excel (.xlsx) | PowerPoint (.pptx) |
|---|---|---|---|---|---|
| **R0** cùng dạng | Có: PDF mặc định; Word giữ bố cục là tùy chọn (`word_flow.build_docx`) | PDF scan → PDF: Có. **Ảnh → ảnh cùng định dạng: Có (1.6.8.1)** `image_pdf.translate_image_layout`: bọc ảnh thành PDF đúng DPI (dữ liệu app) → cùng đường PDF scan (Lens, vàng, mực sót, kiểm chứng) → vẽ ra `<tên>-vi.<đuôi>` đúng số điểm ảnh; GIF/nhiều khung/lỗi ghi ảnh → PDF + lý do; nâng cấp online vẽ lại đúng ảnh đã giao | Có (`office.office_output_path`); PDF bằng Word = tùy chọn, mặc định tắt (`office_pdf.export_pdf`) | Có; PDF bằng Excel = tùy chọn, tắt | Có; PDF bằng PowerPoint = tùy chọn, tắt |
| **R1** cấu trúc | Có: `pdf_translate._column_split`, `reading_order.page_order`, đầu/chân trang. Tự kiểm: `output_audit` (E-LOST-BLOCK, số trang) | Có: Lens + `scan_rules.split_table_cells`, `reading_order`. Tự kiểm: `leftover_ink.leftover` (mực chưa được dịch → vàng) | Có: đi theo đoạn/bảng/đầu-chân trang/hộp chữ của file. Tự kiểm: `office._office_lost` (mất đối tượng → giữ file gốc) | Có: theo ô/trang tính/biểu đồ. Tự kiểm: `_office_lost` | Có: theo khung/ghi chú/biểu đồ. Tự kiểm: `_office_lost` |
| **R2** cả câu | Có: ghép câu vắt cột/khối (`_join_prose`, cờ "xcol" khi không tách lại được) | Có: quy tắc khối của scan (khoảng cách dòng, thụt dòng, chữ hoa/dấu câu) | Có: cả đoạn gửi một lần (`_translate_para_text`) | Có: mỗi ô một đơn vị | Có: mỗi đoạn trong khung |
| **R3** đúng chỗ / thụt dòng / đậm | Có: vẽ lại trong khung gốc, đậm/nghiêng theo span. Tự kiểm: E-OVERLAP, E-OUT-CANVAS | Có (như PDF chữ); đậm theo nét mực `scan_rules.line_is_bold` | Thụt dòng: **Có (sửa trong 1.6.8.1)** `_keep_edge_breaks` giữ cả dấu cách đầu dòng. Đậm nhãn đầu đoạn ("Câu 1:"): **chưa** — bản dịch đặt vào run nhiều chữ nhất (`_write_para_runs`); gửi kèm thẻ đậm (PMT-4) đã trượt kiểm tra 2026-12-05 (tách đôi chữ) → giới hạn | Có: giữ kiểu ô | Có: giữ kiểu run chính |
| **R4** dài hơn | Có: `fit_font_size` thu nhỏ vừa khung, khung đơn dòng được giãn. Tự kiểm: E-OUT-CANVAS / E-OVERLAP → giữ gốc + vàng | Có (như PDF chữ) | Có: Word tự xuống dòng (chấp nhận, user 06:28) | **Có (mới 1.6.8.1)** `office_fit._xlsx_check`: ô không Wrap bị ô bên cạnh che → "Thu nhỏ cho vừa ô"; ô Wrap trong dòng cao cố định → tăng chiều cao dòng; thu dưới 50% → vàng. Tự kiểm: có, ghi Cần soát | **Có (mới 1.6.8.1)** `office_fit._pptx_check`: khung cố định bị tràn → tự thu nhỏ chữ (normAutofit), tối thiểu 50%, còn tràn → vàng. Khung tự giãn: PowerPoint tự lo |
| **R4** ngắn hơn | Có: giữ cỡ chữ gốc trong khung, không phóng to | Có (như PDF chữ) | Có: chữ chảy tự nhiên, ứng dụng không thêm đoạn rỗng (ghi đè run, không tạo đoạn mới). Tự kiểm khoảng trống: chưa (kiểm bằng mắt khi thử nghiệm) | Có: không đổi cỡ chữ | Có: không phóng to (bước thu nhỏ chỉ chạy khi tràn) |
| **R5** font | Có: `pdf_translate.resolve_font`, `_missing_glyph_chars`, `_fallback_font_for`. Tự kiểm: E-TOFU, E-MOJIBAKE | Có (như PDF chữ) | **Có (mới 1.6.8.1)** `office_fit._docx_fix_fonts`: ký tự do bản dịch đưa vào được kiểm trên file font thật; thiếu → font cùng kiểu đủ dấu + vàng + Cần soát | **Có (mới)** `office_fit._xlsx_check` (như Word, theo font của ô) | **Có (mới)** `office_fit._pptx_check` (font run/chủ đề) |
| **R6** số/liều | Có: kiểm số của bản dịch trong `translator` (num_reject → giữ gốc + vàng), bảng liều `dose_report` | Có (như PDF chữ) | Có (cùng bộ dịch). "1,5đ"/"1,0đ" (điểm số viết tắt) không còn bị để nguyên lặng lẽ: **sửa 1.6.8.1** → giữ gốc + vàng | Có (như Word, ô điểm số → vàng) | Có (cùng bộ dịch) |
| **R7** giữ gốc + vàng | Có: `kept_original`, `review_sheet` (Cần soát), "Không làm hại" giữ gốc từng khối | Có: + mực sót của Lens → khung vàng "không đọc được" | Có: `_flag_docx_runs`, `_keep_original_office` | Có: `_xlsx_flag_unit`; nhãn biểu đồ không dịch được → Cần soát (`_chart_label_pass`) | Có; nhãn biểu đồ → Cần soát |

### Chưa làm trong 1.6.8.1 (và lý do)
1. ~~Ảnh~~ — **đã làm trong 1.6.8.1** theo R0 cuối (user 11:09): ảnh → ảnh cùng định dạng, PDF chỉ dự phòng; xem bảng, hàng R0.
2. **.doc / .xls / .ppt (R0):** cần Word hoặc LibreOffice để chuyển đổi (không đóng gói) → bản sau.
3. **Đậm của nhãn đầu đoạn trong Word (R3):** xem bảng; giới hạn đã ghi trong `docs/GIOI_HAN_1.6.8_vi.md`.
4. **Tự kiểm khoảng trống do bản dịch ngắn hơn trong Word (R4):** Word tự dồn chữ; ứng dụng không chèn đoạn rỗng — chưa
   có bước đo tự động sau khi ghi.
5. **Bảng dữ liệu nhúng của biểu đồ Word/PowerPoint ("Sửa dữ liệu")** vẫn tiếng gốc; nhãn hiển thị đã dịch (giới hạn 31).

### Cách đo trong bước tự kiểm Office (`app/office_fit.py`)
- Chỉ xét phần chữ đã đổi so với bản gốc; bản gốc vốn đã tràn thì không đụng (không làm khác bản gốc).
- Độ rộng chữ đo bằng **file font thật** trên máy (Windows); không tìm thấy file font → chỉ hành động khi vượt rất rõ.
- Chạy trên bản tạm, chỉ sửa thẳng phần XML cần sửa (không ghi lại cả file bằng thư viện); chỉ thay file khi bản mới mở
  được, không mất đối tượng nào **và** khi đặt lại đúng các thay đổi được phép thì giống hệt file trước tự kiểm ngoài vùng
  chữ (`office_fit.fit_revert`). Thay đổi được phép (và chỉ những thay đổi này): kiểu ô mới thêm ở cuối = kiểu cũ + "Thu
  nhỏ cho vừa ô" hoặc + font đủ dấu; dòng cao cố định được tăng; `normAutofit` của khung PowerPoint (không đụng khung tự
  giãn `spAutoFit`). Lỗi bất kỳ → giữ file như cũ và báo "Không tự kiểm được… hãy soát bằng mắt".
- Bộ so sánh "không làm hại" (`office._office_skeleton_diff` / `_office_lost`, `scripts/office_compare.py`) bỏ qua ĐÚNG các
  thay đổi trên; mọi thay đổi khác vẫn bị báo (đã chứng minh hai chiều: `tests/test_v1681_fit.py` C1–C6, R1–R4).
- Mọi ghi chú tự kiểm có bản en/fr (`warn_i18n` khóa `fit_*`).
