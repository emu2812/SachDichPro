# Third-party notices — SachDich Pro

SachDich Pro is licensed under the GNU Affero General Public License v3.0
(see `LICENSE`). This file lists code and models from other projects that are
included in, or ported into, SachDich Pro, with their licences.

## Code ported from other projects

### VI-Translate
- Project: https://github.com/breslee1707/VI-Translate (commit `92235db`)
- Author/maintainer: Lê Ngọc Gia Huy (huyg.ai)
- Licence: GNU AGPL-3.0 (same licence as SachDich Pro)
- VI-Translate's `pdf2zh/` directory is itself a fork of PDFMathTranslate
  1.9.11 (below) and uses BabelDOC 0.2.33 assets (below).
- Ported into SachDich Pro on 2026-11-24 (fix45), each file marked with the
  header "Ported from VI-Translate (breslee1707/VI-Translate, commit 92235db,
  AGPL-3.0), itself derived from PDFMathTranslate 1.9.11 — modified for
  SachDich Pro on 2026-11-24":
  - `app/ocr_inpaint.py` — from `pdf2zh/ocr.py`: `OcrLine`, `_local_ink_mask`,
    `_residual_ink_fraction`, the final mask dilation + `cv2.inpaint`
    (Navier-Stokes) step and `MAX_RESIDUAL_INK` (glyph-shaped erase of scanned
    text instead of a flat rectangle).
  - `app/google_browser.py` — `page_verdict()` from `pdf2zh/google_browser.py`
    (accept only the result of the current query; any other page state is
    "loading").
  - `app/google_batch.py` — from `pdf2zh/translator.py`: `RequestPace`,
    `BatchMismatchError`, `result_lines`, and `GoogleTranslator`'s
    `translate_many` / `_batches` / `_translate_batch` / `_translate_joined`
    batching (a page's segments in as few Google requests as possible), and
    `OutageBackoff` (network outage / HTTP 5xx: shared pause 5 -> 10 -> 20 ->
    40 -> 60 s, patience 120 s, one probe request per pause) with the outage
    half of `GoogleTranslator._fetch`.
  - `app/profile_lock.py` — `ProfileLock` from `pdf2zh/installed_browser.py`
    (one app instance owns the dedicated browser profile: `msvcrt.locking`
    LK_NBLCK on Windows, `fcntl.flock` elsewhere; lock file `sachdich.lock`).
    SachDich Pro adds the owner PID record, stale-lock detection and, in
    `app/system_browser.py`, attaching a second instance to the running
    browser instead of refusing.
  - `app/system_browser.py` — start-up steps from
    `pdf2zh/installed_browser.py` `InstalledBrowserWindow.start()`/`navigate()`
    and `Protocol`: `--disable-background-mode`,
    `--disable-session-crashed-bubble`, choose only a tab that has a window
    (`Browser.getWindowForTarget`, up to 5 s), `Browser.setDownloadBehavior`
    deny, a `Runtime.evaluate` probe at start, `errorText` read on navigate,
    and debugging connections limited to the local machine.
  - `tests/test_vi_backoff_lock.py` — outage, profile-lock and start-up cases
    modelled on VI-Translate's `tests/test_service_outage.py` and
    `tests/test_installed_browser.py`.
  - `app/translator.py` (fix45, 2026-11-24 evening) — from
    `pdf2zh/translator.py`: `SegmentRejectedError`, `ServiceUnavailableError`,
    `InvalidResponseError` and the unretryable-error set (43-105),
    `GLITCH_ATTEMPTS` + `_retrying` (529, 711-728; as `google_retrying`),
    the `Retry-After` delta-seconds / HTTP-date parsing of
    `NetworkBlock.refused` (244-255; as `parse_retry_after_header`, Google
    cooldown floor 600 s), `NUMBER_ABBREVIATION_PATTERN` +
    `normalise_number_abbreviation` (430-445, verbatim), the 5000-byte
    percent-encoded query limit (`BATCH_QUERY_BYTES`, applied to single
    segments too, split at sentence/word boundaries), the browser transport's
    own in-memory block (`self.block = NetworkBlock()`, 577-579; as
    `Translator.browser_block`), `pace.turn()` around every Google request of
    `_fetch` (as `_paced`) and no `translate_delay` for Google; from
    `pdf2zh/installed_browser.py` `start_installed_browser` (351-364): the
    30 s total start-up budget across browser candidates
    (`BROWSER_STARTUP_BUDGET`, `_cap_browser_start`).
  - `tests/test_vi_translator_port.py` — cases for the items above;
    `NumberAbbreviationTests`, `RequestRetryTests` and
    `GoogleSegmentLengthTests` adapted from VI-Translate's
    `tests/test_handoff_translator.py` / `tests/test_service_outage.py`.
  - `tests/test_google_batch.py` — B-section cases adapted from VI-Translate's
    `tests/test_google_batching.py`.
  - `app/vi_formula_rules.py` — `formula_regions()`, `_rect`, `_inside_any`
    and the patterns `MATH_OPERATOR_PATTERN`, `PROSE_WORD_PATTERN`,
    `MATH_FUNCTION_PATTERN`, `STACKED_TOKEN_PATTERN` from `pdf2zh/rules.py`
    (keep equations typeset in the prose font untouched on text-layer pages).
  - `app/doclayout.py` — `pdf2zh/doclayout.py` (layout-model loader and
    inference: execution-provider choice, optimized-graph cache rule, CPU
    fallback, resize/pad, box rescaling), lines 1-309 verbatim except the
    BabelDOC import; SachDich Pro adds its own model-path resolver with a
    SHA-256 check and a fail-soft cached loader.
  - `app/layout_hybrid.py` — from `pdf2zh/ocr.py`: `PROTECTED_LAYOUT_CLASSES`,
    `_layout_regions`, `_overlap_fraction`. The way the regions are used
    (per-line protection of figure/formula regions, reading order and title
    boundaries inside SachDich Pro's own OCR overlay, never a whole-page veto)
    is SachDich Pro code.
  - `tests/test_layout_hybrid.py` — the provider-choice, optimized-graph and
    CPU-fallback tests from `tests/test_doclayout.py`.
- VI-Translate's source files carry no per-file copyright header; attribution
  is taken from its `LICENSE`, `THIRD_PARTY_NOTICES.md` and `CITATION.cff`.
- Ideas (not code) also adopted from VI-Translate: "do no harm" handling of
  scanned pages (never paint over what was not read confidently; keep the
  original scan until a translation is ready to be written), one persistent
  browser session for Google Translate; a paragraph takes the style its own
  majority of characters has (one italic variable no longer italicises the
  whole translated paragraph); translated prose keeps a serif face when the
  source was serif (VI writes Vietnamese in Times New Roman).
- The VI-Translate name and logo are not used in the SachDich Pro interface.

### PDFMathTranslate
- Project: https://github.com/PDFMathTranslate/PDFMathTranslate (version 1.9.11)
- Licence: GNU AGPL-3.0
- Reaches SachDich Pro only through the VI-Translate code listed above.

### BabelDOC
- Project: https://github.com/funstory-ai/BabelDOC (version 0.2.33)
- Licence: GNU AGPL-3.0
- Credited because VI-Translate's core depends on it. SachDich Pro does not
  bundle BabelDOC itself. It uses the same pinned layout-model file that
  BabelDOC 0.2.33 downloads (below), fetched directly by
  `scripts/fetch_layout_model.py`. SachDich Pro does not use VI's whole-page
  gate (measured on 2026-11-24: that gate kept the user's cover page and both
  table pages completely untranslated).

## Models and engines

OCR and layout models are bundled in the Setup/ZIP at full quality. Since
v1.6.7 (decision N5, 2026-11-24) **no offline translation model is bundled**:
the user downloads each one inside the app when needed (Settings → offline
translation). Each download is pinned by SHA-256 and installed into the user's
data folder (`offline_models/`, never inside `_internal`). Models that an older
version had bundled are kept (moved to the data folder, never deleted).

- **DocLayout-YOLO DocStructBench** page-layout model (Zhao et al. 2024,
  arXiv:2410.12628; https://github.com/opendatalab/DocLayout-YOLO; weights
  `juliozhao/DocLayout-YOLO-DocStructBench`), ONNX export
  `wybxc/DocLayout-YOLO-DocStructBench-onnx`, file
  `doclayout_yolo_docstructbench_imgsz1024.onnx` (75,324,598 bytes, SHA-256
  `fece9af02f618b603ff7921ccec6861d13e7e1f9830e091dfb7e8ad9311e5b21`), shipped as
  `layout_models/`. Licence: both Hugging Face model cards say **Apache-2.0**;
  the metadata inside the ONNX file says "AGPL-3.0 License
  (https://doclayout_yolo.com/license)" (the Ultralytics export default) and
  `author: Ultralytics`. Both licences are compatible with SachDich Pro's
  AGPL-3.0, and SachDich Pro meets the terms of both.

- **RapidOCR** (https://github.com/RapidAI/RapidOCR) — Apache-2.0.
  **PaddleOCR models** (`PP-OCRv6_det_medium.onnx`, `PP-OCRv6_rec_medium.onnx`,
  `PP-OCRv6_rec_small.onnx`, `ch_PP-OCRv5_rec_mobile.onnx`,
  `korean_PP-OCRv5_rec_mobile.onnx`) — Apache-2.0 (PaddlePaddle). Bundled.
- **Tesseract OCR** and its `tessdata` / `tessdata_best` language data —
  Apache-2.0. `app/vi_lexicon.py` is the Vietnamese word list extracted from
  `tessdata_best/vie.traineddata` (lstm-word-dawg), same licence.
  `app/en_lexicon.py` is the English word list extracted the same way from
  `tessdata_best/eng.traineddata` (scripts/gen_en_lexicon.py), same licence.
  `app/word_lexicon.py` (English 1–3-letter words + French word list) is
  extracted the same way from `tessdata_best/eng.traineddata` and
  `tessdata_best/fra.traineddata` (scripts/gen_word_lexicon.py), same licence.
  `app/de_lexicon.py` (German word list) is extracted the same way from
  Tesseract `deu.traineddata` (tesseract-ocr/tessdata; scripts/gen_de_lexicon.py),
  same licence.
- **llama.cpp** (https://github.com/ggml-org/llama.cpp), release `b12722`,
  Windows CPU x64 build (`llama-b12722-bin-win-cpu-x64.zip`, SHA-256
  `8e0bccb6f41a84ed623084af28530912c96c4194e1fbdce829af3bb2348e1edf`) — MIT,
  Copyright (c) 2023-2026 The ggml authors. Only `llama-server.exe` and the DLLs
  it loads are bundled in `_internal/llama/` (`scripts/fetch_llama_server.py`,
  every file pinned by SHA-256), with the full MIT text as
  `_internal/llama/LICENSE-llama.cpp.txt`. Used only by the optional "Kỹ nhất"
  OCR level, as a local process on 127.0.0.1.
- **LLVM OpenMP runtime** (`libomp.dll`, shipped inside the llama.cpp build) —
  Apache-2.0 with LLVM Exceptions; full text bundled as
  `_internal/llama/LICENSE-LLVM-OpenMP`.
- **Microsoft Visual C++ Runtime** (`vcruntime140.dll`, `vcruntime140_1.dll`,
  `msvcp140.dll`, x64) — Copyright (c) Microsoft Corporation. These files are
  "Distributable Code" of the Microsoft Visual C++ 2015-2022 Redistributable and
  are redistributed unmodified under the Microsoft Software License Terms for
  Microsoft Visual Studio (Distributable Code section; the file list is
  Microsoft's `redist.txt`). They are copied at build time from the build
  machine (System32 of the Visual C++ 2015-2022 x64 Redistributable, or the
  bundled Python as fallback) into `_internal/llama/` next to
  `llama-server.exe` only, so the optional "Kỹ nhất" OCR level runs on a PC
  without the Visual C++ Redistributable installed (`scripts/vcrt_bundle.py`;
  source path, size, SHA-256 and file version of each copy are recorded in
  `_internal/llama/VCRUNTIME-SOURCE.txt`). They are not covered by the AGPL-3.0
  licence of SachDich Pro; the right to redistribute them comes from the
  distributor's own Visual Studio licence (for example Visual Studio Community)
  and its Distributable Code terms. List of distributable files:
  https://learn.microsoft.com/en-us/visualstudio/releases/2022/redistribution#-distributable-code-files-for-visual-studio-2022

Second-read OCR models for the "Kỹ nhất" level (downloaded on demand in
Settings → OCR, not bundled; pinned by size + SHA-256, installed into the
user's data folder):

- **LightOnOCR-3 1B** (LightOn, https://huggingface.co/lightonai/LightOnOCR-3-1B)
  — Apache-2.0. GGUF conversion `prithivMLmods/LightOnOCR-3-1B-GGUF` (pinned
  commit `ff5c331ec2cfee9de1c8054c21ccf88b8c5b0faa`): `LightOnOCR-3-1B.BF16.gguf`
  and `LightOnOCR-3-1B.mmproj-bf16.gguf`.
- **PaddleOCR-VL 1.6** (PaddlePaddle,
  https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.6-GGUF, pinned commit
  `511b09642bb324401f15f97cc23bc67e8f0a291d`) — Apache-2.0. Used only as a
  flag-only fallback (never replaces text) when RAM is too low for LightOnOCR.

Offline translation models (downloaded on demand, not bundled):

- **OPUS-MT** models (Jörg Tiedemann, Santhosh Thottingal, University of
  Helsinki, "OPUS-MT — Building open translation services for the World",
  EAMT 2020), repackaged by Argos Translate (https://github.com/argosopentech)
  — CC-BY 4.0 (https://github.com/Helsinki-NLP/Opus-MT). Each downloaded
  package keeps its original `README.md` in `offline_models/<pair>/`.
  Sources: the Argos package index (pinned SHA-256), its IPFS mirror, then
  Helsinki-NLP; or, once published, the SachDich Pro models release.
- **M2M100 1.2B** (Meta AI; Fan et al., "Beyond English-Centric Multilingual
  Machine Translation", 2020), CTranslate2 int8 conversion
  `jncraton/m2m100_1.2B-ct2-int8` on Hugging Face (pinned commit + SHA-256) —
  MIT.
- **VinAI Translate v2** (VinAI Research; Nguyen et al., "A Vietnamese-English
  Neural Machine Translation System", INTERSPEECH 2022), Hugging Face
  `vinai/vinai-translate-en2vi-v2` (commit `82f8c91bd22e`) and
  `vinai/vinai-translate-vi2en-v2` (commit `ae7baa85da07`) — AGPL-3.0 (same
  licence as SachDich Pro). Used as a CTranslate2 int8 conversion
  (`scripts/fetch_vinai.py`); the conversion is deterministic, and the app
  checks every file against SHA-256 values of our own conversion. Download
  sources: the SachDich Pro models release (once published), otherwise the
  public Hugging Face repos `handez911/vinai-translate-en2vi-ct2-int8` /
  `handez911/vinai-translate-vi2en-ct2-int8` (pinned commits; their
  `model.bin` is byte-identical to our conversion) plus the sentencepiece model
  from the VinAI repo.
- Libraries: PyMuPDF (AGPL-3.0), OpenCV (Apache-2.0), NumPy (BSD-3-Clause),
  ONNX Runtime (MIT), CTranslate2 (MIT), SentencePiece (Apache-2.0),
  deep-translator (MIT), Pillow (HPND). Each keeps its own licence.
- **chrome-lens-py 4.1.0** (Copyright (c) 2024 Bropines,
  https://github.com/bropines/chrome-lens-py) — MIT. Used to read scanned
  pages with Google Lens (1.6.8). Its dependencies: httpx, httpcore
  (BSD-3-Clause), h11, h2, hpack, hyperframe (MIT), anyio (MIT), filetype
  (MIT), socksio (MIT), rich (MIT), markdown-it-py (MIT), mdurl (MIT),
  Pygments (BSD-2-Clause).
- **pystray 0.19.5** (Copyright (c) Moses Palmér,
  https://github.com/moses-palmer/pystray) — LGPL-3.0. Used unmodified for the
  system-tray icon on Windows (1.6.8), loaded as a separate Python package; its
  source is available from the project page above and can be replaced with
  another compatible version.

## Python packages bundled in the Windows build

Every package pinned in `requirements.txt` is bundled (unmodified) by PyInstaller.
Licences below are read from each installed package's own metadata on the
build-check PC (1.6.8, G-9); each package keeps its own licence and copyright
notice, available from the project page. All are compatible with AGPL-3.0.
LGPL packages (python-bidi, pystray) are loaded as separate Python packages and
can be replaced with another compatible version.

| Package | Version | Licence | Project |
|---|---|---|---|
| PyMuPDF | 2.1 | AGPL-3.0 (dual: Artifex commercial) | https://github.com/pymupdf/pymupdf |
| pytesseract | 0.3.13 | Apache-2.0 | https://github.com/madmaze/pytesseract |
| Pillow | 13.0.0 | MIT-CMU (HPND) | https://python-pillow.org |
| deep-translator | 1.11.4 | MIT | https://github.com/nidhaloff/deep_translator |
| python-docx | 1.2.0 | MIT | https://github.com/python-openxml/python-docx |
| openpyxl | 3.1.5 | MIT | https://openpyxl.readthedocs.io |
| python-pptx | 1.0.2 | MIT | https://github.com/scanny/python-pptx |
| lxml | 6.1.3 | BSD-3-Clause | https://lxml.de/ |
| reportlab | 5.1.0 | BSD-3-Clause | https://www.reportlab.com/ |
| requests | 2.34.2 | Apache-2.0 | https://github.com/psf/requests |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | https://numpy.org |
| langdetect | 1.0.9 | Apache-2.0 (metadata also says MIT) | https://github.com/Mimino666/langdetect |
| arabic-reshaper | 3.1.0 | MIT | https://github.com/mpcabd/python-arabic-reshaper/ |
| python-bidi | 0.6.12 | LGPL-3.0 | https://github.com/MeirKriheli/python-bidi |
| tkinterdnd2 | 0.7.0 | MIT | https://github.com/Eliav2/tkinterdnd2 |
| pywebview | 6.2.1 | BSD-3-Clause | https://pywebview.flowrl.com/ |
| bottle | 0.13.4 | MIT | http://bottlepy.org/ |
| proxy_tools | 0.1.0 | MIT | http://github.com/jtushman/proxy_tools |
| rapidocr | 3.10.0 | Apache-2.0 | https://github.com/RapidAI/RapidOCR |
| onnxruntime | 1.32.0 | MIT | https://onnxruntime.ai |
| opencv-python-headless | 5.1.0.95 | Apache-2.0 | https://github.com/opencv/opencv-python |
| pyclipper | 1.4.0 | MIT | https://github.com/fonttools/pyclipper |
| shapely | 2.2.0 | BSD-3-Clause | https://github.com/shapely/shapely |
| omegaconf | 2.4.0 | BSD-3-Clause | https://github.com/hydra-ecosystem/omegaconf |
| PyYAML | 6.0.4 | MIT | https://pyyaml.org/ |
| six | 1.17.0 | MIT | https://github.com/benjaminp/six |
| tqdm | 4.70.1 | MPL-2.0 AND MIT | https://tqdm.github.io |
| colorlog | 6.12.0 | MIT | https://github.com/borntyping/python-colorlog |
| flatbuffers | 25.12.19 | Apache-2.0 | https://google.github.io/flatbuffers/ |
| protobuf | 7.36.2 | BSD-3-Clause | https://developers.google.com/protocol-buffers/ |
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause | https://github.com/pypa/packaging |
| ctranslate2 | 4.9.1 | MIT | https://opennmt.net |
| sentencepiece | 0.2.3 | Apache-2.0 | https://github.com/google/sentencepiece |
| fonttools | 4.68.0 | MIT | http://github.com/fonttools/fonttools |
| chrome_lens_py | 4.1.0 | MIT | https://github.com/bropines/chrome-lens-py |
| httpx | 0.29.0 | BSD-3-Clause | https://github.com/encode/httpx |
| httpcore | 1.0.9 | BSD-3-Clause | https://www.encode.io/httpcore/ |
| h11 | 0.16.0 | MIT | https://github.com/python-hyper/h11 |
| h2 | 4.4.1 | MIT | https://github.com/python-hyper/h2/ |
| hpack | 4.2.0 | MIT | https://github.com/python-hyper/hpack/ |
| hyperframe | 6.1.0 | MIT | https://github.com/python-hyper/hyperframe/ |
| anyio | 4.16.0 | MIT | https://github.com/agronholm/anyio |
| filetype | 1.2.0 | MIT | https://github.com/h2non/filetype.py |
| socksio | 1.0.0 | MIT | https://github.com/sethmlarson/socksio |
| rich | 15.0.0 | MIT | https://github.com/Textualize/rich |
| markdown-it-py | 4.3.0 | MIT | https://github.com/executablebooks/markdown-it-py |
| mdurl | 0.1.2 | MIT | https://github.com/executablebooks/mdurl |
| Pygments | 2.21.0 | BSD-2-Clause | https://pygments.org |
| pystray | 0.19.5 | LGPLv3 | https://github.com/moses-palmer/pystray |

## Services

Google Translate is a third-party web service used from the user's own
computer (MyMemory was removed on 2026-11-24). It does not sponsor or
endorse SachDich Pro; its terms of use apply.

Google Lens (1.6.8) is a third-party Google service: when "Read scanned pages
with Google Lens" is on (default) and the translation mode is not "Offline
only", an image of each scanned page is sent to Google Lens without signing
in. Google does not sponsor or endorse SachDich Pro; its terms apply.

ntfy.sh (1.6.8, optional, OFF by default) is a free third-party push service
(ntfy, Apache-2.0/GPL-2.0 server by Philipp C. Heckel). When "Notify my phone"
is turned on, the app sends only the random channel name and one fixed
sentence (for example "Google verification needs your tick") to
https://ntfy.sh — never a book name, file name or book text. ntfy does not
sponsor or endorse SachDich Pro; its terms apply.
