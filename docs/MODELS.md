# SachDich Pro — offline translation models / Mô hình dịch offline

**Tiếng Việt** · [English](#english)

Tài liệu này mô tả các gói mô hình dịch offline. Các file mô
hình (hàng trăm MB) **không nằm trong git**: chúng là tài sản (asset) của
Release `models-v1`, do workflow `publish-models.yml` tạo trên máy chủ GitHub
từ nguồn gốc công khai, ghim theo commit + SHA-256.

Ứng dụng [SachDich Pro](https://github.com/nhl00000000/SachDichPro) (AGPL-3.0, miễn
phí) tải các gói này **khi người dùng bấm tải** trong app (Cài đặt → Dịch
offline): tải tiếp được khi đứt mạng, đối chiếu SHA-256 đã biên dịch sẵn trong
app (`app/model_pins.py`) — file sai 1 byte bị từ chối. Release `models-v1` là
**prerelease** và **không phải "latest"**, nên trình tự cập nhật của app không
bao giờ nhầm nó là một bản app.

| Gói (id) | Cặp | Mô hình | Kích thước | Giấy phép | Nguồn gốc (ghim) | SHA-256 asset |
|---|---|---|---|---|---|---|
| `vinai_en_vi` | Anh → Việt | VinAI Translate v2, CTranslate2 int8 | model.bin 432.069.826 B (+ 2,5 MB) | AGPL-3.0 | [vinai/vinai-translate-en2vi-v2](https://huggingface.co/vinai/vinai-translate-en2vi-v2) @ `82f8c91bd22e82085186b45a8a76373f5a79f667` | _(điền sau lần chạy đầu)_ |
| `vinai_vi_en` | Việt → Anh | VinAI Translate v2, CTranslate2 int8 | model.bin 432.069.826 B (+ 2,5 MB) | AGPL-3.0 | [vinai/vinai-translate-vi2en-v2](https://huggingface.co/vinai/vinai-translate-vi2en-v2) @ `ae7baa85da07dbe8e23ac26a9f5ef560c17e2138` | _(điền sau lần chạy đầu)_ |
| `argos_en_vi` | Anh → Việt | Argos Translate 1.9 (OPUS-MT) | gói gốc 67.770.159 B | CC-BY-4.0 | `translate-en_vi-1_9.argosmodel`, SHA-256 `86957101aa4099aa9a1a7492e41987d938d3cf0fdaf4fb684c0797a9d567dd16` | _(điền sau lần chạy đầu)_ |
| `argos_vi_en` | Việt → Anh | Argos Translate 1.9 (OPUS-MT) | gói gốc 65.895.840 B | CC-BY-4.0 | `translate-vi_en-1_9.argosmodel`, SHA-256 `ebd51b7189b13eccb9238a5777de1d343008c4c05284a8b89610242364433953` | _(điền sau lần chạy đầu)_ |

M2M100 1.2B (MIT, Meta AI) và các cặp OPUS-MT khác được app tải thẳng từ nguồn
gốc công khai (Hugging Face / Helsinki-NLP, ghim SHA-256), không phát hành lại ở đây.

Mô hình VinAI được chuyển sang CTranslate2 int8 trên runner bằng
`scripts/fetch_vinai.py --strict`: mọi file nguồn Hugging Face đều ghim SHA-256,
và `model.bin` kết quả **phải trùng từng byte** giá trị đã đo (chuyển đổi
CTranslate2 là tất định), không trùng thì không phát hành. Mỗi asset là 1 ZIP;
file lớn hơn 1,9 GB được chia thành `<asset>.partNN` (giới hạn GitHub 2 GB/asset),
app tải từng phần rồi ghép và kiểm SHA-256 từng phần lẫn cả file.

`models-manifest.json` (asset của Release) liệt kê: id, tên asset, cặp, kích thước,
SHA-256, các phần, SHA-256 từng file bên trong, giấy phép, nguồn gốc + commit.

Ghi công đầy đủ: [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md), văn bản giấy
phép: [LICENSES/](../LICENSES/).

---

## English

This document describes the offline translation model packages. Model
files are **not in git**: they are assets of the `models-v1` Release, built on a
GitHub runner by `publish-models.yml` from public upstream sources pinned by
commit and SHA-256.

The free [SachDich Pro](https://github.com/nhl00000000/SachDichPro) app (AGPL-3.0)
downloads a package only when the user asks for it (Settings → offline
translation), resumes interrupted downloads and checks every file against the
SHA-256 values compiled into the app (`app/model_pins.py`). The `models-v1`
release is a **prerelease** and is **not marked latest**, so the app's updater
can never mistake it for an app release.

See the table above for each package, its language pair, size, licence and
pinned upstream; the SHA-256 column is filled in after the first workflow run.
M2M100 1.2B (MIT) and the other OPUS-MT pairs are downloaded by the app directly
from their public upstreams and are not redistributed here.

VinAI models are converted to CTranslate2 int8 on the runner with
`scripts/fetch_vinai.py --strict`; every upstream file is SHA-256 pinned and the
resulting `model.bin` must be byte-identical to the measured value, otherwise
nothing is published. Files above 1.9 GB are split into `<asset>.partNN` parts
(GitHub's 2 GB per-asset limit); the app verifies each part and the joined file.

Attribution: [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md); licence texts:
[LICENSES/](../LICENSES/). The pipeline scripts in this repository are AGPL-3.0,
like SachDich Pro.
