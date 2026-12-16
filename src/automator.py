"""Core logbook automation logic for IPB Student Portal."""

import csv
import io
import json
import sys
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Optional

from playwright.sync_api import Error as PlaywrightError, sync_playwright

CSV_COLUMNS = ["tanggal", "mulai", "selesai", "keterangan", "file", "tipe", "lokasi", "berita"]
_DATA_FIELDS = ("tanggal", "mulai", "selesai", "keterangan", "file", "lokasi")
TIPE_OPTIONS = ("offline", "online", "hybrid")  # portal labels are the capitalized form
BERITA_OPTIONS = {
    "kegiatan": "Berita Acara Kegiatan",
    "ujian": "Berita Acara Ujian",
    "bimbingan": "Berita Acara Pembimbingan (Konsultasi/Mentoring/Coaching)",
}


@dataclass
class CsvLoadResult:
    """Result of loading a logbook CSV file."""

    rows: list[dict[str, str]]
    warnings: list[str] = field(default_factory=list)
    delimiter: str = ","
    encoding: str = "utf-8-sig"


def is_blank_row(row: dict[str, str]) -> bool:
    """Return True when every non-dropdown field in a row is empty."""
    return all(not str(row.get(col) or "").strip() for col in _DATA_FIELDS)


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
    missing = [col for col in CSV_COLUMNS if col not in reader.fieldnames]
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
    slow_mo: int = 200

    def save_to_file(self, path: str) -> None:
        """Save config to a JSON file (excluding password)."""
        data = asdict(self)
        del data["password"]
        with open(path, "w") as f:
            json.dump(data, f, indent=2)

    @classmethod
    def load_from_file(cls, path: str) -> "LogbookConfig":
        """Load config from a JSON file. Password must be provided separately."""
        with open(path, "r") as f:
            data = json.load(f)
        return cls(password="", **data)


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
    ):
        self.config = config
        self._progress_cb = progress_callback or (lambda *_: None)
        self._log_cb = log_callback or (lambda _: None)
        self._stop_flag = threading.Event()
        self._logbook_url = ""

    def run(self) -> bool:
        """Execute the automation. Returns True on success, False on failure/stop."""
        self._stop_flag.clear()

        try:
            result = read_csv_rows(self.config.csv_path)
        except Exception as e:
            self._log_cb(f"❌ Gagal membaca CSV: {e}")
            return False

        for warning in result.warnings:
            self._log_cb(f"⚠ {warning}")

        rows = result.rows
        total = len(rows)
        if total == 0:
            self._log_cb("⚠ Tidak ada entri logbook untuk diproses.")
            return False

        # Leaving the sync_playwright() block closes the browser on every exit path.
        try:
            with sync_playwright() as p:
                page = self._launch_browser(p).new_page()
                if not (self._login(page) and self._navigate_to_form(page)):
                    return False

                for i, row in enumerate(rows):
                    if self._stop_flag.is_set():
                        self._log_cb("Stopped by user.")
                        return False

                    self._progress_cb(i, total, f"Filling entry {i + 1}/{total}...")
                    self._log_cb(f"Entry {i + 1}/{total}: {row['keterangan']}")

                    if not self._fill_entry(page, row):
                        self._log_cb(f"Skipped entry {i + 1} due to error")
                    elif not self._save_entry(page):
                        self._log_cb(f"Periksa entri {i + 1} di portal sebelum menjalankan ulang.")
                        return False

                    # Always reopen a clean form; a failed entry leaves stale values
                    # that make the next entry fail too.
                    if i < total - 1 and not self._open_form(page):
                        self._log_cb("❌ Could not reopen the form; stopping.")
                        return False

                self._progress_cb(total, total, "Done!")
                self._log_cb("All entries submitted.")

        except Exception as e:
            self._log_cb(f"❌ Unexpected error: {e}")
            return False

        return True

    def stop(self) -> None:
        """Request graceful stop at the next entry boundary."""
        self._log_cb("⏸ Stop requested... waiting for current entry to finish.")
        self._stop_flag.set()

    # ------------------------------------------------------------------
    # Steps
    # ------------------------------------------------------------------

    def _launch_browser(self, p):
        """Use the system Edge/Chrome instead of a bundled Chromium."""
        for channel in ("msedge", "chrome"):
            try:
                return p.chromium.launch(
                    channel=channel,
                    headless=self.config.headless,
                    slow_mo=self.config.slow_mo,
                )
            except Exception:
                continue
        raise RuntimeError(
            "No Microsoft Edge or Google Chrome found. Please install one of them."
        )

    def _login(self, page) -> bool:
        self._log_cb("Logging in...")
        try:
            page.goto(self.PORTAL_LOGIN)
            page.get_by_placeholder("Username").fill(self.config.username)
            page.get_by_placeholder("Password").fill(self.config.password)
            page.get_by_role("button", name="Masuk").click()
            page.wait_for_url(self.PORTAL_HOME, timeout=15000)
            self._log_cb("✅ Login successful")
            return True
        except Exception:
            error = page.get_by_text("Login gagal. Username atau password Anda salah.")
            try:
                error.wait_for(state="visible", timeout=2000)
                self._log_cb("❌ Login failed: Username atau password Anda salah.")
            except Exception:
                self._log_cb("❌ Login failed: Could not reach portal.")
            return False

    def _navigate_to_form(self, page) -> bool:
        self._log_cb("Navigating to logbook form...")
        try:
            page.goto(self.PORTAL_AKTIVITAS)
            row_matcher = f"{self.config.row_number} {self.config.semester}"
            page.get_by_role("row", name=row_matcher).get_by_role("link").nth(2).click()
            self._logbook_url = page.url
            if not self._open_form(page):
                return False
            self._log_cb("Form opened")
            return True
        except Exception as e:
            self._log_cb(f"❌ Navigation failed: {e}")
            return False

    def _open_form(self, page) -> bool:
        """Reload the logbook list and open a fresh Tambah form."""
        try:
            for attempt in range(4):
                try:
                    page.goto(self._logbook_url)
                    break
                except PlaywrightError as exc:
                    if "net::ERR_ABORTED" not in str(exc) or attempt == 3:
                        raise
                    self._log_cb(f"Navigasi dibatalkan, mencoba kembali ({attempt + 1}/3).")
                    if self._stop_flag.wait(attempt + 1):
                        return False
            page.locator(self.TAMBAH_SELECTOR).first.click()
            page.get_by_placeholder("Tanggal").wait_for(state="visible", timeout=15000)
            return True
        except Exception as e:
            self._log_cb(f"❌ Could not open the form: {e}")
            return False

    def _save_entry(self, page) -> bool:
        """Submit once and wait for the portal response and form closure."""
        try:
            save = page.get_by_role("button", name="Simpan")
            logbook = self.PORTAL_HOME + "Kegiatan/LogAktivitasKampusMerdeka/"
            with page.expect_request_finished(
                lambda request: request.method == "POST" and request.url.startswith(logbook),
                timeout=60000,
            ) as submission:
                save.click()
            response = submission.value.response()
            if response is None:
                self._log_cb("❌ Tidak ada respons penyimpanan dari portal.")
                return False
            if response.status >= 400:
                self._log_cb(f"❌ Simpan gagal (HTTP {response.status}).")
                return False
            save.wait_for(state="hidden", timeout=60000)
            page.wait_for_load_state("load", timeout=60000)
            page.locator(self.TAMBAH_SELECTOR).first.wait_for(state="visible", timeout=15000)
            return True
        except Exception as e:
            self._log_cb(f"❌ Save failed: {e}")
            return False

    def _fill_entry(self, page, row: dict[str, str]) -> bool:
        """Fill one form entry from a CSV row (keys: CSV_COLUMNS)."""
        try:
            # Tanggal
            page.get_by_placeholder("Tanggal").click()
            page.get_by_placeholder("Tanggal").type(clean_string(row["tanggal"]))
            page.get_by_placeholder("Tanggal").press("Escape")

            # Waktu Selesai
            page.get_by_placeholder("Waktu Selesai").click()
            for _ in range(5):
                page.keyboard.press("Backspace")
            page.get_by_placeholder("Waktu Selesai").type(clean_string(row["selesai"]))
            page.get_by_placeholder("Tanggal").press("Escape")

            # Waktu Mulai
            page.get_by_placeholder("Waktu Mulai").click()
            for _ in range(5):
                page.keyboard.press("Backspace")
            page.get_by_placeholder("Waktu Mulai").type(clean_string(row["mulai"]))
            page.get_by_placeholder("Tanggal").press("Escape")

            # Berita Acara
            berita = BERITA_OPTIONS.get(clean_string(row["berita"]))
            if not berita:
                self._log_cb(f"Unknown berita type: {row['berita']}")
                return False
            page.get_by_role("textbox", name="-- Pilih --").click()
            page.get_by_role("option", name=berita).click()

            # Dosen Penggerak
            page.get_by_label(self.config.dosen).check()

            # Tipe
            tipe = clean_string(row["tipe"])
            if tipe not in TIPE_OPTIONS:
                self._log_cb(f"Unknown tipe: {row['tipe']}")
                return False
            page.get_by_label(tipe.capitalize()).check()

            # Lokasi
            page.get_by_placeholder("Lokasi").fill(row["lokasi"])

            # Topik
            page.get_by_placeholder("Topik").fill(row["keterangan"])

            # File
            resolved_file = resolve_attachment_path(row["file"])
            if resolved_file is None:
                self._log_cb(
                    f"File tidak ditemukan: {resolve_to_absolute_path(row['file'])}"
                )
                return False
            page.locator("#File").set_input_files(str(resolved_file))

            return True

        except Exception as e:
            self._log_cb(f"❌ Error filling entry: {e}")
            return False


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
        slow_mo=123,
    )
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        cfg.save_to_file(f.name)
        loaded = LogbookConfig.load_from_file(f.name)

    assert loaded == LogbookConfig(**{**asdict(cfg), "password": ""})
    assert loaded.password == "", "password must never be persisted"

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

    print("self-check OK: config round-trip & robust CSV parsing verified")
