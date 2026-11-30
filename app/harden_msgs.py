"""Mau cau HARDEN (v1.6.7) - G3 mat khau PDF, G4 duong dan dai, G5 cho trong
dia, G6 ngu may / mat mang. Gop vao ``warn_i18n.TEMPLATES`` (file rieng de
nhieu worker sua warn_i18n.py khong vo tinh xoa mat). Khong import gi.

Quy uoc nhu warn_i18n: "vi" = chuoi luu (log/bao cao JSON), "vi_user" (neu co)
= cau cho nguoi dung, en/fr co dau day du, cung bo tham so.
"""

HARDEN_TEMPLATES = {
    # ---- G3: PDF co mat khau mo (app/pdf_password.py)
    "pdf_pw_cancelled": {
        "vi": "{f}: PDF có mật khẩu mở và bạn đã bỏ qua - không dịch file này (các file khác vẫn dịch tiếp)",
        "en": "{f}: the PDF has an open password and you skipped it - this file is not translated (other files continue)",
        "fr": "{f} : le PDF a un mot de passe d'ouverture et vous l'avez ignoré - ce fichier n'est pas traduit (les autres fichiers continuent)",
    },
    "pdf_pw_wrong": {
        "vi": "{f}: sai mật khẩu {n} lần - bỏ qua file này (các file khác vẫn dịch tiếp). Kiểm tra lại mật khẩu rồi thêm lại file",
        "en": "{f}: wrong password {n} times - this file is skipped (other files continue). Check the password, then add the file again",
        "fr": "{f} : mot de passe erroné {n} fois - ce fichier est ignoré (les autres fichiers continuent). Vérifiez le mot de passe puis ajoutez à nouveau le fichier",
    },
    "pdf_pw_decrypt_failed": {
        "vi": "{f}: mật khẩu đúng nhưng không giải mã được nội dung PDF - bỏ qua file này, bản gốc không bị đụng tới",
        "en": "{f}: the password is correct but the PDF content could not be decrypted - this file is skipped, the original is untouched",
        "fr": "{f} : le mot de passe est correct mais le contenu du PDF n'a pas pu être déchiffré - fichier ignoré, l'original n'est pas modifié",
    },
    "pdf_pw_protect_failed": {
        "vi": '{f}: không khóa được bản dịch bằng mật khẩu của file gốc - không lưu bản dịch (để nội dung không bị lộ). Muốn lưu bản dịch không mật khẩu thì thêm lại file và chọn "Bản dịch không cần mật khẩu"',
        "en": '{f}: the translation could not be locked with the original\'s password - the translation was not saved (so the content is not exposed). To save it without a password, add the file again and choose "Translation without password"',
        "fr": "{f} : impossible de verrouiller la traduction avec le mot de passe de l'original - la traduction n'a pas été enregistrée (pour ne pas exposer le contenu). Pour l'enregistrer sans mot de passe, ajoutez à nouveau le fichier et choisissez « Traduction sans mot de passe »",
    },
    "pdf_pw_output_kept": {
        "vi": "Bản dịch được khóa bằng cùng mật khẩu mở với file gốc (giữ nguyên quyền in/sao chép)",
        "en": "The translation is locked with the same open password as the original (print/copy permissions kept)",
        "fr": "La traduction est verrouillée avec le même mot de passe d'ouverture que l'original (droits d'impression/copie conservés)",
    },
    "pdf_pw_output_plain": {
        "vi": "Bản dịch KHÔNG có mật khẩu (theo lựa chọn của bạn) - ai mở file cũng đọc được",
        "en": "The translation has NO password (your choice) - anyone who opens the file can read it",
        "fr": "La traduction n'a PAS de mot de passe (votre choix) - toute personne qui ouvre le fichier peut la lire",
    },
    "pdf_pw_dual_removed": {
        "vi": "Không khóa được bản song ngữ bằng mật khẩu - đã xóa bản song ngữ để nội dung không bị lộ (bản dịch chính vẫn được giao, có mật khẩu)",
        "en": "The bilingual copy could not be locked with the password - it was deleted so the content is not exposed (the main translation is still delivered, password-protected)",
        "fr": "Impossible de verrouiller la copie bilingue avec le mot de passe - elle a été supprimée pour ne pas exposer le contenu (la traduction principale est livrée, protégée par mot de passe)",
    },
    # Chuoi CU (khong dau) con phat o pdf_tools.pdf_info / handoff / probe_pdf_health
    # khi KHONG co hop hoi mat khau (script, handoff) -> cau co dau cho user.
    "pdf_locked_legacy": {
        "vi": "PDF bi khoa bang mat khau - hay mo khoa truoc khi dich",
        "vi_user": "PDF bị khóa bằng mật khẩu mở - hãy mở file trong ứng dụng (sẽ hỏi mật khẩu) hoặc mở khóa trước khi dịch",
        "en": "The PDF is locked with an open password - open the file in the app (it will ask for the password) or unlock it before translating",
        "fr": "Le PDF est verrouillé par un mot de passe d'ouverture - ouvrez le fichier dans l'application (le mot de passe sera demandé) ou déverrouillez-le avant de traduire",
    },
    "pdf_locked_legacy_probe": {
        "vi": "E-PDF-03: PDF bi khoa bang mat khau",
        "vi_user": "PDF bị khóa bằng mật khẩu mở - hãy mở file trong ứng dụng (sẽ hỏi mật khẩu) hoặc mở khóa trước khi dịch",
        "en": "The PDF is locked with an open password - open the file in the app (it will ask for the password) or unlock it before translating",
        "fr": "Le PDF est verrouillé par un mot de passe d'ouverture - ouvrez le fichier dans l'application (le mot de passe sera demandé) ou déverrouillez-le avant de traduire",
    },
}

# ---- G3 (tiep): chuoi loi CU khong dau o file khac (raise ...) -> cau co dau.
# Chuoi "vi" = NGUYEN VAN chuoi dang phat (de nhan ra); "vi_user" = cau cho user.
# Nguon file:dong: HARDEN/logs/g3_scan_raw_vi_before.log.
RAW_LEGACY = {
    "raw_export_verify": {
        "vi": "Khong kiem tra duoc file PDF vua ghi {p}: {d}",
        "vi_user": "Không kiểm tra được file PDF vừa ghi - hãy xuất lại (chi tiết trong nhật ký)",
        "en": "Could not verify the PDF file just written - please export again (details in the log)",
        "fr": "Impossible de vérifier le fichier PDF qui vient d'être écrit - exportez à nouveau (détails dans le journal)",
    },
    "raw_export_zero": {
        "vi": "File PDF ghi ra 0 byte (o dia day?): {p}",
        "vi_user": "File PDF ghi ra bị rỗng (0 byte) - ổ đĩa có thể đã đầy, hãy giải phóng chỗ trống rồi xuất lại",
        "en": "The PDF file written is empty (0 bytes) - the disk may be full, free some space and export again",
        "fr": "Le fichier PDF écrit est vide (0 octet) - le disque est peut-être plein, libérez de l'espace puis exportez à nouveau",
    },
    "raw_export_unreadable": {
        "vi": "File PDF vua ghi khong mo duoc ({p}): {d}",
        "vi_user": "File PDF vừa ghi không mở được - hãy xuất lại (chi tiết trong nhật ký)",
        "en": "The PDF file just written cannot be opened - please export again (details in the log)",
        "fr": "Le fichier PDF qui vient d'être écrit ne s'ouvre pas - exportez à nouveau (détails dans le journal)",
    },
    "raw_export_pages": {
        "vi": "File PDF vua ghi chi co {n} trang (can >= {m}): {p}",
        "vi_user": "File PDF vừa ghi chỉ có {n} trang (cần ít nhất {m}) - hãy xuất lại",
        "en": "The PDF file just written has only {n} page(s) (at least {m} needed) - please export again",
        "fr": "Le fichier PDF qui vient d'être écrit n'a que {n} page(s) (au moins {m} requises) - exportez à nouveau",
    },
    "raw_epub_empty": {
        "vi": "Khong co trang nao de xuat EPUB",
        "vi_user": "Không có trang nào để xuất EPUB",
        "en": "There is no page to export to EPUB",
        "fr": "Aucune page à exporter en EPUB",
    },
    "raw_dual_style": {
        "vi": "Kieu song ngu khong biet: {s} (chon trong {c})",
        "vi_user": "Kiểu bản song ngữ không hợp lệ: {s} - hãy chọn lại kiểu song ngữ trong Cài đặt",
        "en": "Unknown bilingual layout: {s} - please choose the bilingual layout again in Settings",
        "fr": "Mise en page bilingue inconnue : {s} - choisissez à nouveau la mise en page bilingue dans les Paramètres",
    },
    "raw_dual_nopages": {
        "vi": "PDF goc hoac ban dich khong co trang nao",
        "vi_user": "PDF gốc hoặc bản dịch không có trang nào",
        "en": "The original PDF or the translation has no pages",
        "fr": "Le PDF original ou la traduction n'a aucune page",
    },
    "raw_dual_pagecount": {
        "vi": "So trang khac nhau: goc {a}, ban dich {b} - khong ghep song ngu duoc",
        "vi_user": "Số trang khác nhau (gốc {a}, bản dịch {b}) - không ghép được bản song ngữ",
        "en": "Page counts differ (original {a}, translation {b}) - the bilingual copy cannot be built",
        "fr": "Nombre de pages différent (original {a}, traduction {b}) - impossible de créer la copie bilingue",
    },
    "raw_font_cache": {
        "vi": "khong co thu muc cache font ghi duoc",
        "vi_user": "Không có thư mục nào ghi được để lưu bộ nhớ đệm phông chữ - kiểm tra quyền ghi của thư mục dữ liệu",
        "en": "No writable folder for the font cache - check write permission of the data folder",
        "fr": "Aucun dossier accessible en écriture pour le cache des polices - vérifiez les droits du dossier de données",
    },
    "raw_gb_loop": {
        "vi": "GUI loop cua trinh duyet chua chay - phai goi run() tren main thread (xem _worker_main) truoc khi dich",
        "vi_user": "Cửa sổ Google Dịch chưa sẵn sàng - ứng dụng sẽ tự mở lại cửa sổ rồi dịch tiếp",
        "en": "The Google Translate window is not ready yet - the app will reopen it and continue",
        "fr": "La fenêtre Google Traduction n'est pas encore prête - l'application va la rouvrir et continuer",
    },
    "raw_gb_bad_reply": {
        "vi": "Worker trinh duyet tra loi la: {d}",
        "vi_user": "Cửa sổ Google Dịch trả lời bất thường - ứng dụng sẽ tự khởi động lại cửa sổ",
        "en": "The Google Translate window replied unexpectedly - the app will restart the window",
        "fr": "La fenêtre Google Traduction a répondu de façon inattendue - l'application va la redémarrer",
    },
    "raw_gb_show": {
        "vi": "Khong hien duoc cua so Google: {d}",
        "vi_user": 'Không hiện được cửa sổ Google Dịch - bấm "Mở cửa sổ Google Dịch" để mở lại',
        "en": 'Could not show the Google Translate window - press "Open Google Translate window" to reopen it',
        "fr": "Impossible d'afficher la fenêtre Google Traduction - cliquez sur « Ouvrir la fenêtre Google Traduction » pour la rouvrir",
    },
    "raw_gb_nowebview": {
        "vi": "Khong mo duoc trinh duyet: pywebview chua duoc cai dat ({d})",
        "vi_user": "Không mở được cửa sổ trình duyệt riêng của ứng dụng (thiếu thành phần pywebview) - ứng dụng dùng trình duyệt mặc định thay thế",
        "en": "Could not open the app's own browser window (pywebview component missing) - the default browser is used instead",
        "fr": "Impossible d'ouvrir la fenêtre de navigateur de l'application (composant pywebview manquant) - le navigateur par défaut est utilisé",
    },
    "raw_gb_webview2": {
        "vi": "Khong khoi dong duoc trinh duyet WebView2: {d}",
        "vi_user": "Không khởi động được WebView2 (trình duyệt nhúng của Windows) - ứng dụng dùng trình duyệt mặc định thay thế",
        "en": "Could not start WebView2 (the Windows embedded browser) - the default browser is used instead",
        "fr": "Impossible de démarrer WebView2 (navigateur intégré de Windows) - le navigateur par défaut est utilisé",
    },
    "raw_gb_timeout": {
        "vi": "Het thoi gian cho Google ({n}s) - chua xac minh xong hoac trang khong tra ket qua",
        "vi_user": "Đã chờ Google {n} giây mà chưa có kết quả (chưa xác minh xong hoặc trang không trả kết quả) - ứng dụng tự thử lại",
        "en": "Waited {n} s for Google without a result (verification not finished or the page returned nothing) - the app retries automatically",
        "fr": "Attente de {n} s sans résultat de Google (vérification non terminée ou page sans résultat) - l'application réessaie automatiquement",
    },
    "raw_gb_empty": {
        "vi": "Google khong tra ve ket qua dich",
        "vi_user": "Google không trả về kết quả dịch - ứng dụng tự thử lại",
        "en": "Google returned no translation - the app retries automatically",
        "fr": "Google n'a renvoyé aucune traduction - l'application réessaie automatiquement",
    },
    "raw_gb_send": {
        "vi": "Khong gui duoc lenh toi worker trinh duyet: {d}",
        "vi_user": "Không gửi được yêu cầu tới cửa sổ Google Dịch - ứng dụng sẽ tự khởi động lại cửa sổ",
        "en": "Could not send the request to the Google Translate window - the app will restart the window",
        "fr": "Impossible d'envoyer la demande à la fenêtre Google Traduction - l'application va la redémarrer",
    },
    "raw_gb_start": {
        "vi": "Khong khoi dong duoc worker trinh duyet: {d}",
        "vi_user": "Không khởi động được cửa sổ Google Dịch - ứng dụng sẽ thử lại hoặc dùng trình duyệt mặc định",
        "en": "Could not start the Google Translate window - the app will retry or use the default browser",
        "fr": "Impossible de démarrer la fenêtre Google Traduction - l'application va réessayer ou utiliser le navigateur par défaut",
    },
    "raw_gb_channel": {
        "vi": "Khong mo duoc kenh noi bo cho worker trinh duyet: {d}",
        "vi_user": "Không mở được kết nối nội bộ tới cửa sổ Google Dịch - ứng dụng sẽ thử lại hoặc dùng trình duyệt mặc định",
        "en": "Could not open the internal connection to the Google Translate window - the app will retry or use the default browser",
        "fr": "Impossible d'ouvrir la connexion interne vers la fenêtre Google Traduction - l'application va réessayer ou utiliser le navigateur par défaut",
    },
    "raw_gb_send_tr": {
        "vi": "Khong gui duoc lenh dich toi worker: {d}",
        "vi_user": "Không gửi được đoạn cần dịch tới cửa sổ Google Dịch - ứng dụng sẽ tự khởi động lại cửa sổ",
        "en": "Could not send the text to the Google Translate window - the app will restart the window",
        "fr": "Impossible d'envoyer le texte à la fenêtre Google Traduction - l'application va la redémarrer",
    },
    "raw_gb_noshow_reply": {
        "vi": "Worker trinh duyet khong tra loi lenh hien cua so",
        "vi_user": 'Cửa sổ Google Dịch không phản hồi khi được yêu cầu hiện lên - bấm "Mở cửa sổ Google Dịch" để mở lại',
        "en": 'The Google Translate window did not respond when asked to show - press "Open Google Translate window" to reopen it',
        "fr": "La fenêtre Google Traduction n'a pas répondu à la demande d'affichage - cliquez sur « Ouvrir la fenêtre Google Traduction » pour la rouvrir",
    },
    "raw_handoff_extract": {
        "vi": "Khong nap duoc pdf_translate de trich block",
        "vi_user": "Không nạp được bộ đọc PDF của ứng dụng - hãy cài lại ứng dụng",
        "en": "The app's PDF reader could not be loaded - please reinstall the app",
        "fr": "Le lecteur PDF de l'application n'a pas pu être chargé - réinstallez l'application",
    },
    "raw_handoff_rebuild": {
        "vi": "Khong nap duoc pdf_translate de rebuild PDF",
        "vi_user": "Không nạp được bộ dựng PDF của ứng dụng - hãy cài lại ứng dụng",
        "en": "The app's PDF builder could not be loaded - please reinstall the app",
        "fr": "Le générateur PDF de l'application n'a pas pu être chargé - réinstallez l'application",
    },
    "raw_ocr_none": {
        "vi": "Khong tim thay engine OCR nao. Cai Tesseract OCR (xem README).",
        "vi_user": "Không tìm thấy bộ nhận dạng chữ (OCR) nào - hãy cài lại ứng dụng (bộ cài có sẵn OCR)",
        "en": "No OCR engine found - please reinstall the app (the installer includes OCR)",
        "fr": "Aucun moteur OCR trouvé - réinstallez l'application (le programme d'installation inclut l'OCR)",
    },
    "raw_pymupdf": {
        "vi": "Can cai PyMuPDF: pip install PyMuPDF",
        "vi_user": "Thiếu thành phần đọc PDF (PyMuPDF) - hãy cài lại ứng dụng",
        "en": "The PDF component (PyMuPDF) is missing - please reinstall the app",
        "fr": "Le composant PDF (PyMuPDF) est manquant - réinstallez l'application",
    },
    "raw_pymupdf_render": {
        "vi": "Can cai PyMuPDF de render trang scan: pip install PyMuPDF",
        "vi_user": "Thiếu thành phần đọc PDF (PyMuPDF) nên không đọc được trang scan - hãy cài lại ứng dụng",
        "en": "The PDF component (PyMuPDF) is missing, so scanned pages cannot be read - please reinstall the app",
        "fr": "Le composant PDF (PyMuPDF) est manquant, les pages numérisées ne peuvent pas être lues - réinstallez l'application",
    },
    "raw_project_type": {
        "vi": "File project khong dung dinh dang SachDich Pro (can 1 JSON object, duoc {t})",
        "vi_user": "File dự án không đúng định dạng SachDich Pro",
        "en": "The project file is not in SachDich Pro format",
        "fr": "Le fichier de projet n'est pas au format SachDich Pro",
    },
    "raw_project_fmt": {
        "vi": "File project khong dung dinh dang SachDich Pro",
        "vi_user": "File dự án không đúng định dạng SachDich Pro",
        "en": "The project file is not in SachDich Pro format",
        "fr": "Le fichier de projet n'est pas au format SachDich Pro",
    },
    "raw_project_page": {
        "vi": "File project hong: muc trang {i} khong phai object",
        "vi_user": "File dự án bị hỏng (mục trang {i} sai định dạng)",
        "en": "The project file is damaged (page entry {i} has the wrong format)",
        "fr": "Le fichier de projet est endommagé (entrée de page {i} au mauvais format)",
    },
    "raw_cdp_handshake": {
        "vi": "tra loi bat tay qua dai",
        "vi_user": "Trình duyệt trả lời kết nối bất thường - ứng dụng sẽ kết nối lại",
        "en": "The browser answered the connection abnormally - the app will reconnect",
        "fr": "Le navigateur a répondu anormalement à la connexion - l'application va se reconnecter",
    },
    "raw_cdp_newtab": {
        "vi": "khong tao duoc tab",
        "vi_user": "Không tạo được thẻ Google Dịch trong trình duyệt - ứng dụng sẽ thử lại",
        "en": "Could not create the Google Translate tab in the browser - the app will retry",
        "fr": "Impossible de créer l'onglet Google Traduction dans le navigateur - l'application va réessayer",
    },
    "raw_cdp_attach": {
        "vi": "khong gan duoc vao tab",
        "vi_user": "Không kết nối được vào thẻ Google Dịch - ứng dụng sẽ thử lại",
        "en": "Could not connect to the Google Translate tab - the app will retry",
        "fr": "Impossible de se connecter à l'onglet Google Traduction - l'application va réessayer",
    },
    "raw_cdp_nowindow": {
        "vi": "tab Google khong co cua so de hien khi can xac minh",
        "vi_user": "Thẻ Google Dịch không có cửa sổ để hiện khi cần xác minh - ứng dụng sẽ mở cửa sổ mới",
        "en": "The Google Translate tab has no window to show for verification - the app will open a new window",
        "fr": "L'onglet Google Traduction n'a pas de fenêtre à afficher pour la vérification - l'application va ouvrir une nouvelle fenêtre",
    },
    "raw_cdp_nojs": {
        "vi": "trang Google khong chay duoc JavaScript",
        "vi_user": "Trang Google không chạy được JavaScript - hãy bật JavaScript cho translate.google.com trong trình duyệt",
        "en": "The Google page cannot run JavaScript - please enable JavaScript for translate.google.com in the browser",
        "fr": "La page Google ne peut pas exécuter JavaScript - activez JavaScript pour translate.google.com dans le navigateur",
    },
    "raw_cdp_timeout": {
        "vi": "{m}: het thoi gian cho tra loi",
        "vi_user": "Trình duyệt không trả lời kịp - ứng dụng sẽ thử lại",
        "en": "The browser did not answer in time - the app will retry",
        "fr": "Le navigateur n'a pas répondu à temps - l'application va réessayer",
    },
}
HARDEN_TEMPLATES.update(RAW_LEGACY)

# ---- G4: duong dan dai (app/longpath.py)
HARDEN_TEMPLATES.update(
    {
        "longpath_renamed": {
            "vi": "Đường dẫn bản dịch quá dài (> {n} ký tự) - đã rút gọn tên file thành: {f}",
            "en": "The translation path was too long (> {n} characters) - the file name was shortened to: {f}",
            "fr": "Le chemin de la traduction était trop long (> {n} caractères) - le nom du fichier a été raccourci en : {f}",
        },
        "longpath_moved": {
            "vi": "Thư mục của file gốc có đường dẫn quá dài - bản dịch được lưu vào thư mục ngắn hơn: {d} (tên file: {f})",
            "en": "The original's folder path is too long - the translation was saved to a shorter folder: {d} (file name: {f})",
            "fr": "Le chemin du dossier de l'original est trop long - la traduction a été enregistrée dans un dossier plus court : {d} (nom du fichier : {f})",
        },
        "longpath_unfixable": {
            "vi": "Đường dẫn bản dịch quá dài (> {n} ký tự) và không rút gọn được - hãy chọn thư mục lưu ngắn hơn (vd C:\\SachDich)",
            "en": "The translation path is too long (> {n} characters) and could not be shortened - please choose a shorter save folder (e.g. C:\\SachDich)",
            "fr": "Le chemin de la traduction est trop long (> {n} caractères) et n'a pas pu être raccourci - choisissez un dossier d'enregistrement plus court (p. ex. C:\\SachDich)",
        },
    }
)

# ---- G5: cho trong dia (app/disk_budget.py)
HARDEN_TEMPLATES.update(
    {
        "disk_low": {
            "vi": "Ổ đĩa không đủ chỗ trống để dịch đợt này: cần khoảng {need} GB ở {d}, hiện chỉ còn {free} GB (thiếu {short} GB). Chưa bắt đầu dịch - hãy giải phóng chỗ trống hoặc chọn thư mục lưu ở ổ khác rồi bấm Dịch lại",
            "en": "Not enough free disk space for this run: about {need} GB is needed at {d}, only {free} GB is free ({short} GB short). Translation has not started - free some space or choose a save folder on another drive, then press Translate again",
            "fr": "Espace disque insuffisant pour cette traduction : environ {need} Go nécessaires sur {d}, seulement {free} Go libres (il manque {short} Go). La traduction n'a pas commencé - libérez de l'espace ou choisissez un dossier d'enregistrement sur un autre disque, puis cliquez à nouveau sur Traduire",
        },
        # MINORFIX-C A18b (do that PC user 2026-11-30 13:42, VHD 16 MB day): xuat file khi
        # o DAY -> truoc day hien E-OUT-01 "dong file dang mo / kiem tra quyen ghi" (SAI
        # loi khuyen). Nay noi dung chuyen: o day, file goc + ban cu con nguyen, cach sua.
        "export_disk_full": {
            "vi": "Ổ đĩa đã đầy - không ghi được file xuất. File gốc và bản dịch cũ (nếu có) vẫn còn nguyên, không có file dở dang nào được để lại. Hãy giải phóng chỗ trống trên ổ đĩa đó hoặc chọn thư mục lưu ở ổ khác, rồi bấm xuất lại",
            "en": "The disk is full - the export file could not be written. The original file and any earlier translation are untouched, and no half-written file was left behind. Free some space on that drive or choose a save folder on another drive, then export again",
            "fr": "Le disque est plein - le fichier d'export n'a pas pu être écrit. Le fichier original et l'ancienne traduction (le cas échéant) sont intacts, aucun fichier incomplet n'a été laissé. Libérez de l'espace sur ce disque ou choisissez un dossier d'enregistrement sur un autre disque, puis exportez à nouveau",
        },
        "disk_full": {
            "vi": "Ổ đĩa đã đầy - không ghi được file. File gốc của bạn không bị thay đổi. Hãy giải phóng chỗ trống trên ổ đĩa đó hoặc chọn thư mục lưu ở ổ khác, rồi thử lại",
            "en": "The disk is full - the file could not be written. Your original file is unchanged. Free some space on that drive or choose a save folder on another drive, then try again",
            "fr": "Le disque est plein - le fichier n'a pas pu être écrit. Votre fichier original n'est pas modifié. Libérez de l'espace sur ce disque ou choisissez un dossier d'enregistrement sur un autre disque, puis réessayez",
        },
        # MINORFIX-C F3-notice (C-CHR do tren PC 30/11): Chrome hang ngay hoi "Cho phep"
        # o MOI ket noi; chua bam trong 15 s -> app tu dich bang ho so rieng. Bao user 1 LAN.
        "real_profile_consent_pending": {
            "vi": "Chrome hằng ngày chưa cho phép kết nối: trong cửa sổ Chrome có hộp “Cho phép gỡ lỗi từ xa” - hãy bấm “Cho phép” (nếu có nhiều hộp thì bấm hết). Lần này app dịch bằng hồ sơ Chrome riêng của app; lần mở Google sau sẽ dùng Chrome hằng ngày",
            "en": "Your everyday Chrome has not allowed the connection yet: Chrome shows an “Allow remote debugging” box - click “Allow” (if there are several, click all of them). This time the app translates with its own Chrome profile; the next time Google opens it will use your everyday Chrome",
            "fr": "Votre Chrome habituel n'a pas encore autorisé la connexion : Chrome affiche une boîte « Autoriser le débogage à distance » - cliquez sur « Autoriser » (s'il y en a plusieurs, cliquez sur toutes). Cette fois, l'application traduit avec son propre profil Chrome ; la prochaine ouverture de Google utilisera votre Chrome habituel",
        },
        "real_profile_fallback": {
            "vi": "Không kết nối được Chrome hằng ngày (chi tiết trong nhật ký) - lần này app dịch bằng hồ sơ Chrome riêng của app. Kiểm tra chrome://inspect/#remote-debugging trong Chrome đã bật chưa",
            "en": "Could not connect to your everyday Chrome (details in the log) - this time the app translates with its own Chrome profile. Check that chrome://inspect/#remote-debugging is turned on in Chrome",
            "fr": "Impossible de se connecter à votre Chrome habituel (détails dans le journal) - cette fois, l'application traduit avec son propre profil Chrome. Vérifiez que chrome://inspect/#remote-debugging est activé dans Chrome",
        },
        "disk_cleaned": {
            "vi": "Đã dọn {n} file tạm còn sót của ứng dụng ({mb} MB) - không đụng tới file nào khác của bạn",
            "en": "Removed {n} leftover temporary file(s) of the app ({mb} MB) - none of your other files were touched",
            "fr": "{n} fichier(s) temporaire(s) restant(s) de l'application supprimé(s) ({mb} Mo) - aucun autre de vos fichiers n'a été modifié",
        },
    }
)
