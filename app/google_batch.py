# Ported from VI-Translate (breslee1707/VI-Translate, commit 92235db, AGPL-3.0),
# itself derived from PDFMathTranslate 1.9.11 — modified for SachDich Pro on
# 2026-11-24.
#
# Source: pdf2zh/translator.py (GoogleTranslator.translate_many / _batches /
# _translate_batch / _translate_joined, RequestPace, BatchMismatchError,
# result_lines) and, further down this file, OutageBackoff (translator.py
# 108-185) with its own header. Licensed under the GNU Affero General Public
# License v3.0; see LICENSE and THIRD_PARTY_NOTICES.md.
#
# SachDich Pro changes:
# - The transport is injected (``send(joined_text) -> translated_text``) so
#   the same batching runs over our browser session (dedicated-profile Chrome
#   / WebView2) or the plain /m request, whichever the translator uses.
# - No cache inside: SachDich's translation memory, medical-term protection,
#   per-line validation and provider failover stay in Translator. A batch
#   answer is only a PREFETCH that the normal per-line path consumes.
# - A segment that cannot share a request is not sent alone here; it is left
#   (answer None) for the normal per-line path, which already sends it alone
#   with all of its error handling. Any transport error stops batching for the
#   call and leaves every remaining segment to the per-line path, so batching
#   can never make a page worse than the per-line path (user principle
#   2026-11-23: every extra layer must fail soft).
# - Extra alignment guard: if the digits of a returned line do not match its
#   own source line, the batch is treated as mismatched and halved (catches a
#   merge+split in one batch that keeps the line count but shifts lines).
"""Google request batching + pacing (ported from VI-Translate)."""

from __future__ import annotations

import re
import threading
import time
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from urllib.parse import quote_plus


class BatchMismatchError(RuntimeError):
    """Raised when a batch does not come back one translated line per segment.

    Sending the same batch again would only repeat the answer; halving it finds
    the segment that did not keep to its own line.
    """


class RequestPace:
    """Send one request at a time, at least GAP seconds after the last answer.

    Worker threads used to fire four requests at once, one per segment, which
    is the traffic Google's abuse check looks for. Every translator in the
    process shares one pace, so a queue of documents cannot overlap either.
    """

    # A conservative default for sustained book translations. This is our
    # request budget, not a quota or recovery promise from the free service.
    GAP = 5.0

    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        self._ready_at = float("-inf")
        self.gap = self.GAP  # nhip cham sach dai (1.6.8.4): doi qua set_gap
        # S3 (1.6.8.6): viec CPU chuan bi trang ke chay TRONG luc cho nhip.
        # Hop dong: prepare() KHONG goi Google/Lens, khong doi thu tu gui;
        # loi bi nuot; chay luong rieng nen khong keo dai khoang cho.
        self.prepare = None
        self.prepared_count = 0

    def set_gap(self, seconds):
        self.gap = max(0.0, float(seconds))
        return self.gap

    @contextmanager
    def turn(self) -> Iterator[None]:
        """Hold the only request slot, after waiting out the gap."""
        with self._lock:
            delay = self._ready_at - self._clock()
            if delay > 0:
                _prep = self.prepare
                if _prep is not None:
                    def _run_prep(_f=_prep):
                        try:
                            _f()
                            self.prepared_count += 1
                        except Exception:  # noqa: BLE001 - chuan bi loi khong hong dot
                            pass

                    threading.Thread(target=_run_prep, daemon=True).start()
                self._sleep(delay)
                try:  # S10: chi do, khong doi hanh vi
                    from . import stage_timing as _st
                    _st.add("pace_wait", delay)
                except Exception:
                    pass
            try:
                yield
            finally:
                self._ready_at = self._clock() + self.gap


GOOGLE_PACE = RequestPace()

# Every character str.splitlines() breaks at.
LINE_BREAK_PATTERN = re.compile("[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _batchable_lines(text: str) -> bool:
    """SachDich FIXT-4: a segment may share a batch if it is one line, or several
    non-blank lines split only by "\n" (a blank line would read as the separator,
    other breaks are not kept as lines by result_lines in the same way)."""
    core = text.strip("\n")  # a leading/trailing break: the single send strips it too
    if not LINE_BREAK_PATTERN.search(core):
        return True
    if LINE_BREAK_PATTERN.sub("", core.replace("\n", "")) != core.replace("\n", ""):
        return False
    return all(_CONTROL_RE.sub("", part).strip() for part in core.split("\n"))


def result_lines(text: str) -> list[str]:
    """The non-empty translated lines of an answer (already extracted text)."""
    lines = (_CONTROL_RE.sub("", line).strip() for line in (text or "").splitlines())
    return [line for line in lines if line]


_DIGITS_RE = re.compile(r"\d+")


def _digit_signature(text: str) -> Counter:
    # "1,000" (en) -> "1.000" (vi) and "2.5" -> "2,5": compare digits only.
    joined = re.sub(r"(?<=\d)[.,\u00a0 ](?=\d)", "", text or "")
    return Counter(_DIGITS_RE.findall(joined))


class GoogleBatcher:
    """Translate a page's segments in as few requests as the service allows."""

    # The /m endpoint carries the text in the query string and rejects more
    # than 5,000 encoded bytes; it is the service's limit, not a preference.
    # A batch is measured as it travels, percent-encoded: a Vietnamese letter
    # takes up to nine bytes of the URL, an English one a single byte.
    # SachDich 1.6.8.4 (huong 2, GOOGLE_BLOCK_RESEARCH): dong lo DAY hon -
    # muc tieu 4.500 byte da encode, tran doan 50 -> 160. 1.6.8.8 lane B:
    # 4.500 -> 4.800 byte (tran dich vu 5.000; tham so sl/tl/q= ~30 byte,
    # con chua ~170 byte - khong cham tran, khong bi cat lang) de it luot
    # hon ~6% cung tong ky tu. Nhip 5 s/luot va ngan sach ngay KHONG doi:
    # Google chan theo TONG khoi luong, lo day hon khong gui nhieu hon/ngay.
    # 50 doan cu la nut that khi doan ngan (nhan hinh/o bang ~50 ky tu ->
    # lo chi ~2.500 ky tu, log that trung binh 900-1.100 ky tu/luot).
    # Van xuoi dai van bi tran byte chan truoc. Anh xa doan giu nguyen:
    # 1 dong tra ve / 1 doan + kiem chu so tung dong + chia doi khi lech
    # (BatchMismatchError) nhu cu, nen lo day hon khong doi dau ra.
    BATCH_QUERY_BYTES = 4800
    BATCH_SEGMENTS = 160
    # Google translates each line on its own and keeps the line breaks, so a
    # blank line keeps segments apart without any marker it could translate.
    BATCH_SEPARATOR = "\n\n"
    # Consecutive malformed batches before this document sends singly. An
    # early success must not leave a later failure splitting every page.
    BATCH_MISSES_ALLOWED = 3
    # SachDich FIXT: isolated lines that only lost digits, kept in the batch.
    LOSS_LINES_ALLOWED = 3

    def __init__(self, send: Callable[[str], str], pace: RequestPace | None = None) -> None:
        self.send = send
        self.pace = pace if pace is not None else GOOGLE_PACE
        self._batch_failures = 0
        self._terminal_error: Exception | None = None
        self.stats: Counter[str] = Counter()
        # SachDich FIXT-3: Translator turns this on (see _translate_batch).
        self.send_singles = False

    @property
    def batching(self) -> bool:
        return self._batch_failures < self.BATCH_MISSES_ALLOWED

    def translate_many(self, texts: Sequence[str]) -> list[str | Exception | None]:
        """One answer per text, in order: its translation, the exception that
        stopped batching, or None (left for the per-line path)."""
        self._terminal_error = None
        keys = list(texts)
        answers: dict[str, str | Exception | None] = {}
        waiting = list(dict.fromkeys(k for k in keys if k and k.strip()))
        self.stats["segments"] += len(keys)
        self.stats["duplicates"] += len(keys) - len(set(keys))
        for batch in self._batches(waiting):
            self._translate_batch(batch, answers)
        return [answers.get(key) for key in keys]

    def _batches(self, texts: Sequence[str]) -> Iterator[list[str]]:
        """Group texts into requests, sending alone any that cannot share one."""
        separator = len(quote_plus(self.BATCH_SEPARATOR))
        batch: list[str] = []
        used = 0
        for text in texts:
            size = len(quote_plus(text))
            if size > self.BATCH_QUERY_BYTES or not _batchable_lines(text):
                yield [text]
                continue
            if batch and (
                used + separator + size > self.BATCH_QUERY_BYTES
                or len(batch) >= self.BATCH_SEGMENTS
            ):
                yield batch
                batch, used = [], 0
            used = size if not batch else used + separator + size
            batch.append(text)
        if batch:
            yield batch

    def _translate_batch(self, batch: list[str], answers: dict) -> None:
        if self._terminal_error is not None:
            answers.update((text, self._terminal_error) for text in batch)
            return
        if len(batch) == 1 and self.batching and self.send_singles:
            # SachDich FIXT-3: a lone segment (the page's last one that did not fit
            # the previous request) is sent here too - the same one request the
            # per-line path would make - so its answer is in the prefetch and a
            # glossary re-send for it can share the page's glossary batch.
            # No line split / digit test here: the per-line checks judge it.
            try:
                with self.pace.turn(), outage_no_wait():
                    self.stats["requests"] += 1
                    self.stats["chars"] += len(batch[0])
                    from . import stage_timing as _st
                    with _st.stage("google"):
                        answer = self.send(batch[0])
            except Exception as error:  # noqa: BLE001 - per-line path handles it
                self._terminal_error = error
                answers[batch[0]] = error
                return
            text = _CONTROL_RE.sub("", answer or "").strip()
            answers[batch[0]] = text or None
            self.stats["singles"] += 1
            return
        if len(batch) == 1 or not self.batching:
            # SachDich: left to the per-line path (it sends singles itself).
            for text in batch:
                answers[text] = None
            return
        try:
            lines = self._translate_joined(batch)
        except BatchMismatchError:
            # A segment that did not keep to its own line spoils only its
            # own half.
            self._batch_failures += 1
            self.stats["batch_misses"] += 1
            middle = len(batch) // 2
            self._translate_batch(batch[:middle], answers)
            self._translate_batch(batch[middle:], answers)
            return
        except Exception as error:  # noqa: BLE001 - per-line path handles it
            self._terminal_error = error
            for text in batch:
                answers[text] = error
            return
        self._batch_failures = 0
        self.stats["batch_hits"] += 1
        for text, line in zip(batch, lines):
            answers[text] = line

    def _translate_joined(self, batch: list[str]) -> list[str]:
        with self.pace.turn(), outage_no_wait():
            # SachDich: an outage met by a batch is recorded (every worker
            # pauses) but not waited out HERE - batching stops and the
            # per-line path waits it out on the same segment (VI schedule).
            # A batch-only 5xx can then never cost two minutes per page.
            self.stats["requests"] += 1
            joined = self.BATCH_SEPARATOR.join(text.strip("\n") for text in batch)
            self.stats["chars"] += len(joined)
            from . import stage_timing as _st
            with _st.stage("google"):
                answer = self.send(joined)
        lines = result_lines(answer)
        # SachDich FIXT-4 (4 real Office files of the user: a cell "Thứ 2\n23/11/2026",
        # a Word paragraph with a manual line break): Google translates each line on
        # its own and keeps the breaks, so a segment of k plain lines takes exactly k
        # answer lines - the same answer it gets when sent alone. Before, every such
        # segment went alone (o04.xlsx: 10 of 11 requests). Lines are checked one by
        # one (digits, adjacency) exactly like one-line segments, then rejoined.
        parts = [text.strip("\n").split("\n") for text in batch]
        flat = [ln for p in parts for ln in p]
        if len(lines) != len(flat):
            raise BatchMismatchError(f"{len(flat)} lines ({len(batch)} segments) came back as {len(lines)} lines")
        if len(flat) != len(batch):
            self._check_digits(flat, lines)
            out, i = [], 0
            for p in parts:
                out.append("\n".join(lines[i:i + len(p)]))
                i += len(p)
            return out
        self._check_digits(batch, lines)
        return lines

    def _check_digits(self, batch: list[str], lines: list[str]) -> None:
        # SachDich FIXT (real Google, 2026-11-30): Google often drops or alters one
        # number / protected marker in one line of a page batch. VI then bisects the whole
        # batch (up to ~20 extra requests per page -> CAPTCHA). A line that lost or
        # altered numbers (none added) and whose neighbours carry exactly their own
        # digits is still on its own line: keep the batch; that line's answer goes
        # to the per-line checks, which reject it and keep the original sentence.
        # A line with MORE numbers than its source that look like a merged
        # neighbour (it lost its own digits, or it carries a neighbour's digits),
        # two adjacent bad lines, or more than LOSS_LINES_ALLOWED bad lines still
        # means misalignment -> bisect as VI. Added digits alone (words -> numerals)
        # stay in the batch; the per-line number check judges that line.
        bad = []
        for i, (text, line) in enumerate(zip(batch, lines)):
            want, got = _digit_signature(text), _digit_signature(line)
            if want != got:
                if sum(got.values()) > sum(want.values()):
                    # SachDich FIXT-3 (real Google, Roitt p.545): "approximately
                    # two-thirds" -> "khoảng 2/3" ADDS digits to a line that is still
                    # on its own line. Kept only when it is not a merged neighbour:
                    # it lost none of its own digits and the added digits are not
                    # the source digits of the line before or after it.
                    extra = got - want
                    near = [_digit_signature(batch[j]) for j in (i - 1, i + 1) if 0 <= j < len(batch)]
                    if (want - got) or any(n and not (n - extra) for n in near):
                        raise BatchMismatchError("a returned line does not carry its own source digits")
                bad.append(i)
        if bad:
            if (len(bad) > self.LOSS_LINES_ALLOWED or len(bad) * 2 > len(batch)
                    or any(b2 - b1 == 1 for b1, b2 in zip(bad, bad[1:]))):
                raise BatchMismatchError("a returned line does not carry its own source digits")
            self.stats["loss_lines"] += len(bad)


# ---------------------------------------------------------------------------
# Ported from VI-Translate (breslee1707/VI-Translate, commit 92235db, AGPL-3.0),
# itself derived from PDFMathTranslate 1.9.11 — modified for SachDich Pro on
# 2026-11-24.
#
# Source: pdf2zh/translator.py - OutageBackoff (lines 108-185, verbatim
# algorithm and constants) and the outage half of GoogleTranslator._fetch
# (lines 730-784: ConnectionError/Timeout/HTTP 5xx -> outage.failed ->
# retry; any answer -> outage.succeeded; 429/CAPTCHA never waited out).
#
# SachDich Pro changes:
# - One process-wide GOOGLE_OUTAGE shared by both Google transports (plain
#   /m request and the browser session) and by the page batcher, so the
#   per-line path and the batch prefetch hold back together.
# - ``failed(..., waited=s)``: the browser session already confirmed the
#   outage on its own page for ``s`` seconds; that time counts toward
#   PATIENCE (otherwise each outer retry would pay the inner wait again).
# - Listeners: every pause/recovery/exhaustion is reported (Translator turns
#   it into the user-facing status in vi/en/fr). Called outside the lock.
# - A sleep that returns early (tests patch time.sleep) is treated as having
#   waited the whole delay (``_skew``) so the loop never busy-spins.
# - After PATIENCE the remaining segments are NOT dropped: GoogleOutageError
#   (a RuntimeError, not a block) sends each one on to the next provider of
#   SachDich's chain (Libre if configured -> offline per N3), and still one request per
#   pause checks whether Google is back. VI instead stopped the document.
#   No disk cooldown is written for an outage - a block (429/CAPTCHA) and an
#   outage are different things, as in VI (NetworkBlock vs OutageBackoff).
# ---------------------------------------------------------------------------


class GoogleOutageError(RuntimeError):
    """Google could not be reached for longer than OutageBackoff.PATIENCE.

    Not a block: no cooldown is written, the block goes on to the next
    provider and Google is re-checked once per pause."""


class OutageBackoff:
    """Wait out an unreachable service once per document, not per segment.

    Each segment used to retry on its own: eight attempts and about two minutes
    of backoff, on four threads at once, so a 1944-segment book whose network
    dropped would have spent some sixteen hours retrying. Here the workers hold
    back together for a doubling pause. After PATIENCE seconds without an
    answer each remaining segment is refused at once, and one request per pause
    still checks whether the service is back. A block is not an outage and is
    never waited out this way: see NetworkBlock.
    """

    FIRST_PAUSE = 5.0
    LONGEST_PAUSE = 60.0
    PATIENCE = 120.0

    def __init__(
        self,
        clock: Callable[[], float] | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        # SachDich: looked up at call time so a patched time.sleep/monotonic
        # (tests) is honoured.
        self._base_clock = clock or (lambda: time.monotonic())
        self._sleep = sleep or (lambda s: time.sleep(s))
        # realfix B2: sleep mac dinh + time.sleep that -> cho bang Condition
        # cua OnlinePolicy (user bam "Dịch offline ngay"/"Tạm dừng"/"Dừng" ->
        # thuc day ngay), khong ngu cung toi 60 s.
        # (so sanh dong nhat: test thay ``_sleep`` sau khi tao -> dung ham test).
        self._builtin_sleep = self._sleep if sleep is None else None
        self._skew = 0.0
        self._lock = threading.Lock()
        self._listeners: list = []
        self.reset()

    # -- SachDich helpers ------------------------------------------------
    def _clock(self) -> float:
        return self._base_clock() + self._skew

    def reset(self) -> None:
        with self._lock:
            self._pause = self.FIRST_PAUSE
            self._resume_at = float("-inf")
            self._outage_began: float | None = None
            # Counts recorded failures. A request carries the count it started
            # under, so an answer to something sent before the latest failure says
            # nothing new: four workers hitting one block pause once, not four
            # times, and a reply that was already on its way does not end it.
            self._failures = 0
            self._failure: Exception | None = None

    def add_listener(self, fn) -> None:
        self._listeners.append(fn)

    def remove_listener(self, fn) -> None:
        try:
            self._listeners.remove(fn)
        except ValueError:
            pass

    def _emit(self, event: str, **info) -> None:
        for fn in list(self._listeners):
            try:
                if fn(event, info) is False:  # a dead weak listener
                    self.remove_listener(fn)
            except Exception:  # noqa: BLE001 - status must never break a request
                pass

    @property
    def in_outage(self) -> bool:
        return self._outage_began is not None

    @property
    def exhausted(self) -> bool:
        with self._lock:
            return self._outage_began is not None and self._clock() - self._outage_began >= self.PATIENCE

    def outage_seconds(self) -> float:
        began = self._outage_began
        return 0.0 if began is None else max(0.0, self._clock() - began)

    # -- VI algorithm ----------------------------------------------------
    def before_request(self) -> int:
        """Hold a request while a pause is in force, then return the count it starts under.

        Once patience has run out the outage is raised instead, except for the
        single request per pause that checks whether it is over.
        """
        while True:
            with self._lock:
                now = self._clock()
                exhausted = (
                    self._outage_began is not None
                    and now - self._outage_began >= self.PATIENCE
                )
                if now >= self._resume_at:
                    if exhausted:
                        self._resume_at = now + self._pause
                    return self._failures
                if exhausted:
                    raise GoogleOutageError(str(self._failure))
                delay = self._resume_at - now
                failures = self._failures
                waited = now - self._outage_began if self._outage_began is not None else 0.0
            self._emit("wait", delay=delay, failures=failures, waited=waited, patience=self.PATIENCE)
            waiter = current_waiter()
            if waiter is not None and _check_abort(waiter):
                continue  # Tam dung da giu tai cho -> tinh lai lich
            before = self._base_clock()
            if waiter is not None and self._sleep is self._builtin_sleep and time.sleep is _REAL_SLEEP:
                waiter.wait_change(delay)
            else:
                self._sleep(delay)
            if waiter is not None and _check_abort(waiter):
                continue
            slept = self._base_clock() - before
            if slept < delay:
                with self._lock:
                    self._skew += delay - slept

    def failed(self, started: int, error: Exception, waited: float = 0.0) -> None:
        """Record a request that met the outage, and pause every worker."""
        with self._lock:
            self._failure = error
            if started < self._failures:
                return
            now = self._clock()
            if self._outage_began is None:
                self._outage_began = now - max(0.0, float(waited or 0.0))
            self._failures += 1
            self._resume_at = now + self._pause
            self._pause = min(self._pause * 2, self.LONGEST_PAUSE)

    def succeeded(self, started: int) -> None:
        """Record an answer to a request sent since the latest failure."""
        recovered = False
        with self._lock:
            if started < self._failures:
                return
            recovered = self._outage_began is not None
            self._outage_began = None
            self._failure = None
            self._pause = self.FIRST_PAUSE
            self._resume_at = float("-inf")
        if recovered:
            self._emit("recovered")


GOOGLE_OUTAGE = OutageBackoff()

# realfix B2 (N3): ``waiter`` = OnlinePolicy cua Translator dang goi Google tren
# luong nay (abort_reason / wait_change / hold_while_paused / interrupted).
_REAL_SLEEP = time.sleep
_WAITER = threading.local()


def current_waiter():
    return getattr(_WAITER, "obj", None)


@contextmanager
def abortable_waits(waiter):
    """Trong khoi nay moi lan cho mat mang tren luong hien tai co the bi user
    cat ngang (OnlinePolicy). Long nhau an toan (giu waiter ngoai)."""
    old = getattr(_WAITER, "obj", None)
    _WAITER.obj = waiter
    try:
        yield
    finally:
        _WAITER.obj = old


def _check_abort(waiter) -> bool:
    """"stop"/"offline" -> raise (OnlineWaitStopped / OnlineWaitInterrupted);
    "pause" -> giu tai cho toi "Tiếp tục dịch" roi tra True (tinh lai lich)."""
    try:
        reason = waiter.abort_reason()
    except Exception:  # noqa: BLE001 - trang thai khong doc duoc thi cho nhu cu
        return False
    if not reason:
        return False
    if reason == "pause":
        waiter.hold_while_paused()
        return True
    raise waiter.interrupted(reason)

_NO_WAIT = threading.local()
_CONTROLLED = threading.local()


def outage_controlled() -> bool:
    """True while call_through_outage drives this thread's request: the
    browser page then only CONFIRMS an outage (NETWORK_CONFIRM_WAIT) and lets
    the shared schedule (with user status) do the waiting."""
    return bool(getattr(_CONTROLLED, "depth", 0))


@contextmanager
def outage_no_wait():
    """Inside: an outage is recorded but raised at once (GoogleOutageError)
    instead of being waited out - used by the batch prefetch, whose segments
    all go on to the per-line path, which does wait."""
    depth = getattr(_NO_WAIT, "depth", 0)
    _NO_WAIT.depth = depth + 1
    try:
        yield
    finally:
        _NO_WAIT.depth = depth

_HTTP_5XX_RE = re.compile(r"\bHTTP 5\d\d\b")


def is_transient_outage(error: BaseException) -> bool:
    """VI _fetch: requests.ConnectionError / Timeout and HTTP >= 500 are an
    outage; a block (429 / CAPTCHA / verification), a deferred verification
    or a broken browser are not (they keep their own paths)."""
    name = type(error).__name__
    if name in (
        "RateLimitedError",
        "GoogleVerificationNeeded",
        "VerificationDeferredError",
        "GoogleBrowserTimeoutError",
        "GoogleBrowserUnavailableError",
        "AllProvidersBlocked",
        "GoogleOutageError",
        "OnlineWaitInterrupted",
        "OnlineWaitStopped",
    ):
        return False
    if name == "GoogleNetworkError":
        return True
    try:
        import requests

        if isinstance(error, (requests.ConnectionError, requests.Timeout)):
            return True
    except Exception:  # noqa: BLE001
        pass
    if isinstance(error, RuntimeError) and _HTTP_5XX_RE.search(str(error)):
        return True
    return False


def call_through_outage(attempt: Callable[[], str], outage: OutageBackoff | None = None):
    """VI GoogleTranslator._fetch (outage half): run ``attempt`` - held while a
    pause is in force; an outage pauses every worker and retries the SAME
    request (the segment is never dropped); any real answer ends the outage.
    429 / CAPTCHA / verification errors propagate untouched (block path)."""
    outage = outage if outage is not None else GOOGLE_OUTAGE
    while True:
        if getattr(_NO_WAIT, "depth", 0) and outage.in_outage:
            # Batch prefetch during an outage: leave it to the per-line path.
            raise GoogleOutageError("Google không kết nối được (unreachable) - để đường từng đoạn chờ")
        try:
            started = outage.before_request()
        except GoogleOutageError:
            outage._emit("exhausted", waited=outage.outage_seconds())
            raise
        error = None
        _CONTROLLED.depth = getattr(_CONTROLLED, "depth", 0) + 1
        try:
            answer = attempt()
        except Exception as exc:  # noqa: BLE001 - classified below
            error = exc
        finally:
            _CONTROLLED.depth -= 1
        if error is None:
            outage.succeeded(started)
            return answer
        if is_transient_outage(error):
            # The exception text can carry the request URL (document words):
            # keep only its kind, as VI does.
            failure = GoogleOutageError(f"Google không kết nối được (unreachable, {type(error).__name__})")
            outage.failed(started, failure, waited=float(getattr(error, "waited", 0.0) or 0.0))
            if getattr(_NO_WAIT, "depth", 0):
                raise failure from None
            continue
        if type(error).__name__ not in _BLOCK_ERRORS:
            # The service answered (e.g. HTTP 4xx / empty result): the outage,
            # if there was one, is over.
            outage.succeeded(started)
        raise error


_BLOCK_ERRORS = (
    "RateLimitedError",
    "GoogleVerificationNeeded",
    "VerificationDeferredError",
    "GoogleBrowserTimeoutError",
    "GoogleBrowserUnavailableError",
    "ProfileBusyError",
    # realfix B2: user cat ngang lan cho - Google CHUA tra loi gi.
    "OnlineWaitInterrupted",
    "OnlineWaitStopped",
)


def attach_outage_listener(owner, method_name: str = "_on_google_outage", outage: OutageBackoff | None = None):
    """Register ``owner.<method_name>(event, info)`` WEAKLY (a Translator that
    is gone must not be kept alive or called)."""
    import weakref

    outage = outage if outage is not None else GOOGLE_OUTAGE
    ref = weakref.ref(owner)

    def _listener(event, info):
        obj = ref()
        if obj is None:
            return False
        getattr(obj, method_name)(event, info)
        return True

    outage.add_listener(_listener)
    return _listener
