"""wintest: gom moi wintest_out/*/stage.json -> SUMMARY.md (+ summary.json).

python wintest/summarize.py wintest_out
Exit 1 neu co stage rc != 0 (job hien do) - artifact van duoc tai len.
"""
import glob
import json
import os
import sys


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "wintest_out"
    rows = []
    for p in sorted(glob.glob(os.path.join(root, "*", "stage.json"))):
        try:
            rows.append(json.load(open(p, encoding="utf-8")))
        except (OSError, ValueError) as e:
            rows.append({"stage": os.path.basename(os.path.dirname(p)), "rc": "?", "log_tail": str(e)})
    mach = {}
    try:
        mach = json.load(open(os.path.join(root, "machine.json"), encoding="utf-8-sig"))
    except (OSError, ValueError):
        pass
    bad = [r for r in rows if r.get("rc") != 0]
    lines = ["# wintest - tong hop", "", "May: `" + json.dumps(mach, ensure_ascii=False)[:600] + "`", "",
             f"Stage: {len(rows)} | that bai: {len(bad)}", "",
             "| stage | rc | giay | RAM dinh MB | CPU ghim | dong cuoi log |", "|---|---|---|---|---|---|"]
    for r in rows:
        tail = (r.get("log_tail") or "").strip().splitlines()
        last = tail[-1][:160].replace("|", "/") if tail else ""
        # TRIAGE2: real_chain_* ket thuc som vi app CHO Google (dung thiet ke) -> hien SKIP ro rang
        skip = next((ln.split(":")[0].strip() for ln in tail if ln.startswith("SKIP-google-")), "")
        if skip:
            last = skip + " - " + last
        lines.append(f"| {r.get('stage')} | {r.get('rc')}{' ' + skip if skip else ''}"
                     f"{' TIMEOUT' if r.get('timed_out') else ''} | {r.get('sec')} | "
                     f"{r.get('peak_rss_mb')} | {r.get('affinity_cpus') or '-'} | {last} |")
    md = "\n".join(lines) + "\n"
    open(os.path.join(root, "SUMMARY.md"), "w", encoding="utf-8").write(md)
    json.dump(rows, open(os.path.join(root, "summary.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(md)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(md)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
