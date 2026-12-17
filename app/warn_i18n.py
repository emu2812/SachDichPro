"""Canh bao chat luong theo MA + THAM SO, hien thi theo ngon ngu (fix45).

Truoc fix45: bao cao en/fr van in nguyen cau canh bao tieng Viet ("Kiem
cheo 2 mo hinh...", "Do tin cay trung binh thap..."). Gio:

- Noi phat canh bao goi ``wmsg(ma, **tham_so)`` -> chuoi tieng Viet (giu
  tuong thich: trang/du an .sach cu van luu chuoi nhu truoc).
- ``render(chuoi, lang)``: nhan ra canh bao theo MAU (vi/en/fr) cua tung
  ma, lay lai tham so, in lai bang ngon ngu ``lang``. Ma loi trong tham so
  ("E-NET-03: <tieu de>") cung duoc dich tieu de.
- Canh bao khong nhan ra duoc thi giu nguyen (khong bao gio lam mat thong
  tin). test_fix45 quet bao cao en/fr: khong con chu co dau tieng Viet.
"""

import re

# ma -> {lang: mau}. Tham so viet {ten}. Mau tieng Viet PHAI giong het
# chuoi noi phat da dung (de nhan ra ca du an cu).
TEMPLATES = {
    # ---- OCR (app/ocr_engine.py)
    "ocr_col_failover": {
        "vi": "Cột {c}: {a} lỗi - tự chuyển sang {b}",
        "en": "Column {c}: {a} failed - switched automatically to {b}",
        "fr": "Colonne {c} : {a} en échec - basculé automatiquement sur {b}",
    },
    "ocr_col_failover_nolang": {
        "vi": "Cột {c}: Tesseract chưa có gói ngôn ngữ {l} trên máy - tự chuyển sang {b}",
        "en": "Column {c}: Tesseract has no {l} language pack on this computer - switched automatically to {b}",
        "fr": "Colonne {c} : Tesseract n'a pas le pack de langue {l} sur cet ordinateur - basculé automatiquement sur {b}",
    },
    "ocr_col_cross": {
        "vi": "Cột {c}: đã so sánh chéo {a} + {b}",
        "en": "Column {c}: cross-checked {a} + {b}",
        "fr": "Colonne {c} : vérification croisée {a} + {b}",
    },
    "ocr_col_cross_fail": {
        "vi": "Cột {c}: so sánh chéo lỗi - giữ bản chính",
        "en": "Column {c}: cross-check failed - main reading kept",
        "fr": "Colonne {c} : vérification croisée en échec - lecture principale conservée",
    },
    "ocr_psm6_better": {
        "vi": "Đọc lại lần 2 tốt hơn (độ tin cậy {a}% -> {b}%)",
        "en": "Second reading was better (confidence {a}% -> {b}%)",
        "fr": "La deuxième lecture était meilleure (confiance {a} % -> {b} %)",
    },
    "ocr_psm6_lossy": {
        "vi": "Đọc lại lần 2 tin cậy hơn ({a}% -> {b}%) nhưng mất {n}% nội dung - giữ bản gốc",
        "en": "Second reading was more confident ({a}% -> {b}%) but lost {n}% of the content - first reading kept",
        "fr": "La deuxième lecture était plus fiable ({a} % -> {b} %) mais perdait {n} % du contenu - première lecture conservée",
    },
    "ocr_psm6_fail": {
        "vi": "Đọc lại lần 2 lỗi - giữ bản gốc",
        "en": "Second reading failed - first reading kept",
        "fr": "La deuxième lecture a échoué - première lecture conservée",
    },
    "ocr_header_footer": {
        "vi": "Giữ nguyên {n} số trang (không cần dịch)",
        "en": "Kept {n} page number(s) unchanged (no translation needed)",
        "fr": "{n} numéro(s) de page conservé(s) tel(s) quel(s) (rien à traduire)",
    },
    "ocr_crosscheck": {
        "vi": "Kiểm chéo 2 mô hình: {n} từ hai mô hình đọc khác nhau - đã chọn bản tin cậy hơn và tô vàng để bạn liếc lại",
        "en": "Two-model cross-check: {n} word(s) read differently by the two models - the more reliable reading was kept and highlighted in yellow for you to glance at",
        "fr": "Vérification croisée à 2 modèles : {n} mot(s) lus différemment - la lecture la plus fiable est gardée et surlignée en jaune pour que vous la vérifiiez",
    },
    "ocr_ink_gap": {
        "vi": "Có {n} chỗ trên trang có nét chữ mà lần đọc đầu bỏ sót - đã đọc lại riêng và tô vàng chữ ở đó (hoặc chữ ngay cạnh) để bạn kiểm tra",
        "en": "{n} place(s) on the page had ink the first reading missed - re-read separately and highlighted in yellow (or the word next to it) for you to check",
        "fr": "{n} endroit(s) de la page contenaient de l'encre manquée à la première lecture - relus séparément et surlignés en jaune (ou le mot voisin) pour vérification",
    },
    "ocr_lens_fb_blocked": {
        "vi": "Google Lens tạm không dùng được (Google tạm chặn hoặc đòi xác minh) - trang này đọc bằng bộ đọc trong máy (kém chính xác hơn, nhiều chữ vàng hơn); ứng dụng tự thử lại Google Lens ở trang sau",
        "en": "Google Lens is temporarily unavailable (Google is temporarily blocking or asking for verification) - this page was read with the built-in reader (less accurate, more yellow words); the app will try Google Lens again on the next page",
        "fr": "Google Lens est temporairement indisponible (Google bloque temporairement ou demande une vérification) - cette page a été lue avec le lecteur intégré (moins précis, plus de mots en jaune) ; l'application réessaiera Google Lens à la page suivante",
    },
    "ocr_lens_fb_timeout": {
        "vi": "Google Lens tạm không dùng được (Google trả lời quá lâu) - trang này đọc bằng bộ đọc trong máy (kém chính xác hơn, nhiều chữ vàng hơn); ứng dụng tự thử lại Google Lens ở trang sau",
        "en": "Google Lens is temporarily unavailable (Google took too long to answer) - this page was read with the built-in reader (less accurate, more yellow words); the app will try Google Lens again on the next page",
        "fr": "Google Lens est temporairement indisponible (Google a mis trop de temps à répondre) - cette page a été lue avec le lecteur intégré (moins précis, plus de mots en jaune) ; l'application réessaiera Google Lens à la page suivante",
    },
    "ocr_lens_fb_network": {
        "vi": "Google Lens tạm không dùng được (mất mạng) - trang này đọc bằng bộ đọc trong máy (kém chính xác hơn, nhiều chữ vàng hơn); ứng dụng tự thử lại Google Lens ở trang sau",
        "en": "Google Lens is temporarily unavailable (no network connection) - this page was read with the built-in reader (less accurate, more yellow words); the app will try Google Lens again on the next page",
        "fr": "Google Lens est temporairement indisponible (pas de connexion réseau) - cette page a été lue avec le lecteur intégré (moins précis, plus de mots en jaune) ; l'application réessaiera Google Lens à la page suivante",
    },
    "ocr_lens_fb_bad_reply": {
        "vi": "Google Lens tạm không dùng được (Google trả về dữ liệu lạ) - trang này đọc bằng bộ đọc trong máy (kém chính xác hơn, nhiều chữ vàng hơn); ứng dụng tự thử lại Google Lens ở trang sau",
        "en": "Google Lens is temporarily unavailable (Google returned unexpected data) - this page was read with the built-in reader (less accurate, more yellow words); the app will try Google Lens again on the next page",
        "fr": "Google Lens est temporairement indisponible (Google a renvoyé des données inattendues) - cette page a été lue avec le lecteur intégré (moins précis, plus de mots en jaune) ; l'application réessaiera Google Lens à la page suivante",
    },
    "ocr_lens_fb_empty": {
        "vi": "Google Lens tạm không dùng được (Google trả về trang trống) - trang này đọc bằng bộ đọc trong máy (kém chính xác hơn, nhiều chữ vàng hơn); ứng dụng tự thử lại Google Lens ở trang sau",
        "en": "Google Lens is temporarily unavailable (Google returned an empty page) - this page was read with the built-in reader (less accurate, more yellow words); the app will try Google Lens again on the next page",
        "fr": "Google Lens est temporairement indisponible (Google a renvoyé une page vide) - cette page a été lue avec le lecteur intégré (moins précis, plus de mots en jaune) ; l'application réessaiera Google Lens à la page suivante",
    },
    "ocr_lens_fb_missing": {
        "vi": "Google Lens tạm không dùng được (bản cài thiếu thư viện Google Lens) - trang này đọc bằng bộ đọc trong máy (kém chính xác hơn, nhiều chữ vàng hơn); ứng dụng tự thử lại Google Lens ở trang sau",
        "en": "Google Lens is temporarily unavailable (this installation is missing the Google Lens library) - this page was read with the built-in reader (less accurate, more yellow words); the app will try Google Lens again on the next page",
        "fr": "Google Lens est temporairement indisponible (il manque la bibliothèque Google Lens dans cette installation) - cette page a été lue avec le lecteur intégré (moins précis, plus de mots en jaune) ; l'application réessaiera Google Lens à la page suivante",
    },
    "ocr_lens_fb_error": {
        "vi": "Google Lens tạm không dùng được (lỗi không rõ) - trang này đọc bằng bộ đọc trong máy (kém chính xác hơn, nhiều chữ vàng hơn); ứng dụng tự thử lại Google Lens ở trang sau",
        "en": "Google Lens is temporarily unavailable (unknown error) - this page was read with the built-in reader (less accurate, more yellow words); the app will try Google Lens again on the next page",
        "fr": "Google Lens est temporairement indisponible (erreur inconnue) - cette page a été lue avec le lecteur intégré (moins précis, plus de mots en jaune) ; l'application réessaiera Google Lens à la page suivante",
    },
    "ocr_lens_paused": {
        "vi": "Google Lens lỗi nhiều lần liền nên tạm nghỉ khoảng {m} phút - trang này đọc bằng bộ đọc trong máy (kém chính xác hơn, nhiều chữ vàng hơn); hết lúc nghỉ ứng dụng tự dùng lại Google Lens",
        "en": "Google Lens failed several times in a row, so it is paused for about {m} minutes - this page was read with the built-in reader (less accurate, more yellow words); after the pause the app uses Google Lens again",
        "fr": "Google Lens a échoué plusieurs fois de suite et est mis en pause environ {m} minutes - cette page a été lue avec le lecteur intégré (moins précis, plus de mots en jaune) ; après la pause l'application réutilise Google Lens",
    },
    "ocr_lens_why_blocked": {
        "vi": 'Google tạm chặn hoặc đòi xác minh',
        "en": 'Google is temporarily blocking or asking for verification',
        "fr": 'Google bloque temporairement ou demande une vérification',
    },
    "ocr_lens_why_timeout": {
        "vi": 'Google trả lời quá lâu',
        "en": 'Google took too long to answer',
        "fr": 'Google a mis trop de temps à répondre',
    },
    "ocr_lens_why_network": {
        "vi": 'mất mạng',
        "en": 'no network connection',
        "fr": 'pas de connexion réseau',
    },
    "ocr_lens_why_bad_reply": {
        "vi": 'Google trả về dữ liệu lạ',
        "en": 'Google returned unexpected data',
        "fr": 'Google a renvoyé des données inattendues',
    },
    "ocr_lens_why_empty": {
        "vi": 'Google trả về trang trống',
        "en": 'Google returned an empty page',
        "fr": 'Google a renvoyé une page vide',
    },
    "ocr_lens_why_missing": {
        "vi": 'bản cài thiếu thư viện Google Lens',
        "en": 'this installation is missing the Google Lens library',
        "fr": 'il manque la bibliothèque Google Lens dans cette installation',
    },
    "ocr_lens_why_error": {
        "vi": 'lỗi không rõ',
        "en": 'unknown error',
        "fr": 'erreur inconnue',
    },
    "ocr_lens_why_paused": {
        "vi": 'Google Lens lỗi nhiều lần liền, đang nghỉ một lúc',
        "en": 'Google Lens failed several times in a row and is resting for a while',
        "fr": 'Google Lens a échoué plusieurs fois de suite et fait une pause',
    },
    "ocr_lens_wait": {
        "vi": 'Chế độ OCR «Chỉ Lens»: Google Lens chưa đọc được ({why}) - ĐANG CHỜ, tự đọc tiếp khi Google Lens dùng lại được (không dùng bộ đọc trong máy). Muốn đọc ngay bằng máy: đổi chế độ OCR trên thẻ chờ',
        "en": 'OCR mode “Lens only”: Google Lens could not read yet ({why}) - WAITING, reading continues by itself as soon as Google Lens works again (the built-in reader is not used). To read now with the built-in reader, change the OCR mode on the waiting card',
        "fr": 'Mode OCR « Lens uniquement » : Google Lens n’a pas encore pu lire ({why}) - EN ATTENTE, la lecture reprend d’elle-même dès que Google Lens fonctionne à nouveau (le lecteur intégré n’est pas utilisé). Pour lire tout de suite avec le lecteur intégré, changez le mode OCR sur la carte d’attente',
    },
    "ocr_lens_wait_perm": {
        "vi": 'Chế độ OCR «Chỉ Lens»: Google Lens KHÔNG dùng được trong bản cài này ({why}) - lỗi này không tự hết, app ĐÃ TẠM DỪNG đọc trang (không tự thử lại). Chọn «Chỉ bộ đọc trong máy (offline)» hoặc «Tự động» rồi bấm «Tiếp tục» để đọc bằng bộ đọc trong máy; cài lại app để dùng lại Google Lens',
        "en": 'OCR mode “Lens only”: Google Lens CANNOT be used in this installation ({why}) - this will not fix itself, the app has PAUSED reading (no automatic retries). Choose “Built-in reader only (offline)” or “Automatic” and press “Continue” to read with the built-in reader; reinstall the app to use Google Lens again',
        "fr": 'Mode OCR « Lens uniquement » : Google Lens NE PEUT PAS être utilisé dans cette installation ({why}) - cela ne se réglera pas tout seul, l’application a MIS EN PAUSE la lecture (pas de nouvel essai automatique). Choisissez « Lecteur intégré uniquement (hors ligne) » ou « Automatique » puis appuyez sur « Continuer » pour lire avec le lecteur intégré ; réinstallez l’application pour réutiliser Google Lens',
    },
    "ocr_lens_wait_done": {
        "vi": 'Google Lens dùng lại được - đã đọc tiếp bằng Google Lens',
        "en": 'Google Lens works again - reading continued with Google Lens',
        "fr": 'Google Lens fonctionne à nouveau - lecture poursuivie avec Google Lens',
    },
    "ocr_lens_wait_stopped": {
        "vi": 'Đã dừng trong lúc chờ Google Lens - trang đang chờ chưa đọc; bấm «Tiếp tục dịch» để đọc tiếp',
        "en": 'Stopped while waiting for Google Lens - the waiting page has not been read; press “Continue” to go on',
        "fr": 'Arrêté pendant l’attente de Google Lens - la page en attente n’a pas été lue ; appuyez sur « Continuer » pour reprendre',
    },
    "ocr_lens_switched": {
        "vi": 'Bạn đã đổi chế độ OCR trong lúc chờ Google Lens - trang này đọc bằng bộ đọc trong máy (kém chính xác hơn, nhiều chữ vàng hơn)',
        "en": 'You changed the OCR mode while waiting for Google Lens - this page was read with the built-in reader (less accurate, more yellow words)',
        "fr": 'Vous avez changé le mode OCR pendant l’attente de Google Lens - cette page a été lue avec le lecteur intégré (moins précis, plus de mots en jaune)',
    },
    "ocr_lens_auto_fb": {
        "vi": 'Chế độ OCR «Tự động»: Google Lens tạm không dùng được ({why}) - trang này đọc bằng bộ đọc trong máy (kém chính xác hơn, nhiều chữ vàng hơn); khi Google Lens dùng lại được, ứng dụng tự đọc lại trang này bằng Google Lens và dịch lại chỗ thay đổi',
        "en": 'OCR mode “Automatic”: Google Lens is temporarily unavailable ({why}) - this page was read with the built-in reader (less accurate, more yellow words); when Google Lens works again the app re-reads this page with Google Lens and re-translates what changed',
        "fr": 'Mode OCR « Automatique » : Google Lens est temporairement indisponible ({why}) - cette page a été lue avec le lecteur intégré (moins précis, plus de mots en jaune) ; quand Google Lens fonctionnera à nouveau, l’application relira cette page avec Google Lens et retraduira ce qui a changé',
    },
    "ocr_lens_only_bad": {
        "vi": 'Chế độ OCR «Chỉ Lens»: Google Lens không đọc được trang này ({why}, đã thử lại) - dùng bộ đọc trong máy và TÔ VÀNG toàn bộ {n} chữ của trang để bạn đối chiếu với ảnh gốc',
        "en": 'OCR mode “Lens only”: Google Lens could not read this page ({why}, retried) - the built-in reader was used and ALL {n} words of the page are MARKED IN YELLOW for you to compare with the original image',
        "fr": 'Mode OCR « Lens uniquement » : Google Lens n’a pas pu lire cette page ({why}, nouvel essai fait) - le lecteur intégré a été utilisé et les {n} mots de la page sont TOUS MARQUÉS EN JAUNE pour comparaison avec l’image d’origine',
    },
    "ocr_lens_script": {
        "vi": 'Google Lens chưa được dùng cho chữ viết của trang này (chỉ chữ La-tinh đã được đo) - trang đọc bằng bộ đọc trong máy',
        "en": 'Google Lens is not used for this page’s script yet (only Latin script has been measured) - the page was read with the built-in reader',
        "fr": 'Google Lens n’est pas encore utilisé pour l’écriture de cette page (seule l’écriture latine a été mesurée) - la page a été lue avec le lecteur intégré',
    },
    "ocr_lens_pure": {
        "vi": 'Trang này đọc bằng Google Lens: {f} chữ TÔ VÀNG vì bộ đọc trong máy đọc khác (chữ, số, liều, chữ Hy Lạp) - chữ giữ nguyên như Google Lens đọc, bạn đối chiếu với ảnh gốc',
        "en": 'This page was read with Google Lens: {f} word(s) MARKED IN YELLOW because the built-in reader read it differently (word, number, dose, Greek letter) - the words are kept exactly as Google Lens read them; compare with the original image',
        "fr": 'Cette page a été lue avec Google Lens : {f} mot(s) MARQUÉ(S) EN JAUNE car le lecteur intégré l’a lu différemment (mot, nombre, dose, lettre grecque) - les mots restent tels que Google Lens les a lus ; comparez avec l’image d’origine',
    },
    "ocr_lens_rule": {
        "vi": 'Trang này đọc bằng Google Lens: {f} chữ TÔ VÀNG vì chữ Google Lens trả về có dấu hiệu nghi (ký hiệu lạ, không thành âm tiết tiếng Việt, hoặc dòng chữ xoay) - chữ giữ nguyên như Google Lens đọc, bạn đối chiếu với ảnh gốc',
        "en": 'This page was read with Google Lens: {f} word(s) MARKED IN YELLOW because the text Google Lens returned looks doubtful (odd symbol, not a valid Vietnamese syllable, or rotated line) - the words are kept exactly as Google Lens read them; compare with the original image',
        "fr": 'Cette page a été lue avec Google Lens : {f} mot(s) MARQUÉ(S) EN JAUNE car le texte renvoyé par Google Lens paraît douteux (symbole inhabituel, syllabe vietnamienne invalide ou ligne pivotée) - les mots restent tels que Google Lens les a lus ; comparez avec l’image d’origine',
    },
    "ocr_lens_missed": {
        "vi": '{n} dòng trên trang Google Lens không đọc được chữ nào - giữ nguyên ảnh gốc ở đó và TÔ VÀNG để bạn kiểm tra',
        "en": '{n} line(s) on the page Google Lens could not read at all - the original image is kept there and MARKED IN YELLOW for you to check',
        "fr": '{n} ligne(s) de la page n’ont pas du tout été lues par Google Lens - l’image d’origine y est gardée et MARQUÉE EN JAUNE pour vérification',
    },
    "ocr_lens_diff": {
        "vi": "Trang này đọc bằng Google Lens: {n} chỗ Google Lens và bộ đọc trong máy đọc khác nhau, {l} dòng chỉ Google Lens đọc được - tất cả được TÔ VÀNG để bạn đối chiếu với ảnh gốc",
        "en": "This page was read with Google Lens: {n} spot(s) where Google Lens and the built-in reader disagree and {l} line(s) only Google Lens could read - all are MARKED IN YELLOW for you to compare with the original image",
        "fr": "Cette page a été lue avec Google Lens : {n} endroit(s) où Google Lens et le lecteur intégré diffèrent et {l} ligne(s) lue(s) seulement par Google Lens - tout est MARQUÉ EN JAUNE pour comparaison avec l'image d'origine",
    },
    "searchable_page": {
        "vi": "Trang {p} (scan): ",
        "en": "Page {p} (scan): ",
        "fr": "Page {p} (scan) : ",
    },
    "searchable_has_text": {
        "vi": "trang đã có lớp chữ sẵn - giữ nguyên, không thêm lớp chữ mới",
        "en": "the page already has a text layer - kept as is, no new text layer added",
        "fr": "la page a déjà une couche de texte - conservée telle quelle, aucune nouvelle couche ajoutée",
    },
    "searchable_ocr_fail": {
        "vi": "đọc OCR trang này bị lỗi - trang giữ nguyên ảnh gốc, chưa tìm được chữ trên trang này",
        "en": "OCR of this page failed - the page keeps its original image but its text is not searchable yet",
        "fr": "l'OCR de cette page a échoué - la page garde son image d'origine mais son texte n'est pas encore cherchable",
    },
    "searchable_no_words": {
        "vi": "không đọc được chữ nào - trang giữ nguyên ảnh gốc, chưa tìm được chữ",
        "en": "no text could be read - the page keeps its original image, no searchable text",
        "fr": "aucun texte lu - la page garde son image d'origine, pas de texte cherchable",
    },
    "searchable_yellow": {
        "vi": "{n} chữ OCR chưa chắc (vẫn được chèn để tìm kiếm, cần đối chiếu ảnh): {s}",
        "en": "{n} uncertain OCR word(s) (still added for search, check against the image): {s}",
        "fr": "{n} mot(s) OCR incertain(s) (ajoutés pour la recherche, à vérifier sur l'image) : {s}",
    },
    "searchable_glyph_missing": {
        "vi": "{n} chữ không có phông để chèn (không tìm được các chữ này): {s}",
        "en": "{n} word(s) had no font to embed (these words are not searchable): {s}",
        "fr": "{n} mot(s) sans police disponible (ces mots ne sont pas cherchables) : {s}",
    },
    "page_yellow_heavy": {
        "vi": "Trang này có {p}% diện tích chữ tô vàng - nên đối chiếu kỹ trang này với bản gốc",
        "en": "{p}% of this page's text area is highlighted in yellow - check the whole page carefully against the original",
        "fr": "{p} % de la zone de texte de cette page est surlignée en jaune - vérifiez attentivement toute la page avec l'original",
    },
    "doc_font_shrink": {
        "vi": "Cỡ chữ bản dịch: nhỏ nhất {mn} pt, phổ biến {md} pt (bản gốc {sm} pt) - {n} dòng phải thu nhỏ dưới một nửa cỡ gốc để vừa khung; chữ vẫn đủ, không phải lỗi",
        "en": "Translated font size: smallest {mn} pt, typical {md} pt (original {sm} pt) - {n} line(s) had to shrink below half the original size to fit their frame; the text is complete, this is not an error",
        "fr": "Taille du texte traduit : minimum {mn} pt, courante {md} pt (original {sm} pt) - {n} ligne(s) réduite(s) sous la moitié de la taille d'origine pour tenir dans leur cadre ; le texte est complet, ce n'est pas une erreur",
    },
    "page_tiny_text": {
        "vi": "{n} dòng chữ dịch phải thu nhỏ dưới 2 pt để vừa khung (vd. {t}) - chữ vẫn đủ, phóng to để đọc",
        "en": "{n} translated line(s) had to shrink below 2 pt to fit their frame (e.g. {t}) - the text is complete, zoom in to read",
        "fr": "{n} ligne(s) traduite(s) réduite(s) sous 2 pt pour tenir dans leur cadre (ex. {t}) - le texte est complet, zoomez pour lire",
    },
    "ocr_page_budget": {
        "vi": "Trang này đọc OCR quá {s} giây - đã dừng {n} lượt đọc lại/kiểm tra thêm để không bị treo; chữ đã đọc vẫn dịch, cả trang được ĐÁNH DẤU VÀNG để bạn đối chiếu với ảnh gốc",
        "en": "OCR of this page took over {s} seconds - {n} extra re-read/check pass(es) were stopped so it would not hang; the text already read is still translated, and the whole page is MARKED IN YELLOW for you to compare with the original image",
        "fr": "L'OCR de cette page a dépassé {s} secondes - {n} relecture(s)/vérification(s) supplémentaire(s) ont été arrêtées pour éviter un blocage ; le texte déjà lu est traduit et toute la page est MARQUÉE EN JAUNE pour comparaison avec l'image d'origine",
    },
    "ocr_region_failed": {
        "vi": "Không đọc được {n} vùng (cột {c}) của trang này - mọi bộ đọc đều lỗi ở vùng đó; vùng đó được GIỮ NGUYÊN ảnh gốc, chưa dịch, các vùng còn lại vẫn đọc và dịch bình thường",
        "en": "{n} area(s) of this page (column {c}) could not be read - every OCR engine failed there; that area is KEPT as the original image, not translated, the rest of the page is read and translated as normal",
        "fr": "{n} zone(s) de cette page (colonne {c}) n'ont pas pu être lues - tous les moteurs OCR ont échoué ; cette zone est CONSERVÉE telle quelle (image d'origine), non traduite, le reste de la page est lu et traduit normalement",
    },
    "ocr_ink_unread": {
        "vi": "Có {n} chỗ có nét chữ/số cùng hàng với chữ đã đọc nhưng không đọc ra được (ô bảng, số trang mục lục...) - chưa có trong chữ/bản dịch; đã tô vàng chữ ngay cạnh để bạn đối chiếu với ảnh gốc",
        "en": "{n} place(s) with ink (letters/numbers) on the same row as read text could not be read (table cells, contents page numbers...) - not in the text/translation yet; the word next to each is highlighted in yellow so you can compare with the original image",
        "fr": "{n} endroit(s) avec de l'encre (lettres/chiffres) sur la même ligne qu'un texte lu n'ont pas pu être lus (cellules de tableau, numéros de page du sommaire...) - absents du texte/de la traduction ; le mot voisin est surligné en jaune pour comparer avec l'image d'origine",
    },
    "ocr_table_cells": {
        "vi": "Có {n} ô bảng mà lần đọc cả trang bỏ sót (bộ đọc coi vùng bảng là hình) - đã đọc lại riêng từng ô để không mất chữ",
        "en": "{n} table cell(s) were skipped by the full-page reading (the table area was taken for a picture) - each cell was re-read separately so no text is lost",
        "fr": "{n} cellule(s) de tableau ignorée(s) par la lecture de la page (zone du tableau prise pour une image) - chaque cellule a été relue séparément pour ne perdre aucun texte",
    },
    "ocr_cjk_odd": {
        "vi": "Có {n} chỗ chữ trông bất thường (số kẹp giữa chữ kana, dấu câu lặp đôi, ngoặc số hiệu công văn 〔năm〕) - đã tô vàng để bạn kiểm tra",
        "en": "{n} odd-looking spot(s) (digit between kana, doubled punctuation, document-number brackets 〔year〕) - highlighted in yellow for you to check",
        "fr": "{n} endroit(s) inhabituel(s) (chiffre entre kana, ponctuation doublée, crochets de numéro de document 〔année〕) - surlignés en jaune pour vérification",
    },
    "ocr_cjk_brackets": {
        "vi": "Ngoặc mở/đóng không khớp: có thể máy đọc sót 1 dấu ngoặc - đã tô vàng {n} chữ quanh chỗ đó để bạn kiểm tra",
        "en": "Opening/closing brackets do not match: a bracket may have been missed - {n} character(s) around it highlighted in yellow for you to check",
        "fr": "Parenthèses ouvrantes/fermantes non appariées : une parenthèse a pu être manquée - {n} caractère(s) autour surlignés en jaune pour vérification",
    },
    "ocr_digit_fix": {
        "vi": "Đã tô vàng {n} chỗ có thể đọc nhầm chữ số/chữ cái (ví dụ S00 mg ↔ 500 mg) - app KHÔNG tự sửa, bạn so với trang gốc",
        "en": "Highlighted {n} spot(s) where digits/letters may be misread (e.g. S00 mg ↔ 500 mg) - not changed automatically, please check the original",
        "fr": "{n} endroit(s) surligné(s) : chiffres/lettres peut-être mal lus (ex. S00 mg ↔ 500 mg) - non corrigé automatiquement, vérifiez l'original",
    },
    "ocr_blur_vi": {
        "vi": "Trang quá mờ (độ nét {s}): dấu hỏi và dấu sắc/ngã không phân biệt được bằng mắt máy - đã tô vàng {n} chữ có các dấu này để bạn kiểm tra (nên quét lại trang ở 300 dpi nếu được)",
        "en": "Page too blurred (sharpness {s}): Vietnamese hook/acute/tilde tone marks cannot be told apart by the machine - {n} word(s) with these marks highlighted in yellow for you to check (rescan at 300 dpi if possible)",
        "fr": "Page trop floue (netteté {s}) : les tons vietnamiens hỏi/sắc/ngã ne sont pas distinguables par la machine - {n} mot(s) concernés surlignés en jaune (renumérisez à 300 dpi si possible)",
    },
    "ocr_blur_cjk": {
        "vi": "Trang quá mờ (độ nét {s}): dấu ngoặc/dấu câu toàn khoảng và nửa khoảng không phân biệt được bằng mắt máy - đã tô vàng {n} chữ có các dấu này để bạn kiểm tra (nên quét lại trang ở 300 dpi nếu được)",
        "en": "Page too blurred (sharpness {s}): full-width and half-width brackets/punctuation cannot be told apart - {n} character(s) highlighted in yellow for you to check (rescan at 300 dpi if possible)",
        "fr": "Page trop floue (netteté {s}) : ponctuation pleine/demi-chasse non distinguable - {n} caractère(s) surlignés en jaune (renumérisez à 300 dpi si possible)",
    },
    "ocr_blur_ko": {
        "vi": "Trang quá mờ (độ nét {s}): dấu chấm cuối câu có thể bị mất - đã tô vàng {n} chữ kết thúc câu không có dấu chấm để bạn kiểm tra (nên quét lại trang ở 300 dpi nếu được)",
        "en": "Page too blurred (sharpness {s}): sentence-final periods may be lost - {n} sentence end(s) without a period highlighted in yellow for you to check (rescan at 300 dpi if possible)",
        "fr": "Page trop floue (netteté {s}) : des points de fin de phrase ont pu être perdus - {n} fin(s) de phrase sans point surlignées en jaune (renumérisez à 300 dpi si possible)",
    },
    # FIXR: cau CU (du an .sach / trang thai tam dung luu tu ban truoc) - chi de HIEN dung
    # ngon ngu khi mo lai; code moi KHONG phat cac cau nay (tests/test_fixr_yellow.py).
    "legacy_ocr_low_conf": {
        "vi": "Độ tin cậy trung bình thấp ({c}%) - nên hiệu chỉnh tay",
        "en": "Low average confidence ({c}%) - manual review recommended",
        "fr": "Confiance moyenne faible ({c} %) - relecture manuelle conseillée",
    },
    # FIX-F9 NOGUESS: cau cu khi app con TU SUA chu so (du an luu tu ban truoc) - chi de hien dung ngon ngu.
    "legacy_ocr_digit_fix": {
        "vi": "Đã tự sửa {n} chỗ chữ số bị đọc nhầm thành chữ cái (ví dụ S00 mg → 500 mg) - nên liếc lại các số đã tô vàng",
        "en": "Automatically fixed {n} digit(s) misread as letters (e.g. S00 mg → 500 mg) - please glance at the numbers highlighted in yellow",
        "fr": "{n} chiffre(s) lus comme des lettres corrigés automatiquement (ex. S00 mg → 500 mg) - vérifiez les nombres surlignés en jaune",
    },
    "legacy_ocr_vlm_fixed": {
        "vi": "Bộ đọc lại (Kỹ nhất) đã sửa {n} chữ, vẫn tô vàng để xem lại: {pairs}",
        "en": "Second reader (Best) corrected {n} words, still highlighted for review: {pairs}",
        "fr": "Relecture (Maximal) : {n} mots corrigés, toujours surlignés pour vérification : {pairs}",
    },
    "ocr_low_conf": {
        "vi": "Độ tin cậy trung bình thấp ({c}%) - các chữ nghi sai đã được tô vàng riêng từng chữ, xem lại bằng F3",
        "en": "Low average confidence ({c}%) - each doubtful word is highlighted in yellow individually; review them with F3",
        "fr": "Confiance moyenne faible ({c} %) - chaque mot douteux est surligné en jaune individuellement ; vérifiez-les avec F3",
    },
    "ocr_noise": {
        "vi": "Giữ nguyên vùng hình/trang trí: bỏ qua {n} dòng nét vẽ bị máy đọc nhầm thành chữ rác (không dịch, không viết đè lên hình)",
        "en": "Picture/decoration area kept as is: ignored {n} line(s) of artwork misread as junk text (not translated, nothing written over the picture)",
        "fr": "Zone d'image/décor conservée telle quelle : {n} ligne(s) de dessin lues comme du texte parasite ignorées (non traduites, rien n'est écrit sur l'image)",
    },
    "ocr_noise_edge": {
        "vi": "Đã bỏ {n} mảnh chữ rác dính ở đầu/cuối dòng (nét vẽ/biểu tượng cạnh chữ thật)",
        "en": "Removed {n} junk fragment(s) stuck at line starts/ends (artwork/icons next to real text)",
        "fr": "{n} fragment(s) parasite(s) en début/fin de ligne supprimé(s) (dessin/icône à côté du vrai texte)",
    },
    # OCRV (v1.6.7, app/ocr_vlm.py): chu da thay boi bo doc lai (muc Kỹ nhất)
    "ocr_vlm_flagged": {
        "vi": "Bộ đọc lại (Kỹ nhất) đọc khác ở {n} chữ - KHÔNG tự sửa, giữ nguyên chữ gốc và đã tô vàng để bạn xem lại (gợi ý của bộ đọc lại: {pairs})",
        "en": "Second reader (Best) read {n} words differently - nothing was changed, the original words are kept and highlighted in yellow for you to review (second reader's suggestions: {pairs})",
        "fr": "Relecture (Maximal) : {n} mots lus différemment - rien n'a été modifié, les mots d'origine sont conservés et surlignés en jaune pour vérification (suggestions de la relecture : {pairs})",
    },
    # ---- FIXA (G3b MAJOR-V2/V5, MINOR-8): cau bao moi cua OCR Kỹ nhất / OCR CJK.
    # ocr_vlm_circuit + ocr_vlm_why_* cung duoc dang ky vao i18n.STRINGS (giao
    # dien) boi ocr_vlm._register_ui_strings() neu i18n.py chua co.
    "ocr_vlm_circuit": {
        "vi": "Bộ đọc lại (Kỹ nhất) lỗi {n} trang liên tiếp nên đã tạm tắt từ trang {p}; các trang còn lại đọc bằng OCR Chuẩn (kết quả vẫn đầy đủ, chỉ không được kiểm tra lần hai). Bấm Tiếp tục để thử lại Kỹ nhất.",
        "en": "The second reader (Best mode) failed on {n} pages in a row, so it was turned off from page {p}; the remaining pages use Standard OCR (results are complete, just not double-checked). Press Resume to try Best mode again.",
        "fr": "Le lecteur de relecture (mode Maximal) a échoué sur {n} pages d'affilée : désactivé à partir de la page {p} ; les pages restantes utilisent l'OCR Standard (résultat complet, mais sans seconde vérification). Cliquez sur Reprendre pour réessayer le mode Maximal.",
    },
    # FIX-F9 (ROOTCAUSE-2b item 6c): RAM guard (3.3 GB) khong cho Kỹ nhất chay -> phai NOI
    # RO cho user (truoc: chi ghi log noi bo, user khong biet minh dang dung Chuẩn).
    "ocr_vlm_lowram": {
        "vi": "Máy đang thiếu RAM trống ({gb} GB) nên trang này chỉ dùng OCR Chuẩn, KHÔNG được đọc lại bằng Kỹ nhất - đóng bớt chương trình rồi bấm Tiếp tục để bật lại Kỹ nhất.",
        "en": "Low free memory ({gb} GB), so this page uses Standard OCR only and was NOT double-checked in Best mode - close some programs and press Resume to turn Best mode back on.",
        "fr": "Mémoire libre insuffisante ({gb} Go) : cette page utilise l'OCR Standard uniquement et n'a PAS été vérifiée en mode Maximal - fermez quelques programmes puis cliquez sur Reprendre pour réactiver le mode Maximal.",
    },
    "ocr_vlm_why_cut": {
        "vi": "bộ đọc dừng giữa chừng, kết quả bị cắt cụt",
        "en": "the reader stopped midway and the result was cut off",
        "fr": "le lecteur s'est arrêté en cours de route, résultat tronqué",
    },
    "ocr_vlm_why_short": {
        "vi": "kết quả ngắn bất thường, có thể đọc thiếu",
        "en": "abnormally short result, part of the page may be missing",
        "fr": "résultat anormalement court, une partie de la page manque peut-être",
    },
    "ocr_cjk_model_missing": {
        "vi": "Không đọc được chữ {l} vì bộ OCR chữ Á Đông (RapidOCR) bị thiếu hoặc hỏng trên máy - giữ nguyên trang gốc. Cách sửa: cài lại SachDich Pro bằng bộ cài mới nhất (bộ OCR chữ Á Đông đi kèm bộ cài), rồi dịch lại trang này.",
        "en": "Could not read {l} text because the East Asian OCR pack (RapidOCR) is missing or damaged on this computer - original page kept. To fix: reinstall SachDich Pro with the latest installer (the East Asian OCR pack comes with it), then translate this page again.",
        "fr": "Impossible de lire le texte {l} : le pack OCR d'Asie de l'Est (RapidOCR) est absent ou endommagé sur cet ordinateur - page d'origine conservée. Pour corriger : réinstallez SachDich Pro avec le dernier programme d'installation (le pack OCR d'Asie de l'Est est inclus), puis retraduisez cette page.",
    },
    "ocr_vi_medical_tone": {
        "vi": "Đã tô vàng {n} chữ có thể đọc sai dấu thanh (vd. \"suy tìm\" / \"suy tim\", \"bồ thể\" / \"bổ thể\") - app KHÔNG tự sửa, bạn xem lại chữ gốc",
        "en": "Highlighted {n} word(s) that may have a misread Vietnamese tone mark (e.g. \"suy tìm\" / \"suy tim\") - not changed automatically, please check the original",
        "fr": "{n} mot(s) surligné(s) : accent de ton vietnamien peut-être mal lu (ex. « suy tìm » / « suy tim ») - non corrigé automatiquement, vérifiez l'original",
    },
    "ocr_lang_auto": {
        "vi": "Tự nhận diện ngôn ngữ để đọc chữ: {lang}",
        "en": "Text-reading language detected automatically: {lang}",
        "fr": "Langue de lecture détectée automatiquement : {lang}",
    },
    # ---- Kiem tra doan dich (app/quality.py check_paragraph)
    "qa_empty": {
        "vi": "Đoạn dịch bị trống",
        "en": "Translated paragraph is empty",
        "fr": "Paragraphe traduit vide",
    },
    "qa_placeholder": {
        "vi": "Còn sót ký tự giữ chỗ chưa khôi phục (số/liều chưa khôi phục)",
        "en": "Leftover placeholder not restored (number/dose not restored)",
        "fr": "Marqueur non restauré (nombre/dose non restauré)",
    },
    "qa_control": {
        "vi": "Bản dịch có ký tự điều khiển (có thể làm hỏng file xuất)",
        "en": "Translation contains control characters (may damage the exported file)",
        "fr": "La traduction contient des caractères de contrôle (peut endommager le fichier exporté)",
    },
    "qa_mojibake": {
        "vi": "Nghi ngờ chữ trong bản dịch bị lỗi mã - giữ nguyên đoạn gốc nếu nghi ngờ",
        "en": "Suspected garbled characters (encoding error) in the translation - keep the original paragraph if in doubt",
        "fr": "Caractères suspects (erreur d'encodage) dans la traduction - gardez le paragraphe d'origine en cas de doute",
    },
    "qa_identical": {
        "vi": "Đoạn dịch giống hệt bản gốc (có thể chưa dịch)",
        "en": "Translation identical to the original (may not be translated)",
        "fr": "Traduction identique à l'original (peut-être non traduite)",
    },
    "qa_too_short": {
        "vi": "Bản dịch quá ngắn so với bản gốc ({a}/{b} ký tự) - có thể mất nội dung",
        "en": "Translation much shorter than the original ({a}/{b} characters) - content may be missing",
        "fr": "Traduction beaucoup plus courte que l'original ({a}/{b} caractères) - contenu peut-être manquant",
    },
    "qa_numbers": {
        "vi": "Thiếu số trong bản dịch: gốc {a} - dịch {b}",
        "en": "Numbers missing in the translation: original {a} - translation {b}",
        "fr": "Nombres manquants dans la traduction : original {a} - traduction {b}",
    },
    "qa_brackets": {
        "vi": "Dấu '{br}' không cân bằng ({a} vs {b})",
        "en": "Brackets '{br}' unbalanced ({a} vs {b})",
        "fr": "Parenthèses '{br}' non équilibrées ({a} contre {b})",
    },
    "qa_repeat": {
        "vi": "Có từ bị lặp liên tiếp",
        "en": "A word is repeated consecutively",
        "fr": "Un mot est répété consécutivement",
    },
    "qa_space_after": {
        "vi": "Thiếu khoảng trắng sau dấu câu",
        "en": "Missing space after punctuation",
        "fr": "Espace manquante après la ponctuation",
    },
    "qa_double_space": {
        "vi": "Có khoảng trắng thừa",
        "en": "Extra spaces",
        "fr": "Espaces en trop",
    },
    # ---- Office (app/office.py; chuoi cu khong dau)
    # FIXC (G3c NEW-MINOR-3): loi tho {e} (duong dan nguoi dung, thong bao
    # Windows tieng Viet) KHONG hien cho nguoi dung o en/fr/vi_user - chi giu
    # trong chuoi luu "vi" (bao cao JSON / nhat ky van day du). Mau office_*
    # khac (chart_title/comment) da lam dung kieu nay tu truoc.
    "office_tr_para": {
        "vi": "Khong dich duoc doan '{t}...': {e}",
        "vi_user": "Không dịch được đoạn '{t}...' - giữ nguyên bản gốc",
        "en": "Could not translate paragraph '{t}...' - original kept",
        "fr": "Impossible de traduire le paragraphe '{t}...' - original conservé",
    },
    "office_wr_para": {
        "vi": "Khong ghi duoc doan '{t}...': {e}",
        "vi_user": "Không ghi được đoạn '{t}...' - giữ nguyên bản gốc",
        "en": "Could not write paragraph '{t}...' - original kept",
        "fr": "Impossible d'écrire le paragraphe '{t}...' - original conservé",
    },
    "office_chart": {
        "vi": "Khong dich duoc tieu de bieu do {w}: {e}",
        "vi_user": "Không dịch được tiêu đề biểu đồ {w} - giữ nguyên bản gốc",
        "en": "Could not translate chart title {w} - original kept",
        "fr": "Impossible de traduire le titre du graphique {w} - original conservé",
    },
    "office_cell": {
        "vi": "Khong dich duoc o {w}: {e}",
        "vi_user": "Không dịch được ô {w} - giữ nguyên bản gốc",
        "en": "Could not translate cell {w} - original kept",
        "fr": "Impossible de traduire la cellule {w} - original conservé",
    },
    # ---- trang scan (app/pdf_translate.py _overlay_ocr_blocks; chuoi goc
    # giu nguyen trong code, render nhan dang lai theo mau nay)
    "pt_scan_tr_err": {
        "vi": "lỗi dịch dòng scan - giữ nguyên dòng gốc ({code}): {ref}",
        "en": "scan line translation error - original line kept ({code}): {ref}",
        "fr": "erreur de traduction d'une ligne numérisée - ligne d'origine conservée ({code}) : {ref}",
    },
    "pt_scan_empty": {
        "vi": "bản dịch trống - giữ nguyên dòng gốc: {ref}",
        "en": "empty translation - original line kept: {ref}",
        "fr": "traduction vide - ligne d'origine conservée : {ref}",
    },
    "pt_scan_lowconf": {
        "vi": "dòng scan tin cậy thấp ({conf}) - giữ nguyên dòng gốc: {ref}",
        "en": "low-confidence scan line ({conf}) - original line kept: {ref}",
        "fr": "ligne numérisée peu fiable ({conf}) - ligne d'origine conservée : {ref}",
    },
    "pt_scan_lowconf_page": {
        "vi": "{a}/{b} dòng scan tin cậy thấp (< {t}) - chỉ giữ nguyên đúng các dòng đó, phần còn lại vẫn dịch",
        "en": "{a}/{b} scan lines have low confidence (< {t}) - only those lines kept as original, the rest is translated",
        "fr": "{a}/{b} lignes numérisées peu fiables (< {t}) - seules ces lignes restent d'origine, le reste est traduit",
    },
    "pt_scan_glyph": {
        "vi": "font dịch thiếu ký tự - giữ nguyên dòng: {ref}",
        "en": "translation font lacks characters - line kept: {ref}",
        "fr": "caractères absents de la police - ligne conservée : {ref}",
    },
    "pt_scan_overflow_next": {
        "vi": "bản dịch tràn xuống dòng kế dưới - giữ nguyên dòng gốc: {ref}",
        "en": "translation would overlap the next line - original line kept: {ref}",
        "fr": "la traduction déborderait sur la ligne suivante - ligne d'origine conservée : {ref}",
    },
    "pt_scan_overflow": {
        "vi": "bản dịch tràn khỏi dòng - giữ nguyên dòng gốc: {ref}",
        "en": "translation does not fit the line - original line kept: {ref}",
        "fr": "la traduction ne tient pas sur la ligne - ligne d'origine conservée : {ref}",
    },
    "pt_scan_write_fail": {
        "vi": "viết bản dịch thất bại - đã khôi phục dòng gốc: {ref}",
        "en": "writing the translation failed - original line restored: {ref}",
        "fr": "échec d'écriture de la traduction - ligne d'origine restaurée : {ref}",
    },
    # ---- Google mat ket noi (app/google_batch.OutageBackoff, port VI)
    "google_outage_wait": {
        "vi": "Mất kết nối tới Google Dịch - tạm dừng {s} giây rồi tự gửi lại đúng đoạn đang dịch (lần chờ {n}); không bỏ đoạn nào",
        "en": "Lost connection to Google Translate - pausing {s} seconds, then resending the same passage automatically (wait {n}); no passage is skipped",
        "fr": "Connexion à Google Traduction perdue - pause de {s} secondes, puis renvoi automatique du même passage (attente {n}) ; aucun passage n'est sauté",
    },
    "google_outage_fallback": {
        "vi": "Google Dịch mất kết nối hơn {s} giây - các đoạn tiếp theo tạm dịch bằng dịch vụ kế tiếp (đoạn dịch offline sẽ được đánh dấu để dịch lại online); phần mềm vẫn tự thử lại Google mỗi {p} giây",
        "en": "Google Translate unreachable for more than {s} seconds - the next passages use the next service for now (offline passages are marked for online retranslation); the app keeps rechecking Google every {p} seconds",
        "fr": "Google Traduction injoignable depuis plus de {s} secondes - les passages suivants passent provisoirement par le service suivant (les passages hors ligne sont marqués pour être retraduits en ligne) ; l'application revérifie Google toutes les {p} secondes",
    },
    "google_outage_recovered": {
        "vi": "Đã kết nối lại Google Dịch - dịch tiếp bình thường",
        "en": "Google Translate is reachable again - translation continues normally",
        "fr": "Google Traduction est de nouveau joignable - la traduction reprend normalement",
    },
    # ---- Dich vu tam chan (translator.py) - KHONG co ma HTTP, gio dia phuong
    "prov_blocked_until": {
        "vi": "{p} [E-NET-01]: {n} tạm chặn — tự thử lại lúc {t}",
        "en": "{p} [E-NET-01]: {n} is temporarily blocking requests — retrying automatically at {t}",
        "fr": "{p} [E-NET-01] : {n} bloque temporairement les requêtes — nouvel essai automatique à {t}",
    },
    "prov_still_blocked": {
        "vi": "{p}: {n} tạm chặn — tự thử lại lúc {t}",
        "en": "{p}: {n} is temporarily blocking requests — retrying automatically at {t}",
        "fr": "{p} : {n} bloque temporairement les requêtes — nouvel essai automatique à {t}",
    },
    "verify_timeout_until": {
        "vi": "{p} [E-NET-01]: hết thời gian chờ xác minh — tự thử lại lúc {t}",
        "en": "{p} [E-NET-01]: verification wait timed out — retrying automatically at {t}",
        "fr": "{p} [E-NET-01] : délai de vérification dépassé — nouvel essai automatique à {t}",
    },
    # ---- N3: online mat giua chung (app/online_policy.py)
    "online_wait_blocked": {
        "vi": "Google đang chặn tạm thời vì dịch quá nhiều — không có ô xác minh nào để tích. Đã tạm dừng, phần đã dịch được giữ nguyên. App sẽ tự thử lại lúc {t}, bạn không cần làm gì",
        "en": "Google is temporarily blocking requests because of heavy use — there is no verification box to tick. Paused, translated passages are kept. The app will retry automatically at {t}; you do not need to do anything",
        "fr": "Google bloque temporairement les requêtes en raison d'un usage intensif — il n'y a aucune case de vérification à cocher. Pause, les passages traduits sont conservés. Nouvel essai automatique à {t} ; vous n'avez rien à faire",
    },
    "online_wait_verify": {
        "vi": "Google cần bạn xác minh — hãy tích vào ô trong cửa sổ Google Dịch. Đã tạm dừng, phần đã dịch được giữ nguyên; tự thử lại lúc {t}",
        "en": "Google Translate needs verification - paused at a passage boundary, translated passages are kept; waiting for Google (best quality), retrying automatically at {t}",
        "fr": "Google Traduction demande une vérification - pause à la limite d'un passage, les passages traduits sont conservés ; attente de Google (meilleure qualité), nouvel essai automatique à {t}",
    },
    "online_wait_verify_timeout": {
        "vi": "Ô xác minh của Google đã hết thời gian chờ mà chưa được tích — đây không phải Google chặn thêm vì khối lượng. Đã tạm dừng, phần đã dịch được giữ nguyên. App sẽ tự thử lại lúc {t} để ô hiện lại; khi quay lại máy bạn tích vào ô trong cửa sổ Google Dịch là dịch tiếp ngay",
        "en": "Google's verification box timed out before anyone ticked it — this is not an added volume block. Paused, translated passages are kept. The app will retry at {t} so the box appears again; tick it in the Google Translate window to continue at once",
        "fr": "La case de vérification Google a expiré sans être cochée — ce n'est pas un blocage de volume supplémentaire. Pause, les passages traduits sont conservés. Nouvel essai à {t} pour réafficher la case ; cochez-la pour reprendre aussitôt",
    },
    "online_wait_network": {
        "vi": "Không kết nối được Google Dịch - đã tạm dừng ở ranh giới đoạn, các đoạn đã dịch được giữ nguyên; đang chờ Google (chất lượng tốt nhất), tự thử lại lúc {t}",
        "en": "Cannot reach Google Translate - paused at a passage boundary, translated passages are kept; waiting for Google (best quality), retrying automatically at {t}",
        "fr": "Google Traduction injoignable - pause à la limite d'un passage, les passages traduits sont conservés ; attente de Google (meilleure qualité), nouvel essai automatique à {t}",
    },
    "offline_upgraded": {
        "vi": "Đã nâng cấp {n} đoạn dịch offline lên bản online",
        "en": "Upgraded {n} offline-translated passage(s) to the online version",
        "fr": "{n} passage(s) traduit(s) hors ligne mis à niveau vers la version en ligne",
    },
    "pt_offline": {
        "vi": "{ref}: dịch offline — nên dịch lại online",
        "en": "{ref}: translated offline — retranslate online when possible",
        "fr": "{ref} : traduit hors ligne — à retraduire en ligne si possible",
    },
    # ---- G3a MAJOR-5: 10 mau canh bao trang (app/pdf_translate.py) truoc day
    # chi co tieng Viet. Chuoi vi PHAI giong het chuoi noi phat. Ma loi / ma
    # doan (p0001-s002) KHONG dua vao ban en/fr; for_user() bo ca o ban vi.
    "pt_scan_kept_lines": {
        "vi": "{k}/{t} dòng CHƯA DỊCH (giữ nguyên tiếng gốc) - trang này CHƯA dịch 100%: {s}",
        "en": "{k}/{t} line(s) NOT translated (original text kept) - this page is NOT 100% translated: {s}",
        "fr": "{k}/{t} ligne(s) NON traduite(s) (texte d'origine conservé) - cette page n'est PAS traduite à 100 % : {s}",
    },
    "pt_scan_prot_lines": {
        "vi": "{n} dòng chữ trong hình/vùng bảo vệ giữ nguyên (không dịch để không phá hình) - trang này CHƯA dịch 100%: {s}",
        "en": "{n} line(s) of text inside a picture/protected area kept as is (not translated so the picture is not damaged) - this page is NOT 100% translated: {s}",
        "fr": "{n} ligne(s) de texte dans une image/zone protégée conservée(s) (non traduite(s) pour ne pas abîmer l'image) - cette page n'est PAS traduite à 100 % : {s}",
    },
    "pt_layout_protect": {
        "vi": "Giữ nguyên vùng hình/công thức theo mô hình bố cục: {why} (không dịch, không viết đè lên hình)",
        "en": "Picture/formula areas kept as is (found by the page layout model): {why} (not translated, nothing written over the picture)",
        "fr": "Zones d'image/de formule conservées telles quelles (repérées par le modèle de mise en page) : {why} (non traduites, rien n'est écrit sur l'image)",
    },
    "pt_layout_protect_page": {
        "vi": "giữ nguyên cả trang - mọi dòng chữ đều nằm trong vùng hình/công thức ({why}); không dịch, không viết đè",
        "en": "whole page kept as is - every line of text is inside a picture/formula area ({why}); not translated, nothing written over it",
        "fr": "page entière conservée telle quelle - toutes les lignes sont dans une zone d'image/de formule ({why}) ; non traduite, rien n'est écrit dessus",
    },
    "pt_layout_why_figure": {
        "vi": "{n} dòng nằm trong hình/ảnh minh hoạ",
        "en": "{n} line(s) inside a picture/illustration",
        "fr": "{n} ligne(s) dans une image/illustration",
    },
    "pt_layout_why_formula": {
        "vi": "{n} dòng công thức",
        "en": "{n} formula line(s)",
        "fr": "{n} ligne(s) de formule",
    },
    "pt_layout_model_error": {
        "vi": "mô hình bố cục trang bị lỗi - trang này dịch theo cách thường (không có lớp bảo vệ vùng hình theo mô hình); các trang sau vẫn thử lại.",
        "en": "the page layout model failed - this page was translated the usual way (without the model's picture protection); the next pages try again.",
        "fr": "le modèle de mise en page a échoué - cette page a été traduite de façon habituelle (sans la protection des images par le modèle) ; les pages suivantes réessaient.",
    },
    "pt_scan_group_failed": {
        "vi": "đoạn {ref} ({n} dòng) dịch không đạt ({code}) - giữ NGUYÊN CẢ ĐOẠN gốc, CHƯA DỊCH (sẽ dịch lại khi có dịch vụ trực tuyến)",
        "en": "a {n}-line passage did not pass the translation check - the whole original passage is kept, NOT translated (it will be translated again when the online service is available)",
        "fr": "un passage de {n} ligne(s) n'a pas passé le contrôle de traduction - tout le passage d'origine est conservé, NON traduit (il sera retraduit dès que le service en ligne sera disponible)",
    },
    "pt_scan_title_failed": {
        "vi": "tiêu đề {ref} ({n} dòng) dịch không đạt ({code}) - giữ NGUYÊN tiêu đề gốc, CHƯA DỊCH",
        "en": "a {n}-line heading did not pass the translation check - the original heading is kept, NOT translated",
        "fr": "un titre de {n} ligne(s) n'a pas passé le contrôle de traduction - le titre d'origine est conservé, NON traduit",
    },
    "pt_block_error": {
        "vi": "lỗi dịch đoạn {ref}: {e}",
        "vi_user": "một đoạn không dịch được - giữ nguyên bản gốc, CHƯA DỊCH (chi tiết trong file nhật ký)",
        "en": "a passage could not be translated - the original text is kept, NOT translated (details in the log file)",
        "fr": "un passage n'a pas pu être traduit - le texte d'origine est conservé, NON traduit (détails dans le fichier journal)",
    },
    # ---- B1 (MAJOR-5 con sot): canh bao co chu scan cua S2/S2b
    # (pdf_translate _layout_prose_groups / o bang / nhom nhan) - truoc day
    # khong co mau nen ban en/fr hien nguyen tieng Viet.
    "pt_scan_prose_smaller": {
        "vi": "đoạn {ref} dịch dài hơn nhiều - chữ nhỏ hơn các đoạn khác ({a} so với {b} pt) để không đè bố cục",
        "en": "a much longer translated passage - smaller text than the other passages ({a} vs {b} pt) so the layout is not overlapped",
        "fr": "un passage traduit beaucoup plus long - texte plus petit que les autres passages ({a} contre {b} pt) pour ne pas chevaucher la mise en page",
    },
    "pt_scan_cell_smaller": {
        "vi": "{n} ô bảng có bản dịch dài - chữ nhỏ hơn cỡ chung {a} pt của bảng để không đè đường kẻ",
        "en": "{n} table cell(s) with a long translation - text smaller than the table's common size {a} pt so the rules are not overlapped",
        "fr": "{n} cellule(s) de tableau à traduction longue - texte plus petit que la taille commune {a} pt du tableau pour ne pas chevaucher les filets",
    },
    "pt_scan_label_smaller": {
        "vi": "{n} nhãn cùng hàng dịch dài - chữ nhỏ hơn cỡ chung {a} pt của nhóm nhãn để không đè hình",
        "en": "{n} same-row label(s) with a long translation - text smaller than the label group's common size {a} pt so the picture is not overlapped",
        "fr": "{n} étiquette(s) de même rangée à traduction longue - texte plus petit que la taille commune {a} pt du groupe pour ne pas chevaucher l'image",
    },
    # ---- G3a MAJOR-3: nang cap offline -> online gap file user da sua
    "offline_upgrade_gave_up": {
        "vi": "{f}: còn {n} đoạn chưa dịch được bằng Google sau {k} lần tự thử (Google vẫn trả bản dịch không đạt) - các đoạn này đang giữ bản gốc hoặc bản dịch offline nên chất lượng thấp hơn, ứng dụng đã ngừng tự thử lại file này; bạn có thể bấm Dịch lại file đó (bật Ghi đè) để thử thủ công",
        "en": "{f}: {n} passage(s) still could not be translated by Google after {k} automatic attempts (Google keeps returning a translation that fails the checks) - they keep the original text or the offline translation, so quality is lower, and the app has stopped retrying this file; you can translate the file again (with Overwrite on) to retry manually",
        "fr": "{f} : {n} passage(s) n'ont toujours pas pu être traduits par Google après {k} essais automatiques (Google renvoie encore une traduction refusée) - ils gardent le texte original ou la traduction hors ligne, la qualité est donc moindre, et l'application a cessé de réessayer ce fichier ; vous pouvez retraduire le fichier (avec Écraser activé) pour réessayer manuellement",
    },
    "offline_upgrade_user_changed": {
        "vi": "Không tự nâng cấp bản dịch offline của {f} vì file đã được sửa sau khi xuất - file của bạn được giữ nguyên",
        "en": "The offline translation of {f} was not upgraded automatically because the file was changed after export - your file is kept as it is",
        "fr": "La traduction hors ligne de {f} n'a pas été mise à niveau automatiquement car le fichier a été modifié après l'export - votre fichier est conservé tel quel",
    },
    # ---- FIXB (G3b MAJOR-7): canh bao PDF chu / Office / song ngu / OCR trang /
    # nhap ban dich truoc day CHI co tieng Viet. Chuoi vi PHAI giong het chuoi noi
    # phat (pdf_translate.py, office.py, exporter.py, handoff.py) de nhan ra ca
    # du an cu. Loi tho ({e}) va ma loi KHONG hien cho nguoi dung (vi_user/en/fr);
    # ban day du van trong bao cao JSON. tests/test_warn_static.py chan tai phat.
    # ---- FIXP (DO NO HARM, user 2026-11-28 18:56): trang dich se hong -> giu ban goc
    "pt_dnh_page": {
        "vi": "GIỮ NGUYÊN BẢN GỐC cả trang vì {why} - trang này KHÔNG tính là đã dịch (dịch/xuất lại file để thử lại)",
        "en": "the ORIGINAL page was kept because {why} - this page does NOT count as translated (translate/export the file again to retry)",
        "fr": "la page ORIGINALE a été conservée car {why} - cette page n'est PAS comptée comme traduite (retraduisez/réexportez le fichier pour réessayer)",
    },
    "pt_dnh_block": {
        "vi": "GIỮ NGUYÊN BẢN GỐC đoạn này vì {why} (phần còn lại của trang vẫn dịch; đoạn này KHÔNG tính là đã dịch): {ref}",
        "en": "the ORIGINAL of this passage was kept because {why} (the rest of the page is still translated; this passage does NOT count as translated): {ref}",
        "fr": "l'ORIGINAL de ce passage a été conservé car {why} (le reste de la page est traduit ; ce passage n'est PAS compté comme traduit) : {ref}",
    },
    "pt_dnh_why_overlap": {
        "vi": "bản dịch sẽ đè lên chữ khác",
        "en": "the translation would overlap other text",
        "fr": "la traduction chevaucherait d'autres textes",
    },
    "pt_dnh_why_overflow": {
        "vi": "bản dịch tràn ra ngoài trang",
        "en": "the translation would run off the page",
        "fr": "la traduction déborderait de la page",
    },
    "pt_dnh_why_image": {
        "vi": "bản dịch sẽ che hoặc làm hỏng hình ảnh",
        "en": "the translation would cover or damage a picture",
        "fr": "la traduction masquerait ou abîmerait une image",
    },
    "pt_dnh_why_protected": {
        "vi": "bản dịch sẽ viết đè lên hình/bảng/công thức",
        "en": "the translation would be written over a picture/table/formula",
        "fr": "la traduction serait écrite sur une image/un tableau/une formule",
    },
    "pt_dnh_why_tofu": {
        "vi": "phông chữ thiếu ký tự (sẽ hiện ô vuông)",
        "en": "the font lacks some characters (they would show as boxes)",
        "fr": "la police n'a pas certains caractères (ils s'afficheraient en carrés)",
    },
    "pt_dnh_why_junk": {
        "vi": "bản dịch còn ký tự rác/lỗi mã",
        "en": "the translation contains junk/garbled characters",
        "fr": "la traduction contient des caractères parasites/illisibles",
    },
    "pt_dnh_why_lost": {
        "vi": "một phần nội dung trang sẽ bị mất",
        "en": "part of the page content would be lost",
        "fr": "une partie du contenu de la page serait perdue",
    },
    "pt_dnh_why_number": {
        "vi": "bản dịch sẽ làm mất hoặc lệch số liệu/đơn vị của bản gốc",
        "en": "numbers/units of the original would be lost or misplaced",
        "fr": "des nombres/unités de l'original seraient perdus ou déplacés",
    },
    # MINORFIX-C A8: giu goc vi mat so -> neu ro so bi mat
    "pt_dnh_why_number_n": {
        "vi": "bản dịch sẽ làm mất hoặc lệch số liệu/đơn vị của bản gốc (số: {nums})",
        "en": "numbers/units of the original would be lost or misplaced (numbers: {nums})",
        "fr": "des nombres/unités de l'original seraient perdus ou déplacés (nombres : {nums})",
    },
    "pt_text_kept_blocks": {
        "vi": "{n} đoạn CHƯA DỊCH (giữ nguyên tiếng gốc) - trang này CHƯA dịch 100%",
        "en": "{n} passage(s) NOT translated (original text kept) - this page is NOT 100% translated",
        "fr": "{n} passage(s) NON traduit(s) (texte d'origine conservé) - cette page n'est PAS traduite à 100 %",
    },
    "pt_preserved_toc": {
        "vi": "giữ nguyên cả trang (toc) - không dịch",
        "vi_user": "giữ nguyên cả trang mục lục - không dịch",
        "en": "whole table-of-contents page kept as is - not translated",
        "fr": "page de table des matières conservée telle quelle - non traduite",
    },
    "pt_preserved_index": {
        "vi": "giữ nguyên cả trang (index) - không dịch",
        "vi_user": "giữ nguyên cả trang chỉ mục - không dịch",
        "en": "whole index page kept as is - not translated",
        "fr": "page d'index conservée telle quelle - non traduite",
    },
    "pt_preserved_references": {
        "vi": "giữ nguyên cả trang (references) - không dịch",
        "vi_user": "giữ nguyên cả trang tài liệu tham khảo - không dịch: dịch trích dẫn sẽ làm sai tên tác giả, tên bài, tên tạp chí",
        "en": "whole references page kept as is - not translated: translating citations would corrupt author names, titles and journal names",
        "fr": "page de références conservée telle quelle - non traduite : traduire les citations fausserait les noms d'auteurs, les titres et les revues",
    },
    "pt_preserved_nomenclature": {
        "vi": "giữ nguyên cả trang (nomenclature) - không dịch",
        "vi_user": "giữ nguyên cả trang danh mục ký hiệu - không dịch",
        "en": "whole nomenclature/glossary page kept as is - not translated",
        "fr": "page de nomenclature/glossaire conservée telle quelle - non traduite",
    },
    "pt_dual_failed": {
        "vi": "Không xuất được bản song ngữ ({code}) - bản đơn ngữ vẫn được giao",
        "vi_user": "Không xuất được bản song ngữ - bản đơn ngữ vẫn được giao",
        "en": "Could not export the bilingual version - the single-language version is still delivered",
        "fr": "Impossible d'exporter la version bilingue - la version monolingue est quand même livrée",
    },
    "pt_dual_style_fallback": {
        "vi": "Bản song ngữ kiểu {a} lỗi - đã tự xuất kiểu {b} thay thế",
        "en": "The bilingual style \"{a}\" failed - style \"{b}\" was exported automatically instead",
        "fr": "Le style bilingue « {a} » a échoué - le style « {b} » a été exporté automatiquement à la place",
    },
    "dual_style_side": {
        "vi": "side-by-side",
        "vi_user": "Cạnh nhau",
        "en": "Side by side",
        "fr": "Côte à côte",
    },
    "dual_style_alt": {
        "vi": "alternating",
        "vi_user": "Xen kẽ từng trang",
        "en": "Alternating pages",
        "fr": "Pages alternées",
    },
    "dual_style_layers": {
        "vi": "layers",
        "vi_user": "Hai lớp bật/tắt",
        "en": "Two layers (toggle)",
        "fr": "Deux calques (à bascule)",
    },
    "pt_dual_warn": {
        "vi": "Song ngữ: {w}",
        "en": "Bilingual: {w}",
        "fr": "Bilingue : {w}",
    },
    "exp_dual_links_layer": {
        "vi": "Lop Original: {n} link goc khong copy (annotation khong gan OCG duoc - chi lop dich co link)",
        "vi_user": "Lớp bản gốc: {n} liên kết gốc không sao chép được (chỉ lớp bản dịch có liên kết)",
        "en": "Original layer: {n} original link(s) not copied (only the translated layer has links)",
        "fr": "Calque d'origine : {n} lien(s) d'origine non copié(s) (seul le calque traduit a des liens)",
    },
    "exp_dual_links_dropped": {
        "vi": "{a}/{b} link khong chuyen duoc (loai khong ho tro / dich ngoai pham vi)",
        "vi_user": "{a}/{b} liên kết không chuyển được (loại không hỗ trợ / đích ngoài phạm vi)",
        "en": "{a}/{b} link(s) could not be carried over (unsupported type / target out of range)",
        "fr": "{a}/{b} lien(s) n'ont pas pu être repris (type non pris en charge / cible hors limites)",
    },
    # FIXI-P2 (G3h H-6): exporter.py nay phat chuoi CO DAU; mau cu giu de doc du an cu.
    "exp_dual_links_layer_v2": {
        "vi": "Lớp bản gốc: {n} liên kết gốc không sao chép được (chỉ lớp bản dịch có liên kết)",
        "en": "Original layer: {n} original link(s) not copied (only the translated layer has links)",
        "fr": "Calque d'origine : {n} lien(s) d'origine non copié(s) (seul le calque traduit a des liens)",
    },
    "exp_dual_links_dropped_v2": {
        "vi": "{a}/{b} liên kết không chuyển được (loại không hỗ trợ / đích ngoài phạm vi)",
        "en": "{a}/{b} link(s) could not be carried over (unsupported type / target out of range)",
        "fr": "{a}/{b} lien(s) n'ont pas pu être repris (type non pris en charge / cible hors limites)",
    },
    "pt_overflow_after_write": {
        "vi": "bản dịch tràn sau khi viết (vượt khung gốc/khối bên dưới): {ref}",
        "en": "translation overflowed after writing (beyond the original box / into the block below): {ref}",
        "fr": "la traduction déborde après écriture (hors du cadre d'origine / sur le bloc suivant) : {ref}",
    },
    "pt_formula_step_skipped": {
        "vi": "bỏ qua bước nhận diện công thức: {e}",
        "vi_user": "bỏ qua bước nhận diện công thức (trang vẫn được dịch)",
        "en": "formula detection step skipped (the page is still translated)",
        "fr": "étape de détection des formules ignorée (la page est quand même traduite)",
    },
    "pt_layout_step_skipped": {
        "vi": "bỏ qua bước bố cục giống gốc (dùng cách co chữ trong khung): {e}",
        "vi_user": "bỏ qua bước bố cục giống gốc (dùng cách co chữ trong khung)",
        "en": "original-like layout step skipped (text shrunk to fit inside each box instead)",
        "fr": "étape de mise en page fidèle ignorée (texte réduit pour tenir dans chaque cadre à la place)",
    },
    "pt_cell_qa": {
        "vi": "{w} | ô bảng {ref}",
        "vi_user": "{w} (ô bảng {ref})",
        "en": "{w} (table cell {ref})",
        "fr": "{w} (cellule de tableau {ref})",
    },
    "pt_audit_errors": {
        "vi": "Kiểm chứng sau xuất phát hiện {n} lỗi (mã: {codes}) - file vẫn được giao, hãy kiểm tra lại",
        "vi_user": "Kiểm chứng sau xuất phát hiện {n} lỗi - file vẫn được giao, hãy kiểm tra lại",
        "en": "The check after export found {n} problem(s) - the file was still delivered, please review it",
        "fr": "La vérification après export a trouvé {n} problème(s) - le fichier est quand même livré, veuillez le vérifier",
    },
    "pt_exists_skipped": {
        "vi": "File dịch đã tồn tại, bỏ qua: {f}",
        "en": "Translated file already exists, skipped: {f}",
        "fr": "Le fichier traduit existe déjà, ignoré : {f}",
    },
    "pt_empty_translation": {
        "vi": "đoạn dịch ra trống: {ref}",
        "en": "the translation came back empty - original passage kept: {ref}",
        "fr": "la traduction est revenue vide - passage d'origine conservé : {ref}",
    },
    "pt_formula_placeholder": {
        "vi": "ký tự giữ chỗ công thức hỏng - giữ nguyên đoạn: {ref}",
        "en": "formula placeholder damaged - passage kept as is: {ref}",
        "fr": "marqueur de formule endommagé - passage conservé tel quel : {ref}",
    },
    "pt_cell_error": {
        "vi": "lỗi dịch ô bảng {ref}: {e}",
        "vi_user": "một ô bảng không dịch được - giữ nguyên bản gốc, CHƯA DỊCH",
        "en": "a table cell could not be translated - the original text is kept, NOT translated",
        "fr": "une cellule de tableau n'a pas pu être traduite - le texte d'origine est conservé, NON traduit",
    },
    "pt_overflow_kept": {
        "vi": "bản dịch tràn khỏi khung - giữ nguyên gốc: {ref}",
        "en": "translation does not fit the box - original kept: {ref}",
        "fr": "la traduction déborde du cadre - original conservé : {ref}",
    },
    "pt_shrunk_max": {
        "vi": "bản dịch dài hơn khung gốc, đã co nhỏ tối đa: {ref}",
        "en": "translation longer than the original box - text shrunk as far as allowed: {ref}",
        "fr": "traduction plus longue que le cadre d'origine - texte réduit au maximum autorisé : {ref}",
    },
    "pt_inline_formula_fail": {
        "vi": "viết công thức nội dòng thất bại - đã khôi phục chữ gốc: {ref}",
        "en": "writing the inline formula failed - original text restored: {ref}",
        "fr": "échec d'écriture de la formule en ligne - texte d'origine restauré : {ref}",
    },
    "pt_write_fail_restored": {
        "vi": "viết bản dịch thất bại dù đã kiểm tra - đã khôi phục chữ gốc: {ref}",
        "en": "writing the translation failed despite the checks - original text restored: {ref}",
        "fr": "échec d'écriture de la traduction malgré les vérifications - texte d'origine restauré : {ref}",
    },
    "pt_write_fail_lost": {
        "vi": "viết bản dịch thất bại và không khôi phục được gốc: {ref}",
        "en": "writing the translation failed and the original text could not be restored: {ref}",
        "fr": "échec d'écriture de la traduction et texte d'origine non restauré : {ref}",
    },
    "pt_mixed_write_fail_restored": {
        "vi": "viết bản dịch hỗn hợp kiểu thất bại - đã khôi phục chữ gốc: {ref}",
        "en": "writing the mixed-style translation failed - original text restored: {ref}",
        "fr": "échec d'écriture de la traduction à styles mixtes - texte d'origine restauré : {ref}",
    },
    "pt_mixed_write_fail_lost": {
        "vi": "viết bản dịch hỗn hợp kiểu thất bại và không khôi phục được gốc: {ref}",
        "en": "writing the mixed-style translation failed and the original text could not be restored: {ref}",
        "fr": "échec d'écriture de la traduction à styles mixtes et texte d'origine non restauré : {ref}",
    },
    "pt_scan_rows_unsure": {
        "vi": "{n} hàng bảng không tách chắc chắn được thành từng ô - dịch cả hàng như cũ, nên kiểm tra",
        "en": "{n} table row(s) could not be split into cells reliably - each row was translated as a whole, please check",
        "fr": "{n} ligne(s) de tableau n'ont pas pu être découpées en cellules de façon sûre - chaque ligne a été traduite en entier, à vérifier",
    },
    "pt_rtl_lib_missing": {
        "vi": "Chưa cài thư viện hiển thị chữ Ả Rập nên chữ có thể hiển thị rời - xem hướng dẫn cài đặt trong README",
        "en": "The Arabic text-shaping library is not installed, so letters may appear disconnected - see the installation guide in the README",
        "fr": "La bibliothèque d'affichage de l'arabe n'est pas installée, les lettres peuvent apparaître séparées - voir le guide d'installation dans le README",
    },
    "pt_fake_italic": {
        "vi": "không có font nghiêng thật - đã nghiêng tổng hợp: {ref}",
        "en": "no real italic font - slanted text simulated: {ref}",
        "fr": "pas de vraie police italique - italique simulé : {ref}",
    },
    "pt_glyph_kept": {
        "vi": "font dịch thiếu ký tự - giữ nguyên đoạn: {ref}",
        "en": "translation font lacks characters - passage kept: {ref}",
        "fr": "caractères absents de la police - passage conservé : {ref}",
    },
    "pt_nofit_kept": {
        "vi": "bản dịch không vừa khung - giữ nguyên gốc: {ref}",
        "en": "translation does not fit the box - original kept: {ref}",
        "fr": "la traduction ne tient pas dans le cadre - original conservé : {ref}",
    },
    "pt_scan_no_lines": {
        "vi": "OCR không tìm được dòng chữ nào - giữ nguyên trang gốc",
        "en": "OCR found no line of text - original page kept",
        "fr": "l'OCR n'a trouvé aucune ligne de texte - page d'origine conservée",
    },
    "pt_scan_ocr_failed": {
        "vi": "không OCR được - giữ nguyên trang gốc (E-OCR-02)",
        "vi_user": "không đọc được chữ trên trang (OCR lỗi) - giữ nguyên trang gốc",
        "en": "text on the page could not be read (OCR failed) - original page kept",
        "fr": "le texte de la page n'a pas pu être lu (échec de l'OCR) - page d'origine conservée",
    },
    # FIXP (do no harm): ban dich Office lam mat doi tuong -> giu nguyen file goc
    "office_dnh_units": {
        "vi": "GIỮ NGUYÊN BẢN GỐC {n} đoạn/ô/khung chữ trong {part} vì bản dịch sẽ làm mất hoặc sai lệch liên kết, chú thích, hình trong dòng hay định dạng - chỉ đúng các chỗ đó, phần còn lại của file vẫn dịch (các chỗ đó KHÔNG tính là đã dịch)",
        "en": "the ORIGINAL of {n} paragraph(s)/cell(s)/text box(es) in {part} was kept because the translation would lose or alter links, notes, inline pictures or formatting - only those spots, the rest of the file is translated (those spots do NOT count as translated)",
        "fr": "l'ORIGINAL de {n} paragraphe(s)/cellule(s)/zone(s) de texte dans {part} a été conservé car la traduction ferait perdre ou altérerait des liens, notes, images en ligne ou la mise en forme - seulement ces endroits, le reste du fichier est traduit (ces endroits ne sont PAS comptés comme traduits)",
    },
    "office_dnh_part": {
        "vi": "GIỮ NGUYÊN BẢN GỐC phần {part} vì bản dịch sẽ làm mất hoặc sai lệch nội dung không phải chữ của phần đó - phần còn lại của file vẫn dịch (phần này KHÔNG tính là đã dịch)",
        "en": "the ORIGINAL of part {part} was kept because the translation would lose or alter its non-text content - the rest of the file is translated (this part does NOT count as translated)",
        "fr": "l'ORIGINAL de la partie {part} a été conservé car la traduction ferait perdre ou altérerait son contenu non textuel - le reste du fichier est traduit (cette partie n'est PAS comptée comme traduite)",
    },
    "office_dnh_kept": {
        "vi": "GIỮ NGUYÊN BẢN GỐC cả file vì bản dịch sẽ làm mất hoặc sai lệch hình, khung chữ, bảng hay định dạng của file gốc - file này KHÔNG tính là đã dịch",
        "en": "the ORIGINAL file was kept because the translation would lose or alter pictures, text boxes, tables or formatting of the original - this file does NOT count as translated",
        "fr": "le fichier ORIGINAL a été conservé car la traduction ferait perdre ou altérerait des images, zones de texte, tableaux ou la mise en forme de l'original - ce fichier n'est PAS compté comme traduit",
    },
    # FIXP: dau/chan trang Excel (ma &P/&D...) - chua dich, giu goc va bao
    "office_xlsx_hf_kept": {
        "vi": "{n} đầu trang/chân trang Excel giữ nguyên bản gốc vì chưa hỗ trợ dịch phần này (chưa dịch)",
        "en": "{n} Excel header(s)/footer(s) kept in the original because translating them is not supported yet (not translated)",
        "fr": "{n} en-tête(s)/pied(s) de page Excel conservé(s) dans l'original car leur traduction n'est pas encore prise en charge (non traduit)",
    },
    # FIXP: PDF song ngu (PyMuPDF) - ky tu khong font nao co
    "bil_font_missing": {
        "vi": "{n} đoạn có ký tự không font nào hiển thị được (có thể hiện ô vuông) - hãy đối chiếu bản gốc ở các đoạn đó",
        "en": "{n} passage(s) contain characters no available font can display (may show as boxes) - check them against the original",
        "fr": "{n} passage(s) contiennent des caractères qu'aucune police disponible ne peut afficher (carrés possibles) - vérifiez-les avec l'original",
    },
    "office_offline_blocks": {
        "vi": "{n} đoạn dịch offline — sẽ tự dịch lại bằng Google khi có mạng",
        "en": "{n} passage(s) translated offline — will be re-translated with Google automatically when online",
        "fr": "{n} passage(s) traduit(s) hors ligne — à retraduire automatiquement par Google dès que la connexion sera disponible",
    },
    "office_num_fallback": {
        "vi": "{n} đoạn: bản dịch trực tuyến bị loại vì số không khớp bản gốc — đã dịch offline thay thế",
        "en": "{n} passage(s): the online translation was rejected because its numbers did not match the original — translated offline instead",
        "fr": "{n} passage(s) : la traduction en ligne a été rejetée car ses nombres ne correspondaient pas à l'original — traduit(s) hors ligne à la place",
    },
    # FIXJ-P (AUDIT_FIXHI M-2 / m-3)
    "office_partial": {
        "vi": "{n} ô/đoạn chỉ dịch được một phần — phần còn lại giữ nguyên bản gốc",
        "en": "{n} cell(s)/passage(s) only partly translated — the rest is kept in the original",
        "fr": "{n} cellule(s)/passage(s) traduit(s) seulement en partie — le reste est conservé dans l'original",
    },
    "office_axis_title_v2": {
        "vi": "Không dịch được tiêu đề trục biểu đồ: {e}",
        "vi_user": "Không dịch được tiêu đề trục biểu đồ - giữ nguyên bản gốc",
        "en": "Could not translate a chart axis title - original kept",
        "fr": "Impossible de traduire un titre d'axe de graphique - original conservé",
    },
    # FIXJ-P2: dich xuat khong phai file thuong (thiet bi / thu muc / pipe / ten
    # danh rieng Windows) -> chan TRUOC khi ghi; file sau khi ghi khong dung -> bao loi.
    "export_dest_bad": {
        "vi": "Không xuất được vào “{name}”: đây không phải là một file thường (thiết bị, thư mục, "
              "pipe hoặc tên dành riêng của Windows như CON, NUL, COM1). Chưa ghi gì — hãy chọn tên file khác.",
        "en": "Cannot export to “{name}”: it is not a regular file (a device, folder, pipe or a reserved "
              "Windows name such as CON, NUL, COM1). Nothing was written — please choose another file name.",
        "fr": "Impossible d'exporter vers « {name} » : ce n'est pas un fichier ordinaire (périphérique, dossier, "
              "tube ou nom réservé de Windows comme CON, NUL, COM1). Rien n'a été écrit — choisissez un autre nom de fichier.",
    },
    "export_dest_unverified": {
        "vi": "Xuất chưa thành công: sau khi ghi, “{name}” không có trên ổ đĩa, không phải file thường hoặc "
              "rỗng (0 byte). Hãy kiểm tra ổ đĩa / thư mục rồi xuất lại.",
        "en": "Export did not succeed: after writing, “{name}” is missing, not a regular file or empty "
              "(0 bytes). Please check the drive / folder and export again.",
        "fr": "L'export n'a pas abouti : après l'écriture, « {name} » est absent, n'est pas un fichier ordinaire "
              "ou est vide (0 octet). Vérifiez le disque / le dossier puis exportez de nouveau.",
    },
    # FIXK-P (G3j F12/F13): ten ket thuc bang dau cham / khoang trang; file tam hong
    # truoc khi thay file dich.
    "export_dest_trailing": {
        "vi": "Không xuất được vào “{name}”: tên file kết thúc bằng dấu chấm hoặc khoảng trắng — Windows sẽ tự "
              "cắt đi và có thể ghi đè file khác. Chưa ghi gì — hãy chọn tên file khác.",
        "en": "Cannot export to “{name}”: the file name ends with a dot or a space — Windows would silently strip it "
              "and could overwrite another file. Nothing was written — please choose another file name.",
        "fr": "Impossible d'exporter vers « {name} » : le nom de fichier se termine par un point ou une espace — "
              "Windows le supprimerait et pourrait écraser un autre fichier. Rien n'a été écrit — choisissez un autre nom de fichier.",
    },
    "export_temp_invalid": {
        "vi": "Xuất chưa thành công: tệp vừa tạo cho “{name}” bị lỗi (rỗng hoặc không mở được). File cũ vẫn "
              "nguyên vẹn — hãy xuất lại.",
        "en": "Export did not succeed: the file just created for “{name}” is damaged (empty or cannot be opened). "
              "The old file is untouched — please export again.",
        "fr": "L'export n'a pas abouti : le fichier qui vient d'être créé pour « {name} » est endommagé (vide ou "
              "illisible). L'ancien fichier est intact — exportez de nouveau.",
    },
    "office_num_kept": {
        "vi": "{n} đoạn giữ nguyên bản gốc vì số trong bản dịch không khớp bản gốc",
        "en": "{n} passage(s) kept in the original because the numbers in the translation did not match the original",
        "fr": "{n} passage(s) conservé(s) dans l'original car les nombres de la traduction ne correspondaient pas à l'original",
    },
    "office_chart_title": {
        "vi": "Khong dich duoc tieu de bieu do: {e}",
        "vi_user": "Không dịch được tiêu đề biểu đồ - giữ nguyên bản gốc",
        "en": "Could not translate a chart title - original kept",
        "fr": "Impossible de traduire un titre de graphique - original conservé",
    },
    "office_comment": {
        "vi": "Khong dich duoc ghi chu o {w}: {e}",
        "vi_user": "Không dịch được ghi chú ở ô {w} - giữ nguyên bản gốc",
        "en": "Could not translate the comment in cell {w} - original kept",
        "fr": "Impossible de traduire le commentaire de la cellule {w} - original conservé",
    },
    # FIXI-P (G3h H-6): office.py nay phat chuoi CO DAU (truoc day "Khong dich duoc
    # doan ..." khong dau lot thang ra o canh bao/bao cao). Mau cu (khong dau)
    # o tren giu lai de doc du an / bao cao cu.
    "office_tr_para_v2": {
        "vi": "Không dịch được đoạn '{t}...': {e}",
        "vi_user": "Không dịch được đoạn '{t}...' - giữ nguyên bản gốc",
        "en": "Could not translate paragraph '{t}...' - original kept",
        "fr": "Impossible de traduire le paragraphe '{t}...' - original conservé",
    },
    "office_wr_para_v2": {
        "vi": "Không ghi được đoạn '{t}...': {e}",
        "vi_user": "Không ghi được đoạn '{t}...' - giữ nguyên bản gốc",
        "en": "Could not write paragraph '{t}...' - original kept",
        "fr": "Impossible d'écrire le paragraphe '{t}...' - original conservé",
    },
    "office_chart_v2": {
        "vi": "Không dịch được tiêu đề biểu đồ {w}: {e}",
        "vi_user": "Không dịch được tiêu đề biểu đồ {w} - giữ nguyên bản gốc",
        "en": "Could not translate chart title {w} - original kept",
        "fr": "Impossible de traduire le titre du graphique {w} - original conservé",
    },
    "office_chart_title_v2": {
        "vi": "Không dịch được tiêu đề biểu đồ: {e}",
        "vi_user": "Không dịch được tiêu đề biểu đồ - giữ nguyên bản gốc",
        "en": "Could not translate a chart title - original kept",
        "fr": "Impossible de traduire un titre de graphique - original conservé",
    },
    "office_cell_v2": {
        "vi": "Không dịch được ô {w}: {e}",
        "vi_user": "Không dịch được ô {w} - giữ nguyên bản gốc",
        "en": "Could not translate cell {w} - original kept",
        "fr": "Impossible de traduire la cellule {w} - original conservé",
    },
    "office_comment_v2": {
        "vi": "Không dịch được ghi chú ở ô {w}: {e}",
        "vi_user": "Không dịch được ghi chú ở ô {w} - giữ nguyên bản gốc",
        "en": "Could not translate the comment in cell {w} - original kept",
        "fr": "Impossible de traduire le commentaire de la cellule {w} - original conservé",
    },
    # FIXB (G3b MINOR-6): che do (3) thieu goi dich offline cho cap ngon ngu.
    "offline_pack_missing": {
        "vi": "Chế độ «Chỉ dịch offline» (không dùng mạng): máy chưa có bộ dịch offline {pair} - đoạn này CHƯA DỊCH, giữ nguyên bản gốc, không gửi lên Google. Cần tải bộ dịch offline (nút «Tải bộ dịch offline…» hoặc Cài đặt › Dịch offline); tải xong, ứng dụng tự dịch tiếp",
        "en": "“Offline only” mode (no Internet): the offline pack {pair} is not on this computer - this passage is NOT translated, the original is kept, nothing is sent to Google. The offline pack is needed (“Download offline pack…” button or Settings › Offline translation); once downloaded, translation resumes automatically",
        "fr": "Mode « Hors ligne uniquement » (sans Internet) : le module hors ligne {pair} n'est pas sur l'ordinateur - ce passage n'est PAS traduit, l'original est conservé, rien n'est envoyé à Google. Le module hors ligne est nécessaire (bouton « Télécharger le module hors ligne… » ou Paramètres › Traduction hors ligne) ; une fois téléchargé, la traduction reprend automatiquement",
    },
    "handoff_empty_src": {
        "vi": "{f} dong {n}: 'src' rong, bo qua doan",
        "vi_user": "{f} dòng {n}: thiếu câu gốc ('src' rỗng), bỏ qua đoạn",
        "en": "{f} line {n}: source text ('src') is empty, passage skipped",
        "fr": "{f} ligne {n} : texte source ('src') vide, passage ignoré",
    },
    "handoff_empty_src_v2": {  # FIXI-P2 (G3h H-6): handoff.py nay phat chuoi CO DAU
        "vi": "{f} dòng {n}: thiếu câu gốc ('src' rỗng), bỏ qua đoạn",
        "en": "{f} line {n}: source text ('src') is empty, passage skipped",
        "fr": "{f} ligne {n} : texte source ('src') vide, passage ignoré",
    },
    "handoff_mojibake": {
        "vi": "{f} dòng {n}: 'dst' vẫn lỗi mã, bỏ qua đoạn",
        "en": "{f} line {n}: the translation ('dst') still has garbled characters, passage skipped",
        "fr": "{f} ligne {n} : la traduction ('dst') contient encore des caractères corrompus, passage ignoré",
    },
    "handoff_placeholder": {
        "vi": "{f} dòng {n}: ký tự giữ chỗ src/dst khác nhau, bỏ qua đoạn",
        "en": "{f} line {n}: placeholders differ between src and dst, passage skipped",
        "fr": "{f} ligne {n} : marqueurs différents entre src et dst, passage ignoré",
    },
    # ---- AE (v1.6.7): muc luc PDF (app/pdf_outline.py)
    "outline_kept": {
        "vi": "Mục lục: {n} tiêu đề chưa dịch được - giữ nguyên chữ gốc: {s}",
        "en": "Bookmarks: {n} title(s) could not be translated - original text kept: {s}",
        "fr": "Signets : {n} titre(s) non traduit(s) - texte d'origine conservé : {s}",
    },
    "outline_offline": {
        "vi": "Mục lục: {n} tiêu đề được dịch bằng bộ dịch offline",
        "en": "Bookmarks: {n} title(s) translated with the offline translator",
        "fr": "Signets : {n} titre(s) traduit(s) avec le traducteur hors ligne",
    },
    "outline_review": {
        "vi": "Mục lục: {n} tiêu đề có ký hiệu khác bản gốc - hãy kiểm tra lại",
        "en": "Bookmarks: {n} title(s) have symbols that differ from the original - please check",
        "fr": "Signets : {n} titre(s) contiennent des symboles différents de l'original - à vérifier",
    },
    "outline_dest_dropped": {
        "vi": "Mục lục: {n} mục trỏ tới trang không có trong bản dịch - vẫn giữ tiêu đề nhưng bỏ liên kết trang",
        "en": "Bookmarks: {n} item(s) point to a page not in the translation - title kept, page link removed",
        "fr": "Signets : {n} élément(s) pointent vers une page absente de la traduction - titre conservé, lien de page supprimé",
    },
    "outline_write_fail": {
        "vi": "Mục lục: không ghi được {n} mục vào bản dịch - bản dịch vẫn được giao, chỉ thiếu mục lục",
        "en": "Bookmarks: could not write {n} item(s) into the translation - the translation is still delivered, only without bookmarks",
        "fr": "Signets : impossible d'écrire {n} élément(s) dans la traduction - la traduction est livrée, sans signets",
    },
    # ---- PMT-8/PMT-9 (1.6.8): lop chu an/trung, ky tu goc khong giai ma duoc
    "pmt8_hidden_layer": {
        "vi": "Trang scan có sẵn lớp chữ OCR ẩn cũ - app không dùng lớp đó mà tự đọc lại trang",
        "en": "Scanned page with an old hidden OCR text layer - the app ignored that layer and read the page itself",
        "fr": "Page numérisée avec une ancienne couche OCR cachée - l'application l'a ignorée et a relu la page elle-même",
    },
    "pmt8_dup_dropped": {
        "vi": "Bỏ {n} đoạn chữ ẩn/trắng trùng chữ và trùng chỗ với chữ thật (tránh dịch và vẽ 2 lần)",
        "en": "Dropped {n} hidden/white text copies duplicating visible text at the same place (avoids translating and drawing twice)",
        "fr": "{n} copies de texte cachées/blanches identiques au texte visible au même endroit supprimées (évite une double traduction)",
    },
    "pmt2_src_damaged": {
        "vi": "Trang gốc hỏng một phần (PDF gốc bị lỗi: {why}) - có thể thiếu chữ so với bản in, trang này KHÔNG tính là đã dịch đủ; hãy so với bản gốc",
        "en": "Source page partly damaged (broken source PDF: {why}) - text may be missing compared with the printed page; this page is NOT counted as fully translated; compare with the original",
        "fr": "Page source partiellement endommagée (PDF source défectueux : {why}) - du texte peut manquer ; cette page n'est PAS comptée comme entièrement traduite ; comparez avec l'original",
    },
    "pmt9_undecodable": {
        "vi": "{n} đoạn có ký tự gốc không giải mã được (phông thiếu bảng mã) - đã tô vàng, hãy so với bản gốc",
        "en": "{n} passages contain source characters that cannot be decoded (font without encoding table) - highlighted yellow, compare with the original",
        "fr": "{n} passages contiennent des caractères source indéchiffrables (police sans table d'encodage) - surlignés en jaune, comparez avec l'original",
    },
    "nc_reread": {
        "vi": "{n} đoạn phông hỏng đã được đọc lại bằng OCR từ hình trang và dịch theo chữ đọc được - vẫn tô vàng, hãy so với bản gốc",
        "en": "{n} passages with a broken font were re-read by OCR from the page image and translated from the text read - still highlighted yellow, compare with the original",
        "fr": "{n} passages à police défectueuse ont été relus par OCR sur l'image de la page et traduits d'après le texte lu - toujours surlignés en jaune, comparez avec l'original",
    },
}
# HARDEN (v1.6.7): mau G3-G6 o app/harden_msgs.py (file rieng, tranh dung file).
from .harden_msgs import HARDEN_TEMPLATES as _HARDEN_T  # noqa: E402

TEMPLATES.update(_HARDEN_T)

# ---- GUARD (v1.6.7): bat loi toan cuc (app/crash_guard.py) + mo app lan 2
# (app/single_instance.py). Dict RIENG (gop vao TEMPLATES ngay duoi) de sua cuoi
# TEMPLATES khong vo tinh xoa mat. Cau bao 1 dong, KHONG duong dan, KHONG
# traceback (chi tiet day du nam trong sachdich.log).
GUARD_TEMPLATES = {
    "guard_crash_job": {
        "vi": "Lỗi bất ngờ khi dịch — đã tạm dừng đợt dịch và lưu tiến độ. Bấm “Tiếp tục dịch” để chạy tiếp; “Xem chi tiết” để xem lỗi.",
        "en": "Unexpected error while translating — the run was paused and progress saved. Press “Resume translation” to continue; “Details” shows the error.",
        "fr": "Erreur inattendue pendant la traduction — la traduction a été mise en pause et la progression enregistrée. Cliquez sur « Reprendre la traduction » pour continuer ; « Détails » affiche l'erreur.",
    },
    "guard_crash_bg_job": {
        "vi": "Lỗi bất ngờ ở tác vụ nền — đã tạm dừng đợt dịch và lưu tiến độ. Bấm “Tiếp tục dịch” để chạy tiếp; “Xem chi tiết” để xem lỗi.",
        "en": "Unexpected error in a background task — the run was paused and progress saved. Press “Resume translation” to continue; “Details” shows the error.",
        "fr": "Erreur inattendue dans une tâche de fond — la traduction a été mise en pause et la progression enregistrée. Cliquez sur « Reprendre la traduction » pour continuer ; « Détails » affiche l'erreur.",
    },
    "guard_crash_job_unsaved": {
        "vi": "Lỗi bất ngờ khi dịch — đã tạm dừng đợt dịch nhưng KHÔNG ghi được tiến độ ra đĩa. Đừng đóng app: bấm “Tiếp tục dịch” để chạy tiếp; “Xem chi tiết” để xem lỗi.",
        "en": "Unexpected error while translating — the run was paused but progress could NOT be saved to disk. Do not close the app: press “Resume translation” to continue; “Details” shows the error.",
        "fr": "Erreur inattendue pendant la traduction — la traduction a été mise en pause mais la progression n'a PAS pu être enregistrée sur le disque. Ne fermez pas l'application : cliquez sur « Reprendre la traduction » pour continuer ; « Détails » affiche l'erreur.",
    },
    "guard_crash_bg_job_unsaved": {
        "vi": "Lỗi bất ngờ ở tác vụ nền — đã tạm dừng đợt dịch nhưng KHÔNG ghi được tiến độ ra đĩa. Đừng đóng app: bấm “Tiếp tục dịch” để chạy tiếp; “Xem chi tiết” để xem lỗi.",
        "en": "Unexpected error in a background task — the run was paused but progress could NOT be saved to disk. Do not close the app: press “Resume translation” to continue; “Details” shows the error.",
        "fr": "Erreur inattendue dans une tâche de fond — la traduction a été mise en pause mais la progression n'a PAS pu être enregistrée sur le disque. Ne fermez pas l'application : cliquez sur « Reprendre la traduction » pour continuer ; « Détails » affiche l'erreur.",
    },
    "guard_crash_idle": {
        "vi": "Lỗi bất ngờ — đã ghi vào nhật ký, app vẫn chạy bình thường. Bấm “Xem chi tiết” để xem lỗi.",
        "en": "Unexpected error — written to the log, the app keeps working normally. Press “Details” to see the error.",
        "fr": "Erreur inattendue — consignée dans le journal, l'application continue de fonctionner. Cliquez sur « Détails » pour voir l'erreur.",
    },
    "guard_title": {
        "vi": "SachDich Pro — lỗi bất ngờ",
        "en": "SachDich Pro — unexpected error",
        "fr": "SachDich Pro — erreur inattendue",
    },
    "guard_btn_resume": {
        "vi": "Tiếp tục dịch",
        "en": "Resume translation",
        "fr": "Reprendre la traduction",
    },
    "guard_btn_details": {"vi": "Xem chi tiết", "en": "Details", "fr": "Détails"},
    "guard_btn_close": {"vi": "Đóng", "en": "Close", "fr": "Fermer"},
    "guard_btn_copy": {"vi": "Sao chép", "en": "Copy", "fr": "Copier"},
    "guard_btn_open_log": {
        "vi": "Mở thư mục nhật ký",
        "en": "Open log folder",
        "fr": "Ouvrir le dossier du journal",
    },
    "guard_where_job": {"vi": "luồng dịch", "en": "translation run", "fr": "traduction en cours"},
    "guard_where_thread": {
        "vi": "tác vụ nền ({name})",
        "en": "background task ({name})",
        "fr": "tâche de fond ({name})",
    },
    "guard_where_ui": {"vi": "giao diện", "en": "user interface", "fr": "interface"},
    "guard_details": {
        "vi": "Mã lỗi: {code}\nThời điểm: {t}\nỞ đâu: {where}\nLoại lỗi: {etype}\nNội dung: {msg}\nSố lần gặp trong phiên này: {n}\nVị trí trong mã: {frames}\n\nNhật ký đầy đủ: sachdich.log trong thư mục dữ liệu của app (nút “Mở thư mục nhật ký”).",
        "en": "Error code: {code}\nTime: {t}\nWhere: {where}\nError type: {etype}\nMessage: {msg}\nTimes seen this session: {n}\nCode location: {frames}\n\nFull log: sachdich.log in the app's data folder (button “Open log folder”).",
        "fr": "Code d'erreur : {code}\nHeure : {t}\nOù : {where}\nType d'erreur : {etype}\nMessage : {msg}\nNombre d'occurrences dans cette session : {n}\nEmplacement dans le code : {frames}\n\nJournal complet : sachdich.log dans le dossier de données de l'application (bouton « Ouvrir le dossier du journal »).",
    },
    "instance_busy": {
        "vi": "SachDich Pro đang mở nhưng không trả lời. Mở thêm một cửa sổ mới? (Bản đang mở có thể bị treo — đóng nó trong Trình quản lý tác vụ rồi mở lại sẽ an toàn hơn.)",
        "en": "SachDich Pro is already open but not responding. Open another window anyway? (The open copy may be frozen — closing it in Task Manager and opening again is safer.)",
        "fr": "SachDich Pro est déjà ouvert mais ne répond pas. Ouvrir quand même une autre fenêtre ? (La copie ouverte est peut-être bloquée — la fermer dans le Gestionnaire des tâches puis rouvrir est plus sûr.)",
    },
    "instance_forwarded": {
        "vi": "Đã nhận {n} file từ lần mở app thứ hai (kéo-thả / Mở bằng).",
        "en": "Received {n} file(s) from a second launch of the app (drag & drop / Open with).",
        "fr": "{n} fichier(s) reçu(s) d'un deuxième lancement de l'application (glisser-déposer / Ouvrir avec).",
    },
}
TEMPLATES.update(GUARD_TEMPLATES)


def ui_text(key, lang="vi", **params):
    """Chuoi giao dien GUARD theo ngon ngu ``lang`` (vi/en/fr, thieu -> vi).
    KHONG BAO GIO raise (dung trong bo bat loi toan cuc): ma sai / tham so
    thieu -> tra chuoi tot nhat co the."""
    try:
        tr = TEMPLATES.get(key) or {}
        tpl = tr.get(lang) or tr.get("vi") or key
        try:
            return tpl.format(**params)
        except Exception:  # noqa: BLE001
            return tpl
    except Exception:  # noqa: BLE001
        return str(key)

# Tieu de ma loi (app/error_codes.py chi co tieng Viet).
ERROR_TITLES = {
    "E-PDF-01": ("File does not exist or is not a PDF", "Le fichier n'existe pas ou n'est pas un PDF"),
    "E-PDF-02": ("PDF file is damaged and cannot be opened", "Fichier PDF endommagé, impossible à ouvrir"),
    "E-PDF-03": ("PDF is password-protected", "PDF protégé par mot de passe"),
    "E-PDF-04": ("Scanned page while OCR is off", "Page numérisée alors que l'OCR est désactivé"),
    "E-OCR-01": ("No OCR engine found", "Aucun moteur OCR trouvé"),
    "E-OCR-02": ("OCR failed on the page", "Échec de l'OCR sur la page"),
    "E-OCR-03": ("Low OCR confidence", "Confiance OCR faible"),
    "E-OCR-04": ("Suspected garbled OCR text", "Texte OCR suspect (erreur d'encodage)"),
    "E-NET-01": ("Provider temporarily blocking requests", "Le fournisseur bloque temporairement les requêtes"),
    "E-NET-02": ("Cannot reach the provider", "Impossible de joindre le fournisseur"),
    "E-NET-03": ("All providers are currently blocked", "Tous les fournisseurs sont actuellement bloqués"),
    "E-NET-04": ("Provider returned nothing (no translation)", "Le fournisseur n'a rien renvoyé (pas de traduction)"),
    "E-NET-06": ("Translation service returned unexpected data (not JSON)", "Le service de traduction a renvoyé des données inattendues (pas du JSON)"),
    "E-VERIFY-01": ("Google verification postponed", "Vérification Google reportée"),
    "E-VERIFY-02": ("Google asks for verification (CAPTCHA)", "Google demande une vérification (CAPTCHA)"),
    "E-GLOSS-01": ("Glossary terms applied after translation", "Termes du glossaire appliqués après la traduction"),
    "E-TR-01": ("Translated paragraph faulty", "Paragraphe traduit défectueux"),
    "E-TR-02": ("Translated paragraph empty", "Paragraphe traduit vide"),
    "E-TR-03": ("Paragraph too long and cannot be split", "Paragraphe trop long, impossible à découper"),
    "E-TR-04": ("Offline translation failed the quality check", "La traduction hors ligne n'a pas passé le contrôle qualité"),
    "E-TR-05": ("Google's translation failed the number/term check", "La traduction Google n'a pas passé le contrôle des nombres/termes"),
    "E-OFF-01": ("No offline pack for this language pair", "Aucun module hors ligne pour cette paire de langues"),
    "E-FIT-01": ("Translation does not fit the frame", "La traduction ne tient pas dans le cadre"),
    "E-GLYPH-01": ("Characters missing in the target font", "Caractères absents de la police cible"),
    "E-NUM-01": ("Numbers missing in the translation", "Nombres manquants dans la traduction"),
    "E-NUM-02": ("Numbers-only paragraph, kept as is", "Paragraphe uniquement numérique, conservé"),
    "E-FORM-01": ("Formula kept as is", "Formule conservée telle quelle"),
    "E-PLACE-01": ("Translation lost or altered a protected term, dose or number",
                   "La traduction a perdu ou modifié un terme, une dose ou un nombre protégé"),
    "E-OUT-01": ("Cannot write the output file", "Impossible d'écrire le fichier de sortie"),
    "E-OUT-02": ("Output file already exists", "Le fichier de sortie existe déjà"),
    "E-OUT-03": ("No paragraph could be translated", "Aucun paragraphe n'a pu être traduit"),
    "E-OUT-04": ("Exported file failed verification", "Le fichier exporté n'a pas passé la vérification"),
    "E-UNK-99": ("Unclassified error", "Erreur non classée"),
    "E-APP-01": ("Unexpected error in the translation run", "Erreur inattendue pendant la traduction"),
    "E-APP-02": ("Unexpected error in a background task", "Erreur inattendue dans une tâche de fond"),
    "E-APP-03": ("Unexpected error in the user interface", "Erreur inattendue dans l'interface"),
    "E-APP-04": ("The window stopped responding - stack saved for the error report",
                 "La fenêtre ne répondait plus - pile enregistrée pour le rapport d'erreur"),
}

_LANGS = ("vi", "en", "fr")
_COMPILED = None
_FIELD = re.compile(r"\{(\w+)\}")


def local_clock(epoch, fmt="%H:%M"):
    """Gio DIA PHUONG cua may user cho moc thoi gian ``epoch`` (giay UTC tu
    1970, vd time.time() + cho). Luon qua mui gio cua may (astimezone) -
    khong bao gio in gio UTC tho. Moi thong bao "tự thử lại lúc HH:MM" dung
    ham nay."""
    from datetime import datetime

    try:
        return datetime.fromtimestamp(float(epoch)).astimezone().strftime(fmt)
    except Exception:  # noqa: BLE001
        return "?"


def wmsg(key, **params):
    """Chuoi canh bao (tieng Viet, dang luu) cho ma ``key``."""
    return TEMPLATES[key]["vi"].format(**params)


def _compile(tpl):
    out, pos, names = [], 0, []
    for m in _FIELD.finditer(tpl):
        out.append(re.escape(tpl[pos : m.start()]))
        name = m.group(1)
        if name in names:
            out.append(f"(?P={name})")
        else:
            names.append(name)
            out.append(f"(?P<{name}>.+?)")
        pos = m.end()
    out.append(re.escape(tpl[pos:]))
    return re.compile("^" + "".join(out) + "$", re.S)


def _all_templates():
    """TEMPLATES + cac khoa canh bao trang trong app/i18n.py (warn_*)."""
    global _COMPILED
    if _COMPILED is not None:
        return _COMPILED
    items = dict(TEMPLATES)
    try:
        from . import i18n

        for key in i18n.STRINGS.get("vi", {}):
            if key.startswith("warn_") and all(
                isinstance(i18n.STRINGS.get(lg, {}).get(key), str) for lg in _LANGS
            ):
                items["i18n:" + key] = {lg: i18n.STRINGS[lg][key] for lg in _LANGS}
    except Exception:  # noqa: BLE001
        pass
    comp = []
    for key, tr in items.items():
        for lg in _LANGS + ("vi_user",):
            if tr.get(lg):
                comp.append((_compile(tr[lg]), key, tr))
    # Mau dai (cu the) truoc mau ngan de khong bat nham.
    comp.sort(key=lambda t: -len(t[0].pattern))
    _COMPILED = comp
    return comp


_PAGE_RE = re.compile(r"^Trang (\d+)( \(scan\))?: (.*)$", re.S)
_ERR_RE = re.compile(r"^(E-[A-Z]+-\d+)(?::\s*(.*))?$", re.S)


def render_error(text, lang):
    """'E-NET-03: Tat ca ...' -> tieu de theo ngon ngu."""
    m = _ERR_RE.match(str(text).strip())
    if not m or lang == "vi":
        return text
    t = ERROR_TITLES.get(m.group(1))
    if not t:
        return m.group(1)
    return f"{m.group(1)}: {t[0] if lang == 'en' else t[1]}"


def _render_param(v, lang, user=False):
    out = render(v, lang, user)
    if out == v and lang != "vi" and "; " in v:
        # Danh sach "1 dòng ...; 4 dòng công thức" -> dich tung phan.
        out = "; ".join(render(part, lang, user) for part in v.split("; "))
    return out


def render(text, lang, user=False):
    """Dich 1 canh bao da luu sang ``lang`` (vi/en/fr). Khong nhan ra ->
    tra nguyen (khong mat thong tin). user=True: ban tieng Viet dung mau
    "vi_user" (cau don gian cho nguoi dung) neu mau co."""
    if not isinstance(text, str) or lang not in _LANGS:
        return text
    # Tien to trang "Trang N: " / "Trang N (scan): " -> theo ngon ngu.
    pm = _PAGE_RE.match(text)
    if pm:
        n, scan, rest = pm.group(1), pm.group(2) or "", pm.group(3)
        if lang == "vi":
            head = f"Trang {n}{scan}: "
        else:
            sc = " (scan)" if scan else ""
            head = f"Page {n}{sc}: " if lang == "en" else f"Page {n}{sc} : "
        return head + render(rest, lang, user)
    for rx, _key, tr in _all_templates():
        m = rx.match(text)
        if not m:
            continue
        target = tr.get(lang) or tr["vi"]
        if user and lang == "vi" and tr.get("vi_user"):
            target = tr["vi_user"]
        params = {k: render_error(_render_param(v, lang, user), lang) for k, v in m.groupdict().items()}
        try:
            return target.format(**params)
        except (KeyError, IndexError, ValueError):
            return text
    return render_error(text, lang)


# ---------------------------------------------------------------- G3a MAJOR-5
# Ma doan noi bo (p0001-s002 / p0001-b004 / p0001-c003) va ma loi (E-TR-04,
# [E-UNK-99]) CHI de trong file nhat ky / bao cao ky thuat - KHONG hien cho
# nguoi dung (hop Chi tiet loi, nhat ky trang, bao cao).
REF_RE = re.compile(r"\bp\d{4}-[sbc]\d{3}\b")
_CODE_BRACKET_RE = re.compile(r"\s*[\(\[]\s*E-[A-Z]+-\d+\s*[\)\]]")
_CODE_PREFIX_RE = re.compile(r"\bE-[A-Z]+-\d+\s*:\s*")
_CODE_BARE_RE = re.compile(r"\s*\bE-[A-Z]+-\d+\b")
TECH_RE = re.compile(r"\bp\d{4}-[sbc]\d{3}\b|\bE-[A-Z]+-\d+\b")


def strip_tech(text):
    """Bo ma doan noi bo + ma loi khoi 1 cau (giu nguyen phan con lai)."""
    if not isinstance(text, str) or not TECH_RE.search(text):
        return text
    out = REF_RE.sub("", text)
    out = _CODE_BRACKET_RE.sub("", out)
    out = _CODE_PREFIX_RE.sub("", out)
    out = _CODE_BARE_RE.sub("", out)
    out = re.sub(r"\(\s*\)|\[\s*\]", "", out)
    out = re.sub(r":\s*:", ":", out)
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"\s+([,.)])", r"\1", out)
    out = re.sub(r"\(\s+", "(", out)
    out = re.sub(r"[:\s]+$", "", out)
    out = re.sub(r"^[:\s]+", "", out)
    return out or text


_GROUP_RE = re.compile(r"\(\?P<\w+>\.\+\?\)|\(\?P=\w+\)")


def template_hit(text):
    """FIXJ-P (G3i I-5/I-6): ``text`` khop TRON 1 mau da biet (co ban cho nguoi
    dung vi/en/fr) voi >= 8 ky tu chu co dinh (mau chi gom tham so - vd "{e}" -
    khong tinh, tranh bat nham moi chuoi)."""
    if not isinstance(text, str) or not text.strip():
        return False
    for rx, _key, _tr in _all_templates():
        if len(_GROUP_RE.sub("", rx.pattern).replace("\\", "")) - 2 < 8:
            continue
        if rx.match(text):
            return True
    return False


def for_user(text, lang):
    """Canh bao da luu -> cau cho NGUOI DUNG theo ngon ngu giao dien: dich
    theo mau (vi dung "vi_user" neu co) + bo ma doan / ma loi. Ban goc day du
    van nam trong bao cao JSON / file nhat ky."""
    if not isinstance(text, str):
        return text
    return strip_tech(render(text, lang if lang in _LANGS else "vi", user=True))


# PREP-3 (1.6.8): KS-6 bieu mau XFA / AcroForm (khoi rieng o cuoi file - tranh dung cho sua cua agent khac)
TEMPLATES.update({
    "ks6_xfa": {
        "vi": "PDF dạng biểu mẫu động (XFA) - nội dung thật nằm trong biểu mẫu, không nằm trong trang; các trang chỉ có câu giữ chỗ KHÔNG tính là đã dịch",
        "en": "Dynamic form PDF (XFA) - the real content is inside the form, not on the pages; pages that only show a placeholder are NOT counted as translated",
        "fr": "PDF à formulaire dynamique (XFA) - le contenu réel est dans le formulaire, pas sur les pages ; les pages qui n'affichent qu'un texte d'attente ne sont PAS comptées comme traduites",
    },
    "ks6_form_values": {
        "vi": "{n} ô biểu mẫu (AcroForm) có chữ chưa dịch (giữ nguyên bản gốc, đã tô vàng): {s}",
        "en": "{n} form field(s) (AcroForm) contain untranslated text (kept original, highlighted yellow): {s}",
        "fr": "{n} champ(s) de formulaire (AcroForm) contiennent du texte non traduit (original conservé, surligné en jaune) : {s}",
    },
    "g2_internal_errors": {
        "vi": "App gặp {n} lỗi nhỏ bên trong và đã xử lý an toàn (giữ cách làm cũ ở chỗ đó) - trang: {p}; chi tiết trong nhật ký",
        "en": "The app hit {n} small internal error(s) and handled them safely (kept the old behaviour there) - pages: {p}; details in the log",
        "fr": "L'application a rencontré {n} petite(s) erreur(s) interne(s), traitée(s) sans risque (ancien comportement conservé) - pages : {p} ; détails dans le journal",
    },
})
# PREP-4 (1.6.8): KS-7 chu trong bang khong vao o nao (khoi rieng cuoi file)
TEMPLATES.update({
    "ks7_table_orphan": {
        "vi": "chữ trong bảng không xếp được vào ô - giữ nguyên gốc, đã tô vàng: {t}",
        "en": "text inside a table could not be placed in any cell - original kept, highlighted yellow: {t}",
        "fr": "du texte du tableau n'a pu être placé dans aucune cellule - original conservé, surligné en jaune : {t}",
    },
    "inv07_dup": {
        "vi": "{n} đoạn dịch bị vẽ lặp trên trang - đã tô vàng các chỗ lặp, hãy xem lại trang này",
        "en": "{n} translated paragraph(s) drawn more than once on the page - repeats highlighted yellow, please check this page",
        "fr": "{n} paragraphe(s) traduit(s) dessiné(s) plusieurs fois sur la page - répétitions surlignées en jaune, vérifiez cette page",
    },
})
_COMPILED = None


# PREP-6 (1.6.8): 10 canh bao toi nguoi dung chua co ban en/fr (co tu 1.6.7, test_warn_static bat) + loi OCR khong dau.
TEMPLATES.update({
    "p6_symbol_kept": {
        "vi": "Giữ nguyên đoạn có ký hiệu Symbol '{t}...' (bản dịch không giữ đúng ký hiệu)",
        "en": "Kept the paragraph with Symbol characters '{t}...' unchanged (the translation did not keep the symbols)",
        "fr": "Paragraphe avec symboles Symbol '{t}...' conservé tel quel (la traduction ne gardait pas les symboles)",
    },
    "p6_xlsx_flag_fail": {
        "vi": "Không tô vàng được các ô cần xem lại trong file Excel ({e}) - xem danh sách trong báo cáo",
        "vi_user": "Không tô vàng được các ô cần xem lại trong file Excel - xem danh sách trong báo cáo",
        "en": "Could not highlight the cells to review in the Excel file - see the list in the report",
        "fr": "Impossible de surligner les cellules à vérifier dans le fichier Excel - voir la liste dans le rapport",
    },
    "p6_flag_fail_one": {
        "vi": "không tô vàng được 1 chỗ cần xem lại ({w}) - hãy kiểm tra trang này bằng mắt",
        "en": "could not highlight 1 spot to review ({w}) - please check this page by eye",
        "fr": "impossible de surligner 1 endroit à vérifier ({w}) - vérifiez cette page à l'œil",
    },
    "p6_inv_lines": {
        "vi": "{n} dòng chữ gốc còn nguyên chưa dịch - đã tô vàng để bạn xem lại",
        "en": "{n} original lines are still untranslated - highlighted in yellow for you to review",
        "fr": "{n} lignes d'origine restent non traduites - surlignées en jaune pour vérification",
    },
    "p6_stack_merge_fail": {
        "vi": "gộp nhãn xếp chồng lỗi ({e}) - giữ nguyên các khối, kiểm tra lại trang này",
        "vi_user": "gộp nhãn xếp chồng lỗi - giữ nguyên các khối, kiểm tra lại trang này",
        "en": "merging stacked labels failed - blocks kept as they are, please check this page",
        "fr": "échec de la fusion des étiquettes empilées - blocs conservés, vérifiez cette page",
    },
    "p6_toc_split_fail": {
        "vi": "tách mảnh mục lục/index lỗi ({e}) - giữ nguyên các khối, kiểm tra lại trang này",
        "vi_user": "tách mảnh mục lục/index lỗi - giữ nguyên các khối, kiểm tra lại trang này",
        "en": "splitting table-of-contents/index pieces failed - blocks kept as they are, please check this page",
        "fr": "échec du découpage sommaire/index - blocs conservés, vérifiez cette page",
    },
    "p6_scan_cell_nofit": {
        "vi": "ô bảng {r} ({k} dòng) bản dịch không vừa ô ({c}) - giữ NGUYÊN CẢ Ô gốc, tô vàng để xem lại",
        "en": "table cell {r} ({k} lines): the translation does not fit the cell ({c}) - the WHOLE original cell is kept, highlighted in yellow for review",
        "fr": "cellule {r} ({k} lignes) : la traduction ne tient pas dans la cellule ({c}) - TOUTE la cellule d'origine est conservée, surlignée en jaune",
    },
    "p6_xcol_join_fail": {
        "vi": "nối mảnh câu qua cột lỗi ({e}) - giữ nguyên các khối, kiểm tra lại trang này",
        "vi_user": "nối mảnh câu qua cột lỗi - giữ nguyên các khối, kiểm tra lại trang này",
        "en": "joining a sentence split across columns failed - blocks kept as they are, please check this page",
        "fr": "échec de la jonction d'une phrase coupée entre colonnes - blocs conservés, vérifiez cette page",
    },
    "p6_kept_real_words": {
        "vi": "đoạn giữ nguyên gốc (chưa dịch, có từ thật): {r} - {t}",
        "en": "paragraph kept in the original (untranslated, contains real words): {r} - {t}",
        "fr": "paragraphe conservé dans l'original (non traduit, contient de vrais mots) : {r} - {t}",
    },
    "p6_ocr_budget": {
        "vi": "het ngan sach thoi gian OCR trang",
        "vi_user": "Hết thời gian dành cho OCR trang này",
        "en": "The OCR time budget for this page ran out",
        "fr": "Le temps alloué à l'OCR de cette page est épuisé",
    },
})
_COMPILED = None  # bien dich lai mau khi dung lan sau


# PREP-6 (1.6.8) N-A: chu trong anh Word/Excel khong ve lai duoc (ve len anh mac dinh TAT)
TEMPLATES.update({
    "p6_pic_kept": {
        "vi": "Chữ trong ảnh {n} không vẽ lại được - giữ ảnh gốc, bản dịch: {t}",
        "en": "Text in picture {n} could not be redrawn - original picture kept, translation: {t}",
        "fr": "Le texte de l'image {n} n'a pas pu être redessiné - image d'origine conservée, traduction : {t}",
    },
})
_COMPILED = None


# PICON (1.6.8, user 2026-12-04 07:42/07:46): chu trong anh LUON dich (Word/Excel/PowerPoint/PDF) - truong hop giu anh
TEMPLATES.update({
    "pc_pic_untranslated": {
        "vi": "Chữ trong ảnh {n} chưa dịch được - giữ ảnh gốc, tô vàng; chữ gốc: {t}",
        "en": "Text in picture {n} could not be translated - original picture kept, highlighted yellow; original text: {t}",
        "fr": "Le texte de l'image {n} n'a pas pu être traduit - image d'origine conservée, surlignée en jaune ; texte d'origine : {t}",
    },
    "pc_pic_note": {
        "vi": "Chữ trong ảnh {n} không vẽ lại được và không còn chỗ trống quanh ảnh trên trang chiếu {s} - giữ ảnh gốc, bản dịch ghi vào phần ghi chú của trang chiếu: {t}",
        "en": "Text in picture {n} could not be redrawn and there is no free space around it on slide {s} - original picture kept, translation written into the slide notes: {t}",
        "fr": "Le texte de l'image {n} n'a pas pu être redessiné et il n'y a pas de place libre autour sur la diapositive {s} - image d'origine conservée, traduction écrite dans les notes de la diapositive : {t}",
    },
    "pc_pic_note_shared": {
        "vi": "Chữ trong ảnh {n} không vẽ lại được và không còn chỗ trống quanh ảnh - ảnh dùng chung cho nhiều trang chiếu: giữ ảnh gốc, bản dịch ghi MỘT lần vào phần ghi chú của trang chiếu {f} (ảnh cũng có ở trang chiếu {s}): {t}",
        "en": "Text in picture {n} could not be redrawn and there is no free space around it - the picture is shared by several slides: original picture kept, translation written ONCE into the notes of slide {f} (the picture also appears on slide {s}): {t}",
        "fr": "Le texte de l'image {n} n'a pas pu être redessiné et il n'y a pas de place libre autour - l'image est partagée par plusieurs diapositives : image d'origine conservée, traduction écrite UNE fois dans les notes de la diapositive {f} (l'image figure aussi sur la diapositive {s}) : {t}",
    },
    "pc_pic_yellow_out": {
        "vi": "Ảnh {n}: đã vẽ bản dịch lên ảnh; chỗ cần xem lại nằm trên nét hình nên KHÔNG tô vàng lên hình - ghi bên ngoài ảnh (tô vàng): {t}",
        "en": "Picture {n}: translation drawn on the picture; the spot to review lies on the drawing, so it is NOT highlighted on the picture - written outside the picture (yellow): {t}",
        "fr": "Image {n} : traduction dessinée sur l'image ; le point à vérifier se trouve sur le dessin, il n'est donc PAS surligné sur l'image - écrit à l'extérieur de l'image (jaune) : {t}",
    },
    "pc_pic_note_also": {
        "vi": "(ảnh này cũng có ở trang chiếu {s})",
        "en": "(this picture also appears on slide {s})",
        "fr": "(cette image figure aussi sur la diapositive {s})",
    },
    "pc_pic_layout": {
        "vi": "Chữ trong ảnh {n} (ảnh nằm trên bố cục/trang cái PowerPoint, lặp ở nhiều trang chiếu) không vẽ lại được - giữ ảnh gốc, bản dịch: {t}",
        "en": "Text in picture {n} (picture on a PowerPoint layout/master, repeated on many slides) could not be redrawn - original picture kept, translation: {t}",
        "fr": "Le texte de l'image {n} (image d'une disposition/d'un masque PowerPoint, répétée sur plusieurs diapositives) n'a pas pu être redessiné - image d'origine conservée, traduction : {t}",
    },
    "fit_docx_gap_empty": {
        "vi": "Word: {n} đoạn gốc có chữ nhưng bản dịch thành đoạn trống (để lại dòng trắng, có thể mất chữ) — cần soát: {x}",
        "en": "Word: {n} paragraph(s) with text became empty in the translation (blank line, text may be lost) — review: {x}",
        "fr": "Word : {n} paragraphe(s) avec du texte devenu(s) vide(s) dans la traduction — à vérifier : {x}",
    },
    "fit_docx_gap_br": {
        "vi": "Word: {n} đoạn dịch có nhiều ngắt dòng hơn bản gốc (thêm dòng trắng) — cần soát: {x}",
        "en": "Word: {n} translated paragraph(s) have more line breaks than the original (extra blank lines) — review: {x}",
        "fr": "Word : {n} paragraphe(s) traduit(s) avec plus de sauts de ligne que l'original — à vérifier : {x}",
    },
    "fit_xlsx_shrink": {
        "vi": "Excel: {n} ô có bản dịch dài hơn ô (bị ô bên cạnh che) — đã bật \"Thu nhỏ cho vừa ô\"",
        "en": "Excel: {n} cell(s) with a translation longer than the cell (hidden by the next cell) — \"Shrink to fit\" turned on",
        "fr": "Excel : {n} cellule(s) dont la traduction dépasse la cellule (masquée par la cellule voisine) — « Ajuster » activé",
    },
    "fit_xlsx_row": {
        "vi": "Excel: {n} dòng cao cố định không đủ chỗ cho bản dịch — đã tăng chiều cao dòng",
        "en": "Excel: {n} fixed-height row(s) too short for the translation — row height increased",
        "fr": "Excel : {n} ligne(s) de hauteur fixe trop courte(s) pour la traduction — hauteur augmentée",
    },
    "fit_xlsx_flag": {
        "vi": "Excel: {n} ô thu nhỏ dưới 50% — tô vàng để soát",
        "en": "Excel: {n} cell(s) shrunk below 50% — highlighted yellow for review",
        "fr": "Excel : {n} cellule(s) réduite(s) sous 50 % — surlignée(s) en jaune à vérifier",
    },
    "fit_pptx_shrink": {
        "vi": "PowerPoint: {n} khung chữ có bản dịch dài hơn khung — đã tự thu nhỏ chữ cho vừa khung",
        "en": "PowerPoint: {n} text box(es) with a translation longer than the box — text shrunk to fit",
        "fr": "PowerPoint : {n} zone(s) de texte dont la traduction dépasse la zone — texte réduit pour tenir",
    },
    "fit_pptx_flag": {
        "vi": "PowerPoint: {n} khung chữ thu nhỏ tới 50% vẫn có thể chưa vừa — tô vàng để soát",
        "en": "PowerPoint: {n} text box(es) may still not fit at 50% — highlighted yellow for review",
        "fr": "PowerPoint : {n} zone(s) de texte peut-être encore trop longue(s) à 50 % — surlignée(s) en jaune à vérifier",
    },
    "fit_font_fb": {
        "vi": "Font \"{f}\" thiếu chữ có dấu — {n} chỗ đã đổi sang \"{b}\" (tô vàng để soát)",
        "en": "Font \"{f}\" lacks accented letters — {n} place(s) switched to \"{b}\" (highlighted yellow for review)",
        "fr": "La police \"{f}\" n'a pas les lettres accentuées — {n} endroit(s) passé(s) en \"{b}\" (surligné en jaune à vérifier)",
    },
    "fit_font_nofb": {
        "vi": "Font \"{f}\" thiếu chữ có dấu, không tìm được font thay — {n} chỗ tô vàng để soát",
        "en": "Font \"{f}\" lacks accented letters and no replacement font was found — {n} place(s) highlighted yellow for review",
        "fr": "La police \"{f}\" n'a pas les lettres accentuées et aucune police de remplacement n'a été trouvée — {n} endroit(s) surligné(s) en jaune à vérifier",
    },
    "chart_label_kept": {
        "vi": "Biểu đồ: {n} nhãn giữ nguyên tiếng gốc (không dịch được / cần xem lại): {t} — hãy sửa tay trong biểu đồ",
        "en": "Chart: {n} label(s) kept in the original language (not translated / to review): {t} — please edit them in the chart",
        "fr": "Graphique : {n} étiquette(s) conservée(s) dans la langue d'origine (non traduites / à vérifier) : {t} — à corriger dans le graphique",
    },
    "legacy_converted": {
        "vi": "File {x} (định dạng cũ) đã được Microsoft Office trên máy chuyển sang {y} rồi mới dịch — bản dịch lưu dạng {y}",
        "en": "The {x} file (old format) was converted to {y} by Microsoft Office on this PC before translating — the translation is saved as {y}",
        "fr": "Le fichier {x} (ancien format) a été converti en {y} par Microsoft Office sur ce PC avant la traduction — la traduction est enregistrée en {y}",
    },
    "legacy_no_office": {
        "vi": "Không dịch được file {x} (định dạng cũ): cần Microsoft Office trên máy để chuyển sang {y} — hãy mở file bằng Office, lưu thành {y} rồi dịch file đó",
        "en": "Could not translate the {x} file (old format): Microsoft Office is needed on this PC to convert it to {y} — open it in Office, save it as {y}, then translate that file",
        "fr": "Impossible de traduire le fichier {x} (ancien format) : Microsoft Office est nécessaire sur ce PC pour le convertir en {y} — ouvrez-le dans Office, enregistrez-le en {y}, puis traduisez ce fichier",
    },
    "legacy_conv_failed": {
        "vi": "Không dịch được file {x} (định dạng cũ): Office không chuyển được sang định dạng mới ({e}) — file có thể có mật khẩu hoặc bị hỏng",
        "en": "Could not translate the {x} file (old format): Office could not convert it to the new format — the file may be password-protected or damaged",
        "fr": "Impossible de traduire le fichier {x} (ancien format) : Office n'a pas pu le convertir au nouveau format — le fichier est peut-être protégé par mot de passe ou endommagé",
    },
    "chart_label_embedded": {
        "vi": "Biểu đồ: đã dịch {n} nhãn trên biểu đồ; bảng số liệu nhúng của biểu đồ (Sửa dữ liệu) vẫn tiếng gốc — nếu bấm Sửa dữ liệu, nhãn sẽ trở về tiếng gốc",
        "en": "Chart: {n} label(s) translated on the chart; the chart's embedded data sheet (Edit Data) is still in the original language — editing the data brings the original labels back",
        "fr": "Graphique : {n} étiquette(s) traduite(s) sur le graphique ; la feuille de données intégrée (Modifier les données) reste dans la langue d'origine — la modifier rétablit les étiquettes d'origine",
    },
    "img_fallback_pdf": {
        "vi": "Không vẽ được bản dịch ra ảnh cùng định dạng ({e}) — đã lưu bản dịch dạng PDF thay thế (giữ bố cục)",
        "en": "Could not draw the translation onto an image of the same format — saved the translation as a PDF instead (layout kept)",
        "fr": "Impossible de dessiner la traduction sur une image du même format — traduction enregistrée en PDF à la place (mise en page conservée)",
    },
    "img_same_fmt_err": {
        "vi": "Không lưu thêm được ảnh dịch cùng định dạng ({e}) — bản dịch PDF vẫn đã lưu đủ",
        "en": "Could not also save the translated image in its own format — the PDF translation was saved",
        "fr": "Impossible d'enregistrer aussi l'image traduite dans son format — la traduction PDF est enregistrée",
    },
    "fit_err": {
        "vi": "Không tự kiểm được độ vừa ô / font của file ({e}) — hãy soát bằng mắt",
        "en": "Could not self-check cell fit / fonts of this file — please review by eye",
        "fr": "Impossible de vérifier l'ajustement des cellules / les polices de ce fichier — à vérifier à l'œil",
    },
    "pc_pic_err": {
        "vi": "Không xử lý được chữ trong ảnh của file này - mọi ảnh giữ nguyên gốc, chữ trong ảnh CHƯA được dịch, cần xem lại bằng tay.",
        "en": "Text inside the pictures of this file could not be processed - all pictures kept as original, text in pictures NOT translated, please review by hand.",
        "fr": "Le texte des images de ce fichier n'a pas pu être traité - toutes les images conservées d'origine, texte des images NON traduit, à vérifier à la main.",
    },
    "pc_pic_xlsx": {
        "vi": "Chữ trong ảnh {n} không vẽ lại được - giữ ảnh gốc, bản dịch ghi ở trang tính mới \"{s}\" (tô vàng): {t}",
        "en": "Text in picture {n} could not be redrawn - original picture kept, translation written on the new sheet \"{s}\" (highlighted yellow): {t}",
        "fr": "Le texte de l'image {n} n'a pas pu être redessiné - image d'origine conservée, traduction écrite sur la nouvelle feuille \"{s}\" (surlignée en jaune) : {t}",
    },
    "pc_pic_untranslated_pdf": {
        "vi": "chữ trong hình chưa dịch được - giữ hình gốc, khung vàng; chữ gốc: {t}",
        "en": "text inside a picture could not be translated - original picture kept, yellow frame; original text: {t}",
        "fr": "le texte d'une image n'a pas pu être traduit - image d'origine conservée, cadre jaune ; texte d'origine : {t}",
    },
})
_COMPILED = None


# PREP-7 (1.6.8) N-B: chu trong hinh raster cua PDF so (ve len hinh mac dinh TAT)
TEMPLATES.update({
    "p7_pic_redrawn": {
        "vi": "Đã vẽ bản dịch lên {n} hình (chữ trong hình); {y} dòng nghi ngờ tô vàng",
        "en": "Translation drawn onto {n} picture(s) (text inside pictures); {y} doubtful line(s) highlighted yellow",
        "fr": "Traduction dessinée sur {n} image(s) (texte dans les images) ; {y} ligne(s) douteuse(s) surlignée(s) en jaune",
    },
    "p7_pic_kept_pdf": {
        "vi": "chữ trong hình không vẽ lại được an toàn - giữ hình gốc, khung vàng; bản dịch trong ghi chú: {t}",
        "en": "text inside a picture could not be redrawn safely - original picture kept, yellow frame; translation in the note: {t}",
        "fr": "le texte d'une image n'a pas pu être redessiné sans risque - image d'origine conservée, cadre jaune ; traduction dans la note : {t}",
    },
})
_COMPILED = None

# PICLENS (1.6.8, user 2026-12-04 08:47 "Đồng ý, cho Lens đọc cả hình trong file"): Google Lens doc chu TRONG ANH
TEMPLATES.update({
    "pc_pic_lens_fb_blocked": {
        "vi": "Google Lens tạm không dùng được (Google tạm chặn hoặc đòi xác minh) khi đọc chữ trong {k} ảnh - các ảnh đó đọc bằng bộ đọc trong máy (kém chính xác hơn, nhiều chữ vàng hơn)",
        "en": "Google Lens was temporarily unavailable (Google is temporarily blocking or asking for verification) while reading the text in {k} picture(s) - those pictures were read with the built-in reader (less accurate, more yellow words)",
        "fr": "Google Lens était temporairement indisponible (Google bloque temporairement ou demande une vérification) pour lire le texte de {k} image(s) - ces images ont été lues avec le lecteur intégré (moins précis, plus de mots en jaune)",
    },
    "pc_pic_lens_fb_timeout": {
        "vi": "Google Lens tạm không dùng được (Google trả lời quá lâu) khi đọc chữ trong {k} ảnh - các ảnh đó đọc bằng bộ đọc trong máy (kém chính xác hơn, nhiều chữ vàng hơn)",
        "en": "Google Lens was temporarily unavailable (Google took too long to answer) while reading the text in {k} picture(s) - those pictures were read with the built-in reader (less accurate, more yellow words)",
        "fr": "Google Lens était temporairement indisponible (Google a mis trop de temps à répondre) pour lire le texte de {k} image(s) - ces images ont été lues avec le lecteur intégré (moins précis, plus de mots en jaune)",
    },
    "pc_pic_lens_fb_network": {
        "vi": "Google Lens tạm không dùng được (mất mạng) khi đọc chữ trong {k} ảnh - các ảnh đó đọc bằng bộ đọc trong máy (kém chính xác hơn, nhiều chữ vàng hơn)",
        "en": "Google Lens was temporarily unavailable (no network connection) while reading the text in {k} picture(s) - those pictures were read with the built-in reader (less accurate, more yellow words)",
        "fr": "Google Lens était temporairement indisponible (pas de connexion réseau) pour lire le texte de {k} image(s) - ces images ont été lues avec le lecteur intégré (moins précis, plus de mots en jaune)",
    },
    "pc_pic_lens_fb_bad_reply": {
        "vi": "Google Lens tạm không dùng được (Google trả về dữ liệu lạ) khi đọc chữ trong {k} ảnh - các ảnh đó đọc bằng bộ đọc trong máy (kém chính xác hơn, nhiều chữ vàng hơn)",
        "en": "Google Lens was temporarily unavailable (Google returned unexpected data) while reading the text in {k} picture(s) - those pictures were read with the built-in reader (less accurate, more yellow words)",
        "fr": "Google Lens était temporairement indisponible (Google a renvoyé des données inattendues) pour lire le texte de {k} image(s) - ces images ont été lues avec le lecteur intégré (moins précis, plus de mots en jaune)",
    },
    "pc_pic_lens_fb_missing": {
        "vi": "Google Lens tạm không dùng được (bản cài thiếu thư viện Google Lens) khi đọc chữ trong {k} ảnh - các ảnh đó đọc bằng bộ đọc trong máy (kém chính xác hơn, nhiều chữ vàng hơn)",
        "en": "Google Lens was temporarily unavailable (this installation is missing the Google Lens library) while reading the text in {k} picture(s) - those pictures were read with the built-in reader (less accurate, more yellow words)",
        "fr": "Google Lens était temporairement indisponible (il manque la bibliothèque Google Lens dans cette installation) pour lire le texte de {k} image(s) - ces images ont été lues avec le lecteur intégré (moins précis, plus de mots en jaune)",
    },
    "pc_pic_lens_fb_paused": {
        "vi": "Google Lens tạm không dùng được (Google Lens lỗi nhiều lần liền nên đang tạm nghỉ) khi đọc chữ trong {k} ảnh - các ảnh đó đọc bằng bộ đọc trong máy (kém chính xác hơn, nhiều chữ vàng hơn)",
        "en": "Google Lens was temporarily unavailable (Google Lens failed several times in a row and is paused) while reading the text in {k} picture(s) - those pictures were read with the built-in reader (less accurate, more yellow words)",
        "fr": "Google Lens était temporairement indisponible (Google Lens a échoué plusieurs fois de suite et est en pause) pour lire le texte de {k} image(s) - ces images ont été lues avec le lecteur intégré (moins précis, plus de mots en jaune)",
    },
    "pc_pic_lens_fb_error": {
        "vi": "Google Lens tạm không dùng được (lỗi không rõ) khi đọc chữ trong {k} ảnh - các ảnh đó đọc bằng bộ đọc trong máy (kém chính xác hơn, nhiều chữ vàng hơn)",
        "en": "Google Lens was temporarily unavailable (unknown error) while reading the text in {k} picture(s) - those pictures were read with the built-in reader (less accurate, more yellow words)",
        "fr": "Google Lens était temporairement indisponible (erreur inconnue) pour lire le texte de {k} image(s) - ces images ont été lues avec le lecteur intégré (moins précis, plus de mots en jaune)",
    },
    "pc_pic_lens_diff": {
        "vi": "Chữ trong ảnh đọc bằng Google Lens: {n} chữ trong {k} ảnh được TÔ VÀNG vì bộ đọc trong máy đọc khác (chữ, số, liều, chữ Hy Lạp) - chữ giữ nguyên như Google Lens đọc, bạn đối chiếu với ảnh gốc",
        "en": "Text in pictures was read with Google Lens: {n} word(s) in {k} picture(s) are MARKED IN YELLOW because the built-in reader read it differently (word, number, dose, Greek letter) - the words are kept exactly as Google Lens read them; compare with the original picture",
        "fr": "Le texte des images a été lu avec Google Lens : {n} mot(s) dans {k} image(s) sont MARQUÉS EN JAUNE car le lecteur intégré l’a lu différemment (mot, nombre, dose, lettre grecque) - les mots restent tels que Google Lens les a lus ; comparez avec l’image d’origine",
    },
    "pc_pic_lens_rule": {
        "vi": "Chữ trong ảnh đọc bằng Google Lens: {n} chữ trong {k} ảnh được TÔ VÀNG vì chữ Google Lens trả về có dấu hiệu nghi (ký hiệu lạ, không thành âm tiết tiếng Việt, hoặc dòng chữ xoay) - chữ giữ nguyên như Google Lens đọc, bạn đối chiếu với ảnh gốc",
        "en": "Text in pictures was read with Google Lens: {n} word(s) in {k} picture(s) are MARKED IN YELLOW because the text Google Lens returned looks doubtful (odd symbol, not a valid Vietnamese syllable, or rotated line) - the words are kept exactly as Google Lens read them; compare with the original picture",
        "fr": "Le texte des images a été lu avec Google Lens : {n} mot(s) dans {k} image(s) sont MARQUÉS EN JAUNE car le texte renvoyé par Google Lens paraît douteux (symbole inhabituel, syllabe vietnamienne invalide ou ligne pivotée) - les mots restent tels que Google Lens les a lus ; comparez avec l’image d’origine",
    },
    "pc_pic_lens_missed": {
        "vi": "Chữ trong ảnh đọc bằng Google Lens: {n} dòng chữ trong {k} ảnh Google Lens không đọc được - giữ nguyên chữ gốc trong ảnh và TÔ VÀNG để bạn kiểm tra (không dịch)",
        "en": "Text in pictures was read with Google Lens: {n} line(s) of text in {k} picture(s) could not be read by Google Lens - the original text is kept in the picture and MARKED IN YELLOW for you to check (not translated)",
        "fr": "Le texte des images a été lu avec Google Lens : {n} ligne(s) de texte dans {k} image(s) n’ont pas pu être lues par Google Lens - le texte d’origine est gardé dans l’image et MARQUÉ EN JAUNE pour vérification (non traduit)",
    },
    "pc_pic_lens_pending": {
        "vi": "Chế độ OCR «Tự động»: chữ trong {k} ảnh đọc bằng bộ đọc trong máy vì Google Lens tạm không dùng được - khi Google Lens dùng lại được, ứng dụng tự đọc lại các ảnh này bằng Google Lens và dịch lại chỗ thay đổi",
        "en": "OCR mode “Automatic”: text in {k} picture(s) was read with the built-in reader because Google Lens was temporarily unavailable - when Google Lens works again the app re-reads these pictures with Google Lens and re-translates what changed",
        "fr": "Mode OCR « Automatique » : le texte de {k} image(s) a été lu avec le lecteur intégré car Google Lens était temporairement indisponible - quand Google Lens fonctionnera à nouveau, l’application relira ces images avec Google Lens et retraduira ce qui a changé",
    },
})

# 1.6.8.2 D12 (lane C): cua so Google doc treo lien tuc -> bao hong, app mo lai cua so
TEMPLATES.update({
    "gb_eval_stuck": {
        "vi": "Cua so Google khong doc duoc nua (nhieu lan doc trang bi treo) - mo lai cua so",
        "vi_user": "Cửa sổ Google Dịch không đọc được nữa (nhiều lần đọc trang bị treo) - ứng dụng mở lại cửa sổ",
        "en": "The Google Translate window could no longer be read (page reads kept hanging) - reopening the window",
        "fr": "La fenêtre Google Traduction ne pouvait plus être lue (lectures de page bloquées) - réouverture de la fenêtre",
    },
})
# V1682 lan D: G-6 cau lap + D10 chu goc con hien (canh bao luu bang tieng Viet trong bao cao)
TEMPLATES.update({
    "g6_dup_sentence": {
        "vi": 'bản dịch có câu bị lặp lại (bản gốc không lặp): "{s}"',
        "en": 'the translation repeats a sentence (the original does not): "{s}"',
        "fr": 'la traduction répète une phrase (l\'original non) : "{s}"',
    },
    "g6_dup_sentence_w": {
        "vi": '{w}: bản dịch có câu bị lặp lại (bản gốc không lặp): "{s}"',
        "en": '{w}: the translation repeats a sentence (the original does not): "{s}"',
        "fr": '{w} : la traduction répète une phrase (l\'original non) : "{s}"',
    },
    "d10_showthrough": {
        "vi": "{n} dòng đã dịch nhưng chữ gốc vẫn còn hiện bên dưới (chưa che được) - đã tô vàng, cần xem lại",
        "en": "{n} translated line(s) still show the original text underneath (not fully covered) - highlighted yellow, please check",
        "fr": "{n} ligne(s) traduite(s) laissent encore voir le texte d'origine dessous (pas entièrement masqué) - surlignée(s) en jaune, à vérifier",
    },
})
_COMPILED = None
