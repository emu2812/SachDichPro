"""V168-NEXT-1 (d): duong dan du lieu test chay DUOC CA tren PC Windows cua user lan VM (truoc day nhieu bo test chi co
duong dan VM /home/hatch/... va /usr/share/fonts/... -> tren PC rot vi MOI TRUONG, khong phai vi app).
Thu tu tim: bien moi truong (neu co) -> cac thu muc ung vien (VM, roi PC C:\\SachDichTest\\...) -> tra ung vien dau tien
(test tu bao loi ro rang neu khong co). Chi dung cho TEST; app khong import file nay."""
import os

_HOME = os.path.expanduser("~")
PC_TESTDATA = os.environ.get("SD_TESTDATA") or r"C:\SachDichTest\testdata"


def first(*cands):
    """Ung vien dau tien TON TAI (bo qua None/''); khong co -> ung vien dau tien khac rong (de test bao loi ro)."""
    cs = [c for c in cands if c]
    for c in cs:
        if os.path.exists(c):
            return c
    return cs[0] if cs else ""


def font(name):
    """Font DejaVu dung de VE anh test (do do tren VM bang DejaVu): VM /usr/share/fonts/..., PC <testdata>\\fonts."""
    return first(os.environ.get("SD_TEST_FONTS") and os.path.join(os.environ["SD_TEST_FONTS"], name),
                 os.path.join("/usr/share/fonts/truetype/dejavu", name),
                 os.path.join(PC_TESTDATA, "fonts", name),
                 os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "fonts", name))


def glens(env="GLENS_DIR"):
    return first(os.environ.get(env),
                 os.path.join(_HOME, "workspace/goals/windows-book-translation-app-with-ocr/hidden_files/glens"),
                 r"C:\SachDichTest\fixf9\glens_min")


def rp10():
    return first(os.environ.get("SD_RP10"), "/home/hatch/workspace/v166-gate/fix45/final/RELEASE/REPLAYF10/rp10",
                 r"C:\SachDichTest\fixf9\rp10")


def eyeball(env="FIXEYE_EYE"):
    return first(os.environ.get(env), "/home/hatch/workspace/v166-gate/fix45/final/RELEASE/eyeball",
                 r"C:\SachDichTest\XEM_KET_QUA")


def b1c():
    return first(os.environ.get("RS_B1"), os.path.join(_HOME, "workspace/SachDichPro-168/lens_pc_b1c/out"),
                 os.path.join(PC_TESTDATA, "lens_pc_b1c", "out"))


def tesseract(env="TESS_CMD"):
    import shutil

    return first(os.environ.get(env), os.path.join(_HOME, "workspace/glens_tess/tesseract"),
                 os.environ.get("TESSERACT_CMD"), shutil.which("tesseract") or "",
                 r"C:\SachDichTest\tesseract\tesseract.exe")
