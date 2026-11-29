# H8 — upgrade_probe.py (nâng cấp thật từ bản cũ)

Chứng minh trên runner Windows thật: người dùng đang có **bản ZIP đã phát hành**
(giải nén vào `%RUNNER_TEMP%\Tải về\SachDichPro-Windows (5)\` — dấu cách, ngoặc, chữ có dấu)
được nâng lên bản mới **bằng chính code cập nhật của bản cũ**, dữ liệu người dùng giữ nguyên;
và `SachDichPro-Setup.exe` cài đè lên + gỡ cài đặt vẫn giữ dữ liệu.

```
python wintest/upgrade_probe.py --old-zip old\SachDichPro-Windows.zip --old-src <checkout tag cũ> \
    --new-zip SachDichPro-Windows-portable.zip --new-sha SachDichPro-Windows-portable.zip.sha256 \
    [--new-setup SachDichPro-Setup.exe] --out wintest_out\upgrade [--new-version 1.6.7]
```

Bước workflow mẫu: `../../upgrade_step.yml` (tải bản latest thật bằng `gh release download`,
checkout đúng tag bằng `git worktree`).

## Làm gì (H8 — quyết định v1.6.7: ZIP đổi tên `SachDichPro-Windows-portable.zip`)
Updater cũ (v1.6.5 xoá cả thư mục `.old` sau khi đổi = mất dữ liệu; v1.6.6 carry-over) chỉ tìm
asset `SachDichPro-Windows.zip`. v1.6.7 không còn asset tên đó ⇒ updater cũ PHẢI từ chối.
Chạy cho CẢ HAI tag v1.6.5 và v1.6.6 (`wintest.yml` bước [13]).
1. Giải nén ZIP cũ vào thư mục có dấu; gieo `settings.json`, `translate_cache.db`, `vocab.db`,
   `provider_cooldown.json`, `projects\Sách y khoa\note.txt`, `exports\ban_dich.txt`,
   `sachdich.log`, `offline_models\en-vi\…` (giá trị đánh dấu ngẫu nhiên); băm SHA-256 MỌI file.
2. Máy chủ giả `releases/latest` (JSON GitHub thật) phục vụ ĐÚNG danh sách asset thật của v1.6.7:
   portable + `.sha256`, Setup + `.sha256`.
3. Driver nạp `app.update` CỦA BẢN CŨ, gọi đúng chuỗi GUI cũ: `latest_release()` → (bấm pill)
   `stage_update()`. Kiểm: thấy tag mới, `url == ""`, `stage_update` raise, `staged_version` None,
   không tải file nào, thư mục cài giống hệt từng byte, không `.old`, không payload `.update`
   (thư mục `.update` RỖNG do code cũ `rmtree+mkdir` trước khi tải → cảnh báo, không phải dữ liệu).
   Windows: lặp lại khi exe CŨ đang chạy (GUI thật) → exe không bị tắt; sau khi đóng exe + dữ liệu nguyên.
4. Rủi ro tồn đọng (cảnh báo): `update_state()` cũ với bản staged cũ (v1.6.5 đã tải sẵn v1.6.6).
5. (`--new-setup`) Setup `/CURRENTUSER /DIR="…\Cài đặt thử (H8)\SachDichPro" /IMPORTFROM=<thư mục
   ZIP cũ THẬT ở bước 1>` → settings/tm/vocab/projects/exports/offline_models có đủ, bản cũ giống hệt
   từng byte → gieo → Setup đè lên → giữ dữ liệu → `unins000.exe /VERYSILENT` → dữ liệu còn.

Kết quả: `upgrade.json` (facts, từng bước + giây, từng kiểm tra OK/WARN/FAIL + lý do),
`upgrade.log`, `driver_*.json/log`, `updater_log_this_run.txt`, `setup_*.log`, `paths_*.json`.
Exit 0 = đạt; 1 = có kiểm tra sai (in rõ vì sao); 2 = thiếu đầu vào.

## Giới hạn (ghi thật)
- Driver chạy code cập nhật cũ từ **mã nguồn** của tag (Python runner), không phải từ trong
  exe cũ đóng gói (exe cũ không có cờ CLI nào cho cập nhật). Exe cũ (GUI thật) chạy song song để
  chứng minh không bị tắt; GUI cũ tự kiểm tra cập nhật với GitHub THẬT (v1.6.5 không có biến API).
- Phiên bản exe cũ lấy từ `app/config.py` của tag (exe cũ không có `--paths-json`, không có
  version resource); exe mới đọc bằng `--paths-json`.
- `--local-selftest` (Linux): chạy thật máy chủ giả + code cập nhật cũ (latest_release,
  stage_update, staged_version, update_state) với ZIP/Setup giả + đối chứng (phát hành lại tên cũ
  ⇒ probe PHẢI bắt, rc 6); KHÔNG chạy được exe / GUI cũ / Setup.
