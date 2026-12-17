"""Chinh sach "dung luong KHONG BAO GIO gioi han chat luong" (N6).

User 2026-11-24 23:10 (vinh vien, ap dung ca ban sau): dung luong / RAM / toc
do KHONG duoc la ly do chon ban mo hinh/du lieu kem hon. Mo hinh lon dat o kho
cong khai nhl00000000/SachDichPro, Release models-v1 (tai khi can); asset > 2 GB chia phan
(app/asset_parts.py). Moi lua chon truoc day vi dung luong phai do lai voi ban
lon hon va dung ban lon hon NEU tot hon (so do that, log tho giu lai).

File nay la NGUON SU THAT cho tests/test_no_size_tradeoff.py:
  * SIZE_REDUCED   : ban thu nho cua mot mo hinh co ban lon hon (mien phi,
                     giay phep cho phan phoi lai). KHONG duoc nam trong cau hinh
                     mac dinh - tru khi co trong MEASURED_KEEP (giu vi CHAT
                     LUONG do that, kem bang chung).
  * MEASURED_KEEP  : ten "nho" van dung vi do that ban lon hon KHONG tot hon
                     hoac khong ton tai - kem ly do + duong dan log.
  * EXCLUDED       : ban lon hon bi loai vi GIAY PHEP (khong phai dung luong).
  * CT2_COMPUTE_TYPE: kieu tinh CTranslate2 cho mo hinh dich (do that N6).
"""

# ---------------------------------------------------------------- kieu tinh CT2
# Do that N6 (2026-11-24, ~/workspace/v166-gate/fix45/n6/REPORT.md): xem
# ct2_compute_type(). Gia tri o day duoc dien theo ket qua do; app/offline_mt.py
# goi ct2_compute_type(engine) thay vi chon cung "int8" (de xuat diff N6).
#
# KET QUA DO (FLORES-200 devtest, chrF++ word_order=2, n6/raw/flores.jsonl):
#   VinAI en->vi y khoa n=49 : int8 62.38 | float32 62.64 (+0.26)
#   VinAI vi->en y khoa n=49 : int8 63.60 | float32 63.39 (-0.21)
#   -> float32 KHONG tot hon (chenh +-0.2..0.3 chrF++, nguoc dau giua 2 chieu,
#      cau thu nghiem dau ra giong het - n6/logs/diag_f32.log). Giu int8 vi
#      CHAT LUONG NGANG NHAU, khong phai vi dung luong. (int8_float32 tren CPU =
#      cung trong so int8, cac lop con lai float32 nhu int8 cua CT2 CPU.)
CT2_COMPUTE_TYPE = {
    # engine: kieu tinh uu tien (roi lui theo get_supported_compute_types)
    "vinai": "int8",
    "m2m": "int8",
    "argos": "int8",
}


def ct2_compute_type(engine, supported=None):
    """Kieu tinh CT2 cho engine. `supported` = tap tu
    ctranslate2.get_supported_compute_types('cpu'); kieu uu tien khong co thi
    lui ve float32 (chinh xac nhat, luon co tren CPU)."""
    want = CT2_COMPUTE_TYPE.get(engine, "float32")
    if supported is None:
        return want
    supported = set(supported)
    if want in supported:
        return want
    return "float32" if "float32" in supported else sorted(supported)[0]


# ---------------------------------------------------------------- ban thu nho
SIZE_REDUCED = {
    # ten (file/thu muc/repo)        : ban lon hon thay the
    "PP-OCRv6_det_tiny.onnx": "PP-OCRv6_det_medium.onnx",
    "PP-OCRv6_det_small.onnx": "PP-OCRv6_det_medium.onnx",
    "PP-OCRv6_rec_tiny.onnx": "PP-OCRv6_rec_medium.onnx",
    "PP-OCRv6_rec_small.onnx": "PP-OCRv6_rec_medium.onnx",
    "ch_PP-OCRv5_det_mobile.onnx": "ch_PP-OCRv5_det_server.onnx",
    "ch_PP-OCRv5_rec_mobile.onnx": "ch_PP-OCRv5_rec_server.onnx",
    "ch_PP-OCRv4_det_mobile.onnx": "ch_PP-OCRv4_det_server.onnx",
    "ch_PP-OCRv4_rec_mobile.onnx": "ch_PP-OCRv4_rec_server.onnx",
    "m2m100_418M": "m2m100_1.2B",
    "facebook/m2m100_418M": "facebook/m2m100_1.2B",
    "tessdata_fast": "tessdata_best",
}
# GIU vi CHAT LUONG (N6 do that, n6/REPORT.md 3d): OPUS fr<->en co so
# opus-2020-02-26 KHONG nam trong SIZE_REDUCED du co ban transformer-big
# (Tatoeba opusTCv20210807+bt 2022-03-09): tc-big hon +2.7..+3.0 chrF++ tren
# FLORES nhung tu vung KHONG co '<' '≤' '≥' '±' 'µ' (sentencepiece tach ra
# token ngoai tu vung -> mat ky hieu: "HbA1c < 7,0%" -> "HbA1c . 7,0%",
# n6/raw/gate_fr.jsonl small0/small1). Sach y khoa -> giu goi co so (giu du
# ky hieu). Chi xet lai neu co lop bao ve ky hieu + do lai.
MEASURED_KEEP_MT = {
    "fr-en/opus-2020-02-26.zip": "tc-big mat ky hieu y khoa < ≤ ≥ ± µ (ngoai tu vung) - n6/REPORT.md 3d",
    "en-fr/opus-2020-02-26.zip": "nhu tren",
}

# ten -> (vai tro duoc phep trong ocr_engine.RAPIDOCR_MODEL_FILES, ly do + log).
# Vai tro "*" = moi noi (khong co ban lon hon). Vai tro CHINH (det/multi) KHONG
# BAO GIO duoc dung ban thu nho.
MEASURED_KEEP = {
    "PP-OCRv6_rec_small.onnx": ("multi_s",
        "Han: chi dung lam mo hinh PHU doc so/Latin; ban medium o vai tro nay lam "
        "HONG cong ci_ocr_check ko Noto Serif ('일'->'0') - heavy/raw/ci_cjk_tree.txt"
    ),
    "ch_PP-OCRv5_rec_mobile.onnx": ("ch5",
        "Trung/Nhat: mo hinh PHU kiem cheo; v5 server o vai tro nay 7->7 loi (khong hon) "
        "- heavy/raw/cjk_models.jsonl (v5srv_sec)"
    ),
    # Vai tro CHINH zh/ja/ko: PP-OCRv6 medium (lon nhat cua v6) da do voi
    # ch_PP-OCRv5 server det+rec (N6, n6/raw/cjk_server.jsonl, 9 trang
    # zh/ja/ko x scan/blur_heavy/faint 300 dpi): medium 3 loi ky tu / 0 silent,
    # v5 server 15 loi / 1 silent -> giu medium vi CHAT LUONG.
    "korean_PP-OCRv5_rec_mobile.onnx": ("*",
        "Han: RapidOCR/PaddleOCR KHONG cong bo ban korean server/lon hon (default_models.yaml "
        "rapidocr 3.10.0 chi co korean_PP-OCRv5_rec_mobile)"
    ),
    "tessdata_fast": ("fallback",
        "chi la duong DU PHONG khi may thieu file best cua 1 ngon ngu; app luon dung "
        "best neu co (ocr_engine.best_tessdata_dir) va dong goi best cho 6 ngon ngu"
    ),
}

EXCLUDED = {
    "NLLB-200 (facebook/nllb-200-*)": "CC-BY-NC-4.0: cam thuong mai -> khong phan phoi lai cung app AGPL",
    "MADLAD-400": "da do: kem hon (khong phai ly do dung luong)",
    "SeamlessM4T v2": "CC-BY-NC-4.0",
}

# Cau van ban phat hanh (README / CHANGELOG / release body) KHONG duoc noi doi
# chat luong lay dung luong. Mau vi + en; so khop khong phan biet hoa thuong.
TRADEOFF_PATTERNS = (
    r"nh[eẹ] h[oơ]n",
    r"gi[aả]m dung l[uư][oợ]ng",
    r"ti[eế]t ki[eệ]m dung l[uư][oợ]ng",
    r"cho nh[eẹ]",
    r"cho g[oọ]n dung l[uư][oợ]ng",
    r"(b[aả]n|m[oô] h[iì]nh) (nh[oỏ]|r[uú]t g[oọ]n) (h[oơ]n )?(đ[eể]|cho) (nh[eẹ]|g[oọ]n|ti[eế]t ki[eệ]m)",
    r"đ[oổ]i ch[aấ]t l[uư][oợ]ng l[aấ]y (dung l[uư][oợ]ng|t[oố]c đ[oộ])",
    r"ch[aấ]p nh[aậ]n (gi[aả]m|k[eé]m) ch[aấ]t l[uư][oợ]ng",
    r"smaller model",
    r"lighter model",
    r"to save (disk )?space",
    r"for (download |file )?size reasons?",
    r"\bfor size\b",
    r"reduced?[- ]size model",
    r"to reduce (the )?(download|install(er)?|package|bundle) size",
    r"trade(s|d)? (off )?(some )?quality for (size|speed|space)",
    r"quality[- ]for[- ](size|space)",
)
