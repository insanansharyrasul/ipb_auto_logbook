"""Core logbook automation logic for IPB Student Portal."""

import csv
import io
import json
import os
import re
import sys
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Literal, Optional

from playwright.sync_api import Error as PlaywrightError, sync_playwright

# Frozen builds default Playwright to browsers inside the bundle (none are shipped);
# an empty value restores the per-user cache. Must run before sync_playwright().
if getattr(sys, "frozen", False):
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "")

CSV_COLUMNS = ["tanggal", "mulai", "selesai", "keterangan", "file", "tipe", "lokasi", "berita", "dosen"]
# "dosen" adds lecturers to the configured ones for that row only.
OPTIONAL_COLUMNS = ("dosen",)
_DATA_FIELDS = ("tanggal", "mulai", "selesai", "keterangan", "file", "lokasi")
TIPE_OPTIONS = ("offline", "online", "hybrid")  # portal labels are the capitalized form
BERITA_OPTIONS = {
    "kegiatan": "Berita Acara Kegiatan",
    "ujian": "Berita Acara Ujian",
    "bimbingan": "Berita Acara Pembimbingan (Konsultasi/Mentoring/Coaching)",
}
ALLOWED_ATTACHMENT_EXTS = {".pdf", ".png", ".jpg", ".jpeg"}
MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024
_BULAN_ID = {
    "01": "Januari",
    "02": "Februari",
    "03": "Maret",
    "04": "April",
    "05": "Mei",
    "06": "Juni",
    "07": "Juli",
    "08": "Agustus",
    "09": "September",
    "10": "Oktober",
    "11": "November",
    "12": "Desember",
}
_BLOCKED_ANALYTICS_HOSTS = ("google-analytics.com", "googletagmanager.com")


EntryStatus = Literal["succeeded", "fill_failed", "save_failed", "unprocessed"]


@dataclass
class CsvLoadResult:
    """Result of loading a logbook CSV file."""

    rows: list[dict[str, str]]
    warnings: list[str] = field(default_factory=list)
    delimiter: str = ","
    encoding: str = "utf-8-sig"


@dataclass
class EntryOutcome:
    """Result of attempting (or skipping) a single logbook row."""

    row_index: int  # 0-based index in the source CSV
    row: dict[str, str]
    status: EntryStatus
    error: str = ""


@dataclass
class RunSummary:
    """Aggregated result of a LogbookAutomator.run() invocation."""

    outcomes: list[EntryOutcome] = field(default_factory=list)
    aborted: bool = False
    abort_reason: str = ""
    started_entries: bool = False

    @property
    def failed_outcomes(self) -> list[EntryOutcome]:
        """Return all outcomes that did not succeed."""
        return [o for o in self.outcomes if o.status != "succeeded"]

    @property
    def succeeded_count(self) -> int:
        """Count of entries confirmed saved on the portal."""
        return sum(1 for o in self.outcomes if o.status == "succeeded")

    @property
    def all_succeeded(self) -> bool:
        """True only when at least one entry ran, none aborted, and all succeeded."""
        return (
            self.started_entries
            and not self.aborted
            and len(self.outcomes) > 0
            and not self.failed_outcomes
        )


def is_blank_row(row: dict[str, str]) -> bool:
    """Return True when every non-dropdown field in a row is empty."""
    return all(not (row.get(col) or "").strip() for col in _DATA_FIELDS)


def _detect_delimiter(content: str) -> str:
    """Detect CSV delimiter (comma, semicolon, or tab) silently."""
    lines = [line for line in content.splitlines() if line.strip()]
    if not lines:
        return ","
    sample = "\n".join(lines[:10])
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
        if dialect.delimiter in (",", ";", "\t"):
            return dialect.delimiter
    except csv.Error:
        pass
    header = lines[0]
    counts = {sep: header.count(sep) for sep in (",", ";", "\t")}
    best = max(counts, key=lambda sep: counts[sep])
    return best if counts[best] > 0 else ","


def read_csv_rows(path: str) -> CsvLoadResult:
    """Read and normalize logbook rows from CSV, handling common Excel/human errors."""
    abs_path = Path(resolve_to_absolute_path(path))
    encoding = "utf-8-sig"
    try:
        content = abs_path.read_text(encoding=encoding)
    except UnicodeDecodeError:
        encoding = "cp1252"
        content = abs_path.read_text(encoding=encoding)

    delimiter = _detect_delimiter(content)
    reader = csv.DictReader(io.StringIO(content, newline=""), delimiter=delimiter)
    if reader.fieldnames is None:
        return CsvLoadResult(
            rows=[],
            warnings=["File CSV kosong atau tidak memiliki header."],
            delimiter=delimiter,
            encoding=encoding,
        )

    reader.fieldnames = [(h or "").strip().lower() for h in reader.fieldnames]
    warnings: list[str] = []
    missing = [
        col for col in CSV_COLUMNS
        if col not in reader.fieldnames and col not in OPTIONAL_COLUMNS
    ]
    if missing:
        warnings.append(
            f"Kolom wajib tidak ditemukan di header CSV: {', '.join(missing)}."
        )

    rows: list[dict[str, str]] = []
    for raw in reader:
        if all(
            not (v if isinstance(v, str) else "".join(v or [])).strip()
            for v in raw.values()
        ):
            continue

        row = {col: str(raw.get(col) or "").strip() for col in CSV_COLUMNS}
        if row["file"].startswith('"') and row["file"].endswith('"'):
            row["file"] = row["file"][1:-1].strip()
        row_num = len(rows) + 1

        raw_tipe = row["tipe"]
        clean_tipe = clean_string(raw_tipe)
        if clean_tipe in TIPE_OPTIONS:
            row["tipe"] = clean_tipe
        elif raw_tipe:
            warnings.append(
                f"Baris {row_num}: nilai tipe '{raw_tipe}' tidak dikenal "
                f"(harus: {', '.join(TIPE_OPTIONS)})."
            )

        raw_berita = row["berita"]
        clean_berita = clean_string(raw_berita)
        if clean_berita in BERITA_OPTIONS:
            row["berita"] = clean_berita
        elif raw_berita:
            warnings.append(
                f"Baris {row_num}: nilai berita '{raw_berita}' tidak dikenal "
                f"(harus: {', '.join(BERITA_OPTIONS)})."
            )

        rows.append(row)

    if not rows:
        warnings.append("File CSV tidak berisi baris data logbook.")

    return CsvLoadResult(
        rows=rows,
        warnings=warnings,
        delimiter=delimiter,
        encoding=encoding,
    )


def _base_dir() -> Path:
    """Directory that holds user data (data.csv, files/).

    Frozen exe: the folder the .exe sits in, so users edit data next to it.
    Dev: the project root.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).parent.parent


def resolve_to_absolute_path(file_path: str) -> str:
    """Resolve a path relative to the user-data dir to an absolute path."""
    return str((_base_dir() / file_path).resolve())


def resolve_attachment_path(file_path: str) -> Optional[Path]:
    """Resolve an attachment path, falling back to files/ for bare relative names."""
    cleaned = file_path.strip()
    if not cleaned:
        return None
    candidate = Path(cleaned)
    if candidate.is_absolute():
        return candidate if candidate.is_file() else None
    for base in (_base_dir(), _base_dir() / "files"):
        resolved = (base / candidate).resolve()
        if resolved.is_file():
            return resolved
    return None


def clean_string(string: str) -> str:
    """Normalize a string: lowercase and strip whitespace."""
    return string.lower().replace(" ", "")


def _short_error(exc: Exception) -> str:
    """Return a single-line error summary without Playwright's verbose call log or cookies."""
    first_line = str(exc).splitlines()[0] if str(exc) else ""
    return f"{type(exc).__name__}: {first_line}" if first_line else type(exc).__name__


def same_numbers(a: str, b: str) -> bool:
    """Compare dates or times ignoring separators and leading zeros."""
    return [int(n) for n in re.findall(r"\d+", a)] == [int(n) for n in re.findall(r"\d+", b)]


def _clean_config_text(value: object) -> str:
    """Strip whitespace and accidental markdown bullets, backticks, or quotes."""
    if value is None:
        return ""
    text = str(value).strip()
    while text:
        prev = text
        text = re.sub(r"^(?:[-*•]+)\s+", "", text).strip()
        if len(text) >= 2 and text[0] == text[-1] and text[0] in ("`", '"', "'"):
            text = text[1:-1].strip()
        if text == prev:
            break
    return text


def _parse_bool(value: object, default: bool) -> bool:
    """Parse boolean values tolerating hand-edited JSON strings or numbers."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        low = value.strip().lower()
        if low in ("true", "1", "yes", "y", "on"):
            return True
        if low in ("false", "0", "no", "n", "off"):
            return False
    return default


def _parse_nonneg_int(value: object, default: int) -> int:
    """Parse a non-negative integer from JSON values (int, float, or numeric string)."""
    try:
        return max(0, int(round(float(_clean_config_text(value)))))
    except (TypeError, ValueError):
        return default


def resolve_csv_path(raw_path: str, config_dir: Optional[Path] = None) -> str:
    """Resolve a configured CSV path, checking base dir, config dir, and files/."""
    cleaned = _clean_config_text(raw_path)
    if not cleaned:
        return ""
    candidate = Path(cleaned)
    if candidate.is_absolute():
        return str(candidate)
    base = _base_dir().resolve()
    if (base / candidate).resolve().is_file():
        return cleaned
    search_bases: list[Path] = []
    if config_dir is not None:
        search_bases.append(config_dir.resolve())
    search_bases.append((base / "files").resolve())
    for folder in search_bases:
        resolved = (folder / candidate).resolve()
        if resolved.is_file():
            try:
                return resolved.relative_to(base).as_posix()
            except ValueError:
                return str(resolved)
    return cleaned


def split_dosen(value: str) -> list[str]:
    """Split the dosen field on ';' (names themselves contain commas)."""
    names = [_clean_config_text(name) for name in value.split(";")]
    return [name for name in names if name]


def _normalize_hhmm(value: str) -> str:
    """Normalize 'H:MM' or 'HH:MM' to 'HH:MM' when valid, else return stripped input."""
    cleaned = clean_string(value)
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", cleaned)
    if not match:
        return cleaned
    return f"{int(match.group(1)):02d}:{int(match.group(2)):02d}"


def portal_entry_key(row: dict[str, str]) -> Optional[str]:
    """Build the portal table dedup key 'DD Bulan YYYY, HH:MM - HH:MM||keterangan'."""
    tanggal = clean_string(row.get("tanggal") or "")
    match = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", tanggal)
    if not match:
        return None
    day, month, year = int(match.group(1)), f"{int(match.group(2)):02d}", match.group(3)
    bulan = _BULAN_ID.get(month)
    if not bulan:
        return None
    mulai = _normalize_hhmm(row.get("mulai") or "")
    selesai = _normalize_hhmm(row.get("selesai") or "")
    keterangan = re.sub(r"\s+", " ", (row.get("keterangan") or "").strip())
    return f"{day:02d} {bulan} {year}, {mulai} - {selesai}||{keterangan}"


def validate_entry_time(mulai: str, selesai: str) -> Optional[str]:
    """Return an error message if selesai <= mulai (portal silently zeroes it to 00:00)."""
    m_norm = _normalize_hhmm(mulai)
    s_norm = _normalize_hhmm(selesai)
    if not (re.fullmatch(r"\d{2}:\d{2}", m_norm) and re.fullmatch(r"\d{2}:\d{2}", s_norm)):
        return None
    if s_norm <= m_norm:
        return (
            f"Jam selesai ({s_norm}) harus lebih besar dari jam mulai ({m_norm}); "
            "portal IPB mengubah jam lewat tengah malam (00:00) menjadi durasi 00:00."
        )
    return None


@dataclass
class LogbookConfig:
    """Configuration for a logbook automation run."""

    username: str = ""
    password: str = ""
    dosen: str = ""
    row_number: str = ""
    semester: str = ""
    csv_path: str = "data.csv"
    headless: bool = False
    save_delay: int = 1000  # ms, between saves and before navigation clicks
    skip_existing: bool = True

    def save_to_file(self, path: str) -> None:
        """Save config to a JSON file (excluding password)."""
        data = asdict(self)
        del data["password"]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

    @classmethod
    def load_from_file(cls, path: str) -> "LogbookConfig":
        """Load and sanitize config from a JSON file. Password is never loaded."""
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("File config JSON harus berupa objek key-value.")

        defaults = cls()
        config_dir = Path(path).resolve().parent
        kwargs: dict[str, object] = {}

        for text_key in ("username", "row_number", "semester"):
            if text_key in data:
                kwargs[text_key] = _clean_config_text(data[text_key])

        if "dosen" in data:
            raw_dosen = "" if data["dosen"] is None else str(data["dosen"])
            kwargs["dosen"] = "; ".join(split_dosen(raw_dosen))

        if "csv_path" in data:
            kwargs["csv_path"] = resolve_csv_path(
                "" if data["csv_path"] is None else str(data["csv_path"]),
                config_dir=config_dir,
            )

        if "headless" in data:
            kwargs["headless"] = _parse_bool(data["headless"], defaults.headless)

        if "skip_existing" in data:
            kwargs["skip_existing"] = _parse_bool(
                data["skip_existing"], defaults.skip_existing
            )

        if "save_delay" in data:
            kwargs["save_delay"] = _parse_nonneg_int(
                data["save_delay"], defaults.save_delay
            )

        return cls(password="", **kwargs)


class LogbookAutomator:
    """Orchestrates Playwright-based logbook automation.

    Runs in a background thread; communicates progress via callbacks.
    """

    PORTAL_LOGIN = "https://studentportal.ipb.ac.id/Account/Login"
    PORTAL_HOME = "https://studentportal.ipb.ac.id/"
    PORTAL_AKTIVITAS = "https://studentportal.ipb.ac.id/Kegiatan/AktivitasKampusMerdeka"
    TAMBAH_SELECTOR = 'a[onclick*="/LogAktivitasKampusMerdeka/Tambah"]'

    def __init__(
        self,
        config: LogbookConfig,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
        log_callback: Optional[Callable[[str], None]] = None,
        entry_callback: Optional[Callable[[EntryOutcome], None]] = None,
        entries: Optional[list[tuple[int, dict[str, str]]]] = None,
    ):
        self.config = config
        self._progress_cb = progress_callback or (lambda *_: None)
        self._log_cb = log_callback or (lambda _: None)
        self._entry_cb = entry_callback or (lambda _: None)
        self._entries = (
            [(idx, dict(row)) for idx, row in entries] if entries is not None else None
        )
        self._stop_flag = threading.Event()
        self._logbook_url = ""
        self._existing_keys: set[str] = set()
        self._current_pos = 0
        self.last_summary = RunSummary()

    def _record_outcome(
        self,
        row_index: int,
        row: dict[str, str],
        status: EntryStatus,
        error: str = "",
    ) -> EntryOutcome:
        outcome = EntryOutcome(
            row_index=row_index,
            row=dict(row),
            status=status,
            error=error,
        )
        self.last_summary.outcomes.append(outcome)
        self._entry_cb(outcome)
        return outcome

    def _mark_remaining_unprocessed(
        self,
        remaining: list[tuple[int, dict[str, str]]],
        reason: str,
    ) -> None:
        self.last_summary.aborted = True
        self.last_summary.abort_reason = reason
        for orig_idx, row in remaining:
            self._record_outcome(orig_idx, row, "unprocessed", reason)

    def run(self) -> bool:
        """Execute the automation. Returns True only if all entries succeeded."""
        self._stop_flag.clear()
        self.last_summary = RunSummary()
        self._existing_keys = set()

        if not self.config.row_number.strip() or not self.config.semester.strip():
            msg = "Row Number dan Semester wajib diisi."
            self._log_cb(f"⚠ {msg}")
            self.last_summary.aborted = True
            self.last_summary.abort_reason = msg
            return False

        if self._entries is None:
            try:
                result = read_csv_rows(self.config.csv_path)
            except Exception as e:
                msg = f"Gagal membaca CSV: {e}"
                self._log_cb(f"❌ {msg}")
                self.last_summary.aborted = True
                self.last_summary.abort_reason = msg
                return False

            for warning in result.warnings:
                self._log_cb(f"⚠ {warning}")

            indexed_rows = list(enumerate(result.rows))
        else:
            indexed_rows = [(idx, dict(row)) for idx, row in self._entries]

        total = len(indexed_rows)
        if total == 0:
            msg = "Tidak ada baris logbook untuk diproses."
            self._log_cb(f"⚠ {msg}")
            self.last_summary.aborted = True
            self.last_summary.abort_reason = msg
            return False

        # Leaving the sync_playwright() block closes the browser on every exit path.
        self._current_pos = 0
        try:
            with sync_playwright() as p:
                page = self._launch_browser(p).new_page()
                self._install_page_optimizations(page)

                if not (self._login(page) and self._navigate_to_form(page)):
                    self.last_summary.aborted = True
                    self.last_summary.abort_reason = "Login atau navigasi ke form gagal."
                    return False

                self.last_summary.started_entries = True
                form_open = True

                for pos, (orig_idx, row) in enumerate(indexed_rows):
                    self._current_pos = pos
                    if self._stop_flag.is_set():
                        self._log_cb("Stopped by user.")
                        self._mark_remaining_unprocessed(
                            indexed_rows[pos:],
                            "Dihentikan oleh pengguna",
                        )
                        return False

                    suffix = f" (row #{orig_idx + 1})" if self._entries is not None else ""
                    entry_key = portal_entry_key(row)
                    if self.config.skip_existing and entry_key and entry_key in self._existing_keys:
                        self._progress_cb(
                            pos + 1, total, f"Skipped entry {pos + 1}/{total}{suffix} (already exists)"
                        )
                        self._log_cb(
                            f"⏭ Entry {pos + 1}/{total}{suffix} dilewati (sudah ada di portal): {row['keterangan']}"
                        )
                        self._record_outcome(orig_idx, row, "succeeded")
                        continue

                    if not form_open:
                        if not self._open_next_form(page, reload=False):
                            self._log_cb("❌ Could not reopen the form; stopping.")
                            self._mark_remaining_unprocessed(
                                indexed_rows[pos:],
                                "Form tidak dapat dibuka kembali",
                            )
                            return False
                        form_open = True

                    self._progress_cb(
                        pos, total, f"Filling entry {pos + 1}/{total}{suffix}..."
                    )
                    self._log_cb(
                        f"Entry {pos + 1}/{total}{suffix}: {row['keterangan']}"
                    )

                    fill_ok, fill_err = self._fill_entry(page, row)
                    if not fill_ok:
                        self._log_cb(f"Skipped entry {pos + 1} due to error")
                        self._record_outcome(orig_idx, row, "fill_failed", fill_err)
                        if pos < total - 1 and not self._open_form(page):
                            self._log_cb("❌ Could not reopen the form; stopping.")
                            self._mark_remaining_unprocessed(
                                indexed_rows[pos + 1 :],
                                "Form tidak dapat dibuka kembali",
                            )
                            return False
                        continue

                    save_ok, save_err = self._save_entry(page)
                    form_open = False
                    for retry_attempt in range(1, 3):
                        if save_ok or not (
                            save_err == "SESSION_EXPIRED"
                            or save_err.startswith("RETRYABLE:")
                        ):
                            break
                        if save_err != "SESSION_EXPIRED":
                            if self._retry_backoff(2 * retry_attempt):
                                self._log_cb("Stopped by user.")
                                self._mark_remaining_unprocessed(
                                    indexed_rows[pos:],
                                    "Dihentikan oleh pengguna",
                                )
                                return False
                        # Read-before-retry: confirm the row did not already save before retrying.
                        if (
                            self._refresh_existing_keys(page)
                            and entry_key
                            and entry_key in self._existing_keys
                        ):
                            self._log_cb(
                                f"✅ Baris {orig_idx + 1} ternyata sudah tersimpan di portal; lanjut tanpa duplikat."
                            )
                            save_ok, save_err = True, ""
                            break
                        self._log_cb(
                            f"🔄 Mencoba ulang baris {orig_idx + 1} (percobaan {retry_attempt + 1}/3)..."
                        )
                        if not self._open_form(page):
                            save_err = "RETRYABLE: Form tidak dapat dibuka ulang saat retry."
                            continue
                        form_open = True
                        fill_ok, fill_err = self._fill_entry(page, row)
                        if not fill_ok:
                            save_err = fill_err
                            break
                        save_ok, save_err = self._save_entry(page)
                        form_open = False

                    if not save_ok:
                        self._log_cb(
                            f"Periksa baris {orig_idx + 1} di portal sebelum menjalankan ulang."
                        )
                        self._record_outcome(orig_idx, row, "save_failed", save_err)
                        self._mark_remaining_unprocessed(
                            indexed_rows[pos + 1 :],
                            f"Tidak diproses setelah baris #{orig_idx + 1} gagal disimpan",
                        )
                        return False

                    if entry_key:
                        self._existing_keys.add(entry_key)
                    self._record_outcome(orig_idx, row, "succeeded")
                    if pos < total - 1:
                        self._pause()

                    # After a successful save, the portal already reloaded Index with Tambah visible,
                    # so avoid a redundant full page.goto() before the next row.
                    if pos < total - 1:
                        next_row = indexed_rows[pos + 1][1]
                        next_key = portal_entry_key(next_row)
                        if not (self.config.skip_existing and next_key and next_key in self._existing_keys):
                            if not self._open_next_form(page, reload=False):
                                self._log_cb("❌ Could not reopen the form; stopping.")
                                self._mark_remaining_unprocessed(
                                    indexed_rows[pos + 1 :],
                                    "Form tidak dapat dibuka kembali",
                                )
                                return False
                            form_open = True

                self._progress_cb(total, total, "Done!")
                if self.last_summary.all_succeeded:
                    self._log_cb("All entries submitted.")
                else:
                    failed_count = len(self.last_summary.failed_outcomes)
                    self._log_cb(
                        f"⚠ Selesai dengan {self.last_summary.succeeded_count} berhasil, "
                        f"{failed_count} gagal."
                    )

        except Exception as e:
            msg = f"Unexpected error: {_short_error(e)}"
            self._log_cb(f"❌ {msg}")
            if self.last_summary.started_entries:
                recorded = {o.row_index for o in self.last_summary.outcomes}
                remaining = [
                    pair for pair in indexed_rows[self._current_pos:] if pair[0] not in recorded
                ]
                self._mark_remaining_unprocessed(remaining, msg)
            else:
                self.last_summary.aborted = True
                self.last_summary.abort_reason = msg
            return False

        return self.last_summary.all_succeeded

    def stop(self) -> None:
        """Request graceful stop at the next entry boundary."""
        self._log_cb("⏸ Stop requested... waiting for current entry to finish.")
        self._stop_flag.set()

    # ------------------------------------------------------------------
    # Steps
    # ------------------------------------------------------------------

    def _pause(self) -> None:
        """Wait out the configured delay; a stop request ends it early."""
        self._stop_flag.wait(self.config.save_delay / 1000)

    def _retry_backoff(self, seconds: float) -> bool:
        """Wait before retrying a transient failure; returns True if stop was requested."""
        return self._stop_flag.wait(seconds)

    def _install_page_optimizations(self, page) -> None:
        """Abort third-party analytics requests that slow down portal page loads."""
        route_fn = getattr(page, "route", None)
        if not callable(route_fn):
            return
        try:
            def _handle(route):
                url = route.request.url
                if any(host in url for host in _BLOCKED_ANALYTICS_HOSTS):
                    route.abort()
                else:
                    route.continue_()

            route_fn("**/*", _handle)
        except Exception:
            pass

    def _read_existing_keys_from_page(self, page) -> set[str]:
        """Read existing logbook entries from the currently loaded Index DOM."""
        evaluate = getattr(page, "evaluate", None)
        if not callable(evaluate):
            return set()
        try:
            keys = evaluate("""() => {
              const trs = Array.from(document.querySelectorAll('table tbody tr'));
              const out = [];
              for (const tr of trs) {
                const tds = Array.from(tr.querySelectorAll('td')).map(
                  td => td.innerText.trim().replace(/\\s+/g, ' ')
                );
                if (tds.length >= 3 && tds[1] && tds[2]) {
                  out.push(tds[1] + '||' + tds[2]);
                }
              }
              return out;
            }""")
            return set(keys or [])
        except Exception:
            return set()

    def _refresh_existing_keys(self, page) -> bool:
        """Reload the logbook Index page (re-logging in if needed) and refresh existing keys."""
        if not self._logbook_url or not callable(getattr(page, "goto", None)):
            return False
        for attempt in range(2):
            try:
                page.goto(self._logbook_url, timeout=60000)
                if self._is_session_expired(page):
                    self._log_cb("🔄 Sesi portal habis, login ulang...")
                    if not self._login(page):
                        return False
                    page.goto(self._logbook_url, timeout=60000)
                self._existing_keys = self._read_existing_keys_from_page(page)
                return True
            except Exception as exc:
                self._log_cb(f"⚠ Gagal memuat ulang tabel logbook ({_short_error(exc)}).")
                if attempt == 0 and not self._retry_backoff(2):
                    continue
                return False
        return False

    def _launch_browser(self, p):
        """Use the system Edge/Chrome, else Playwright's own Chromium."""
        for channel in ("msedge", "chrome", None):
            try:
                return p.chromium.launch(
                    channel=channel,
                    headless=self.config.headless,
                )
            except Exception as e:
                error = e
        raise RuntimeError(
            "No usable browser found. Install Microsoft Edge or Google Chrome, "
            f"or run `playwright install chromium`. Last error: {error}"
        )

    def _login(self, page) -> bool:
        for attempt in range(2):
            self._log_cb("Logging in..." if attempt == 0 else "🔄 Mencoba login ulang...")
            try:
                page.goto(self.PORTAL_LOGIN, timeout=30000)
                page.get_by_placeholder("Username").fill(self.config.username)
                page.get_by_placeholder("Password").fill(self.config.password)
                page.get_by_role("button", name="Masuk").click()
                page.wait_for_url(self.PORTAL_HOME, timeout=20000)
                self._log_cb("✅ Login successful")
                return True
            except Exception:
                error = page.get_by_text("Login gagal. Username atau password Anda salah.")
                try:
                    error.wait_for(state="visible", timeout=2000)
                    self._log_cb("❌ Login failed: Username atau password Anda salah.")
                    return False
                except Exception:
                    if attempt == 0 and not self._retry_backoff(2):
                        continue
                    self._log_cb("❌ Login failed: Could not reach portal.")
                    return False
        return False

    def _activity_row(self, page):
        """Rows whose No and Tahun Semester cells each equal the configured value."""

        def whole_cell(value: str) -> re.Pattern[str]:
            words = r"\s+".join(map(re.escape, value.split()))
            return re.compile(rf"^\s*{words}\s*$", re.IGNORECASE)

        return (
            page.get_by_role("row")
            .filter(has=page.locator("td:first-child", has_text=whole_cell(self.config.row_number)))
            .filter(has=page.locator("td:nth-child(2)", has_text=whole_cell(self.config.semester)))
        )

    def _navigate_to_logbook_index(self, page) -> bool:
        """Navigate from Aktivitas list to the target activity's logbook Index page."""
        self._log_cb("Navigating to logbook...")
        try:
            self._pause()
            page.goto(self.PORTAL_AKTIVITAS, timeout=30000)
            activity_url = page.url
            row = self._activity_row(page)
            try:
                row.wait_for()  # strict: raises unless exactly one row matches
            except PlaywrightError as e:
                self._log_cb(
                    f"❌ Harus ada tepat satu aktivitas dengan No '{self.config.row_number}' "
                    f"dan Tahun Semester '{self.config.semester}': {e}"
                )
                return False
            self._pause()
            row.get_by_role("link").nth(2).click()
            page.wait_for_url(lambda url: url != activity_url, timeout=30000)
            page.wait_for_load_state("domcontentloaded", timeout=30000)
            self._logbook_url = page.url
            if self.config.skip_existing:
                self._existing_keys = self._read_existing_keys_from_page(page)
                if self._existing_keys:
                    self._log_cb(
                        f"📋 Ditemukan {len(self._existing_keys)} baris yang sudah tersimpan di portal (auto-skip aktif)."
                    )
            return True
        except Exception as e:
            self._log_cb(f"❌ Navigation failed: {_short_error(e)}")
            return False

    def _navigate_to_form(self, page) -> bool:
        if not self._navigate_to_logbook_index(page):
            return False
        if not self._open_next_form(page, reload=False):
            return False
        self._log_cb("Form opened")
        return True

    def _is_session_expired(self, page) -> bool:
        """Detect redirect to login page or Student Portal session modal."""
        try:
            if "/Account/Login" in (page.url or ""):
                return True
            if page.locator("input[placeholder='Username']").is_visible():
                return True
        except Exception:
            pass
        return False

    def _open_next_form(self, page, *, reload: bool) -> bool:
        """Open Tambah modal directly when Index is already loaded, else reload first."""
        if reload:
            return self._open_form(page)
        locator = getattr(page, "locator", None)
        if not callable(locator):
            return self._open_form(page)
        try:
            if self._is_session_expired(page):
                return self._open_form(page)
            tambah = page.locator(self.TAMBAH_SELECTOR).first
            if tambah.is_visible():
                tambah.click()
                page.get_by_placeholder("Tanggal").wait_for(state="visible", timeout=30000)
                return True
        except Exception:
            pass
        return self._open_form(page)

    def _open_form(self, page) -> bool:
        """Reload the logbook list and open a fresh Tambah form."""
        try:
            for attempt in range(4):
                try:
                    page.goto(self._logbook_url, timeout=60000)
                    break
                except PlaywrightError as exc:
                    if "net::ERR_ABORTED" not in str(exc) or attempt == 3:
                        raise
                    self._log_cb(f"Navigasi dibatalkan, mencoba kembali ({attempt + 1}/3).")
                    if self._stop_flag.wait(attempt + 1):
                        return False
            if self._is_session_expired(page):
                self._log_cb("🔄 Sesi portal habis, login ulang...")
                if not self._login(page):
                    return False
                page.goto(self._logbook_url, timeout=60000)
            page.locator(self.TAMBAH_SELECTOR).first.wait_for(state="visible", timeout=60000)
            page.locator(self.TAMBAH_SELECTOR).first.click()
            page.get_by_placeholder("Tanggal").wait_for(state="visible", timeout=30000)
            return True
        except Exception as e:
            self._log_cb(f"❌ Could not open the form: {_short_error(e)} (url={page.url})")
            return False

    def _save_entry(self, page) -> tuple[bool, str]:
        """Submit once and wait for the portal response and form closure."""
        step = "init"
        try:
            if self._is_session_expired(page):
                self._log_cb("🔄 Sesi habis sebelum klik Simpan.")
                return False, "SESSION_EXPIRED"
            save = page.get_by_role("button", name="Simpan")
            logbook = self.PORTAL_HOME + "Kegiatan/LogAktivitasKampusMerdeka/"
            step = "expect_post"
            with page.expect_request_finished(
                lambda request: request.method == "POST" and request.url.startswith(logbook),
                timeout=60000,
            ) as submission:
                save.click()
            step = "check_response"
            response = submission.value.response()
            if response is None:
                msg = "RETRYABLE: Tidak ada respons penyimpanan dari portal."
                self._log_cb(f"❌ {msg}")
                return False, msg
            if response.status == 429 or response.status >= 500:
                msg = (
                    f"RETRYABLE: Portal gagal memproses penyimpanan data "
                    f"(HTTP {response.status})."
                )
                self._log_cb(f"❌ {msg}")
                return False, msg
            if response.status >= 400:
                msg = f"Portal gagal memproses penyimpanan data (HTTP {response.status})."
                self._log_cb(f"❌ {msg}")
                return False, msg
            if "/Account/Login" in (response.url or "") or self._is_session_expired(page):
                self._log_cb("🔄 Redirect ke login saat menyimpan (sesi habis).")
                return False, "SESSION_EXPIRED"
            step = "wait_modal_hidden"
            save.wait_for(state="hidden", timeout=60000)
            step = "wait_load"
            page.wait_for_load_state("domcontentloaded", timeout=60000)
            if self._is_session_expired(page):
                self._log_cb("🔄 Sesi habis setelah reload halaman.")
                return False, "SESSION_EXPIRED"
            step = "wait_tambah_visible"
            page.locator(self.TAMBAH_SELECTOR).first.wait_for(state="visible", timeout=60000)
            return True, ""
        except Exception as e:
            if self._is_session_expired(page):
                self._log_cb(f"🔄 Sesi habis pada tahap {step}: {_short_error(e)}")
                return False, "SESSION_EXPIRED"
            detail = f"[{step}] {_short_error(e)} (url={page.url})"
            msg = f"RETRYABLE: Gagal menerima konfirmasi simpan dari portal: {detail}"
            self._log_cb(f"❌ {msg}")
            return False, msg

    def _validate_attachment(self, file_field: str) -> tuple[Optional[Path], str]:
        """Resolve and validate attachment existence, extension, and size."""
        resolved_file = resolve_attachment_path(file_field)
        if resolved_file is None:
            return None, f"File tidak ditemukan: {resolve_to_absolute_path(file_field)}"
        ext = resolved_file.suffix.lower()
        if ext not in ALLOWED_ATTACHMENT_EXTS:
            return None, (
                f"Ekstensi file '{ext}' tidak didukung portal "
                f"(harus: {', '.join(sorted(ALLOWED_ATTACHMENT_EXTS))})."
            )
        size = resolved_file.stat().st_size
        if size > MAX_ATTACHMENT_BYTES:
            return None, f"Ukuran file melebihi 10 MB ({size / (1024 * 1024):.1f} MB)."
        return resolved_file, ""

    def _fill_entry(self, page, row: dict[str, str]) -> tuple[bool, str]:
        """Fill one form entry from a CSV row (keys: CSV_COLUMNS)."""
        try:
            time_err = validate_entry_time(row["mulai"], row["selesai"])
            if time_err:
                self._log_cb(f"⚠ {time_err}")
                return False, time_err

            berita = BERITA_OPTIONS.get(clean_string(row["berita"]))
            if not berita:
                self._log_cb(f"Unknown berita type: {row['berita']}")
                return False, f"Jenis berita tidak dikenal: '{row['berita']}'"

            names = split_dosen(f"{self.config.dosen};{row.get('dosen', '')}")
            if not names:
                self._log_cb("Dosen Penggerak belum diisi.")
                return False, "Dosen Penggerak belum diisi"

            tipe = clean_string(row["tipe"])
            if tipe not in TIPE_OPTIONS:
                self._log_cb(f"Unknown tipe: {row['tipe']}")
                return False, f"Tipe tidak dikenal: '{row['tipe']}'"

            resolved_file, file_err = self._validate_attachment(row["file"])
            if resolved_file is None:
                self._log_cb(file_err)
                return False, file_err

            # Tanggal: Bootstrap datepicker / input mask ignores fill(), so use instant key events.
            tanggal_el = page.get_by_placeholder("Tanggal")
            tanggal_el.click()
            tanggal_el.press("Control+a")
            tanggal_el.press_sequentially(clean_string(row["tanggal"]), delay=0)
            tanggal_el.press("Escape")

            # Waktu Selesai (fill() works cleanly and avoids 5x Backspace + slow typing)
            selesai_el = page.get_by_placeholder("Waktu Selesai")
            selesai_el.click()
            selesai_el.fill(_normalize_hhmm(row["selesai"]))
            tanggal_el.press("Escape")

            # Waktu Mulai
            mulai_el = page.get_by_placeholder("Waktu Mulai")
            mulai_el.click()
            mulai_el.fill(_normalize_hhmm(row["mulai"]))
            tanggal_el.press("Escape")

            # Berita Acara
            page.get_by_role("textbox", name="-- Pilih --").click()
            page.get_by_role("option", name=berita).click()

            # Dosen Penggerak
            for name in names:
                page.get_by_label(name).check()

            # Tipe
            page.get_by_label(tipe.capitalize()).check()

            # Lokasi
            page.get_by_placeholder("Lokasi").fill(row["lokasi"])

            # Topik
            page.get_by_placeholder("Topik").fill(row["keterangan"])

            # File
            page.locator("#File").set_input_files(str(resolved_file))

            # The date/time pickers may rewrite typed text; never save a wrong value.
            for label, key in (
                ("Tanggal", "tanggal"),
                ("Waktu Mulai", "mulai"),
                ("Waktu Selesai", "selesai"),
            ):
                actual = page.get_by_placeholder(label).input_value()
                if not same_numbers(actual, row[key]):
                    msg = f"{label} di form berisi '{actual}', seharusnya '{row[key]}'"
                    self._log_cb(f"❌ {msg}")
                    return False, msg

            return True, ""

        except Exception as e:
            msg = f"Error mengisi form: {e}"
            self._log_cb(f"❌ Error filling entry: {e}")
            return False, msg


if __name__ == "__main__":
    # Self-check: config save/load round-trip (used by the GUI Save/Load buttons).
    import tempfile

    cfg = LogbookConfig(
        username="alice",
        password="secret",
        dosen="Jeffrey Einstein, S.Komp., Ph.D.",
        row_number="1",
        semester="2026/2027 Semester Genap",
        csv_path="data.csv",
        headless=True,
        save_delay=123,
        skip_existing=False,
    )
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        cfg.save_to_file(f.name)
        loaded = LogbookConfig.load_from_file(f.name)

    assert loaded == LogbookConfig(**{**asdict(cfg), "password": ""})
    assert loaded.password == "", "password must never be persisted"

    # Configs saved by older versions still carry slow_mo.
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump({"username": "alice", "slow_mo": 200}, f)
    assert LogbookConfig.load_from_file(f.name) == LogbookConfig(username="alice")

    # Sanitize dirty config JSON: UTF-8 BOM, markdown bullets/backticks, string types,
    # unknown keys, and relative CSV path resolution next to the config file.
    with tempfile.TemporaryDirectory() as tmp_cfg:
        side_csv = Path(tmp_cfg) / "local_side.csv"
        side_csv.write_text(
            "tanggal,mulai,selesai,keterangan,file,tipe,lokasi,berita\n",
            encoding="utf-8",
        )
        dirty_cfg = Path(tmp_cfg) / "dirty.json"
        dirty_cfg.write_text(
            json.dumps(
                {
                    "username": "  `alice`  ",
                    "dosen": "- `Jeffrey Einstein, S.Komp., Ph.D.`; * 'Budi, M.Si.'",
                    "row_number": 9,
                    "semester": " '2026/2027 Semester Ganjil' ",
                    "csv_path": '"local_side.csv"',
                    "headless": "true",
                    "save_delay": "2000",
                    "unknown_future_key": 123,
                }
            ),
            encoding="utf-8-sig",
        )
        loaded_dirty = LogbookConfig.load_from_file(str(dirty_cfg))
        assert loaded_dirty.username == "alice"
        assert loaded_dirty.dosen == "Jeffrey Einstein, S.Komp., Ph.D.; Budi, M.Si."
        assert loaded_dirty.row_number == "9"
        assert loaded_dirty.semester == "2026/2027 Semester Ganjil"
        assert Path(loaded_dirty.csv_path).resolve() == side_csv.resolve()
        assert loaded_dirty.headless is True
        assert loaded_dirty.save_delay == 2000

    assert same_numbers("01/09/2026", "1-9-2026") and same_numbers("09:00", "9:00")
    assert not same_numbers("", "09:00") and not same_numbers("09:00", "17:00")

    assert split_dosen(" A, S.P., M.Si. ; B, Ph.D.;") == ["A, S.P., M.Si.", "B, Ph.D."]
    assert split_dosen(" ; ") == []

    # Dev-mode base dir resolves under the project root, not sys.executable.
    assert resolve_to_absolute_path("data.csv").endswith("data.csv")
    assert (
        Path(resolve_to_absolute_path("data.csv")).parent
        == Path(__file__).parent.parent
    )

    # Attachment fallback resolves bare filenames under files/ as well as files/...
    expected_example = (Path(__file__).parent.parent / "files" / "example_file.txt").resolve()
    assert resolve_attachment_path("files/example_file.txt") == expected_example
    assert resolve_attachment_path("example_file.txt") == expected_example
    assert resolve_attachment_path("") is None
    assert resolve_attachment_path("definitely_missing_12345.jpg") is None

    # Robust CSV parsing checks: BOM, semicolon delimiter, header casing/spaces,
    # dropdown normalization, invalid dropdown warning, blank rows, and cp1252.
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)

        bom_semi = tmp_dir / "bom_semi.csv"
        bom_semi.write_text(
            " Tanggal ; Mulai ; Selesai ; Keterangan ; File ; TIPE ; Lokasi ; BERITA \n"
            '01/09/2026;09:00;17:00;Rapat tim;"""files/1.jpg"""; Online ;Jakarta; Kegiatan \n'
            ";;;;;;;\n"
            "02/09/2026;09:00;17:00;Kerja;files/2.jpg;wfh;Jakarta;ujian\n",
            encoding="utf-8-sig",
        )
        res = read_csv_rows(str(bom_semi))
        assert res.delimiter == ";"
        assert len(res.rows) == 2
        assert res.rows[0]["tanggal"] == "01/09/2026"
        assert res.rows[0]["file"] == "files/1.jpg"
        assert res.rows[0]["tipe"] == "online"
        assert res.rows[0]["berita"] == "kegiatan"
        assert res.rows[1]["tipe"] == "wfh"
        assert len(res.warnings) == 1 and "Baris 2" in res.warnings[0]
        assert res.rows[0]["dosen"] == "", "dosen column is optional"

        missing_col = tmp_dir / "missing_col.csv"
        missing_col.write_text(
            "tanggal,mulai,selesai,keterangan,file,tipe,lokasi\n"
            "01/09/2026,09:00,17:00,Rapat,files/1.jpg,offline,Jakarta\n",
            encoding="utf-8",
        )
        res_missing = read_csv_rows(str(missing_col))
        assert any("berita" in w for w in res_missing.warnings)

        cp1252_csv = tmp_dir / "cp1252.csv"
        cp1252_csv.write_bytes(
            (
                "tanggal,mulai,selesai,keterangan,file,tipe,lokasi,berita\n"
                "01/09/2026,09:00,17:00,Diskusi \u201cawal\u201d,files/1.jpg,offline,Jakarta,kegiatan\n"
            ).encode("cp1252")
        )
        res_cp = read_csv_rows(str(cp1252_csv))
        assert res_cp.encoding == "cp1252"
        assert res_cp.warnings == []
        assert "awal" in res_cp.rows[0]["keterangan"]

        assert is_blank_row({"tanggal": "", "tipe": "offline", "berita": "kegiatan"})
        assert not is_blank_row({"tanggal": "01/09/2026", "tipe": "offline"})

    # Per-entry outcome tracking & retry subset checks (no real browser needed).
    class _FakeBrowser:
        def new_page(self):
            return object()

    class _FakePlaywrightCtx:
        def __enter__(self):
            return object()

        def __exit__(self, *args):
            return False

    class _FakeAutomator(LogbookAutomator):
        def __init__(self, *args, login_ok=True, fill_results=None, save_results=None, stop_on=None, **kwargs):
            super().__init__(*args, **kwargs)
            self._login_ok = login_ok
            self._fill_results = list(fill_results or [])
            self._save_results = list(save_results or [])
            self._stop_on = stop_on
            self._call_idx = 0
            self.pauses = 0
            self.attempted_rows: list[str] = []

        def _launch_browser(self, p):
            return _FakeBrowser()

        def _pause(self) -> None:
            self.pauses += 1

        def _login(self, page) -> bool:
            return self._login_ok

        def _navigate_to_form(self, page) -> bool:
            return True

        def _open_form(self, page) -> bool:
            return True

        def _fill_entry(self, page, row):
            self.attempted_rows.append(row["keterangan"])
            res = self._fill_results.pop(0)
            if self._stop_on is not None and self._call_idx == self._stop_on:
                self._stop_flag.set()
            self._call_idx += 1
            return res

        def _save_entry(self, page):
            return self._save_results.pop(0)

    sample_rows = [
        {
            "tanggal": f"0{i}/09/2026",
            "mulai": "09:00",
            "selesai": "17:00",
            "keterangan": f"Task {i}",
            "file": "files/1.jpg",
            "tipe": "offline",
            "lokasi": "Bogor",
            "berita": "kegiatan",
        }
        for i in range(1, 5)
    ]

    # Browser fallback order: msedge, chrome, then bundled Chromium (channel=None).
    class _FakeChromium:
        def __init__(self, works):
            self.works, self.tried = works, []
            self.chromium = self

        def launch(self, channel, **kwargs):
            self.tried.append(channel)
            if channel not in self.works:
                raise Exception(f"missing {channel}")
            return channel

    launcher = LogbookAutomator(LogbookConfig())
    fake = _FakeChromium(works=[None])
    assert launcher._launch_browser(fake) is None
    assert fake.tried == ["msedge", "chrome", None]
    try:
        launcher._launch_browser(_FakeChromium(works=[]))
        raise AssertionError("expected RuntimeError")
    except RuntimeError as e:
        assert "playwright install chromium" in str(e) and "missing None" in str(e)

    orig_sync_playwright = sync_playwright
    sync_playwright = lambda: _FakePlaywrightCtx()  # type: ignore[assignment]
    try:
        with tempfile.TemporaryDirectory() as tmp2:
            csv_file = Path(tmp2) / "test.csv"
            with open(csv_file, "w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
                writer.writeheader()
                writer.writerows(sample_rows)

            test_cfg = LogbookConfig(
                username="u",
                password="p",
                row_number="1",
                semester="2026/2027 Semester Genap",
                csv_path=str(csv_file),
                save_delay=0,
            )

            # 1) _fill_entry failure records fill_failed, continues, and returns False.
            seen_events: list[EntryOutcome] = []
            a1 = _FakeAutomator(
                test_cfg,
                entry_callback=seen_events.append,
                fill_results=[(True, ""), (False, "File tidak ditemukan"), (True, ""), (True, "")],
                save_results=[(True, ""), (True, ""), (True, "")],
            )
            assert a1.run() is False
            assert [o.status for o in a1.last_summary.outcomes] == [
                "succeeded",
                "fill_failed",
                "succeeded",
                "succeeded",
            ]
            assert a1.last_summary.outcomes[1].error == "File tidak ditemukan"
            assert len(seen_events) == 4
            assert a1.pauses == 2, "pause only after a save that has an entry after it"

            # 2) _save_entry failure records save_failed + unprocessed for remaining rows.
            a2 = _FakeAutomator(
                test_cfg,
                fill_results=[(True, ""), (True, "")],
                save_results=[(True, ""), (False, "Portal gagal memproses penyimpanan data.")],
            )
            assert a2.run() is False
            assert [o.status for o in a2.last_summary.outcomes] == [
                "succeeded",
                "save_failed",
                "unprocessed",
                "unprocessed",
            ]
            assert a2.last_summary.aborted is True

            # 3) Stop mid-run marks remaining rows unprocessed.
            a3 = _FakeAutomator(
                test_cfg,
                fill_results=[(True, ""), (True, "")],
                save_results=[(True, ""), (True, "")],
                stop_on=1,
            )
            assert a3.run() is False
            assert [o.status for o in a3.last_summary.outcomes] == [
                "succeeded",
                "succeeded",
                "unprocessed",
                "unprocessed",
            ]

            # 4) Explicit subset entries preserve original row_index and all_succeeded -> True.
            a4 = _FakeAutomator(
                test_cfg,
                entries=[(1, sample_rows[1]), (3, sample_rows[3])],
                fill_results=[(True, ""), (True, "")],
                save_results=[(True, ""), (True, "")],
            )
            assert a4.run() is True
            assert a4.attempted_rows == ["Task 2", "Task 4"]
            assert [o.row_index for o in a4.last_summary.outcomes] == [1, 3]

            # 5) Login failure sets started_entries=False and leaves outcomes empty.
            a5 = _FakeAutomator(
                test_cfg,
                entries=[(1, sample_rows[1])],
                login_ok=False,
            )
            assert a5.run() is False
            assert a5.last_summary.started_entries is False
            assert a5.last_summary.outcomes == []

            # 6) SESSION_EXPIRED save error triggers a clean retry and succeeds.
            a6 = _FakeAutomator(
                test_cfg,
                entries=[(0, sample_rows[0]), (1, sample_rows[1])],
                fill_results=[(True, ""), (True, ""), (True, "")],
                save_results=[(False, "SESSION_EXPIRED"), (True, ""), (True, "")],
            )
            assert a6.run() is True
            assert [o.status for o in a6.last_summary.outcomes] == ["succeeded", "succeeded"]

            # 7) portal_entry_key, validate_entry_time, and _short_error checks.
            assert (
                portal_entry_key(sample_rows[0])
                == "01 September 2026, 09:00 - 17:00||Task 1"
            )
            assert validate_entry_time("09:00", "17:00") is None
            assert validate_entry_time("19:00", "00:00") is not None
            assert validate_entry_time("15:00", "15:00") is not None
            assert _short_error(
                RuntimeError("Timeout 60000ms exceeded.\nCall log:\n  - cookie: SECRET")
            ) == "RuntimeError: Timeout 60000ms exceeded."

            # 8) skip_existing skips entries already present in _existing_keys.
            class _FakeSkipAutomator(_FakeAutomator):
                def _navigate_to_form(self, page) -> bool:
                    self._existing_keys = {portal_entry_key(sample_rows[0])}  # type: ignore[arg-type]
                    return True

            a7 = _FakeSkipAutomator(
                LogbookConfig(
                    username="u",
                    password="p",
                    row_number="1",
                    semester="2026/2027 Semester Genap",
                    csv_path=str(csv_file),
                    skip_existing=True,
                    save_delay=0,
                ),
                entries=[(0, sample_rows[0]), (1, sample_rows[1])],
                fill_results=[(True, "")],
                save_results=[(True, "")],
            )
            assert a7.run() is True
            assert a7.attempted_rows == ["Task 2"]
            assert [o.status for o in a7.last_summary.outcomes] == ["succeeded", "succeeded"]

            # 9) Read-before-retry: post-submit timeout already saved on portal -> zero duplicate.
            class _FakeReadBeforeRetryAutomator(_FakeAutomator):
                def __init__(self, *args, saved_on_refresh=False, **kwargs):
                    super().__init__(*args, **kwargs)
                    self._saved_on_refresh = saved_on_refresh
                    self.backoffs: list[float] = []

                def _retry_backoff(self, seconds: float) -> bool:
                    self.backoffs.append(seconds)
                    return False

                def _refresh_existing_keys(self, page) -> bool:
                    if self._saved_on_refresh:
                        self._existing_keys.add(portal_entry_key(sample_rows[0]))  # type: ignore[arg-type]
                    return True

            a8 = _FakeReadBeforeRetryAutomator(
                test_cfg,
                entries=[(0, sample_rows[0])],
                fill_results=[(True, "")],
                save_results=[(False, "RETRYABLE: [wait_modal_hidden] TimeoutError")],
                saved_on_refresh=True,
            )
            assert a8.run() is True
            assert a8.attempted_rows == ["Task 1"]
            assert a8.backoffs == [2]

            # 10) Post-submit HTTP 500 not saved on portal -> retries up to 3 attempts and succeeds.
            a9 = _FakeReadBeforeRetryAutomator(
                test_cfg,
                entries=[(0, sample_rows[0])],
                fill_results=[(True, ""), (True, ""), (True, "")],
                save_results=[
                    (False, "RETRYABLE: HTTP 500"),
                    (False, "RETRYABLE: [wait_load] TimeoutError"),
                    (True, ""),
                ],
                saved_on_refresh=False,
            )
            assert a9.run() is True
            assert len(a9.attempted_rows) == 3
            assert a9.backoffs == [2, 4]
    finally:
        sync_playwright = orig_sync_playwright  # type: ignore[assignment]

    # Blank Row Number or Semester must stop the run before any browser opens.
    for no, sem in (("", ""), ("27", " "), ("", "2026/2027 Semester Genap")):
        blank = LogbookAutomator(LogbookConfig(row_number=no, semester=sem), entries=[(0, {})])
        assert not blank.run()
        assert "wajib diisi" in blank.last_summary.abort_reason

    # Match whole cells in the No and Tahun Semester columns only.
    genap, ganjil = "2026/2027 Semester Genap", "2025/2026 Semester Ganjil"
    selection_errors: list[str] = []
    with sync_playwright() as p:
        page = LogbookAutomator(LogbookConfig(headless=True))._launch_browser(p).new_page()
        activity_rows = "".join(
            f"""<tr>
              <td class="text-center"> {no} </td><td>{sem}</td><td>Magang</td><td>Non-Kompetisi</td>
              <td><a href="JavaScript:void(0)">Komunikasi</a></td>
              <td>01 Sep - 30 Sep 2026</td><td>27</td><td>Aktif</td><td>A</td>
              <td><div class="btn-group">
                <a href="#" title="Detail"><i class="fa fa-eye"></i></a>
                <a href="/Kegiatan/LogAktivitasKampusMerdeka/Index/{no}" title="Log"><i class="fa fa-list"></i></a>
                <a href="#" title="Ubah"><i class="fa fa-edit"></i></a>
                <a title="Finalisasi"></a><a title="Hapus"></a>
              </div></td>
            </tr>""" for no, sem in ((11, genap), (4, genap), (2, ganjil), (1, genap), (5, genap), (5, genap))
        )
        page.set_content(f"""<table class="table table-striped">
              <thead><tr><th>No</th><th>Tahun Semester</th><th>Nama Kegiatan</th>
                <th>Kelompok Kegiatan</th><th>Soft Skill</th><th>Waktu Kegiatan</th>
                <th>Jam Kegiatan</th><th>Status</th><th>Nilai Kegiatan</th><th>Aksi</th>
              </tr></thead><tbody>{activity_rows}</tbody>
            </table>
            <h4>Aktivitas yang Ditolak dan Dihapus</h4>
            <table class="table table-striped">
              <thead><tr><th>No</th><th>Tahun Semester</th><th>Nama Kegiatan</th>
                <th>Kelompok Kegiatan</th><th>Waktu Kegiatan</th><th>Jam Kegiatan</th>
                <th>Dokumen</th><th>Catatan</th></tr></thead><tbody></tbody>
            </table>""")
        for no, sem, expected in (
            ("1", genap, 1),
            ("1", genap.lower(), 1),
            ("11", genap, 1),
            ("27", genap, 0),
            ("1", ganjil, 0),
            ("1", "2026/2027", 0),
            ("5", genap, 2),
            ("4", genap, 1),
            ("4", "4", 0),
            ("4", "27", 0),
            ("4", "Magang", 0),
        ):
            matcher = LogbookAutomator(LogbookConfig(row_number=no, semester=sem))
            count = matcher._activity_row(page).count()
            if count != expected:
                selection_errors.append(f"{no} / {sem}: expected {expected} matches, got {count}")

    assert not selection_errors, "\n" + "\n".join(selection_errors)

    print("self-check OK: config round-trip, CSV parsing & outcome tracking verified")
