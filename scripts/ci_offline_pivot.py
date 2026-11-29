"""CI: chung minh dich OFFLINE cho cap KHONG dong goi san (vd tieng Nhat).

Chay tren may co mang binh thuong (runner Windows cua GitHub):
  1. tai goi ja->en va en->ja bang CHINH bo tai cua app
     (offline_mt.download_pair: chinh thuc -> IPFS -> OPUS-MT Helsinki,
     kiem kich thuoc / SHA-256 / CRC truoc khi cai)
  2. dich THAT doan y khoa tieng Nhat ja->en->vi va vi->en->ja (di vong
     qua tieng Anh, tu dien y khoa ap o chang en->vi)
  3. kiem: so lieu / lieu / ma ICD giu nguyen 100%, khong con ma che,
     ban dich khong rong; ghi ket qua tho ra file JSON.

Ma thoat (v1.6.6 gate):
  0 = DAT: tai duoc goi + moi ban dich hoac (a) qua cong kiem tra va du so/ma,
      hoac (b) bi cong offline_quality TU CHOI (hanh vi an toan dung cua app:
      block nam lai hang doi dich online, khong bao gio thanh ban cuoi).
      Dung --require-quality de (b) cung tinh la KHONG DAT.
  1 = KHONG DAT (chan phat hanh): goi tai ve SAI toan ven (SHA-256 / kich
      thuoc / ZIP hong), ban dich DUOC CHAP NHAN nhung mat so/ma, hoac loi
      bat ngo (crash).
  3 = KHONG TOI DUOC NGUON TAI (moi nguon chi loi mang: ket noi, timeout,
      SSL, HTTP 403/429/5xx - vd Cloudflare chan IP datacenter). Khong phai
      loi app; workflow ghi canh bao ro rang, khong chan phat hanh.
Khong bao gio sua file nao ngoai thu muc goi offline cua app va file --out.

Chay:  python scripts/ci_offline_pivot.py --out ci_offline_pivot.json
"""

import argparse
import json
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import offline_mt as om  # noqa: E402
from app import offline_quality as oq  # noqa: E402
from app.medical import MEDICAL_GLOSSARY  # noqa: E402

JA_TEXT = (
    "心不全は世界で6400万人以上が罹患している。"
    "アモキシシリンの通常の開始用量は500mgを1日3回、7日間である。"
    "クレアチニンクリアランスが30 mL/min未満の患者には12時間ごとに250 mgを投与する。"
    "高血圧(ICD-10 I10)は脳卒中のリスクを高める。"
)
VI_TEXT = (
    "Suy tim ảnh hưởng đến hơn 64 triệu người trên thế giới. "
    "Liều khởi đầu thường dùng của amoxicillin là 500 mg, ngày uống ba lần trong 7 ngày. "
    "Bệnh nhân có độ thanh thải creatinin dưới 30 mL/phút nên dùng 250 mg mỗi 12 giờ. "
    "Tăng huyết áp (ICD-10 I10) làm tăng nguy cơ đột quỵ."
)
# So / ma bat buoc giu nguyen trong ban dich (kiem tren chuoi, khong qua mo hinh)
JA_MUST = ("500", "250", "30", "12", "I10")
VI_MUST = ("64", "500", "7", "30", "250", "12", "I10")


def _must_missing(out, must):
    return [
        m for m in must if not re.search(r"(?<![0-9A-Za-z])" + re.escape(m) + r"(?![0-9])", out)
    ]


# Loi MANG (khong toi duoc nguon) - khac han loi TOAN VEN (SHA/kich thuoc/
# ZIP hong) la loi phai chan phat hanh. Chuoi khop voi _fetch() trong
# app/offline_mt.py (DownloadSourceError "HTTP <ma>" / "<TenLoi>: ...").
_NET_ERR = re.compile(
    r"(HTTP (403|408|425|429|5\d\d)\b|ConnectionError|ConnectTimeout|ReadTimeout|"
    r"Timeout|SSLError|ProxyError|ChunkedEncodingError|NameResolution|"
    r"Max retries exceeded|tải chưa đủ)"
)


def classify_download_error(exc):
    """'network' khi MOI nguon da thu chi loi mang; nguoc lai 'integrity'
    (co it nhat 1 nguon tai ve duoc nhung sai SHA/kich thuoc/ZIP...) hoac
    'other' (khong co danh sach nguon - vd chua co goi cho cap nay)."""
    tried = list(getattr(exc, "tried", None) or [])
    if not tried:
        return "other"
    return "network" if all(_NET_ERR.search(t) for t in tried) else "integrity"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="ci_offline_pivot.json")
    ap.add_argument("--pairs", default="ja_en,en_ja")
    ap.add_argument(
        "--require-quality",
        action="store_true",
        help="ban dich bi cong chat luong tu choi cung tinh KHONG DAT",
    )
    a = ap.parse_args(argv)
    report = {"user_agent": om.user_agent(), "downloads": {}, "runs": []}
    ok = True
    net_only = True  # moi loi tai deu la loi mang?
    for pair in a.pairs.split(","):
        fc, tc = pair.split("_")
        t0 = time.time()
        try:
            path = om.find_model(fc, tc) or om.download_pair(fc, tc)
            report["downloads"][pair] = {
                "ok": True,
                "path": path,
                "seconds": round(time.time() - t0, 1),
            }
        except Exception as e:  # noqa: BLE001
            kind = classify_download_error(e)
            report["downloads"][pair] = {
                "ok": False,
                "kind": kind,
                "tried": list(getattr(e, "tried", None) or []),
                "error": str(e)[:600],
            }
            ok = False
            net_only = net_only and kind == "network"
    if not ok:
        report["ok"] = False
        report["outcome"] = "network_unreachable" if net_only else "download_failed"
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
        print(json.dumps(report, ensure_ascii=True, indent=1))
        if net_only:
            print(
                "KHONG TOI DUOC NGUON TAI (chi loi mang o moi nguon) - "
                "khong phai loi app, khong ket luan duoc chat luong"
            )
            return 3
        print("KHONG DAT: tai goi loi khong phai do mang (toan ven/khac)")
        return 1
    if ok:
        terms = {k.lower(): v for k, v in MEDICAL_GLOSSARY.items()}
        for name, text, src, dst, must in (
            ("ja->en->vi", JA_TEXT, "ja", "vi", JA_MUST),
            ("vi->en->ja", VI_TEXT, "vi", "ja", VI_MUST),
        ):
            t0 = time.time()
            try:
                out = om.translate(text, src, dst, terms=terms, allow_download=False)
                # CUNG cong kiem tra voi app (offline_quality.validate):
                # so + thang so, so+don vi, ma, ma che lot, URL/rac, he chu,
                # do dai, lap. Bo kiem cu (chi tim chuoi so) da de lot
                # "250 インチ" + URL oricon (do that 22/11/2026).
                probs = oq.validate(text, out, src, dst)
                miss = _must_missing(out, must)
                run_ok = bool(out.strip()) and not probs and not miss
                report["runs"].append(
                    {
                        "name": name,
                        "route": om.route(src, dst),
                        "seconds": round(time.time() - t0, 2),
                        "input": text,
                        "output": out,
                        "problems": probs,
                        "missing_numbers_codes": miss,
                        "verdict": "accepted" if run_ok else "ACCEPTED_BUT_WRONG",
                        "ok": run_ok,
                    }
                )
                ok = ok and run_ok
            except om.OfflineQualityError as e:
                # App tu choi ban dich (dung hanh vi an toan) - nhung CI phai
                # bao KHONG DAT: cap nay chua dich offline duoc dat chuan.
                report["runs"].append(
                    {
                        "name": name,
                        "route": om.route(src, dst),
                        "seconds": round(time.time() - t0, 2),
                        "input": text,
                        "rejected_output": e.output,
                        "problems": e.problems,
                        "verdict": "rejected_by_gate",
                        "ok": not a.require_quality,
                    }
                )
                ok = ok and not a.require_quality
            except Exception as e:  # noqa: BLE001
                report["runs"].append({"name": name, "ok": False, "error": str(e)[:600]})
                ok = False
    report["ok"] = ok
    report["outcome"] = "pass" if ok else "fail"
    rej = [r["name"] for r in report["runs"] if r.get("verdict") == "rejected_by_gate"]
    if rej:
        report["note"] = (
            "Cong chat luong offline TU CHOI: " + ", ".join(rej) + " -> cap nay "
            "trong app se dich lai online (khong bao gio thanh ban cuoi)."
        )
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print(json.dumps(report, ensure_ascii=True, indent=1))
    print("DAT" if ok else "KHONG DAT")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
