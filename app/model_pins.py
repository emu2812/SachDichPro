"""Ghim SHA-256 cho mo hinh dich offline tai tu kho CONG KHAI
nhl00000000/SachDichPro (Release RIENG tag models-v1, prerelease, khong "latest";
quyet dinh 2026-11-25: kho chinh da PUBLIC -> khong can kho mo hinh rieng).

FILE NAY DUOC SINH bang:  python scripts/pin_models.py <models-manifest.json>
(doc manifest do workflow publish-models.yml tao tren runner, doi chieu ghim
cua nguon goc, ghi lai file nay). KHONG sua tay.

Quy tac an toan (N5, 2026-11-24): asset co "sha256": None = CHUA GHIM -> app
TU CHOI tai tu kho nay (khong bao gio chap nhan file khong ghim) va dung nguon
cong khai da ghim khac (Hugging Face / Helsinki-NLP / chi muc Argos).
"""

# NOI DUY NHAT dat nguon tai (doi 1 dong nay neu quyet dinh khac):
#   DANG DUNG: kho chinh PUBLIC https://github.com/nhl00000000/SachDichPro/releases/download/models-v1/
#   (du phong neu sau nay can: kho rieng https://github.com/nhl00000000/SachDichPro-models/...)
# Tag "models-v1" KHONG BAO GIO trung tag ban app (vX.Y.Z); release mo hinh
# danh dau prerelease + make_latest=false de /releases/latest (updater) khong
# bao gio tra ve no. scripts/pin_models.py --base <url> ghi lai dong nay.
MODELS_RELEASE_BASE = "https://github.com/nhl00000000/SachDichPro/releases/download/models-v1/"
MODELS_TAG = "models-v1"
MANIFEST_NAME = "models-manifest.json"

# id goi -> asset trong Release. "parts": file > 1,9 GB duoc chia phan
# (<asset>.part01, ...); moi phan ghim rieng + ghim ca file ghep.
# "files": kich thuoc + SHA-256 tung file SAU khi giai nen (bien lai cai dat).
PINS = {
    "vinai_en_vi": {"asset": "sdp-vinai_en_vi-ct2-int8.zip", "size": None, "sha256": None, "parts": [], "files": {}},
    "vinai_vi_en": {"asset": "sdp-vinai_vi_en-ct2-int8.zip", "size": None, "sha256": None, "parts": [], "files": {}},
    "argos_en_vi": {"asset": "sdp-argos_en_vi-1_9.zip", "size": None, "sha256": None, "parts": [], "files": {}},
    "argos_vi_en": {"asset": "sdp-argos_vi_en-1_9.zip", "size": None, "sha256": None, "parts": [], "files": {}},
}
