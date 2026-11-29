#!/bin/bash
# Full suite v1.6.6 consolidation — Bước 6. Chạy TUẦN TỰ, OMP_THREAD_LIMIT=1.
# GUI suites dưới xvfb-run. Mỗi suite bọc timeout. Ghi kết quả ra /tmp/step6-full.log
cd ~/workspace/SachDichPro || exit 1
export OMP_THREAD_LIMIT=1
V=~/workspace/.venv-test/bin/python
LOG=/tmp/step6-full.log
: > "$LOG"
run() { # $1=name $2=cmd...
  local name="$1"; shift
  echo "=== $name ===" | tee -a "$LOG"
  timeout 280 "$@" >> "$LOG" 2>&1
  echo "[$name] exit=$?" | tee -a "$LOG"
}
run logic $V -u tests/test_logic.py
run layout $V -u tests/test_layout.py
run office $V -u tests/test_office.py
run audit_fixes $V -u tests/test_audit_fixes.py
run audit3 $V -u tests/test_audit3.py
run audit_round3 $V -u tests/test_audit_round3.py
run rtl $V -u tests/test_rtl.py
run apply_errors $V -u tests/test_apply_errors.py
run apply_export $V -u tests/test_apply_export.py
run export_layout $V -u tests/test_export_layout.py
run e2e $V -u tests/test_e2e.py
run ocr_real $V -u tests/test_ocr_real.py
run real_world $V -u tests/test_real_world.py
run apply_packaging $V -u tests/test_apply_packaging.py
run providers $V -u tests/test_providers.py
run handoff $V -u tests/test_handoff.py
run qa_sheet $V -u tests/test_qa_sheet.py
run apply_project_vocab $V -u tests/test_apply_project_vocab.py
run google_browser $V -u tests/test_google_browser.py
echo "=== GUI (Xvfb) ===" | tee -a "$LOG"
timeout 280 xvfb-run -a -s "-screen 0 1280x1000x24" $V -u tests/test_i18n.py >> "$LOG" 2>&1
echo "[i18n-xvfb] exit=$?" | tee -a "$LOG"
timeout 280 xvfb-run -a -s "-screen 0 1280x1000x24" $V -u tests/test_apply_ui.py >> "$LOG" 2>&1
echo "[apply_ui-xvfb] exit=$?" | tee -a "$LOG"
echo "=== ruff + pip check ===" | tee -a "$LOG"
$V -m ruff check app tests >> "$LOG" 2>&1; echo "[ruff] exit=$?" | tee -a "$LOG"
$V -m pip check >> "$LOG" 2>&1; echo "[pip-check] exit=$?" | tee -a "$LOG"
grep -E "PASSED|FAILED|TONG|TAT CA|exit=" "$LOG"
