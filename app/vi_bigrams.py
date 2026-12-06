"""FIXEYE-4 (FULLREAD 01/12/2026, G2 = 10 trang scan sach Mien dich hoc / Truyen nhiem cua nguoi
dung): 54/65 loi OCR doc SAI DAU van ra TU CO THAT ("bồ thể" thay "bổ thể", "Chồng A" thay "Chống
A", "hộ ABO" thay "hệ ABO", "Nông độ", "hiểu giá", "làn đầu"...) -> tu dien am tiet khong bat duoc,
Google dich ra nghia khac ("body", "Husband", "households", "Shallow", "high price", "first lane").

CUM 2 TU DUNG thuong gap trong sach y khoa tieng Viet. ocr_engine.flag_vi_context_tones dung
bang nay (+ thuat ngu cua app) de: cap 2 tu lien nhau KHONG co trong bang, nhung chi doi DAU / MU
cua 1 tu thi trung 1 cum trong bang -> CHI TO VANG DAM tu do (FIXEYE-4 RC3: KHONG BAO GIO sua chu OCR;
cum dung chi luu lam goi y 'tone_suggest' cho tab Hieu chinh).

Danh sach viet tay theo kien thuc tieng Viet y khoa chung. TRUNG THUC: danh sach duoc viet KHI DA
XEM 65 loi that cua trang G2 (FULLREAD muc 4), nen do tren G2 KHONG phai do doc lap (held-out); do
bao dong nham duoc kiem them tren van ban tieng Viet so sach (2 file Word that cua nguoi dung).
"""

_RAW = """
bổ thể|hệ thống|thành phần|hoạt hóa|hoạt động|cơ chế|cơ thể|cơ địa|cơ quan|cơ bản|cơ học|cơ trơn|cơ vân
kháng nguyên|kháng thể|kháng sinh|kháng độc|kháng viêm|kháng virus|kháng khuẩn|kháng nấm
miễn dịch|đáp ứng|dịch thể|tế bào|bạch cầu|hồng cầu|tiểu cầu|đại thực|thực bào|đơn nhân|đa nhân|trung tính|ái toan|ái kiềm
lần đầu|lần sau|lần thứ|lần nữa|nhiều lần|mỗi lần|một lần|hai lần|ba lần
hệ ABO|nhóm máu|truyền máu|truyền nhầm|nhầm nhóm|chống A|chống B|kháng A|kháng B|huyết thanh|huyết tương|huyết áp|huyết khối|huyết học
nồng độ|tốc độ|mức độ|nhiệt độ|độ dài|độ nhạy|đặc hiệu|đặc điểm|đặc biệt|đặc trưng
hiệu giá|hiệu quả|hiệu lực|hiệu ứng|tác dụng|tác nhân|tác động
tối cấp|cấp tính|mạn tính|bán cấp|cấp cứu|cung cấp
bằng chứng|chứng minh|triệu chứng|biến chứng|hội chứng|chứng tỏ
đối với|đối tượng|đối kháng|tương đối|tuyệt đối
cố định|ổn định|xác định|quy định|chỉ định|chẩn đoán|phân biệt|phân loại|phân tử|phân bố|phân chia|phân hủy|phân giải|một phần|thành phần|bộ phận|phần lớn|phần nhỏ
da dày|niêm mạc|da niêm|dạ dày|ruột non|ruột già|đường tiêu|tiêu hóa|hô hấp|đường hô|phế quản|phế nang|viêm phổi|phổi phế|nhu mô|màng phổi|màng não|màng tim|màng bụng
tính thấm|tăng thấm|thấm qua|thấm ra|thẩm thấu|thâm nhiễm|thâm nhập
phản vệ|phản ứng|phản xạ|sốc phản|dị ứng|quá mẫn|mẫn cảm|mày đay
độc tố|giải độc|ngộ độc|nhiễm độc|độc lực|gây độc
liều lượng|liều cao|liều thấp|mỗi liều|liều dùng|liều duy|nếu cần|cần thiết|nếu có|nếu không
để thấy|để tạo|để chẩn|để điều|để phòng|để bảo|để loại|để giảm|để tăng
thể tích|thể lực|thể trạng|thể bệnh|thể nặng|thể nhẹ|cá thể|có thể|cơ thể|thể hiện|thể dịch|thể tối|thể cấp|thể mạn
dẫn đến|dẫn tới|dẫn lưu|dẫn truyền|hướng dẫn|dẫn chất|dẫn xuất
mỗi ngày|mỗi giờ|mỗi thành|mỗi loại|mỗi người|mỗi bệnh
đầy đủ|đầy hơi|tràn đầy
tổn thương|thương tổn|chấn thương|vết thương|thương hàn
thẳng đứng|đường thẳng|trực tiếp|gián tiếp
phấn hoa|hay ngắn|cơ phế|tiền enzyme|hơn nhiều|nhiều so|gãi nhiều
số lượng|số lần|số ít|đa số|một số|chỉ số|hệ số|tần số|con số|số liệu
nước mắt|nước bọt|nước tiểu|mất nước|nước muối
chuyển hóa|chuyển dạng|chuyển đổi|vận chuyển|di chuyển|chuyển sang
bề mặt|mặt ngoài|mặt trong|có mặt|sự có|vắng mặt
nằm trong|nằm ở|nằm tiềm|tiềm ẩn|tiềm tàng|ủ bệnh
tấn công|xâm nhập|xâm lấn|xâm lược
điển hình|không điển|hình thái|hình dạng|hình thành|mô hình|sơ đồ|hình ảnh
tiến triển|tiến hành|tiến bộ|cải tiến
bằng cách|bằng đường|bằng nhau|cân bằng|thăng bằng
thuốc kháng|thuốc chống|thuốc ức|dùng thuốc|uống thuốc|thuốc tiêm|thuốc men
nhiều loại|nhiều yếu|nhiều tế|rất nhiều|nhiều hơn|nhiều nơi
cơ chế|chế độ|ức chế|hạn chế|bào chế|điều chế|chế phẩm|khống chế
chẩn đoán|chẩn trị
tăng cường|tăng sinh|tăng lên|tăng cao|gia tăng|làm tăng|giảm đi|suy giảm|làm giảm|thuyên giảm
yếu tố|suy yếu|chủ yếu|thiết yếu|cốt yếu|điểm yếu
ngắn hạn|ngắn ngày|ngắn hơn|chuỗi ngắn|thời gian|thời kỳ|giai đoạn
tiền enzym|tiền chất|tiền sử|tiền thân
lâm sàng|cận lâm|biểu hiện|biểu mô|bệnh nhân|người bệnh|bệnh lý|bệnh sinh|gây bệnh|mầm bệnh|phòng bệnh|bệnh nguyên
virus viêm|viêm gan|viêm não|viêm màng|viêm mũi|viêm da|viêm khớp|viêm ruột|viêm phế|viêm họng|viêm tai|viêm cơ
nhiễm khuẩn|nhiễm trùng|nhiễm virus|nhiễm nấm|nhiễm ký|lây nhiễm|lây truyền|truyền nhiễm|truyền dịch|di truyền|truyền tĩnh
tĩnh mạch|động mạch|mao mạch|mạch máu|vách mạch|thành mạch|giãn mạch|co mạch|mạch bạch
tiêm tĩnh|tiêm bắp|tiêm dưới|đường tiêm|đường uống|tiêm chủng|tiêm phòng|vắc xin|vaccin phòng
ký sinh|sinh trùng|vi khuẩn|vi sinh|vi rút|vi nấm|sinh vật|sinh học|sinh lý|sản sinh|sinh ra|tái sinh
co giật|co cứng|co thắt|co bóp|co rút
gan lách|tủy xương|tuyến ức|hạch bạch|bạch huyết|lách to|gan to
sản xuất|tiết ra|bài tiết|chế tiết|giải phóng|phóng thích|kích thích|kích hoạt
hạt nhân|trong hạt|giải phóng hạt|hóa chất|chất trung|trung gian|tổng hợp|hợp chất|kết hợp|phối hợp|hỗn hợp|trường hợp|thích hợp|phù hợp
điều trị|điều chỉnh|điều hòa|điều kiện|điều này|điều đó
tác dụng|tác giả|hợp tác
phát hiện|phát triển|phát sinh|xuất hiện|xuất huyết|xuất tiết|đề xuất
như vậy|như sau|cũng như|ví dụ|chẳng hạn
một chuỗi|hai chuỗi|ba chuỗi|chuỗi peptid|chuỗi nặng|chuỗi nhẹ|chuỗi alpha|chuỗi beta
phân tử|phân lượng|tử lượng|trọng lượng
tạo nên|tạo thành|tạo ra|cấu tạo|cấu trúc|sáng tạo
bảo vệ|bảo tồn|bảo quản|bảo đảm
không đặc|không có|không phải|không được|không thể|không còn|không bao
hàng rào|rào cản|hóa học|vật lý|sinh hóa
gồm có|bao gồm|gồm các|gồm hai|gồm ba|gồm nhiều
trực khuẩn|cầu khuẩn|xoắn khuẩn|phế cầu|tụ cầu|liên cầu|não mô|mô cầu
tăng bạch|bạch cầu|đơn bào|đa bào|nguyên bào|tương bào|lympho bào
dịch não|não tủy|tủy sống|thần kinh|thực vật|ý thức|hôn mê
truyền nhầm|nhầm lẫn
quá yếu|rất yếu|quá ngắn|rất ngắn|mỗi thứ|còn nhiều|nhiều điều|thì thấy|nhìn thấy|thấy được|để phân|để chúng
ngăn cách|ngăn cản|ngăn chặn|ngăn ngừa|môi trường|thăng bằng|thâm nhiễm|túi mật|đường mật|tắc mật|ưu tiên|đầu tiên|tiên lượng|tiên quyết
cầu trùng|vi trùng|phế cầu|nhiều loài|các loài|loài người|loài vật|bệnh lý|dịch tễ|có hiểu|hiểu biết|tìm hiểu
xúc tiến|dây chuyền|mỗi phần
""".split("\n")


def _pairs():
    out = set()
    for row in _RAW:
        for item in row.split("|"):
            ws = item.strip().lower().split()
            for a, b in zip(ws, ws[1:]):
                out.add((a, b))
    return out


VI_BIGRAMS = frozenset(_pairs())
