"""wintest: thu nha cung cap dich THAT tu IP cua runner Windows (ghi trung thuc).

python wintest/providers_probe.py <out.json>

Goi truc tiep ham cua app (_google_translate = translate.google.com/m; MyMemory
da bo hoan toan - N4 2026-11-24) voi 5 cau y khoa en->vi va
1 cau vi->en. Lich su: moi cau 1 lan, cach nhau 2 s (giong nguoi dung, khong
ban don dap). Ghi: thanh cong / HTTP 429 / trang xac minh / loi khac + giay.
Google tu IP runner (trung tam du lieu) thuong bi 429 hoac /sorry - day la
KET QUA, khong phai loi script; may nha nguoi dung cung bi 429 (da do
2026-11-23) nen duong binh thuong cua ho la cua so trinh duyet.
Script luon exit 0 tru khi khong import duoc app.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from app import translator as T  # noqa: E402

CASES = [
    ("en", "vi", "Heart failure is a common clinical syndrome."),
    ("en", "vi", "The patient received 5 mg of amlodipine once daily."),
    ("en", "vi", "Blood pressure was 140/90 mmHg at the first visit."),
    ("en", "vi", "Clinical immunology"),
    ("en", "vi", "Renal clearance decreases with age."),
    ("vi", "en", "Bệnh nhân được điều trị bằng kháng sinh trong 7 ngày."),
]


def classify(e):
    n = type(e).__name__
    s = str(e)
    if isinstance(e, T.RateLimitedError) or "429" in s:
        return "http_429"
    if "Verification" in n or "xác minh" in s or "CAPTCHA" in s:
        return "verification_page"
    if "Quota" in n:
        return "quota"
    return "error"


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "providers_probe.json"
    res = {"google_m": []}
    for name, fn in (("google_m", lambda t, s, d: T._google_translate(t, s, d)),):
        for src, dst, text in CASES:
            t0 = time.time()
            row = {"src": src, "dst": dst, "text": text}
            try:
                row["result"] = fn(text, src, dst)
                row["status"] = "ok"
            except Exception as e:  # noqa: BLE001 - ghi lai moi loai loi
                row["status"] = classify(e)
                row["error"] = f"{type(e).__name__}: {e}"[:300]
            row["sec"] = round(time.time() - t0, 2)
            res[name].append(row)
            print(name, row["status"], row.get("result", row.get("error")))
            if row["status"] in ("http_429", "quota", "verification_page"):
                # Bi chan/het han muc = dung han nha cung cap nay (khong goi don).
                row["stopped_provider"] = True
                break
            time.sleep(2)
    res["summary"] = {k: {s: sum(1 for r in v if r["status"] == s) for s in {r["status"] for r in v}}
                      for k, v in res.items() if isinstance(v, list)}
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps(res["summary"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
