"""Chuyen nganh Logistics - tu dien Anh-Viet va bao ve ma / so van tai.

Nguyen tac dich tai lieu logistics (sai mot ma la mat hang / sai cang):
  1. Ma container, so van don (B/L, AWB), ma HS, ma cang, ma chuyen bay,
     so theo doi: KHONG BAO GIO duoc dich - giu nguyen 100% bang placeholder.
  2. Thuat ngu Incoterms, phuong thuc van tai, hai quan, kho bai: dich theo
     tu dien chuan truoc, khong de may dich tu doan mo (vd: "bill of lading"
     phai la "van don duong bien", khong phai "hoa don tai hang").
  3. Chu viet tat: mo rong nghia o lan xuat hien dau tien.
  4. Trong luong / kich thuoc / so luong kien: giu nguyen don vi va dau
     cham thap phan (12.5 kg khong duoc thanh 12,5 kg trong chung tu goc).
"""

import re

from .medical import SLOT_PREFIXES

# Xem ghi chu o app/medical.py: dinh dang __SD0__ duoc may dich giu nguyen.
SLOT_OPEN = "__SD"
SLOT_CLOSE = "__"
_SLOT_LENIENT_RE = re.compile(
    "__(" + "|".join(p[2:] for p in SLOT_PREFIXES) + r")\s*(\d+)\s*__", re.IGNORECASE
)

# ------------------------------------------------------------------ tu dien
# Anh (khoa) -> Viet. Cum dai truoc de "bill of lading" thang "van don
# duong bien" chu khong phai "hoa don tai hang".
LOGISTICS_GLOSSARY = {
    # --- Incoterms 2020 ---
    "ex works": "giao tại xưởng",
    "free carrier": "giao cho người chuyên chở",
    "free alongside ship": "giao dọc mạn tàu",
    "free on board": "giao lên tàu",
    "cost and freight": "tiền hàng và cước phí",
    "cost insurance and freight": "tiền hàng, bảo hiểm và cước phí",
    "carriage paid to": "cước phí trả tới",
    "carriage and insurance paid to": "cước phí và bảo hiểm trả tới",
    "delivered at place": "giao tại nơi đến",
    "delivered at place unloaded": "giao tại nơi đến đã dỡ hàng",
    "delivered duty paid": "giao đã nộp thuế",
    "incoterms": "điều kiện giao hàng Incoterms",
    # --- chung tu ---
    "bill of lading": "vận đơn đường biển",
    "air waybill": "vận đơn hàng không",
    "commercial invoice": "hóa đơn thương mại",
    "packing list": "phiếu đóng gói",
    "certificate of origin": "giấy chứng nhận xuất xứ",
    "certificate of quality": "giấy chứng nhận chất lượng",
    "customs declaration": "tờ khai hải quan",
    "import declaration": "tờ khai nhập khẩu",
    "export declaration": "tờ khai xuất khẩu",
    "customs clearance": "thông quan hải quan",
    "customs broker": "đại lý hải quan",
    "customs duty": "thuế hải quan",
    "import duty": "thuế nhập khẩu",
    "export duty": "thuế xuất khẩu",
    "value added tax": "thuế giá trị gia tăng",
    "cargo insurance": "bảo hiểm hàng hóa",
    "insurance certificate": "giấy chứng nhận bảo hiểm",
    "delivery order": "lệnh giao hàng",
    "booking confirmation": "xác nhận đặt chỗ",
    "shipping instruction": "hướng dẫn gửi hàng",
    "letter of credit": "thư tín dụng",
    "phytosanitary certificate": "giấy chứng nhận kiểm dịch thực vật",
    "health certificate": "giấy chứng nhận kiểm dịch",
    "fumigation certificate": "giấy chứng nhận hun trùng",
    # --- phuong thuc van tai ---
    "sea freight": "vận tải đường biển",
    "air freight": "vận tải hàng không",
    "road freight": "vận tải đường bộ",
    "rail freight": "vận tải đường sắt",
    "multimodal transport": "vận tải đa phương thức",
    "full container load": "hàng nguyên container",
    "less than container load": "hàng lẻ container",
    "container terminal": "bãi container",
    "port of loading": "cảng xếp hàng",
    "port of discharge": "cảng dỡ hàng",
    "port of destination": "cảng đích",
    "port of origin": "cảng xuất phát",
    "place of delivery": "nơi giao hàng",
    "place of receipt": "nơi nhận hàng",
    "transshipment": "chuyển tải",
    "transshipment port": "cảng chuyển tải",
    "direct shipment": "gửi thẳng",
    "consolidation": "gom hàng",
    "deconsolidation": "tách hàng",
    "freight forwarder": "công ty giao nhận vận tải",
    "freight forwarding": "giao nhận vận tải",
    "shipping line": "hãng tàu",
    "vessel": "tàu",
    "container ship": "tàu container",
    "cargo ship": "tàu chở hàng",
    "bulk carrier": "tàu chở hàng rời",
    "feeder vessel": "tàu gom hàng",
    "mother vessel": "tàu mẹ",
    "voyage": "chuyến tàu",
    "estimated time of departure": "thời gian dự kiến khởi hành",
    "estimated time of arrival": "thời gian dự kiến đến",
    "estimated time of berthing": "thời gian dự kiến cập cảng",
    "cut-off time": "giờ cắt máng",
    "closing time": "giờ đóng hàng",
    "free time": "thời gian miễn phí lưu bãi",
    "demurrage": "phí lưu container tại cảng",
    "detention": "phí lưu container ngoài cảng",
    "storage charge": "phí lưu kho",
    "terminal handling charge": "phí xếp dỡ tại cảng",
    "documentation fee": "phí chứng từ",
    "seal fee": "phí niêm phong",
    "bunker adjustment factor": "phụ phí nhiên liệu",
    "currency adjustment factor": "phụ phí biến động tiền tệ",
    # --- container & hang hoa ---
    "container": "container",
    "twenty-foot container": "container 20 feet",
    "forty-foot container": "container 40 feet",
    "forty-foot high cube container": "container 40 feet cao",
    "reefer container": "container lạnh",
    "dry container": "container khô",
    "open top container": "container mở nóc",
    "flat rack container": "container mặt phẳng",
    "tank container": "container bồn",
    "container number": "số container",
    "container seal number": "số niêm phong container",
    "gross weight": "tổng trọng lượng",
    "net weight": "trọng lượng tịnh",
    "tare weight": "trọng lượng vỏ",
    "chargeable weight": "trọng lượng tính cước",
    "volumetric weight": "trọng lượng thể tích",
    "measurement": "thể tích",
    "number of packages": "số kiện hàng",
    "marks and numbers": "ký mã hiệu",
    "description of goods": "mô tả hàng hóa",
    "harmonized system code": "mã HS",
    "hs code": "mã HS",
    "country of origin": "nước xuất xứ",
    "shipper": "người gửi hàng",
    "consignee": "người nhận hàng",
    "notify party": "bên được thông báo",
    "carrier": "người vận chuyển",
    "agent": "đại lý",
    # --- kho bai ---
    "warehouse": "kho",
    "bonded warehouse": "kho ngoại quan",
    "distribution center": "trung tâm phân phối",
    "inventory": "hàng tồn kho",
    "stock": "hàng tồn kho",
    "inbound": "hàng nhập kho",
    "outbound": "hàng xuất kho",
    "picking": "soạn hàng",
    "packing": "đóng gói",
    "labelling": "dán nhãn",
    "pallet": "pallet",
    "palletizing": "xếp pallet",
    "cross-docking": "chuyển hàng qua kho",
    "last mile delivery": "giao hàng chặng cuối",
    "supply chain": "chuỗi cung ứng",
    "cold chain": "chuỗi lạnh",
    "lead time": "thời gian giao hàng",
    "order fulfilment": "hoàn tất đơn hàng",
    "tracking number": "số theo dõi",
    "proof of delivery": "bằng chứng giao hàng",
}

# ------------------------------------------------------------------ viet tat
LOGISTICS_ABBR = {
    "FCL": "hàng nguyên container",
    "LCL": "hàng lẻ container",
    "B/L": "vận đơn đường biển",
    "AWB": "vận đơn hàng không",
    "HBL": "vận đơn nhà",
    "MBL": "vận đơn chủ",
    "ETD": "thời gian dự kiến khởi hành",
    "ETA": "thời gian dự kiến đến",
    "ETB": "thời gian dự kiến cập cảng",
    "POD": "cảng dỡ hàng",
    "POL": "cảng xếp hàng",
    "CFS": "kho gom hàng lẻ",
    "CY": "bãi container",
    "THC": "phí xếp dỡ tại cảng",
    "D/O": "lệnh giao hàng",
    "C/O": "giấy chứng nhận xuất xứ",
    "C/Q": "giấy chứng nhận chất lượng",
    "FOB": "giao lên tàu",
    "CIF": "tiền hàng, bảo hiểm và cước phí",
    "CFR": "tiền hàng và cước phí",
    "EXW": "giao tại xưởng",
    "DDP": "giao đã nộp thuế",
    "DAP": "giao tại nơi đến",
    "DPU": "giao tại nơi đến đã dỡ hàng",
    "FCA": "giao cho người chuyên chở",
    "CPT": "cước phí trả tới",
    "CIP": "cước phí và bảo hiểm trả tới",
    "FAS": "giao dọc mạn tàu",
    "HS": "mã HS",
    "CBM": "mét khối",
    "GW": "tổng trọng lượng",
    "NW": "trọng lượng tịnh",
    "TEU": "container 20 feet tiêu chuẩn",
    "FEU": "container 40 feet tiêu chuẩn",
    "RF": "container lạnh",
    "SOC": "container của chủ hàng",
    "COC": "container của hãng tàu",
    "VGM": "tổng trọng lượng đã xác minh",
    "SOLAS": "Công ước an toàn sinh mạng trên biển",
    "IMO": "Tổ chức Hàng hải Quốc tế",
    "IATA": "Hiệp hội Vận tải Hàng không Quốc tế",
    "FIATA": "Liên đoàn Quốc tế các Hiệp hội Giao nhận",
    "L/C": "thư tín dụng",
    "T/T": "chuyển khoản",
    "VAT": "thuế giá trị gia tăng",
    "3PL": "logistics bên thứ ba",
    "4PL": "logistics bên thứ tư",
    "SKU": "mã hàng",
    "PO": "đơn đặt hàng",
    "GRN": "phiếu nhập kho",
}

# ------------------------------------------------------------------ bao ve
# So container ISO 6346: 4 chu cai (3 chu chu so huu + 1 loai) + 6 so + 1 so kiem tra
CONTAINER_RE = re.compile(r"\b[A-Z]{4}\d{7}\b")
# So van don duong bien: 4 chu cai + 9 so (vi du MSKU123456789); AWB: 3 so + 8 so
BL_RE = re.compile(r"\b[A-Z]{4}\d{9}\b")
AWB_RE = re.compile(r"\b\d{3}-\d{8}\b")
# Ma HS: 4-6 chu so (lien nhau hoac co dau cham, vd: 8471.30.10, 847130)
HS_RE = re.compile(r"\b\d{4}(?:\.\d{2}){0,2}\b|\b\d{6}\b")
# Ma cang UN/LOCODE: 5 ky tu (2 chu quoc gia + 3 chu cang), vd: VNSGN, CNSHA.
# CHI khop khi dung sau tu khoa cang (POL/POD/Port/Origin/Destination/
# loaded at...) vi mau nay trung het voi tu tieng Anh 5 chu hoa (CARGO,
# PORTS, READY) - khop tran se khoa ca cau viet hoa, lam chung tu
# khong dich duoc. Cho phep 1 gioi tu chen giua ("loaded at VNSGN").
# M3: (?i) CHI ap cho cum tu khoa - nhom ma ([A-Z]{5}) phai PHAN
# BIET HOA/THUONG: truoc day (?i) ap cho ca regex nen "ready",
# "ships", "today" sau tu khoa deu bi khoa (khong duoc dich).
PORT_RE = re.compile(
    r"(?i:\b(?:pol|pod|port|origin|destination|loading|discharge|loaded|load|place of (?:receipt|delivery))\b(?:\s+(?:at|from|to|of|in|via))?[\s:/\-]*)([A-Z]{5})\b"
)
# So theo doi van don / tracking: chuoi dai chu + so (toi thieu 8 ky tu),
# BAT BUOC co it nhat 1 chu so - neu khong se an ca tu tieng Anh dai
# (SHIPMENT, WAREHOUSE, CONTAINER, DELIVERY...).
# m6: gioi han tren 20 -> 40 ky tu (ma tracking that co the dai 25-26
# ky tu; van doi hoi co so nen tu thuong dai khong bi an).
TRACKING_RE = re.compile(r"\b(?=[A-Z0-9]*\d)[A-Z0-9]{8,40}\b")
# So container viet cach: "MSKU 1234567" (4 chu + khoang trang + 7 so)
CONTAINER_SPACED_RE = re.compile(r"\b[A-Z]{4}\s\d{7}\b")
# Trong luong / kich thuoc / so kien: so + don vi (khong phan biet hoa
# thuong; so kieu chau Au 1.000 / 12,5 cung duoc bao ve nguyen cum).
# M4: phan nguyen cho phep bat ky do dai nao (\d+ thay cho \d{1,3}):
# truoc day "1000 kg" khong khop (1000 co 4 chu so) nen trong luong
# lon hoan toan khong duoc bao ve.
WEIGHT_RE = re.compile(
    r"\b\d+(?:[.,]\d{3})*(?:[.,]\d+)?\s*(?:kg|kgs|tons?|T|MT|CBM|cbm|m3|m³|cm|mm|pcs|ctns|pkgs|plt|pallets?|lbs?|ft|oz)\b",
    re.IGNORECASE,
)
# So thap phan (giu dau cham) va khoang gia tri
DECIMAL_RE = re.compile(r"\b\d+\.\d+\b")
RANGE_RE = re.compile(r"\b\d+(?:\.\d+)?\s*[-–—]\s*\d+(?:\.\d+)?\b")
# So chuyen bay: 2 chu hang + 1-4 so (vd: VN123, KE4567)
FLIGHT_RE = re.compile(r"\b[A-Z]{2}\d{1,4}\b")

# Cum giu nguyen (ten hang tau / cang / thuat ngu tieng Anh quoc te).
# M6: "bill of lading" / "air waybill" KHONG con o day - chung co
# trong LOGISTICS_GLOSSARY ("van don duong bien" / "van don hang
# khong") nhung protect chay TRUOC glossary nen slot khoa chung lai,
# glossary khong bao gio duoc ap dung (tu dien chet). Chi giu nhung
# cum KHONG co trong tu dien (giua nguyen tieng Anh la dung).
KEEP_TERMS = (
    "telex release",
    "surrendered",
    "switch bill",
)


def protect_logistics_text(text, slots=None, slot_open=None):
    """Thay the can bao ve bang placeholder truoc khi dich.
    Tra ve (text_da_bao_ve, slots: {placeholder: gia_tri_goc}).
    Nhan them dict slots co san de danh so placeholder tiep tuc -
    tranh trung key khi bao ve nhieu chuyen nganh trong cung 1 doan.
    slot_open: tien to do choose_slot_prefix(text goc) chon - mac dinh
    '__SD'; truyen dung tien to de key khong trung literal goc."""
    if slots is None:
        slots = {}
    slot_open = slot_open or SLOT_OPEN

    def _slot(value):
        key = f"{slot_open}{len(slots)}{SLOT_CLOSE}"
        slots[key] = value
        return key

    def _sub(pattern, s):
        return pattern.sub(lambda m: _slot(m.group(0)), s)

    out = text
    out = _sub(CONTAINER_RE, out)  # ma container
    out = _sub(CONTAINER_SPACED_RE, out)  # ma container viet cach
    out = _sub(BL_RE, out)  # so van don bien
    out = _sub(AWB_RE, out)  # so van don hang khong
    out = _sub(FLIGHT_RE, out)  # so chuyen bay
    # M4: WEIGHT_RE chay TRUOC HS_RE - "1000 kg" ma de HS_RE chay
    # truoc thi "1000" bi khoa rieng (ma HS gia), "kg" tran troi.
    out = _sub(WEIGHT_RE, out)  # trong luong / kich thuoc
    out = _sub(HS_RE, out)  # ma HS
    out = _sub(DECIMAL_RE, out)  # so thap phan (giu dau cham)
    out = _sub(RANGE_RE, out)  # khoang gia tri
    # Ma cang: PORT_RE co nhom tu khoa o dau - chi thay THE MA (nhom 1),
    # giu nguyen tu khoa ("POL VNSGN" -> "POL __SD0__").
    out = PORT_RE.sub(lambda m: m.group(0)[: m.start(1) - m.start(0)] + _slot(m.group(1)), out)
    # Cum giu nguyen - thay TAT CA lan xuat hien, khong chi lan dau.
    # BAT BUOC co ranh gioi tu: khong ranh gioi thi "surrendered" khop
    # giua "unsurrendered" ("un__SD0__") - placeholder che doi tu.
    for phrase in sorted(KEEP_TERMS, key=len, reverse=True):
        pat = re.compile(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", re.IGNORECASE)
        out = pat.sub(lambda m: _slot(m.group(0)), out)
    # So theo doi dai: chi bao ve khi toan chuoi deu chu hoa/so (tranh
    # an ca tu thuong nhu "container" - TRACKING_RE chi khop chu hoa)
    out = _sub(TRACKING_RE, out)
    return out, slots


def restore_protected_text(text, slots):
    """Khoi phuc phan da bao ve. May dich doi khi chen khoang trang vao
    giua placeholder ('__SD 0__') hoac viet thuong hoa ('__sd0__') lam
    khoi phuc chinh xac that bai - khoi phuc 'khoan dung' bang 1 regex.

    CHI 1 LAN DUY NHAT (single-pass, C-2): gia tri khoi phuc co the
    trung hinh dang slot (vd literal goc '__SD0__' khi tien to mac
    dinh trung doan) - replace() lap lai tung key se thay the ca gia
    tri vua khoi phuc (literal goc bien mat, lieu bi nhan doi). re.sub
    1 lan khong quet lai phan da thay nen gia tri khoi phuc duoc giu
    nguyen. Mau khoan dung khop moi tien to trong SLOT_PREFIXES va ca
    key chinh xac, nen khong can vong replace rieng. Dang khong phai
    key trong slots (literal goc) duoc giu nguyen."""
    if not slots or "__" not in (text or ""):
        return text

    def _rep(m):
        try:
            # int() de '__SD007__' cung ve dung slot '__SD7__'.
            key = f"__{m.group(1).upper()}{int(m.group(2))}__"
        except Exception:
            return m.group(0)
        return slots.get(key, m.group(0))

    return _SLOT_LENIENT_RE.sub(_rep, text)


def apply_logistics_glossary(text, glossary=None):
    """Dich thuat ngu logistics theo tu dien TRUOC khi gui may dich.
    Khop cum dai truoc, khong phan biet hoa/thuong, giu nguyen
    chu cai dau cau."""
    g = dict(LOGISTICS_GLOSSARY)
    if glossary:
        g.update({k.lower(): v for k, v in glossary.items()})
    for term in sorted(g, key=len, reverse=True):
        vi = g[term]
        pat = re.compile(r"\b" + re.escape(term) + r"\b", re.IGNORECASE)

        def _rep(m, vi=vi):
            orig = m.group(0)
            if orig[:1].isupper():
                return vi[:1].upper() + vi[1:]
            return vi

        text = pat.sub(_rep, text)
    return text


def expand_logistics_abbr_first_use(text):
    """Mo rong chu viet tat o lan xuat hien dau: 'FCL' -> 'FCL (hang nguyen container)'."""
    seen = set()
    for abbr in sorted(LOGISTICS_ABBR, key=len, reverse=True):
        if abbr in seen:
            continue
        pat = re.compile(r"\b" + re.escape(abbr) + r"\b")
        for m in pat.finditer(text):
            if abbr == "PO":
                # m5: "PO Box" la hop thu buu dien, khong phai don
                # dat hang - bo qua lan nay, xet lan sau (nhu guard
                # PO Box ben y khoa).
                nxt = re.match(r"\s*([^\W\d_]+)", text[m.end() :])
                if nxt and nxt.group(1).lower() in ("box", "hộp", "hop"):
                    continue
            seen.add(abbr)
            text = text[: m.start()] + f"{abbr} ({LOGISTICS_ABBR[abbr]})" + text[m.end() :]
            break
    return text


def detect_logistics_terms(text):
    """Liet ke thuat ngu logistics tim thay trong doan (de hien thi thong ke).
    Khop theo ranh gioi tu: khong ranh gioi thi "stock" khop giua
    "livestock" - thong ke sai."""
    low = text.lower()
    found = sorted(
        {
            t
            for t in LOGISTICS_GLOSSARY
            if re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", low)
        },
        key=len,
        reverse=True,
    )
    abbrs = sorted({a for a in LOGISTICS_ABBR if re.search(r"\b" + re.escape(a) + r"\b", text)})
    return {"terms": found[:100], "abbrs": abbrs[:50]}
