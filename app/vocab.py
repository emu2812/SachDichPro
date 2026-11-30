"""So tu vung: luu tu da tra, on tap flashcard (mien phi, offline)."""

import csv
import os
import sqlite3
import threading
import time

from . import config


class VocabDB:
    """SQLite tu vung. Khoi tao KHONG BAO GIO lam chet app (R3-B):
    - DB hong (``file is not a database``) -> chuyen file hong sang
      ``<db>.corrupt-<timestamp>`` (giu lai lam bang chung) roi tao
      DB moi sach; app mo len binh thuong, chi mat tu vung cu.
    - Duong dan khong mo duoc (thu muc khong ghi duoc / khong ton
      tai) -> dung DB trong bo nho (``:memory:``), tu vung chi song
      trong phien lam viec, app van chay.
    Loi that gap: ``VocabDB()`` duoc goi ngay trong ``App.__init__``
    (gui.py) khong co try/except - DB hong 1 lan la app khong mo
    duoc nua. 2 co ``self.corrupt_backup`` / ``self.in_memory`` de
    GUI/test biet chuyen gi da xay ra."""

    def __init__(self, db_path=None):
        self.db_path = db_path or config.VOCAB_DB
        self.corrupt_backup = None
        self.in_memory = False
        # realfix F (realpc D2): ket noi SQLite truoc day KHONG bao gio dong ->
        # tren Windows vocab.db bi khoa (WinError 32) khi xoa/di chuyen thu muc
        # du lieu, go cai, cap nhat. Nay co close() + context manager; dung lai
        # sau close() thi tu mo lai (fail soft - khong mat tu vung).
        self._lock = threading.RLock()
        self.conn = None
        self._open()

    def _open(self):
        # Giu NGUYEN hanh vi cu (R3-B): moi sqlite3.DatabaseError (ke ca
        # OperationalError - lop con) -> _quarantine_and_recreate (file hong ->
        # .corrupt-*, khong mo duoc -> DB trong bo nho). Nhanh OperationalError
        # rieng cua ban cu la ma chet (except DatabaseError dung truoc).
        try:
            self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
            self._create_table()
        except sqlite3.DatabaseError:
            self._quarantine_and_recreate()

    def _close_conn(self):
        conn, self.conn = self.conn, None
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    def _ensure(self):
        with self._lock:
            if self.conn is None:
                self._open()
            return self.conn

    @property
    def closed(self):
        return self.conn is None

    def close(self):
        """Dong ket noi SQLite (nha khoa vocab.db tren Windows). Goi nhieu lan
        duoc; dung lai sau do -> tu mo lai. DB trong bo nho (``:memory:``,
        khong co file nao bi khoa) KHONG dong: dong la mat tu vung cua phien."""
        with self._lock:
            if self.in_memory:
                return
            conn, self.conn = self.conn, None
            if conn is not None:
                try:
                    conn.commit()
                except Exception:
                    pass
                conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass

    def _create_table(self):
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS vocab ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, word TEXT, meaning TEXT,"
            "example TEXT, src TEXT, dst TEXT, created REAL, reviews INTEGER DEFAULT 0,"
            "UNIQUE(word, src, dst))"
        )
        self.conn.commit()

    def _quarantine_and_recreate(self):
        """Chuyen DB hong sang file backup roi tao DB moi; neu khong
        chuyen duoc (khoa/quyen) thi dung DB trong bo nho de app van
        chay, khong xoa file hong."""
        try:
            self.conn.close()
        except Exception:
            pass
        backup = f"{self.db_path}.corrupt-{int(time.time())}"
        try:
            os.replace(self.db_path, backup)
            self.corrupt_backup = backup
            self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
            self._create_table()
        except Exception:
            self.conn = sqlite3.connect(":memory:", check_same_thread=False)
            self.in_memory = True
            self._create_table()

    def add(self, word, meaning, example="", src="en", dst="vi"):
        """Them/cap nhat 1 tu. Chuan hoa khoang trang thua o 2 dau;
        tu rong (None/''/chi khoang trang) thi tu choi (tra False) thay
        vi ghi hang rong/NULL vao DB (loi that: ``add('', ...)`` va
        ``add(None, ...)`` deu luu duoc, hien hang trang trong tab Tu
        vung). Chu hoa/thuong GIU NGUYEN (Apple cong ty != apple qua
        tao) nen chi chuan hoa khoang trang, khong doi chu."""
        word = (word or "").strip() if isinstance(word, str) else ""
        if not word:
            return False
        meaning = meaning.strip() if isinstance(meaning, str) else ""
        example = example.strip() if isinstance(example, str) else ""
        src = src.strip() if isinstance(src, str) else "en"
        dst = dst.strip() if isinstance(dst, str) else "vi"
        try:
            with self._lock:
                conn = self._ensure()
                conn.execute(
                    "INSERT OR REPLACE INTO vocab (word, meaning, example, src, dst, created, reviews)"
                    " VALUES (?,?,?,?,?,?,COALESCE((SELECT reviews FROM vocab WHERE word=? AND src=? AND dst=?),0))",
                    (word, meaning, example, src, dst, time.time(), word, src, dst),
                )
                conn.commit()
            return True
        except Exception:
            return False

    def list_all(self, limit=500):
        with self._lock:
            rows = self._ensure().execute(
                "SELECT word, meaning, example, src, dst, reviews FROM vocab"
                " ORDER BY created DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            {
                "word": r[0],
                "meaning": r[1],
                "example": r[2],
                "src": r[3],
                "dst": r[4],
                "reviews": r[5],
            }
            for r in rows
        ]

    def delete(self, word, src, dst):
        with self._lock:
            conn = self._ensure()
            conn.execute("DELETE FROM vocab WHERE word=? AND src=? AND dst=?", (word, src, dst))
            conn.commit()

    def mark_reviewed(self, word, src, dst):
        with self._lock:
            conn = self._ensure()
            conn.execute(
                "UPDATE vocab SET reviews=reviews+1 WHERE word=? AND src=? AND dst=?", (word, src, dst)
            )
            conn.commit()

    def export_csv(self, path):
        rows = self.list_all(limit=10000)
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["Tu", "Nghia", "Vi du", "Ngon ngu goc", "Ngon ngu dich", "So lan on"])
            for r in rows:
                w.writerow(
                    [r["word"], r["meaning"], r["example"], r["src"], r["dst"], r["reviews"]]
                )
        return len(rows)
