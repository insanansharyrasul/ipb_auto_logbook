"""Core logbook automation logic for IPB Student Portal."""

import csv
import io
import json
import mimetypes
import os
import random
import re
import sys
import threading
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from datetime import date, datetime, time as clock_time
from pathlib import Path
from typing import Callable, Iterable, Literal, Optional

from playwright.sync_api import Error as PlaywrightError, TimeoutError as PlaywrightTimeoutError, sync_playwright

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
AUTOMATION_MODES = ("human", "experimental")
BERITA_IDS = {"bimbingan": "1", "ujian": "2", "kegiatan": "3"}
TIPE_LURING_VALUES = {"hybrid": "", "offline": "true", "online": "false"}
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
_NOT_LISTED = "Portal menerima entri, tetapi entri tidak ada di daftar logbook. Periksa di portal sebelum mencoba lagi."
_FILE_MISSING = "File tidak ditemukan"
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


def _option_error(column: str, value: str, options: Iterable[str]) -> str:
    problem = f"nilai {column} '{value}' tidak dikenal" if value.strip() else f"kolom {column} kosong"
    return f"{problem} (harus: {', '.join(options)})."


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


def _split_wrapped(record: list[str], delimiter: str) -> list[str]:
    """Split a row that was saved as one quoted cell."""
    if len(record) == 1 and delimiter in record[0]:
        return next(csv.reader([record[0]], delimiter=delimiter))
    return record


def _xlsx_rows(path: Path) -> list[list[str]]:
    from openpyxl import load_workbook

    workbook = load_workbook(path, read_only=True, data_only=True)
    records = []
    try:
        for cells in workbook.worksheets[0].values:
            record = []
            for i, value in enumerate(cells):
                column = records[0][i].lower() if records and i < len(records[0]) else ""
                if column in ("mulai", "selesai") and isinstance(value, (datetime, clock_time)):
                    value = value.strftime("%H:%M")
                elif column == "tanggal" and isinstance(value, date):
                    value = value.strftime("%d/%m/%Y")
                record.append("" if value is None else str(value).strip())
            if any(record):
                records.append(record)
    finally:
        workbook.close()
    return records


def read_csv_rows(path: str) -> CsvLoadResult:
    """Normalize CSV or first-sheet XLSX data using the same column rules."""
    abs_path = Path(resolve_to_absolute_path(path))
    if abs_path.suffix.lower() == ".xlsx":
        records = _xlsx_rows(abs_path)
        delimiter, encoding = ",", "xlsx"
    else:
        encoding = "utf-8-sig"
        try:
            content = abs_path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            encoding = "cp1252"
            content = abs_path.read_text(encoding=encoding)

        delimiter = _detect_delimiter(content)
        records = [
            _split_wrapped(record, delimiter)
            for record in csv.reader(io.StringIO(content, newline=""), delimiter=delimiter)
            if any(value.strip() for value in record)
        ]
    if not records:
        return CsvLoadResult(
            rows=[],
            warnings=["File kosong atau tidak memiliki header."],
            delimiter=delimiter,
            encoding=encoding,
        )

    header = [h.strip().lower() for h in records[0]]
    warnings: list[str] = []
    missing = [
        col for col in CSV_COLUMNS
        if col not in header and col not in OPTIONAL_COLUMNS
    ]
    if missing:
        warnings.append(
            f"Kolom wajib tidak ditemukan di header: {', '.join(missing)}."
        )

    rows: list[dict[str, str]] = []
    for record in records[1:]:
        raw = dict(zip(header, record))
        row = {col: str(raw.get(col) or "").strip() for col in CSV_COLUMNS}
        if row["file"].startswith('"') and row["file"].endswith('"'):
            row["file"] = row["file"][1:-1].strip()
        row_num = len(rows) + 1

        raw_tipe = row["tipe"]
        clean_tipe = clean_string(raw_tipe)
        if clean_tipe in TIPE_OPTIONS:
            row["tipe"] = clean_tipe
        elif "tipe" not in missing:
            warnings.append(f"Baris {row_num}: {_option_error('tipe', raw_tipe, TIPE_OPTIONS)}")

        raw_berita = row["berita"]
        clean_berita = clean_string(raw_berita)
        if clean_berita in BERITA_OPTIONS:
            row["berita"] = clean_berita
        elif "berita" not in missing:
            warnings.append(f"Baris {row_num}: {_option_error('berita', raw_berita, BERITA_OPTIONS)}")

        rows.append(row)

    if not rows:
        warnings.append("File tidak berisi baris data logbook.")

    return CsvLoadResult(
        rows=rows,
        warnings=warnings,
        delimiter=delimiter,
        encoding=encoding,
    )


# example.jpeg came with older versions, and updating keeps the user's folder.
EXAMPLE_PROOFS = ("contoh-bukti-", "example.jpeg")


def _base_dir() -> Path:
    """Directory that holds user data (data.csv, files/).

    Installed with the Windows setup file: Documents, so updates never touch it.
    Extracted from an archive: the folder the .exe sits in.
    Dev: the project root.
    """
    if getattr(sys, "frozen", False):
        folder = Path(sys.executable).parent
        # Only the setup file puts an uninstaller next to the exe.
        if any(folder.glob("unins*.exe")):
            from PyQt6.QtCore import QStandardPaths

            documents = QStandardPaths.StandardLocation.DocumentsLocation
            return Path(QStandardPaths.writableLocation(documents)) / "IPB Auto Logbook"
        return folder
    return Path(__file__).parent.parent


def resolve_to_absolute_path(file_path: str) -> str:
    """Resolve a path relative to the user-data dir to an absolute path."""
    return str((_base_dir() / file_path).resolve())


def resolve_attachment_path(file_path: str, proof_folder: str = "") -> Optional[Path]:
    """Resolve an attachment path, falling back to files/ for bare relative names."""
    cleaned = file_path.strip()
    if not cleaned:
        return None
    if proof_folder:
        folder = Path(proof_folder).resolve()
        name = cleaned.replace("\\", "/").removeprefix("files/")
        candidate = (folder / name).resolve()
        return candidate if candidate.parent == folder and candidate.is_file() else None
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
    if re.match(r"(Page\.(goto|wait_for_url)|APIRequestContext\.\w+): Timeout", first_line):
        return "Portal IPB terlalu lama merespons. Coba lagi sebentar lagi."
    if match := re.search(r"net::ERR_\w+", first_line):
        return f"Tidak bisa terhubung ke portal IPB ({match[0]}). Cek koneksi internet."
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


def sample_request_delay_ms(
    min_ms: int,
    max_ms: int,
    rng: Optional[random.Random] = None,
) -> int:
    """Sample an integer delay in [min_ms, max_ms] from a truncated Gaussian distribution."""
    lo = max(0, int(min_ms))
    hi = max(0, int(max_ms))
    if lo > hi:
        lo, hi = hi, lo
    if hi == 0:
        return 0
    if lo == hi:
        return lo
    mean = (lo + hi) / 2.0
    sigma = (hi - lo) / 4.0
    sample = (rng or random).gauss(mean, sigma)
    return int(round(max(lo, min(hi, sample))))


@dataclass
class LogbookConfig:
    """Configuration for a logbook automation run."""

    username: str = ""
    password: str = ""
    dosen: str = ""
    row_number: str = ""
    semester: str = ""
    activity_name: str = ""  # blank = match on row_number and semester only
    csv_path: str = "data.csv"
    headless: bool = False
    save_delay: int = 1000  # ms, between saves and before navigation clicks
    mode: str = "human"
    skip_existing: bool = True
    request_delay_min_ms: int = 300
    request_delay_max_ms: int = 800
    proof_folder: str = ""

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

        for text_key in ("username", "row_number", "semester", "activity_name", "mode", "proof_folder"):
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

        # Configs saved before the min/max range replaced a single delay.
        if (
            "request_delay_ms" in data
            and "request_delay_min_ms" not in data
            and "request_delay_max_ms" not in data
        ):
            data["request_delay_min_ms"] = data["request_delay_ms"]
            data["request_delay_max_ms"] = data["request_delay_ms"]

        for int_key in ("save_delay", "request_delay_min_ms", "request_delay_max_ms"):
            if int_key in data:
                kwargs[int_key] = _parse_nonneg_int(
                    data[int_key], getattr(defaults, int_key)
                )

        return cls(password="", **kwargs)


class HiddenBrowser:
    """One hidden browser kept open between portal steps, because starting and closing one is slow.

    Playwright objects only work on the thread that created them, so use an instance on one thread.
    """

    def __init__(self) -> None:
        self._playwright = self._browser = None

    @property
    def is_open(self) -> bool:
        return self._browser is not None

    def open(self) -> None:
        if self._browser is not None:
            return
        self._playwright = sync_playwright().start()
        try:
            config = LogbookConfig(mode="experimental")
            self._browser = LogbookAutomator(config)._launch_browser(self._playwright)
        except Exception:
            self.close()
            raise

    def close(self) -> None:
        playwright, self._playwright, self._browser = self._playwright, None, None
        if playwright is not None:
            playwright.stop()

    @contextmanager
    def page(self, session: Optional[dict]):
        self.open()
        try:
            page = self._browser.new_page(storage_state=session)
        except PlaywrightError:
            # Edge was closed or crashed since the last step.
            self.close()
            self.open()
            page = self._browser.new_page(storage_state=session)
        try:
            yield page
        finally:
            try:
                page.close()
            except PlaywrightError:
                self.close()


class LogbookAutomator:
    """Orchestrates Playwright-based logbook automation.

    Runs in a background thread; communicates progress via callbacks.
    """

    PORTAL_LOGIN = "https://studentportal.ipb.ac.id/Account/Login"
    PORTAL_HOME = "https://studentportal.ipb.ac.id/"
    PORTAL_AKTIVITAS = "https://studentportal.ipb.ac.id/Kegiatan/AktivitasKampusMerdeka"
    PORTAL_TAMBAH_POST = "https://studentportal.ipb.ac.id/Kegiatan/LogAktivitasKampusMerdeka/Tambah"
    TAMBAH_SELECTOR = 'a[onclick*="/LogAktivitasKampusMerdeka/Tambah"]'

    def __init__(
        self,
        config: LogbookConfig,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
        log_callback: Optional[Callable[[str], None]] = None,
        entry_callback: Optional[Callable[[EntryOutcome], None]] = None,
        entries: Optional[list[tuple[int, dict[str, str]]]] = None,
        session: Optional[dict] = None,
    ):
        self.config = config
        self.session = session  # portal cookies; memory only, never written to disk
        self.error = ""
        self._progress_cb = progress_callback or (lambda *_: None)
        self._log_cb = log_callback or (lambda _: None)
        self._entry_cb = entry_callback or (lambda _: None)
        self._entries = (
            [(idx, dict(row)) for idx, row in entries] if entries is not None else None
        )
        self._stop_flag = threading.Event()
        self._logbook_url = ""
        # Logbook page of the chosen activity, when this session already read it from the portal.
        self.known_url = ""
        self.browser: Optional[HiddenBrowser] = None
        self._html_only = clean_string(self.config.mode) == "experimental"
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

    def _row_error(self, row: dict[str, str]) -> str:
        """First problem that would stop this row from being submitted, or ""."""
        proof = Path(row["file"].strip()).name.lower()
        if row["keterangan"].strip().lower().startswith("contoh:") or proof.startswith(EXAMPLE_PROOFS):
            return "masih baris contoh. Ganti keterangan dan file bukti dengan milikmu."
        tanggal = row["tanggal"].strip()
        try:
            datetime.strptime(clean_string(tanggal), "%d/%m/%Y")
        except ValueError:
            return f"tanggal '{tanggal}' tidak valid (harus DD/MM/YYYY)."
        for column in ("mulai", "selesai"):
            try:
                datetime.strptime(clean_string(row[column]), "%H:%M")
            except ValueError:
                return f"jam {column} '{row[column]}' tidak valid (harus HH:MM)."
        if time_err := validate_entry_time(row["mulai"], row["selesai"]):
            return time_err
        for column, options in (("tipe", TIPE_OPTIONS), ("berita", BERITA_OPTIONS)):
            if clean_string(row[column]) not in options:
                return _option_error(column, row[column], options)
        if not split_dosen(f"{self.config.dosen};{row.get('dosen', '')}"):
            return "Dosen Penggerak belum diisi."
        return self._validate_attachment(row["file"])[1]

    def _drop_invalid_rows(
        self, indexed_rows: list[tuple[int, dict[str, str]]]
    ) -> list[tuple[int, dict[str, str]]]:
        """Report every invalid row at once and return the rows that can be submitted."""
        valid = []
        problems: dict[str, list[str]] = {}
        for orig_idx, row in indexed_rows:
            if error := self._row_error(row):
                problems.setdefault(error, []).append(str(orig_idx + 1))
                self._record_outcome(orig_idx, row, "fill_failed", error)
            else:
                valid.append((orig_idx, row))
        if problems:
            self._log_cb(
                f"⚠ {len(indexed_rows) - len(valid)} dari {len(indexed_rows)} baris "
                "bermasalah dan tidak akan dikirim:"
            )
            for error, rows in problems.items():
                self._log_cb(f"  Baris {', '.join(rows)}: {error}")
            if any(error.startswith(_FILE_MISSING) for error in problems):
                self._log_cb(
                    "  Periksa folder bukti dan pastikan nama file beserta ekstensinya sesuai kolom file."
                )
        return valid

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
                msg = f"Gagal membaca logbook: {e}"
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

        indexed_rows = self._drop_invalid_rows(indexed_rows)
        total = len(indexed_rows)
        if total == 0:
            msg = "Tidak ada baris yang bisa dikirim. Perbaiki logbook, lalu jalankan lagi."
            self._log_cb(f"❌ {msg}")
            self.last_summary.aborted = True
            self.last_summary.abort_reason = msg
            return False

        mode = clean_string(self.config.mode)
        if mode not in AUTOMATION_MODES:
            mode = "human"

        # Leaving the sync_playwright() block closes the browser on every exit path.
        self._current_pos = 0
        try:
            with self._new_page() as page:
                self._install_page_optimizations(page)

                if mode == "experimental":
                    return self._run_experimental(page, indexed_rows)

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

                    suffix = f" (baris {orig_idx + 1})" if orig_idx != pos else ""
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
        """Skip requests the run does not need, because the portal serves them slowly."""
        route_fn = getattr(page, "route", None)
        if not callable(route_fn):
            return
        try:
            def _handle(route):
                url = route.request.url
                needed = not self._html_only or route.request.resource_type in ("document", "xhr", "fetch")
                if not needed or any(host in url for host in _BLOCKED_ANALYTICS_HOSTS):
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
                page.goto(self._logbook_url, wait_until="domcontentloaded", timeout=60000)
                if self._is_session_expired(page):
                    self._log_cb("🔄 Sesi portal habis, login ulang...")
                    if not self._login(page):
                        return False
                    page.goto(self._logbook_url, wait_until="domcontentloaded", timeout=60000)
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
                    headless=self.config.headless or self._html_only,
                )
            except Exception as e:
                error = e
        raise RuntimeError(
            "No usable browser found. Install Microsoft Edge or Google Chrome, "
            f"or run `playwright install chromium`. Last error: {error}"
        )

    def _goto(self, page, url: str) -> None:
        """Open a portal page, retrying because the portal sometimes stalls for one request."""
        for attempt in range(3):
            try:
                # Not "load": one stalled image on the portal would block the whole run.
                page.goto(url, wait_until="domcontentloaded", timeout=30000)
                return
            except PlaywrightError as exc:
                if attempt == 2 or self._stop_flag.is_set():
                    raise
                self._log_cb(f"⚠ {_short_error(exc)} Mencoba lagi ({attempt + 1}/2)...")
                if self._retry_backoff(2):
                    raise

    def _fail(self, message: str) -> bool:
        self.error = message
        self._log_cb(f"❌ {message}")
        return False

    @contextmanager
    def _new_page(self):
        if self.browser is not None:
            with self.browser.page(self.session) as page:
                yield page
        else:
            with sync_playwright() as p:
                yield self._launch_browser(p).new_page(storage_state=self.session)

    def _open_portal(self, page) -> None:
        """Prepare a page for reading; logs in unless known_url makes that needless."""
        self._html_only = True
        self._install_page_optimizations(page)
        if not self._use_known_url() and not self._login(page):
            raise RuntimeError(self.error)

    def _use_known_url(self) -> bool:
        if not (self.session and self.known_url):
            return False
        self._logbook_url = self.known_url
        return True

    def _open_known_logbook(self, page) -> Optional[dict]:
        """Form metadata straight from the known page; None means go through login and the list."""
        if not self._use_known_url():
            return None
        try:
            return self._fetch_experimental_state(page)
        except Exception as exc:
            self._log_cb(f"⚠ {_short_error(exc)} Membuka lewat daftar aktivitas...")
            return None

    def fetch_activities(self) -> list[dict[str, str]]:
        """Activities listed on the portal. Raises RuntimeError with a readable message."""
        self.config = replace(self.config, headless=True)
        with self._new_page() as page:
            self._open_portal(page)
            if page.url != self.PORTAL_AKTIVITAS:
                self._goto(page, self.PORTAL_AKTIVITAS)
            activities = self._read_activities(page)
            if not activities or not all(a["no"] and a["nama"] for a in activities):
                # The list may be filled in by the portal's scripts.
                self._html_only = False
                self._goto(page, self.PORTAL_AKTIVITAS)
                activities = self._read_activities(page)
            return activities

    def fetch_dosen(self) -> list[str]:
        """Dosen Penggerak offered by the selected activity's form."""
        # Experimental mode skips the pauses that Human mode adds between clicks.
        self.config = replace(self.config, headless=True, mode="experimental")
        with self._new_page() as page:
            self._open_portal(page)
            state = self._open_known_logbook(page)
            if state is None:
                if not (self._login(page) and self._navigate_to_logbook_index(page)):
                    raise RuntimeError(self.error)
                state = self._safe_refresh_experimental_state(page)
            if state is None:
                raise RuntimeError("Form logbook aktivitas ini tidak bisa dibuka. Coba buka di portal.")
            return [d["label"] for d in state["meta"]["dosenList"] if d["label"]]

    def _read_activities(self, page) -> list[dict[str, str]]:
        # The second table on the page lists rejected and deleted activities.
        if not page.locator("table").count():
            return []
        # textContent, because Playwright's has_text matches on it when the row is opened later.
        return page.locator("table").first.locator("tbody tr").evaluate_all(
            r"""trs => trs.filter(tr => tr.cells.length > 1).map(tr => {
              const cell = i => (tr.cells[i]?.textContent || '').trim().replace(/\s+/g, ' ');
              return {no: cell(0), semester: cell(1), nama: cell(2), waktu: cell(5), status: cell(7),
                      url: tr.querySelectorAll('a[href]')[2]?.href || ''};
            })"""
        )

    def _login(self, page) -> bool:
        if self.session:
            try:
                self._goto(page, self.PORTAL_AKTIVITAS)
                if not self._is_session_expired(page):
                    return True
            except PlaywrightError:
                pass
            self.session = None
        for attempt in range(3):
            self._log_cb("Logging in..." if attempt == 0 else "🔄 Mencoba login ulang...")
            try:
                page.goto(self.PORTAL_LOGIN, wait_until="domcontentloaded", timeout=30000)
                # A retry can find the previous attempt already signed in.
                if "/Account/Login" in page.url:
                    page.get_by_placeholder("Username").fill(self.config.username)
                    page.get_by_placeholder("Password").fill(self.config.password)
                    page.get_by_role("button", name="Masuk").click(no_wait_after=True)
                    if not self._wait_signed_in(page):
                        return self._fail("Login gagal: username atau password salah.")
                self._log_cb("✅ Login successful")
                self.session = page.context.storage_state()
                return True
            except Exception as exc:
                reason = _short_error(exc)
                self._html_only = False
                if attempt == 2 or self._retry_backoff(2):
                    break
                self._log_cb(f"⚠ {reason}")
        return self._fail(f"Login gagal: {reason}")

    def _wait_signed_in(self, page) -> bool:
        """True once the home page opens, False when the portal rejects the password."""
        error = page.get_by_text("Login gagal. Username atau password Anda salah.")
        for second in range(45):
            try:
                page.wait_for_url(self.PORTAL_HOME, wait_until="domcontentloaded", timeout=1000)
                return True
            except PlaywrightTimeoutError:
                if error.is_visible():
                    return False
                if second == 44 or self._stop_flag.is_set():
                    raise
        return False

    def _activity_row(self, page):
        """Rows whose No and Tahun Semester cells equal the configured values.

        The word "Semester" is optional: "2026/2027 Ganjil" matches "2026/2027 Semester Ganjil".
        """

        def whole_cell(value: str) -> re.Pattern[str]:
            words = [re.escape(w) for w in value.split() if w.lower() != "semester"]
            pattern = r"\s+(?:semester\s+)?".join(words)
            return re.compile(rf"^\s*(?:semester\s+)?{pattern}\s*$", re.IGNORECASE)

        rows = (
            page.get_by_role("row")
            .filter(has=page.locator("td:first-child", has_text=whole_cell(self.config.row_number)))
            .filter(has=page.locator("td:nth-child(2)", has_text=whole_cell(self.config.semester)))
        )
        # Row numbers shift when an activity is deleted, so a saved choice also checks the name.
        if self.config.activity_name:
            rows = rows.filter(
                has=page.locator("td:nth-child(3)", has_text=whole_cell(self.config.activity_name))
            )
        return rows

    def _activity_error(self, page) -> str:
        """Explain why the configured activity did not match exactly one row."""
        wanted = f"No '{self.config.row_number}' dan Tahun Semester '{self.config.semester}'"
        if self.config.activity_name:
            wanted = f"'{self.config.activity_name}' ({wanted})"
        found = self._activity_row(page).count()
        if found > 1:
            return f"Ada {found} aktivitas dengan {wanted}; harus tepat satu."
        activities = self._read_activities(page)
        if not activities:
            return "Halaman Aktivitas tidak berisi aktivitas. Periksa daftar aktivitas di portal."
        available = ", ".join(f"No {a['no']} ({a['semester']})" for a in activities)
        return (
            f"Aktivitas dengan {wanted} tidak ditemukan. Yang ada di portal: {available}. "
            "Ambil ulang daftar aktivitas, lalu pilih lagi."
        )

    def _navigate_to_logbook_index(self, page) -> bool:
        """Navigate from Aktivitas list to the target activity's logbook Index page."""
        if self._open_logbook_from_list(page):
            return True
        if not self._html_only:
            return False
        self._log_cb("🔄 Mencoba lagi dengan halaman portal lengkap...")
        self._html_only = False
        try:
            self._goto(page, self.PORTAL_AKTIVITAS)
        except PlaywrightError as exc:
            return self._fail(f"Halaman aktivitas tidak bisa dibuka: {_short_error(exc)}")
        return self._open_logbook_from_list(page)

    def _open_logbook_from_list(self, page) -> bool:
        self._log_cb("Navigating to logbook...")
        try:
            if clean_string(self.config.mode) != "experimental":
                self._pause()
            self._goto(page, self.PORTAL_AKTIVITAS)
            activity_url = page.url
            row = self._activity_row(page)
            try:
                row.wait_for(timeout=1000 if self._html_only else 10000)  # strict: raises unless exactly one row matches
            except PlaywrightError:
                return self._fail(self._activity_error(page))
            if clean_string(self.config.mode) != "experimental":
                self._pause()
            row.get_by_role("link").nth(2).click()
            page.wait_for_url(lambda url: url != activity_url, wait_until="domcontentloaded", timeout=60000)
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
            return self._fail(f"Halaman logbook tidak bisa dibuka: {_short_error(e)}")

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
                    page.goto(self._logbook_url, wait_until="domcontentloaded", timeout=60000)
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
                page.goto(self._logbook_url, wait_until="domcontentloaded", timeout=60000)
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
        resolved_file = resolve_attachment_path(file_field, self.config.proof_folder)
        if resolved_file is None and not self.config.proof_folder and file_field.strip() and self.config.csv_path:
            beside_csv = Path(resolve_to_absolute_path(self.config.csv_path)).parent / file_field.strip()
            resolved_file = resolve_attachment_path(str(beside_csv))
        if resolved_file is None:
            return None, f"{_FILE_MISSING}: {file_field.strip() or '(kolom file kosong)'}"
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
            berita = BERITA_OPTIONS[clean_string(row["berita"])]
            names = split_dosen(f"{self.config.dosen};{row.get('dosen', '')}")
            tipe = clean_string(row["tipe"])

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

    # ------------------------------------------------------------------
    # Experimental Mode (Direct HTTP POST)
    # ------------------------------------------------------------------

    def _fetch_experimental_state(self, page) -> Optional[dict]:
        """Fetch logbook Index and Tambah modal metadata using the Playwright API context."""
        ctx = page.context
        r = ctx.request.get(self._logbook_url, timeout=60000)
        if "/Account/Login" in r.url:
            return None
        html = r.text()
        state = page.evaluate("""(h) => {
          const doc = new DOMParser().parseFromString(h, 'text/html');
          const trs = Array.from(doc.querySelectorAll('table tbody tr'));
          const keys = [];
          for (const tr of trs) {
            const tds = Array.from(tr.querySelectorAll('td')).map(
              td => td.innerText.trim().replace(/\\s+/g, ' ')
            );
            if (tds.length >= 3 && tds[1] && tds[2]) {
              keys.push(tds[1] + '||' + tds[2]);
            }
          }
          const a = doc.querySelector('a[onclick*="/LogAktivitasKampusMerdeka/Tambah"]');
          const m = a?.getAttribute('onclick')?.match(/'([^']+)'/);
          return { keys, tambahUrl: m ? m[1] : null };
        }""", html)
        if not state or not state.get("tambahUrl"):
            raise RuntimeError("Link form Tambah tidak ditemukan di halaman logbook.")

        tambah_url = state["tambahUrl"]
        if tambah_url.startswith("/"):
            tambah_url = self.PORTAL_HOME.rstrip("/") + tambah_url
        rt = ctx.request.get(tambah_url, timeout=60000)
        if "/Account/Login" in rt.url:
            return None
        meta = page.evaluate("""(h) => {
          const doc = new DOMParser().parseFromString(h, 'text/html');
          const dosenList = [];
          let i = 0;
          while (true) {
            const idEl = doc.querySelector(`#ListDosenPembimbing_${i}__Key_PembimbingId`);
            const cbEl = doc.querySelector(`#ListDosenPembimbing_${i}__Value`);
            if (!idEl || !cbEl) break;
            const label = (cbEl.closest('label') || cbEl.parentElement)?.innerText?.trim() || '';
            dosenList.push({ index: i, id: idEl.value, label });
            i++;
          }
          return {
            aktivitasId: doc.querySelector('#AktivitasId')?.value || '',
            token: doc.querySelector('input[name="__RequestVerificationToken"]')?.value || '',
            dosenList
          };
        }""", rt.text())
        return {"keys": set(state["keys"]), "count": len(state["keys"]), "meta": meta}

    def _resolve_dosen_indices(
        self, requested_names: list[str], dosen_list: list[dict]
    ) -> tuple[list[dict], str]:
        """Match configured/row dosen names against portal checkbox labels."""
        matched: list[dict] = []
        seen_idx: set[int] = set()
        for name in requested_names:
            needle = name.strip().lower()
            candidates = [d for d in dosen_list if needle in d["label"].lower()]
            exact = [d for d in candidates if d["label"].strip().lower() == needle]
            if len(candidates) > 1 and not exact:
                options = ", ".join(d["label"] for d in candidates)
                return [], f"Dosen Penggerak '{name}' cocok dengan beberapa nama: {options}."
            found = next(iter(exact or candidates), None)
            if found is None:
                available = ", ".join(d["label"] for d in dosen_list) or "(kosong)"
                return [], f"Dosen Penggerak '{name}' tidak ditemukan (tersedia: {available})."
            if found["index"] not in seen_idx:
                seen_idx.add(found["index"])
                matched.append(found)
        return matched, ""

    def _safe_refresh_experimental_state(self, page) -> Optional[dict]:
        """Refresh portal keys and form metadata without letting transient GET errors crash the run."""
        try:
            refreshed = self._fetch_experimental_state(page)
        except Exception as exc:
            self._log_cb(f"⚠ Gagal memeriksa status portal ({_short_error(exc)}).")
            return None
        if refreshed is not None:
            return refreshed
        self._log_cb("🔄 Sesi habis saat cek ulang, login ulang...")
        if not self._login(page):
            return None
        try:
            return self._fetch_experimental_state(page)
        except Exception as exc:
            self._log_cb(f"⚠ Gagal memuat metadata setelah login ulang ({_short_error(exc)}).")
            return None

    @staticmethod
    def _retry_after_seconds(resp, attempt: int) -> float:
        """Compute backoff seconds, honoring numeric Retry-After headers on 429/503."""
        headers = getattr(resp, "headers", None)
        if callable(headers):
            try:
                headers = headers()
            except Exception:
                headers = None
        if isinstance(headers, dict):
            raw = headers.get("retry-after") or headers.get("Retry-After")
            if raw is not None:
                try:
                    return max(1.0, min(60.0, float(str(raw).strip())))
                except ValueError:
                    pass
        if getattr(resp, "status", 0) in (429, 503):
            return float(5 * attempt)
        return float(2 * attempt)

    def _unconfirmed_rows(
        self, page, posted: list[tuple[int, Optional[str]]], count_before: int
    ) -> set[int]:
        """Row indices the portal accepted but does not list."""
        state = self._safe_refresh_experimental_state(page)
        if state is None:
            self._log_cb("⚠ Daftar di portal tidak bisa dibaca; periksa sendiri apakah entri sudah tersimpan.")
            return set()
        # Count first: the portal may format a description differently from the CSV.
        if state["count"] - count_before >= len(posted):
            return set()
        return {idx for idx, key in posted if key not in state["keys"]}

    def _run_experimental(
        self, page, indexed_rows: list[tuple[int, dict[str, str]]]
    ) -> bool:
        """Post every row, then confirm against the portal's own list."""
        posted: list[tuple[int, Optional[str]]] = []
        state = self._start_experimental(page)
        if state is None:
            return False
        ok = self._post_rows(page, indexed_rows, state, posted)
        # The first post is confirmed as soon as it is sent.
        unconfirmed = self._unconfirmed_rows(page, posted, state["count"]) if len(posted) > 1 else set()
        for outcome in self.last_summary.outcomes:
            if outcome.row_index in unconfirmed:
                outcome.status, outcome.error = "save_failed", _NOT_LISTED
                self._log_cb(f"❌ Baris {outcome.row_index + 1}: {_NOT_LISTED}")
                self._entry_cb(outcome)
        if not ok or unconfirmed:
            if not self.last_summary.aborted:
                self._log_cb(
                    f"⚠ Selesai dengan {self.last_summary.succeeded_count} berhasil, "
                    f"{len(self.last_summary.failed_outcomes)} gagal."
                )
            return False
        self._log_cb("All entries submitted.")
        return True

    def _start_experimental(self, page) -> Optional[dict]:
        """Log in, open the logbook and read its rows and form metadata."""
        min_delay_ms = max(0, int(self.config.request_delay_min_ms))
        max_delay_ms = max(0, int(self.config.request_delay_max_ms))
        if min_delay_ms > max_delay_ms:
            min_delay_ms, max_delay_ms = max_delay_ms, min_delay_ms
        if min_delay_ms == max_delay_ms:
            delay_desc = f"jeda {min_delay_ms} ms"
        else:
            delay_desc = f"jeda acak {min_delay_ms}-{max_delay_ms} ms (normal)"
        self._log_cb(
            f"⚡ Experimental mode aktif (direct HTTP POST, {delay_desc}). "
            "Mode ini jauh lebih cepat, tetapi berisiko terkena rate limit atau perubahan form portal."
        )
        state = self._open_known_logbook(page)
        if state is None:
            if not (self._login(page) and self._navigate_to_logbook_index(page)):
                self.last_summary.aborted = True
                self.last_summary.abort_reason = "Login atau navigasi ke halaman logbook gagal."
                return None
            state = self._safe_refresh_experimental_state(page)
        if state is None:
            self.last_summary.aborted = True
            self.last_summary.abort_reason = "Gagal membaca metadata form logbook."
            return None

        self._existing_keys = state["keys"]
        return state

    def _post_rows(
        self,
        page,
        indexed_rows: list[tuple[int, dict[str, str]]],
        state: dict,
        posted: list[tuple[int, Optional[str]]],
    ) -> bool:
        """Fast direct HTTP POST with read-before-retry and Gaussian rate pacing."""
        min_delay_ms, max_delay_ms = sorted(
            max(0, int(ms))
            for ms in (self.config.request_delay_min_ms, self.config.request_delay_max_ms)
        )
        meta = state["meta"]
        total = len(indexed_rows)
        file_cache: dict[Path, dict] = {}
        self.last_summary.started_entries = True
        ctx = page.context

        for pos, (orig_idx, row) in enumerate(indexed_rows):
            self._current_pos = pos
            if self._stop_flag.is_set():
                self._log_cb("Stopped by user.")
                self._mark_remaining_unprocessed(
                    indexed_rows[pos:],
                    "Dihentikan oleh pengguna",
                )
                return False

            suffix = f" (baris {orig_idx + 1})" if orig_idx != pos else ""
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

            self._progress_cb(pos, total, f"Posting entry {pos + 1}/{total}{suffix}...")
            self._log_cb(f"Entry {pos + 1}/{total}{suffix}: {row['keterangan']}")

            berita_id = BERITA_IDS[clean_string(row["berita"])]
            tipe_key = clean_string(row["tipe"])
            names = split_dosen(f"{self.config.dosen};{row.get('dosen', '')}")

            matched_dosen, dosen_err = self._resolve_dosen_indices(names, meta["dosenList"])
            if dosen_err:
                self._log_cb(dosen_err)
                self._record_outcome(orig_idx, row, "fill_failed", dosen_err)
                continue

            resolved_file, file_err = self._validate_attachment(row["file"])
            if resolved_file is None:
                self._log_cb(file_err)
                self._record_outcome(orig_idx, row, "fill_failed", file_err)
                continue

            if resolved_file not in file_cache:
                mime = mimetypes.guess_type(resolved_file.name)[0] or "application/octet-stream"
                file_cache[resolved_file] = {
                    "name": resolved_file.name,
                    "mimeType": mime,
                    "buffer": resolved_file.read_bytes(),
                }

            def _build_multipart(current_meta: dict) -> dict:
                payload = {
                    "Id": "",
                    "AktivitasId": current_meta["aktivitasId"],
                    "Waktu": clean_string(row["tanggal"]),
                    "Tmw": _normalize_hhmm(row["mulai"]),
                    "Tsw": _normalize_hhmm(row["selesai"]),
                    "JenisLogbookKegiatanKampusMerdekaId": berita_id,
                    "IsLuring": TIPE_LURING_VALUES[tipe_key],
                    "Lokasi": row["lokasi"],
                    "Keterangan": row["keterangan"],
                    "FilePath": "",
                    "File": file_cache[resolved_file],
                    "__RequestVerificationToken": current_meta["token"],
                }
                matched_ids = {d["index"] for d in matched_dosen}
                for d in current_meta["dosenList"]:
                    i = d["index"]
                    payload[f"ListDosenPembimbing[{i}].Key.PembimbingId"] = d["id"]
                    payload[f"ListDosenPembimbing[{i}].Value"] = (
                        "true" if i in matched_ids else "false"
                    )
                return payload

            saved = False
            last_err = ""
            for attempt in range(1, 4):
                backoff_sec = float(2 * attempt)
                try:
                    resp = ctx.request.post(
                        self.PORTAL_TAMBAH_POST,
                        multipart=_build_multipart(meta),
                        timeout=60000,
                    )
                    if "/Account/Login" in resp.url:
                        self._log_cb("🔄 Sesi habis, login ulang...")
                        if not self._login(page):
                            last_err = "Login ulang gagal."
                            break
                        refreshed = self._safe_refresh_experimental_state(page)
                        if refreshed is None:
                            last_err = "Gagal memuat ulang metadata form."
                            break
                        self._existing_keys = refreshed["keys"]
                        meta = refreshed["meta"]
                        if entry_key and entry_key in self._existing_keys:
                            saved = True
                            break
                        continue

                    body = resp.text()
                    has_validation_err = (
                        "field-validation-error" in body
                        or "validation-summary-errors" in body
                    )
                    if (
                        resp.status < 400
                        and "MinIO API" not in body
                        and "Gagal!" not in body
                        and not has_validation_err
                    ):
                        saved = True
                        if entry_key:
                            self._existing_keys.add(entry_key)
                        break

                    if has_validation_err:
                        last_err = "Portal menolak form (validasi gagal pada respons HTTP 200)."
                        self._log_cb(f"❌ {last_err}")
                        break

                    if 400 <= resp.status < 500 and resp.status != 429:
                        last_err = f"Portal menolak permintaan (HTTP {resp.status})."
                        self._log_cb(f"❌ {last_err}")
                        break

                    backoff_sec = self._retry_after_seconds(resp, attempt)
                    if resp.status == 429:
                        last_err = (
                            f"Rate limit dari portal (HTTP 429, percobaan {attempt}/3; "
                            f"menunggu {backoff_sec:.0f}s)."
                        )
                    else:
                        last_err = f"HTTP {resp.status} dari portal (percobaan {attempt}/3)."
                    self._log_cb(f"⚠ {last_err} Memeriksa status portal...")
                except Exception as exc:
                    last_err = _short_error(exc)
                    self._log_cb(f"⚠ Percobaan {attempt}/3 gagal ({last_err}). Memeriksa portal...")

                if self._retry_backoff(backoff_sec):
                    self._log_cb("Stopped by user.")
                    self._mark_remaining_unprocessed(
                        indexed_rows[pos:],
                        "Dihentikan oleh pengguna",
                    )
                    return False

                refreshed = self._safe_refresh_experimental_state(page)
                if refreshed is not None:
                    self._existing_keys = refreshed["keys"]
                    meta = refreshed["meta"]
                    if entry_key and entry_key in self._existing_keys:
                        self._log_cb(
                            f"✅ Baris {orig_idx + 1} sudah tersimpan di portal; lanjut tanpa duplikat."
                        )
                        saved = True
                        break

            if saved:
                posted.append((orig_idx, entry_key))
                # Without this check a changed portal form could lose every row silently.
                if len(posted) == 1 and self._unconfirmed_rows(page, posted, state["count"]):
                    posted.clear()
                    saved, last_err = False, _NOT_LISTED

            if not saved:
                self._log_cb(f"❌ Gagal menyimpan baris {orig_idx + 1}: {last_err}")
                self._record_outcome(orig_idx, row, "save_failed", last_err)
                self._mark_remaining_unprocessed(
                    indexed_rows[pos + 1 :],
                    f"Tidak diproses setelah baris #{orig_idx + 1} gagal disimpan",
                )
                return False

            self._record_outcome(orig_idx, row, "succeeded")
            if pos < total - 1 and max_delay_ms > 0:
                wait_ms = sample_request_delay_ms(min_delay_ms, max_delay_ms)
                if wait_ms > 0 and self._stop_flag.wait(wait_ms / 1000.0):
                    self._log_cb("Stopped by user.")
                    self._mark_remaining_unprocessed(
                        indexed_rows[pos + 1 :],
                        "Dihentikan oleh pengguna",
                    )
                    return False

        self._progress_cb(total, total, "Done!")
        return self.last_summary.all_succeeded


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
        mode="experimental",
        skip_existing=False,
        request_delay_min_ms=111,
        request_delay_max_ms=222,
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

    from unittest.mock import patch

    with tempfile.TemporaryDirectory() as tmp:
        app = Path(tmp)
        with (
            patch.object(sys, "frozen", True, create=True),
            patch.object(sys, "executable", str(app / "IPB-Auto-Logbook.exe")),
        ):
            assert _base_dir() == app, "an extracted archive keeps data next to the exe"
            (app / "unins000.exe").touch()
            assert _base_dir() != app and _base_dir().name == "IPB Auto Logbook"

    # Attachment fallback resolves bare filenames under files/ as well as files/...
    expected_example = (Path(__file__).parent.parent / "files" / "contoh-bukti-1.png").resolve()
    assert resolve_attachment_path("files/contoh-bukti-1.png") == expected_example
    assert resolve_attachment_path("contoh-bukti-1.png") == expected_example

    # The shipped example must be readable and complete, but never reach the portal.
    example = read_csv_rows(resolve_to_absolute_path("data.csv"))
    checker = LogbookAutomator(LogbookConfig(dosen="Dosen"))
    assert len(example.rows) == 2 and not example.warnings, example.warnings
    for row in example.rows:
        assert checker._validate_attachment(row["file"])[1] == ""
        assert "baris contoh" in checker._row_error(row)
        assert "baris contoh" in checker._row_error({**row, "keterangan": "Rapat"})
        assert "baris contoh" in checker._row_error({**row, "file": "files/foto.jpg"})

    with tempfile.TemporaryDirectory() as csv_dir:
        proof = Path(csv_dir) / "files" / "only-beside-csv.png"
        proof.parent.mkdir()
        proof.write_bytes(b"x")
        beside = LogbookAutomator(LogbookConfig(csv_path=str(Path(csv_dir) / "d.csv")))
        assert beside._validate_attachment("files/only-beside-csv.png") == (proof.resolve(), "")
        assert beside._validate_attachment("files/none.png")[1] == f"{_FILE_MISSING}: files/none.png"
        assert beside._validate_attachment(" ")[0] is None
        beside.config.proof_folder = str(proof.parent)
        assert beside._validate_attachment(proof.name) == (proof, "")
        assert beside._validate_attachment("files/" + proof.name) == (proof, "")
        assert beside._validate_attachment("contoh-bukti-1.png")[0] is None

        from openpyxl import Workbook
        book = Workbook()
        book.active.append(CSV_COLUMNS)
        book.active.append([date(2026, 9, 2), clock_time(8), clock_time(16), "Rapat",
                            proof.name, "offline", "Bogor", "kegiatan"])
        xlsx = Path(csv_dir) / "log.xlsx"
        book.save(xlsx)
        result = read_csv_rows(str(xlsx))
        assert not result.warnings and len(result.rows) == 1
        assert list(result.rows[0].values())[:3] == ["02/09/2026", "08:00", "16:00"]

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

        wrapped = tmp_dir / "wrapped.csv"
        wrapped.write_text(
            "tanggal,mulai,selesai,keterangan,file,tipe,lokasi,berita\n"
            '"08/09/2026,09:00,17:00,""Rapat, lalu demo"",files/1.jpg,offline,Kantor,kegiatan"\n'
            "09/09/2026,09:00,17:00,Kerja,files/2.jpg,offline,Kantor,ujian\n",
            encoding="utf-8",
        )
        res_wrapped = read_csv_rows(str(wrapped))
        assert res_wrapped.rows[0]["keterangan"] == "Rapat, lalu demo"
        assert [row["berita"] for row in res_wrapped.rows] == ["kegiatan", "ujian"]
        assert not res_wrapped.warnings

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
        def new_page(self, **kwargs):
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

        def _row_error(self, row) -> str:
            return ""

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
            assert _short_error(PlaywrightError("Page.goto: Timeout 30000ms exceeded.")).startswith("Portal IPB")
            assert "ERR_NAME" in _short_error(PlaywrightError("Page.goto: net::ERR_NAME_NOT_RESOLVED at x"))
            assert _short_error(
                RuntimeError("Timeout 60000ms exceeded.\nCall log:\n  - cookie: SECRET")
            ) == "RuntimeError: Timeout 60000ms exceeded."

            matched, err = LogbookAutomator(LogbookConfig())._resolve_dosen_indices(
                ["Budi"], [{"index": 0, "label": "Budi A"}, {"index": 1, "label": "Budi B"}]
            )
            assert matched == [] and "beberapa nama" in err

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

            # 11) Gaussian delay sampling and legacy request_delay_ms migration.
            assert sample_request_delay_ms(0, 0) == 0
            assert sample_request_delay_ms(500, 500) == 500
            rng = random.Random(42)
            samples = [sample_request_delay_ms(800, 300, rng=rng) for _ in range(1000)]
            assert all(300 <= s <= 800 for s in samples)
            mean_sample = sum(samples) / len(samples)
            assert 520 <= mean_sample <= 580, f"unexpected mean: {mean_sample}"
            center_count = sum(1 for s in samples if 425 <= s <= 675)
            assert center_count > 600, f"expected bell-curve concentration, got {center_count}"

            legacy_delay_cfg = Path(tmp2) / "legacy_delay.json"
            legacy_delay_cfg.write_text(
                json.dumps({"username": "bob", "request_delay_ms": 400}),
                encoding="utf-8",
            )
            loaded_delay = LogbookConfig.load_from_file(str(legacy_delay_cfg))
            assert loaded_delay.request_delay_min_ms == 400
            assert loaded_delay.request_delay_max_ms == 400

            # 12) Experimental mode: 429 Retry-After + transient refresh timeout,
            # and silent HTTP 200 validation rejection.
            class _FakeResp:
                def __init__(self, status=200, body="ok", url="https://studentportal.ipb.ac.id/Kegiatan/LogAktivitasKampusMerdeka/Index/1", headers=None):
                    self.status = status
                    self._body = body
                    self.url = url
                    self.headers = headers or {}

                def text(self):
                    return self._body

            class _FakeRequestCtx:
                def __init__(self, responses):
                    self._responses = list(responses)

                def post(self, url, multipart=None, timeout=60000):
                    nxt = self._responses.pop(0)
                    if isinstance(nxt, Exception):
                        raise nxt
                    return nxt

            class _FakeExpPage:
                def __init__(self, responses):
                    self.context = type("Ctx", (), {"request": _FakeRequestCtx(responses)})()

            class _FakeExpBrowser:
                def __init__(self, responses):
                    self._page = _FakeExpPage(responses)

                def new_page(self, **kwargs):
                    return self._page

            class _FakeExpAutomator(LogbookAutomator):
                def __init__(self, *args, responses, refresh_results, **kwargs):
                    super().__init__(*args, **kwargs)
                    self._responses = responses
                    self._refresh_results = list(refresh_results)
                    self.backoffs: list[float] = []

                def _launch_browser(self, p):
                    return _FakeExpBrowser(self._responses)

                def _login(self, page) -> bool:
                    return True

                def _navigate_to_logbook_index(self, page) -> bool:
                    self._logbook_url = "https://studentportal.ipb.ac.id/Kegiatan/LogAktivitasKampusMerdeka/Index/1"
                    return True

                def _retry_backoff(self, seconds: float) -> bool:
                    self.backoffs.append(seconds)
                    return False

                def _fetch_experimental_state(self, page):
                    nxt = self._refresh_results.pop(0)
                    if isinstance(nxt, Exception):
                        raise nxt
                    return nxt

            exp_file = Path(tmp2) / "bukti.jpg"
            exp_file.write_bytes(b"\xff\xd8\xff\xd9")
            exp_row = {**sample_rows[0], "file": str(exp_file)}

            def _make_exp_meta(*saved: dict) -> dict:
                return {
                    "keys": {portal_entry_key(row) for row in saved},
                    "count": len(saved),
                    "meta": {
                        "aktivitasId": "99",
                        "token": "tok",
                        "dosenList": [{"index": 0, "id": "1", "label": "Dr. Tester"}],
                    },
                }

            exp_cfg = LogbookConfig(
                username="u",
                password="p",
                dosen="Dr. Tester",
                row_number="1",
                semester="2026/2027 Semester Genap",
                csv_path=str(csv_file),
                mode="experimental",
                request_delay_min_ms=0,
                request_delay_max_ms=0,
            )

            a10 = _FakeExpAutomator(
                exp_cfg,
                entries=[(0, exp_row)],
                responses=[
                    _FakeResp(status=429, body="Too Many Requests", headers={"Retry-After": "7"}),
                    _FakeResp(status=200, body="<table>saved</table>"),
                ],
                refresh_results=[
                    _make_exp_meta(),
                    RuntimeError("transient GET timeout\nCookie: SECRET"),
                    _make_exp_meta(exp_row),
                ],
            )
            assert a10.run() is True
            assert a10.backoffs == [7.0]

            exp_rows = [{**row, "file": str(exp_file)} for row in sample_rows[:3]]

            # Invalid rows are reported together, before any browser opens.
            logs: list[str] = []
            blank_berita = [{**row, "berita": ""} for row in exp_rows]
            a12 = LogbookAutomator(exp_cfg, entries=list(enumerate(blank_berita)), log_callback=logs.append)
            a12._launch_browser = None  # type: ignore[assignment]
            assert a12.run() is False
            assert any("Baris 1, 2, 3: kolom berita kosong" in line for line in logs), logs
            for change, expected in (
                ({"tanggal": "31/02/2026"}, "tanggal"),
                ({"mulai": "9.00"}, "jam mulai"),
                ({"selesai": "08:00"}, "Jam selesai"),
                ({"tipe": "wfh"}, "tipe 'wfh'"),
                ({"file": "tidak_ada.png"}, "File tidak ditemukan"),
                ({}, ""),
            ):
                error = a12._row_error({**exp_row, **change})
                assert expected in error and bool(error) == bool(change), error

            a11 = _FakeExpAutomator(
                exp_cfg,
                entries=[(0, exp_row)],
                responses=[
                    _FakeResp(status=200, body='<span class="field-validation-error">Required</span>'),
                ],
                refresh_results=[_make_exp_meta()],
            )
            assert a11.run() is False
            assert a11.last_summary.outcomes[0].status == "save_failed"
            assert "validasi" in a11.last_summary.outcomes[0].error.lower()

            # Experimental mode trusts the portal's list, not the POST response.
            exp_rows = [{**row, "file": str(exp_file)} for row in sample_rows[:3]]

            def _run_exp(rows, refresh_results):
                events: list[tuple[int, str]] = []
                automator = _FakeExpAutomator(
                    exp_cfg,
                    entries=list(enumerate(rows)),
                    responses=[_FakeResp() for _ in rows],
                    refresh_results=refresh_results,
                    entry_callback=lambda o: events.append((o.row_index, o.status)),
                )
                ok = automator.run()
                return ok, [o.status for o in automator.last_summary.outcomes], events

            ok, statuses, _ = _run_exp(
                exp_rows, [_make_exp_meta(), _make_exp_meta(exp_rows[0]), _make_exp_meta(*exp_rows)]
            )
            assert ok and statuses == ["succeeded"] * 3
            ok, statuses, events = _run_exp(
                exp_rows, [_make_exp_meta(), _make_exp_meta(exp_rows[0]), _make_exp_meta(*exp_rows[::2])]
            )
            assert not ok and statuses == ["succeeded", "save_failed", "succeeded"]
            assert events[-1] == (1, "save_failed")
            ok, statuses, _ = _run_exp(exp_rows, [_make_exp_meta(), _make_exp_meta()])
            assert not ok and statuses == ["save_failed", "unprocessed", "unprocessed"]
    finally:
        sync_playwright = orig_sync_playwright  # type: ignore[assignment]

    # Blank Row Number or Semester must stop the run before any browser opens.
    for no, sem in (("", ""), ("27", " "), ("", "2026/2027 Semester Genap")):
        blank = LogbookAutomator(LogbookConfig(row_number=no, semester=sem), entries=[(0, {})])
        assert not blank.run()
        assert "wajib diisi" in blank.last_summary.abort_reason

    # Match whole cells in the No and Tahun Semester columns only.
    hidden = HiddenBrowser()
    with hidden.page(None) as page:
        assert page.evaluate("1 + 1") == 2
    first = hidden._browser
    with hidden.page(None):
        assert hidden._browser is first, "steps share one browser"
    first.close()
    with hidden.page(None) as page:
        assert page.evaluate("1 + 1") == 2, "a dead browser is replaced"
    hidden.close()

    genap, ganjil = "2026/2027 Semester Genap", "2025/2026 Semester Ganjil"
    selection_errors: list[str] = []
    with sync_playwright() as p:
        page = LogbookAutomator(LogbookConfig(headless=True))._launch_browser(p).new_page()
        stalled = []

        def portal(route):
            request = route.request
            if request.resource_type == "image":
                stalled.append(route)
                return
            rejected = request.method == "POST" and "salah" in (request.post_data or "")
            body = "<p>Login gagal. Username atau password Anda salah.</p>" if rejected else ""
            if request.method == "POST" and not rejected:
                # Playwright does not follow a redirect from a mocked response.
                route.fulfill(content_type="text/html", body="<script>location = '/'</script>")
                return
            route.fulfill(content_type="text/html", body=f"""{body}<img src=/stalled.png><form method=post>
              <input placeholder=Username name=u><input placeholder=Password name=p><button>Masuk</button></form>""")

        for password, signed_in in (("benar", True), ("salah", False)):
            login_page = page.context.browser.new_page()
            login_page.route("**/*", portal)
            lines: list[str] = []
            login = LogbookAutomator(LogbookConfig(username="u", password=password), log_callback=lines.append)
            assert login._login(login_page) is signed_in, lines
            assert bool(login.error) is not signed_in, "the setup screen shows this error"
            assert len(lines) == 2, f"no retry needed: {lines}"
            for route in stalled:
                route.abort()
            stalled.clear()
            login_page.close()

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
            ("1", "2026/2027 Genap", 1),
            ("2", "2025/2026  ganjil", 1),
            ("1", "2026/2027 Ganjil", 0),
            ("4", "4", 0),
            ("4", "27", 0),
            ("4", "Magang", 0),
        ):
            matcher = LogbookAutomator(LogbookConfig(row_number=no, semester=sem))
            count = matcher._activity_row(page).count()
            if count != expected:
                selection_errors.append(f"{no} / {sem}: expected {expected} matches, got {count}")

        missing = LogbookAutomator(LogbookConfig(row_number="9", semester=genap))._activity_error(page)
        assert "tidak ditemukan" in missing and f"No 2 ({ganjil})" in missing, missing
        double = LogbookAutomator(LogbookConfig(row_number="5", semester=genap))._activity_error(page)
        assert "Ada 2 aktivitas" in double, double
        listed = LogbookAutomator(LogbookConfig())._read_activities(page)
        assert listed[0] == {
            "no": "11", "semester": genap, "nama": "Magang", "waktu": "01 Sep - 30 Sep 2026", "status": "Aktif",
            "url": listed[0]["url"],
        } and listed[0]["url"].endswith("/Index/11"), listed[0]
        for name, expected in (("Magang", 1), ("Magang Lain", 0)):
            named = LogbookAutomator(LogbookConfig(row_number="4", semester=genap, activity_name=name))
            assert named._activity_row(page).count() == expected
        page.set_content("<p>Kosong</p>")
        empty = LogbookAutomator(LogbookConfig(row_number="9", semester=genap))._activity_error(page)
        assert "tidak berisi aktivitas" in empty, empty

    assert not selection_errors, "\n" + "\n".join(selection_errors)

    print("self-check OK: config round-trip, CSV parsing & outcome tracking verified")
