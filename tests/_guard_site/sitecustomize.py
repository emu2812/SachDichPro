"""Tu cai chan mo cua so ngoai (tests/_no_open.py) vao MOI tien trinh Python con
cua bo test (PYTHONPATH do tests/_no_open.py dat). Khong anh huong app that."""
import os
import sys

_tests = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.environ.get("SACHDICH_TEST_NO_OPEN") == "1":
    if _tests not in sys.path:
        sys.path.append(_tests)
    try:
        import _no_open  # noqa: F401
    except Exception as e:  # noqa: BLE001
        print(f"[NO_OPEN] sitecustomize failed: {e!r}", file=sys.stderr)
