"""Engine Handoff JSONL thi diem (A-30, opt-in) cho SachDich Pro.

Y tuong hoc tu che do Handoff cua VI-Translate (SKILL.md "Handoff mode",
``load_segment_table`` trong ``translator.py`` cua ho): tach sach thanh cac
doan, ghi ra JSONL, de tac nhan ben ngoai (hoac nguoi dung) dich tung doan,
roi ghep lai thanh PDF giu nguyen bo cuc. Viet lai clean-room theo kien
truc SachDich Pro (AGPL-3.0: chi hoc y tuong, khong copy code, khong dung
brand cua ho).

Quy trinh 2 luot:
  1. Trich xuat: ``create_handoff(pdf, segments.jsonl)`` — moi dong 1 doan
     ``{"page", "block_id", "src", "dst", "status", "provider"}``.
  2. Dich ngoai (tac nhan/nguoi) hoac dich bang chuoi provider cua app,
     ghi vao ``translations.jsonl`` (cung dinh dang, chi can ``src``+``dst``).
  3. Ghep lai: ``resume(pdf, segments.jsonl, translations.jsonl, out.pdf)``
     — dich bang bang tra cuu, thieu doan nao thi dich tiep bang provider
     (neu co) hoac giu nguyen goc, roi viet ``<stem>-missing.jsonl`` cho
     cac doan van chua co ban dich. Lap lai den khi con 0 doan thieu.

Luat loader (chuyen tu 4 luat cua ``load_segment_table`` + test-lock A-110):
  - ``dst`` rong -> bo qua, doan van o trang thai pending.
  - ``src`` rong (sau chuan hoa) -> bo qua + dem ``skipped_empty_src``,
    khong nap khoa ``""`` vao bang (khoa rong se "dich" ca doan khong
    co src - loi that R3-B).
  - record khong phai JSON object, thieu ``src``/``dst`` hoac sai kieu ->
    raise ``ValueError`` kem so dong (khong bo qua lang).
  - chuan hoa ca ``src`` lan ``dst`` truoc khi so sanh (bo ky tu dieu
    khien, sua mojibake sua duoc, ``{vN}`` cu -> token ``__SDVn__``).
  - ``dst`` van mojibake khong sua duoc -> warning + bo qua.
  - tap placeholder ``__SDn__``/``__SDFn__`` cua ``src`` va ``dst`` khac
    nhau -> warning + bo qua (khong de hong cong thuc).
  - ``dst == src`` (passthrough, tuc la chua dich) -> KHONG tinh la ban
    dich, khong ghi cache, doan van pending.
  - ``src`` trung nhau -> giu ban ghi hop le dau tien, dem so trung.

Chuoi mac dinh KHONG thay doi: Handoff chi chay khi goi truc tiep cac ham
o day (hoac CLI). Rebuild tai su dung ``translate_pdf_layout`` voi mot
``HandoffTranslator`` dong vai tro translator, nen toan bo bao ve bo cuc
(A-04 do truoc khi xoa, A-05 audit sau xuat, A-11 xuat an toan) van ap
dung nhu dich thuong.
"""

import argparse
import json
import os
import re
import sys

import fitz

from .layout import classify_preserved_page, split_list_page_blocks
from .pdf_tools import PDFError
from .quality import detect_mojibake, find_mojibake, strip_control_chars

try:
    from .pdf_translate import extract_blocks, translate_pdf_layout
except Exception:  # pragma: no cover - pdf_translate nang, chi dung khi rebuild
    extract_blocks = None
    translate_pdf_layout = None

HANDOFF_VERSION = 1

STATUSES = ("pending", "done", "failed", "skipped")

# Doan chi co so / ky hieu: khong bao gio gui dich (giong translate_text).
_LETTER_RE = re.compile(r"[A-Za-zÀ-ỹ\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")

# Placeholder cua SachDich: __SDn__ (slot bao ve) va __SDFn__ (cong thuc).
# Sau chuan hoa, {vN} cu cua VI tro thanh __SDVn__ (token mo, giu nguyen).
_PLACEHOLDER_RE = re.compile(r"__SD(?:V|F)?\d+__")
_LEGACY_V_RE = re.compile(r"\{v(\d+)\}")


def segment_id(page_no, index):
    """ID on dinh cua doan: p<so trang 4 chu so>-b<chi so block 3 chu so>."""
    return f"p{page_no:04d}-b{index:03d}"


def _has_letter(text):
    return bool(_LETTER_RE.search(text or ""))


def normalize_text(text):
    """Chuan hoa text truoc khi so sanh/tra cuu (ap dung giong nhau cho
    ca src lan dst): bo ky tu dieu khien, sua mojibake sua duoc,
    {vN} cu -> __SDVn__, gop khoang trang."""
    out = strip_control_chars(text or "")
    # Sua mojibake sua duoc (vd: "â€" -> "–"): find_mojibake tra ve tung
    # doan nghi kem ban sua; chi thay cho nao sua duoc, cho khac giu nguyen.
    for hit in find_mojibake(out):
        fixed = hit.get("fixed")
        if fixed:
            out = out.replace(hit["snippet"], fixed, 1)
    out = _LEGACY_V_RE.sub(lambda m: f"__SDV{m.group(1)}__", out)
    return re.sub(r"\s+", " ", out).strip()


def placeholders(text):
    """Tap placeholder trong text (sau chuan hoa)."""
    return set(_PLACEHOLDER_RE.findall(normalize_text(text)))


def extract_segments(pdf_path, pages=None):
    """Trich cac doan co the dich tu PDF thanh list dict (chua ghi file).

    Moi doan: {"page", "block_id", "src", "dst", "status", "provider"}.
    - Trang References -> toan bo block "skipped" (giu nguyen ca trang, A-10).
    - Trang Muc luc/Index/Bang ky hieu (FIXS-4): tach manh nhu khi xuat bo cuc
      (layout.split_list_page_blocks) - ten muc/thuat ngu "pending", so muc/so
      trang/chu viet tat "skipped" (dst = src).
    - Block chi co so/ky hieu (khong co chu cai) -> "skipped", dst = src.
    - Con lai -> "pending", dst = "".
    So doan = so block text (khong mat doan nao).
    """
    if extract_blocks is None:
        raise PDFError("Khong nap duoc pdf_translate de trich block")
    doc = fitz.open(pdf_path)
    try:
        if doc.needs_pass:
            raise PDFError("PDF bi khoa bang mat khau - hay mo khoa truoc khi dich")
        wanted = None if pages is None else set(pages)
        segments = []
        for pno in range(1, doc.page_count + 1):
            if wanted is not None and pno not in wanted:
                continue
            page = doc[pno - 1]
            page_text = page.get_text()
            preserved = classify_preserved_page(page_text)
            blocks = extract_blocks(page)
            if preserved != "references":
                blocks, _k = split_list_page_blocks(page, blocks, preserved)
                preserved = None
            for idx, block in enumerate(blocks):
                text = (block.get("text") or "").strip()
                if not text:
                    continue
                seg = {
                    "page": pno,
                    "block_id": segment_id(pno, idx),
                    "src": text,
                    "dst": "",
                    "status": "pending",
                    "provider": "",
                }
                if preserved is not None:
                    seg["status"] = "skipped"
                    seg["dst"] = text
                    seg["provider"] = "kept"
                elif block.get("list_keep") or not _has_letter(text):
                    seg["status"] = "skipped"
                    seg["dst"] = text
                    seg["provider"] = "kept"
                segments.append(seg)
        return segments
    finally:
        doc.close()


def _atomic_write_jsonl(path, records):
    """Ghi JSONL theo cach an toan: ghi file .tmp roi os.replace (khong bao
    gio de file do dang). Ghi de file cu (cat ngan file miss cu, A-110)."""
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    os.replace(tmp_path, path)


def emit_segments(pdf_path, out_path, pages=None):
    """Luu JSONL cac doan trich tu PDF. Tra ve thong ke."""
    segments = extract_segments(pdf_path, pages=pages)
    _atomic_write_jsonl(out_path, segments)
    return {
        "path": out_path,
        "total": len(segments),
        "pending": sum(1 for s in segments if s["status"] == "pending"),
        "skipped": sum(1 for s in segments if s["status"] == "skipped"),
    }


def read_segments(path):
    """Doc file JSONL cac doan. Record hong -> ValueError kem so dong."""
    records = []
    with open(path, encoding="utf-8") as fh:
        for number, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except ValueError as err:
                # v1.6.6 (Buoc 4, g): bao loi chi ghi TEN FILE + dong,
                # khong ghi full path, khong nhung raw exception.
                raise ValueError(
                    f"{os.path.basename(path)} dòng {number}: không phải JSON hợp lệ"
                ) from err
            if not isinstance(rec, dict):
                raise ValueError(
                    f"{os.path.basename(path)} dòng {number}: mỗi dòng phải là 1 JSON object"
                )
            records.append(rec)
    return records


def load_translations(path):
    """Nap bang dich tu file JSONL (translations.jsonl hoac segments.jsonl
    da co dst). Tra ve (bang, bao_cao).

    bang: {src_da_chuan_hoa: dst_da_chuan_hoa}. Bao cao gom so luong nap
    duoc + so record bi bo qua theo tung ly do + danh sach warning.
    """
    table = {}
    report = {
        "loaded": 0,
        "skipped_empty": 0,
        "skipped_empty_src": 0,
        "passthrough": 0,
        "mojibake": 0,
        "placeholder_mismatch": 0,
        "duplicates": 0,
        "warnings": [],
    }
    with open(path, encoding="utf-8") as fh:
        for number, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                src, dst = rec["src"], rec["dst"]
            except (ValueError, KeyError, TypeError) as err:
                raise ValueError(
                    f"{os.path.basename(path)} dòng {number}: cần 1 JSON object có 'src' và 'dst'"
                ) from err
            if not isinstance(src, str) or not isinstance(dst, str):
                raise ValueError(
                    f"{os.path.basename(path)} dòng {number}: 'src' và 'dst' phải là chuỗi"
                )
            src_n = normalize_text(src)
            dst_n = normalize_text(dst)
            if not src_n:
                # Src rong ("" hoac chi khoang trang): khong co gi de
                # tra cuu. Neu nap vao bang thi khoa "" se "dich" MOI
                # doan khong co src (merge danh dau done + gan dst
                # rac, adapter dich ca text rong) - loi that do duoc
                # R3-B. Bo qua + dem rieng, khong nap vao bang.
                report["skipped_empty_src"] += 1
                report["warnings"].append(f"{path} dòng {number}: thiếu câu gốc ('src' rỗng), bỏ qua đoạn")  # FIXI-P2 H-6
                continue
            if not dst_n:
                report["skipped_empty"] += 1
                continue
            if dst_n == src_n:
                # Passthrough: chua dich, khong tinh la ban dich (A-110).
                report["passthrough"] += 1
                continue
            if detect_mojibake(dst_n):
                report["mojibake"] += 1
                report["warnings"].append(
                    f"{os.path.basename(path)} dòng {number}: 'dst' vẫn lỗi mã, bỏ qua đoạn"
                )
                continue
            if placeholders(src_n) != placeholders(dst_n):
                report["placeholder_mismatch"] += 1
                report["warnings"].append(
                    f"{os.path.basename(path)} dòng {number}: ký tự giữ chỗ src/dst khác nhau, bỏ qua đoạn"
                )
                continue
            if src_n in table:
                report["duplicates"] += 1
                continue
            table[src_n] = dst_n
            report["loaded"] += 1
    return table, report


def merge_translations(segments_path, translations_path, out_path=None):
    """Ap bang dich vao file segments: doan nao co ban dich hop le thi
    chuyen thanh done (+dst, +provider). Ghi de file segments (an toan
    bang tmp+replace). Tra ve thong ke."""
    table, load_report = load_translations(translations_path)
    records = read_segments(segments_path)
    updated = 0
    for rec in records:
        if rec.get("status") in ("done", "skipped"):
            # "skipped" la doan GIU NGUYEN co chu dich (trang TOC /
            # chi co so, A-10): khong duoc lat thanh done khi src cua
            # no trung voi 1 doan van xuoi co ban dich - lat xong thi
            # ban dich se vao bang (dst != src) va luc rebuild ca trang
            # TOC cung bi dich theo (loi that do duoc R3-B).
            continue
        src_n = normalize_text(rec.get("src", ""))
        if src_n and src_n in table:
            rec["dst"] = table[src_n]
            rec["status"] = "done"
            rec["provider"] = rec.get("provider") or "handoff"
            updated += 1
    out = out_path or segments_path
    _atomic_write_jsonl(out, records)
    total = len(records)
    done = sum(1 for r in records if r.get("status") == "done")
    failed = sum(1 for r in records if r.get("status") == "failed")
    skipped = sum(1 for r in records if r.get("status") == "skipped")
    # Cho dich = phan con lai (nhu progress()): record thieu status
    # hoac status la khong duoc bien mat khoi so lieu.
    pending = total - done - failed - skipped
    return {
        "path": out,
        "total": total,
        "updated": updated,
        "done": done,
        "pending": pending,
        "load": load_report,
    }


def progress(segments_path):
    """Dem tien do trong file segments: (da xong, tong). 'Da xong' gom
    done + skipped (skipped la giu nguyen co chu dich, khong phai thieu)."""
    records = read_segments(segments_path)
    total = len(records)
    done = sum(1 for r in records if r.get("status") in ("done", "skipped"))
    failed = sum(1 for r in records if r.get("status") == "failed")
    skipped = sum(1 for r in records if r.get("status") == "skipped")
    # Cho dich = phan con lai (khong chi dem status == "pending"):
    # record thieu field status hoac status la thi truoc day bien mat
    # khoi ca 3 so (total=2, done=0, pending=0) - tien do bao sai.
    pending = total - done - failed
    return {
        "total": total,
        "done": done,
        "pending": pending,
        "failed": failed,
        "skipped": skipped,
    }


class HandoffTranslator:
    """Adapter dich dung bang tra cuu Handoff, chay tren pipeline giu bo
    cuc binh thuong (``translate_pdf_layout`` goi ``translate_paragraph``).

    - Doan co trong bang -> tra dst trong bang (khong goi provider, khong
      ghi vao Translation Memory cua provider).
    - Doan khong co trong bang: neu co ``fallback`` (Translator that) thi
      dich bang fallback va ghi lai de lan sau khoi dich lai; neu khong co
      fallback thi giu nguyen goc va ghi vao ``missing``.
    - Ket qua cua fallback ma giong het goc (passthrough) thi KHONG ghi
      lai lam ban dich (A-110).
    """

    def __init__(self, table, fallback=None):
        self.table = dict(table or {})
        self.fallback = fallback
        self.stats = {"table_hit": 0, "fallback": 0, "missing": 0}
        self.missing = []  # src goc cua doan chua dich duoc
        self.new_translations = {}  # src chuan hoa -> dst (fallback dich duoc)

    def translate_paragraph(self, text, src, dst, glossary=None, specialty="general"):
        key = normalize_text(text)
        # Khoa "" (text rong) khong bao gio tra bang - bang chuan
        # khong co khoa "" (load_translations da loai src rong), nhung
        # bang truyen tay van co the chua no (loi that R3-B: dich ca
        # text rong thanh ban dich rac).
        if key and key in self.table:
            self.stats["table_hit"] += 1
            return self.table[key]
        if self.fallback is not None:
            if hasattr(self.fallback, "translate_paragraph"):
                out = self.fallback.translate_paragraph(text, src, dst, glossary, specialty)
            else:
                out = self.fallback.translate_text(text, src, dst, glossary, specialty)
            self.stats["fallback"] += 1
            if normalize_text(out) and normalize_text(out) != key:
                self.new_translations[key] = normalize_text(out)
            else:
                self.missing.append(text)
            return out
        self.stats["missing"] += 1
        self.missing.append(text)
        return text

    def translate_text(self, text, src, dst, glossary=None, specialty="general", progress=None):
        parts = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
        out = []
        for i, para in enumerate(parts):
            if not _has_letter(para):
                out.append(para)
            else:
                out.append(self.translate_paragraph(para, src, dst, glossary, specialty))
            if progress:
                progress(i + 1, len(parts))
        return "\n\n".join(out)

    def export_new_translations(self, path):
        """Ghi cac ban dich moi do fallback dich duoc ra JSONL (de ghep
        vao file segments o lan sau). Tra ve so record da ghi."""
        records = [
            {
                "page": 0,
                "block_id": "",
                "src": src,
                "dst": dst,
                "status": "done",
                "provider": "provider",
            }
            for src, dst in self.new_translations.items()
        ]
        if records:
            _atomic_write_jsonl(path, records)
        return len(records)


def create_handoff(pdf_path, segments_path, pages=None):
    """Buoc 1: trich doan tu PDF ra file JSONL. Tra ve thong ke."""
    return emit_segments(pdf_path, segments_path, pages=pages)


def resume(
    pdf_path,
    segments_path,
    translations_path,
    dst_path,
    translator=None,
    opts=None,
    missing_path=None,
):
    """Buoc 3: ghep lai PDF tu file segments (+ file dich ngoai neu co).

    - Ghep translations vao segments truoc (neu co file dich).
    - Rebuild PDF bang translate_pdf_layout + HandoffTranslator (toan bo
      bao ve bo cuc/A-05/A-11 van ap dung).
    - Sau rebuild: ghi cac ban dich moi do fallback dich duoc vao file
      segments, viet file still-missing.jsonl (cat ngan file cu).
    Tra ve bao cao gom bao cao PDF + muc "handoff".
    """
    if translate_pdf_layout is None:
        raise PDFError("Khong nap duoc pdf_translate de rebuild PDF")
    opts = dict(opts or {})
    opts.setdefault("dst_lang", "vi")
    opts.setdefault("src_lang", "auto")
    if translations_path:
        merge_translations(segments_path, translations_path)
    table, load_report = load_translations(segments_path)
    adapter = HandoffTranslator(table, fallback=translator)
    report = translate_pdf_layout(pdf_path, dst_path, adapter, opts)
    # Ghi ban dich moi vao segments de lan sau khoi dich lai.
    if adapter.new_translations:
        tmp_new = segments_path + ".new.jsonl"
        adapter.export_new_translations(tmp_new)
        merge_translations(segments_path, tmp_new)
        try:
            os.remove(tmp_new)
        except OSError:
            pass
    # File doan van thieu (cat ngan file cu, A-110).
    if missing_path is None:
        stem = os.path.splitext(segments_path)[0]
        missing_path = stem + "-missing.jsonl"
    records = read_segments(segments_path)
    missing = [r for r in records if r.get("status") == "pending"]
    _atomic_write_jsonl(missing_path, missing)
    prog = progress(segments_path)
    report["handoff"] = {
        "total": prog["total"],
        "done": prog["done"],
        "pending": prog["pending"],
        "from_table": adapter.stats["table_hit"],
        "from_provider": adapter.stats["fallback"],
        "missing": adapter.stats["missing"],
        "still_missing_file": missing_path,
        "still_missing": len(missing),
        "load": load_report,
    }
    return report


def _cmd_extract(args):
    stats = create_handoff(args.pdf, args.out, pages=args.pages)
    print(
        f"Da trich {stats['total']} doan ({stats['pending']} cho dich, "
        f"{stats['skipped']} giu nguyen) -> {stats['path']}"
    )
    return 0


def _cmd_progress(args):
    prog = progress(args.segments)
    print(
        f"Tien do: {prog['done']}/{prog['total']} doan xong "
        f"(cho dich {prog['pending']}, loi {prog['failed']}, "
        f"giu nguyen {prog['skipped']})"
    )
    return 0


def _cmd_merge(args):
    stats = merge_translations(args.segments, args.translations, args.out)
    print(
        f"Da ghep {stats['updated']} doan moi; hien {stats['done']}/"
        f"{stats['total']} xong, con {stats['pending']} cho dich"
    )
    return 0


def _cmd_resume(args):
    from .config import DEFAULT_SETTINGS
    from .translator import Translator

    settings = dict(DEFAULT_SETTINGS)
    settings["dst_lang"] = args.dst_lang
    settings["src_lang"] = args.src_lang
    translator = Translator(settings)
    opts = {"dst_lang": args.dst_lang, "src_lang": args.src_lang}
    report = resume(
        args.pdf,
        args.segments,
        args.translations,
        args.out,
        translator=translator,
        opts=opts,
        missing_path=args.missing,
    )
    h = report.get("handoff", {})
    print(
        f"Xong: {h['done']}/{h['total']} doan (tu bang {h['from_table']}, "
        f"tu provider {h['from_provider']}, thieu {h['missing']}). "
        f"Con {h['still_missing']} doan trong {h['still_missing_file']}"
    )
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="handoff",
        description="Handoff JSONL thi diem (A-30): trich doan, dich ngoai, ghep lai PDF.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("extract", help="trich doan tu PDF ra JSONL")
    p.add_argument("pdf")
    p.add_argument("out")
    p.add_argument(
        "--pages",
        type=int,
        nargs="*",
        default=None,
        help="chi trich cac trang nay (vd: --pages 1 2 3)",
    )
    p.set_defaults(func=_cmd_extract)

    p = sub.add_parser("progress", help="xem tien do file segments")
    p.add_argument("segments")
    p.set_defaults(func=_cmd_progress)

    p = sub.add_parser("merge", help="ghep file dich vao file segments")
    p.add_argument("segments")
    p.add_argument("translations")
    p.add_argument("--out", default=None)
    p.set_defaults(func=_cmd_merge)

    p = sub.add_parser("resume", help="ghep lai PDF tu file segments")
    p.add_argument("pdf")
    p.add_argument("segments")
    p.add_argument("--translations", default=None)
    p.add_argument("--out", default=None, help="file PDF dich (mac dinh theo quy uoc)")
    p.add_argument("--dst-lang", default="vi")
    p.add_argument("--src-lang", default="auto")
    p.add_argument("--missing", default=None)
    p.set_defaults(func=_cmd_resume)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
