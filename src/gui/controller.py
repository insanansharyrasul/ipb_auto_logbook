"""QtQuick-facing controller and logbook row model."""

from __future__ import annotations

import csv
import json
import queue
import re
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import (
    QAbstractListModel,
    QModelIndex,
    QObject,
    QStandardPaths,
    QThread,
    Qt,
    QUrl,
    pyqtProperty,
    pyqtSignal,
    pyqtSlot,
)
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PyQt6.QtWidgets import QFileDialog, QMessageBox

from src.automator import (
    BERITA_OPTIONS,
    CSV_COLUMNS,
    EntryOutcome,
    HiddenBrowser,
    LogbookAutomator,
    LogbookConfig,
    RunSummary,
    TIPE_OPTIONS,
    _short_error,
    clean_string,
    is_blank_row,
    read_csv_rows,
    resolve_to_absolute_path,
    split_dosen,
)

_ROLE0 = int(Qt.ItemDataRole.UserRole)
_ROW_STATUS_ROLE = _ROLE0 + len(CSV_COLUMNS)
_ROW_ERROR_ROLE = _ROLE0 + len(CSV_COLUMNS) + 1
_ROW_SELECTED_ROLE = _ROLE0 + len(CSV_COLUMNS) + 2
_ROW_NUMBER_ROLE = _ROLE0 + len(CSV_COLUMNS) + 3
_FAILED_ROW_INDEX_ROLE = _ROLE0 + len(CSV_COLUMNS)
_FAILED_STATUS_ROLE = _ROLE0 + len(CSV_COLUMNS) + 1
_FAILED_ERROR_ROLE = _ROLE0 + len(CSV_COLUMNS) + 2
_FAILED_SELECTED_ROLE = _ROLE0 + len(CSV_COLUMNS) + 3
_DEFAULTS = {"tipe": "offline", "berita": "kegiatan"}
_CSV_FILTERS = ["CSV files (*.csv)", "All files (*)"]
_JSON_FILTERS = ["JSON files (*.json)", "All files (*)"]
_REPO = "insanansharyrasul/ipb_auto_logbook"


def _is_newer(tag: str, current: str) -> bool:
    """Whether a release tag such as v3.10.0 is newer than the running version."""
    new, old = ([int(n) for n in re.findall(r"\d+", v)] for v in (tag, current))
    return new > old


def _norm_csv_path(path: str) -> str:
    """Normalize a CSV path for consistent comparison across relative/absolute forms."""
    cleaned = path.strip()
    if not cleaned:
        return ""
    return str(Path(resolve_to_absolute_path(cleaned)).resolve()).lower()


def _normalized(row: dict) -> dict[str, str]:
    """A row with every CSV column, normalizing tipe/berita to valid defaults."""
    normalized = {c: str(row.get(c) or "").strip() for c in CSV_COLUMNS}
    tipe = clean_string(normalized["tipe"])
    normalized["tipe"] = tipe if tipe in TIPE_OPTIONS else _DEFAULTS["tipe"]
    berita = clean_string(normalized["berita"])
    normalized["berita"] = berita if berita in BERITA_OPTIONS else _DEFAULTS["berita"]
    return normalized


@dataclass
class _Row:
    """One table row and its place in the CSV."""

    values: dict[str, str]
    csv_index: int | None = None  # position in the loaded CSV; None = not saved yet
    status: str = ""
    error: str = ""
    selected: bool = False


class LogbookRowsModel(QAbstractListModel):
    """Editable list of CSV rows, one role per column plus upload status and selection."""

    countChanged = pyqtSignal()
    selectionChanged = pyqtSignal()
    undoChanged = pyqtSignal()
    modified = pyqtSignal()
    rowFieldEdited = pyqtSignal(int, str, str)

    def __init__(self) -> None:
        super().__init__()
        self._rows: list[_Row] = []
        self._undo: list[list[_Row]] = []
        self._last_edit: tuple[int, str] | None = None

    def roleNames(self) -> dict[int, bytes]:  # noqa: N802 (Qt override)
        roles = {_ROLE0 + i: name.encode() for i, name in enumerate(CSV_COLUMNS)}
        roles[_ROW_STATUS_ROLE] = b"uploadStatus"
        roles[_ROW_ERROR_ROLE] = b"uploadError"
        roles[_ROW_SELECTED_ROLE] = b"selected"
        roles[_ROW_NUMBER_ROLE] = b"number"
        return roles

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index: QModelIndex, role: int = 0):
        if not index.isValid():
            return None
        row = self._rows[index.row()]
        if role == _ROW_STATUS_ROLE:
            return row.status
        if role == _ROW_ERROR_ROLE:
            return row.error
        if role == _ROW_SELECTED_ROLE:
            return row.selected
        if role == _ROW_NUMBER_ROLE:
            return str(index.row() + 1)
        col = role - _ROLE0
        if 0 <= col < len(CSV_COLUMNS):
            return row.values[CSV_COLUMNS[col]]
        return None

    @pyqtProperty(int, notify=countChanged)
    def count(self) -> int:
        return len(self._rows)

    @pyqtProperty(int, notify=selectionChanged)
    def selectedCount(self) -> int:
        return sum(row.selected for row in self._rows)

    @pyqtProperty(bool, notify=undoChanged)
    def canUndo(self) -> bool:
        return bool(self._undo)

    @pyqtSlot(int, str, str)
    def setField(self, row: int, column: str, value: str) -> None:  # noqa: N802
        if column not in CSV_COLUMNS or not 0 <= row < len(self._rows):
            return
        if self._rows[row].values[column] == value:
            return
        if self._last_edit != (row, column):
            self._remember()
            self._last_edit = (row, column)
        item = self._rows[row]
        item.values[column] = value
        index = self.index(row, 0)
        self.dataChanged.emit(index, index, [_ROLE0 + CSV_COLUMNS.index(column)])
        self.modified.emit()
        if item.csv_index is not None:
            self.rowFieldEdited.emit(item.csv_index, column, value)

    @pyqtSlot(result=int)
    def addRow(self) -> int:  # noqa: N802
        """Add a blank row below the selection, or at the end. Returns its position."""
        selected = [i for i, row in enumerate(self._rows) if row.selected]
        at = selected[-1] + 1 if selected else len(self._rows)
        self._remember()
        self._insert(at, _Row(_normalized({})))
        self._changed()
        return at

    @pyqtSlot()
    def duplicateSelected(self) -> None:  # noqa: N802
        selected = [i for i, row in enumerate(self._rows) if row.selected]
        if not selected:
            return
        self._remember()
        for i in reversed(selected):
            self._insert(i + 1, _Row(dict(self._rows[i].values)))
        self._changed()

    @pyqtSlot(int)
    def moveSelected(self, step: int) -> None:  # noqa: N802
        """Move the selected rows one place up (-1) or down (1)."""
        order = range(len(self._rows)) if step < 0 else range(len(self._rows) - 1, -1, -1)
        moves = []
        blocked = {-1, len(self._rows)}
        for i in order:
            if self._rows[i].selected:
                if i + step in blocked:
                    blocked.add(i)
                else:
                    moves.append(i)
        if not moves:
            return
        self._remember()
        for i in moves:
            upper = min(i, i + step)
            self.beginMoveRows(QModelIndex(), upper + 1, upper + 1, QModelIndex(), upper)
            self._rows[upper], self._rows[upper + 1] = self._rows[upper + 1], self._rows[upper]
            self.endMoveRows()
        self._changed()

    @pyqtSlot()
    def sortByDate(self) -> None:  # noqa: N802
        def key(row: _Row):
            try:
                day = datetime.strptime(clean_string(row.values["tanggal"]), "%d/%m/%Y")
            except ValueError:
                return (1, datetime.min, "")
            return (0, day, row.values["mulai"].strip().zfill(5))

        ordered = sorted(self._rows, key=key)
        if all(a is b for a, b in zip(ordered, self._rows)):
            return
        self._remember()
        self._replace(ordered)
        self._changed()

    @pyqtSlot()
    def removeSelected(self) -> None:  # noqa: N802
        if not self.selectedCount:
            return
        self._remember()
        for i in range(len(self._rows) - 1, -1, -1):
            if self._rows[i].selected:
                self.beginRemoveRows(QModelIndex(), i, i)
                self._rows.pop(i)
                self.endRemoveRows()
        self._changed()

    @pyqtSlot()
    def clear(self) -> None:
        if self._rows:
            self._remember()
            self._replace([])
            self._changed()

    @pyqtSlot()
    def undo(self) -> None:
        if not self._undo:
            return
        self._replace(self._undo.pop())
        self._changed()
        for row in self._rows:
            if row.csv_index is not None:
                for column, value in row.values.items():
                    self.rowFieldEdited.emit(row.csv_index, column, value)

    @pyqtSlot(int, bool)
    def setSelected(self, row: int, selected: bool) -> None:  # noqa: N802
        if 0 <= row < len(self._rows):
            self._rows[row].selected = selected
            self._refresh(_ROW_SELECTED_ROLE)
            self.selectionChanged.emit()

    @pyqtSlot(bool)
    def selectAll(self, selected: bool) -> None:  # noqa: N802
        for row in self._rows:
            row.selected = selected
        self._refresh(_ROW_SELECTED_ROLE)
        self.selectionChanged.emit()

    def _remember(self) -> None:
        self._last_edit = None
        self._undo.append([replace(row, values=dict(row.values)) for row in self._rows])
        del self._undo[:-50]
        self.undoChanged.emit()

    def _insert(self, at: int, row: _Row) -> None:
        self.beginInsertRows(QModelIndex(), at, at)
        self._rows.insert(at, row)
        self.endInsertRows()

    def _replace(self, rows: list[_Row]) -> None:
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()

    def _refresh(self, *roles: int) -> None:
        if self._rows:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self._rows) - 1, 0), list(roles))

    def _changed(self, *, modified: bool = True) -> None:
        self._last_edit = None
        self._refresh(_ROW_NUMBER_ROLE)
        self.countChanged.emit()
        self.selectionChanged.emit()
        self.undoChanged.emit()
        if modified:
            self.modified.emit()

    def load(self, rows: list[dict[str, str]]) -> None:
        self._undo.clear()
        self._replace([_Row(_normalized(row), csv_index=i) for i, row in enumerate(rows)])
        self._changed(modified=False)

    def mark_saved(self) -> dict[int, int]:
        """Number rows by their place in the file just written. Returns old to new positions."""
        self._replace([row for row in self._rows if not is_blank_row(row.values)])
        numbers = {}
        for new, row in enumerate(self._rows):
            if row.csv_index is not None:
                numbers[row.csv_index] = new
            row.csv_index = new
        # Older snapshots still carry the previous positions.
        self._undo.clear()
        self._changed(modified=False)
        return numbers

    def set_row_status(self, csv_index: int, status: str, error: str = "") -> None:
        """Update the transient upload status for a CSV row without dirtying the data."""
        for i, row in enumerate(self._rows):
            if row.csv_index == csv_index:
                row.status, row.error = status, error
                index = self.index(i, 0)
                self.dataChanged.emit(index, index, [_ROW_STATUS_ROLE, _ROW_ERROR_ROLE])
                return

    def clear_statuses(self) -> None:
        """Clear transient upload statuses across all rows."""
        for row in self._rows:
            row.status = row.error = ""
        self._refresh(_ROW_STATUS_ROLE, _ROW_ERROR_ROLE)

    def to_rows(self) -> list[dict[str, str]]:
        return [dict(row.values) for row in self._rows]


@dataclass
class _FailedItem:
    """In-memory snapshot of one failed or unprocessed logbook entry."""

    row_index: int
    row: dict[str, str]
    status: str
    error: str
    selected: bool


class FailedEntriesModel(QAbstractListModel):
    """Selectable list of failed or unprocessed entries available for retry."""

    countChanged = pyqtSignal()
    selectionChanged = pyqtSignal()
    summaryChanged = pyqtSignal()

    def __init__(self) -> None:
        super().__init__()
        self._items: list[_FailedItem] = []

    # -- QAbstractListModel ------------------------------------------------

    def roleNames(self) -> dict[int, bytes]:  # noqa: N802
        roles = {_ROLE0 + i: name.encode() for i, name in enumerate(CSV_COLUMNS)}
        roles[_FAILED_ROW_INDEX_ROLE] = b"rowIndex"
        roles[_FAILED_STATUS_ROLE] = b"status"
        roles[_FAILED_ERROR_ROLE] = b"error"
        roles[_FAILED_SELECTED_ROLE] = b"selected"
        return roles

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._items)

    def data(self, index: QModelIndex, role: int = 0):
        if not index.isValid():
            return None
        item = self._items[index.row()]
        if role == _FAILED_ROW_INDEX_ROLE:
            return item.row_index
        if role == _FAILED_STATUS_ROLE:
            return item.status
        if role == _FAILED_ERROR_ROLE:
            return item.error
        if role == _FAILED_SELECTED_ROLE:
            return item.selected
        col = role - _ROLE0
        if 0 <= col < len(CSV_COLUMNS):
            return item.row.get(CSV_COLUMNS[col], "")
        return None

    # -- QML API -----------------------------------------------------------

    @pyqtProperty(int, notify=countChanged)
    def count(self) -> int:
        return len(self._items)

    @pyqtProperty(int, notify=selectionChanged)
    def selectedCount(self) -> int:
        return sum(1 for item in self._items if item.selected)

    @pyqtProperty(bool, notify=selectionChanged)
    def hasSelectedSaveFailed(self) -> bool:
        return any(item.selected and item.status == "save_failed" for item in self._items)

    @pyqtProperty(bool, notify=summaryChanged)
    def hasSaveFailed(self) -> bool:
        return any(item.status == "save_failed" for item in self._items)

    @pyqtProperty(int, notify=summaryChanged)
    def fillFailedCount(self) -> int:
        return sum(1 for item in self._items if item.status == "fill_failed")

    @pyqtProperty(int, notify=summaryChanged)
    def saveFailedCount(self) -> int:
        return sum(1 for item in self._items if item.status == "save_failed")

    @pyqtProperty(int, notify=summaryChanged)
    def unprocessedCount(self) -> int:
        return sum(1 for item in self._items if item.status == "unprocessed")

    @pyqtProperty(str, notify=summaryChanged)
    def summaryText(self) -> str:
        if not self._items:
            return ""
        counts = {"fill_failed": 0, "save_failed": 0, "unprocessed": 0}
        for item in self._items:
            counts[item.status] = counts.get(item.status, 0) + 1
        parts: list[str] = []
        if counts["fill_failed"]:
            parts.append(f"{counts['fill_failed']} gagal isi")
        if counts["save_failed"]:
            parts.append(f"{counts['save_failed']} gagal simpan")
        if counts["unprocessed"]:
            parts.append(f"{counts['unprocessed']} belum diupload")
        return ", ".join(parts)

    @pyqtSlot(int, bool)
    def setSelected(self, index: int, selected: bool) -> None:  # noqa: N802
        if not 0 <= index < len(self._items):
            return
        if self._items[index].selected == selected:
            return
        self._items[index].selected = selected
        qidx = self.index(index, 0)
        self.dataChanged.emit(qidx, qidx, [_FAILED_SELECTED_ROLE])
        self.selectionChanged.emit()

    @pyqtSlot()
    def selectAllSafe(self) -> None:  # noqa: N802
        self._bulk_select(lambda item: item.status != "save_failed")

    @pyqtSlot()
    def selectAll(self) -> None:  # noqa: N802
        self._bulk_select(lambda _item: True)

    @pyqtSlot()
    def deselectAll(self) -> None:  # noqa: N802
        self._bulk_select(lambda _item: False)

    @pyqtSlot()
    def clear(self) -> None:
        if not self._items:
            return
        self.beginResetModel()
        self._items = []
        self.endResetModel()
        self.countChanged.emit()
        self.selectionChanged.emit()
        self.summaryChanged.emit()

    def _bulk_select(self, predicate) -> None:
        changed = False
        for item in self._items:
            target = bool(predicate(item))
            if item.selected != target:
                item.selected = target
                changed = True
        if changed and self._items:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(len(self._items) - 1, 0),
                [_FAILED_SELECTED_ROLE],
            )
            self.selectionChanged.emit()

    # -- Python API --------------------------------------------------------

    def apply_outcome(self, outcome: EntryOutcome) -> None:
        """Merge a single entry outcome into the failed queue."""
        pos = next(
            (i for i, item in enumerate(self._items) if item.row_index == outcome.row_index),
            None,
        )
        if outcome.status == "succeeded":
            if pos is None:
                return
            self.beginRemoveRows(QModelIndex(), pos, pos)
            self._items.pop(pos)
            self.endRemoveRows()
            self.countChanged.emit()
            self.selectionChanged.emit()
            self.summaryChanged.emit()
            return

        row_snapshot = {c: str(outcome.row.get(c) or "") for c in CSV_COLUMNS}
        default_selected = outcome.status != "save_failed"
        if pos is not None:
            existing = self._items[pos]
            existing.row = row_snapshot
            existing.status = outcome.status
            existing.error = outcome.error
            existing.selected = default_selected
            qidx = self.index(pos, 0)
            self.dataChanged.emit(qidx, qidx)
            self.selectionChanged.emit()
            self.summaryChanged.emit()
            return

        ins = next(
            (i for i, item in enumerate(self._items) if item.row_index > outcome.row_index),
            len(self._items),
        )
        self.beginInsertRows(QModelIndex(), ins, ins)
        self._items.insert(
            ins,
            _FailedItem(
                row_index=outcome.row_index,
                row=row_snapshot,
                status=outcome.status,
                error=outcome.error,
                selected=default_selected,
            ),
        )
        self.endInsertRows()
        self.countChanged.emit()
        self.selectionChanged.emit()
        self.summaryChanged.emit()

    def sync_row_field(self, row_index: int, column: str, value: str) -> None:
        """Reflect in-app DataPage edits inside a queued failed entry snapshot."""
        if column not in CSV_COLUMNS:
            return
        for pos, item in enumerate(self._items):
            if item.row_index == row_index:
                if item.row.get(column) == value:
                    return
                item.row[column] = value
                qidx = self.index(pos, 0)
                self.dataChanged.emit(qidx, qidx, [_ROLE0 + CSV_COLUMNS.index(column)])
                return

    def selected_entries(self) -> list[tuple[int, dict[str, str]]]:
        """Return (row_index, row_copy) pairs for every checked entry."""
        return [(item.row_index, dict(item.row)) for item in self._items if item.selected]

    def all_rows(self) -> list[dict[str, str]]:
        """Return CSV-column dicts for all queued entries (for export)."""
        return [{c: item.row.get(c, "") for c in CSV_COLUMNS} for item in self._items]

    def remap_rows(self, numbers: dict[int, int]) -> None:
        """Follow rows to their new CSV position after a save; drop the deleted ones."""
        self.beginResetModel()
        self._items = [item for item in self._items if item.row_index in numbers]
        for item in self._items:
            item.row_index = numbers[item.row_index]
        self._items.sort(key=lambda item: item.row_index)
        self.endResetModel()
        self.countChanged.emit()
        self.selectionChanged.emit()
        self.summaryChanged.emit()

    def items_snapshot(self) -> list[tuple[int, str, str]]:
        """Return (row_index, status, error) tuples for current failed items."""
        return [(item.row_index, item.status, item.error) for item in self._items]


class _PortalThread(QThread):
    """Runs portal jobs one at a time and keeps their hidden browser open in between."""

    _IDLE_SECONDS = 300

    def __init__(self) -> None:
        super().__init__()
        self._jobs: queue.Queue = queue.Queue()

    def submit(self, job) -> None:
        self._jobs.put(job)
        if not self.isRunning():
            self.start()

    def quit_after_jobs(self, wait_ms: int) -> None:
        if self.isRunning():
            self._jobs.put(None)
            self.wait(wait_ms)

    def run(self) -> None:
        browser = HiddenBrowser()
        while True:
            try:
                job = self._jobs.get(timeout=self._IDLE_SECONDS if browser.is_open else None)
            except queue.Empty:
                browser.close()
                continue
            if job is None:
                break
            job(browser)
        browser.close()


def _warm_up(browser: HiddenBrowser) -> None:
    try:
        browser.open()
    except Exception:
        pass  # The first real step reports the same problem to the user.


class _RunWorker(QObject):
    """Runs the automator off the UI thread, relaying its callbacks as signals."""

    progress = pyqtSignal(int, int, str)
    log = pyqtSignal(str)
    entry_outcome = pyqtSignal(object)
    done = pyqtSignal(bool, object)

    def __init__(
        self,
        config: LogbookConfig,
        entries: list[tuple[int, dict[str, str]]] | None = None,
        session: dict | None = None,
    ) -> None:
        super().__init__()
        self.automator = LogbookAutomator(
            config=config,
            progress_callback=self.progress.emit,
            log_callback=self.log.emit,
            entry_callback=self.entry_outcome.emit,
            entries=entries,
            session=session,
        )

    def run(self, browser: HiddenBrowser) -> None:
        try:
            if self.automator.config.mode == "experimental":
                self.automator.browser = browser
            else:
                # Playwright cannot run twice on one thread, and Human mode opens its own window.
                browser.close()
            ok = self.automator.run()
            self.done.emit(ok, self.automator.last_summary)
        except Exception as exc:  # pragma: no cover - defensive thread boundary
            self.log.emit(f"✗ Fatal error: {exc}")
            self.done.emit(False, self.automator.last_summary)


class _FetchWorker(QObject):
    """Reads activities or dosen from the portal off the UI thread."""

    done = pyqtSignal(str, object)
    failed = pyqtSignal(str)
    finished = pyqtSignal()

    def __init__(self, config: LogbookConfig, what: str, session: dict | None, log) -> None:
        super().__init__()
        self._what = what
        self.automator = LogbookAutomator(config, session=session)
        self.automator._log_cb = log

    def run(self, browser: HiddenBrowser) -> None:
        try:
            self.automator.browser = browser
            fetch = getattr(self.automator, f"fetch_{self._what}")
            self.done.emit(self._what, fetch())
        except Exception as exc:
            self.failed.emit(str(exc) if type(exc) is RuntimeError else _short_error(exc))
        self.finished.emit()


def _settings_path() -> Path:
    folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppConfigLocation)
    return Path(folder) / "settings.json"


def _config_errors(config: LogbookConfig, *, require_csv: bool) -> dict[str, str]:
    """Validate trimmed GUI values, keyed by the corresponding QML properties."""
    errors = {}
    if not config.username:
        errors["username"] = "Username wajib diisi."
    if not config.password:
        errors["password"] = "Password wajib diisi."
    if not config.row_number:
        errors["rowNumber"] = "Pilih aktivitas dulu."
    elif not (config.row_number.isascii() and config.row_number.isdecimal()):
        errors["rowNumber"] = "Row Number hanya boleh berisi angka."
    if not config.semester:
        errors["semester"] = "Pilih aktivitas dulu."
    if require_csv and not config.csv_path:
        errors["csvPath"] = "Pilih file CSV atau XLSX untuk memulai otomasi."
    return errors


def _config_prop(type_, field: str, notify):
    """Read/write Qt property backed by one LogbookConfig field."""

    def fset(self: AppController, value) -> None:
        if getattr(self._config, field) != value:
            setattr(self._config, field, value)
            self.configChanged.emit()

    return pyqtProperty(type_, lambda self: getattr(self._config, field), fset, notify=notify)


class AppController(QObject):
    """Exposes configuration, CSV data, and run state to the QML UI."""

    configChanged = pyqtSignal()
    configLoaded = pyqtSignal()
    configValidationFailed = pyqtSignal()
    runningChanged = pyqtSignal()
    stoppingChanged = pyqtSignal()
    statusTextChanged = pyqtSignal()
    statusKindChanged = pyqtSignal()
    progressChanged = pyqtSignal()
    logTextChanged = pyqtSignal()
    dataMessageChanged = pyqtSignal()
    unsavedChangesChanged = pyqtSignal()
    portalChanged = pyqtSignal()
    _fetchLog = pyqtSignal(str)
    updateChanged = pyqtSignal()

    username = _config_prop(str, "username", configChanged)
    password = _config_prop(str, "password", configChanged)
    dosen = _config_prop(str, "dosen", configChanged)
    rowNumber = _config_prop(str, "row_number", configChanged)
    semester = _config_prop(str, "semester", configChanged)
    activityName = _config_prop(str, "activity_name", configChanged)
    proofFolder = _config_prop(str, "proof_folder", configChanged)
    csvPath = _config_prop(str, "csv_path", configChanged)
    headless = _config_prop(bool, "headless", configChanged)
    saveDelay = _config_prop(int, "save_delay", configChanged)
    mode = _config_prop(str, "mode", configChanged)
    skipExisting = _config_prop(bool, "skip_existing", configChanged)
    requestDelayMinMs = _config_prop(int, "request_delay_min_ms", configChanged)
    requestDelayMaxMs = _config_prop(int, "request_delay_max_ms", configChanged)

    def __init__(self) -> None:
        super().__init__()
        self._config = LogbookConfig()
        self._require_csv = True
        self._preview = False
        self._running = False
        self._stopping = False
        self._status_text = "Ready"
        self._status_kind = "idle"
        self._progress_current = 0
        self._progress_total = 0
        self._log_text = ""
        self._data_message = ""
        self._data_message_kind = "idle"
        self._has_unsaved_changes = False
        self._worker: _RunWorker | None = None
        self._portal = _PortalThread()
        self._last_run_csv_path = ""
        self._loaded_csv_path = ""
        self._last_run_raw_csv_path = ""
        self._rows_model = LogbookRowsModel()
        self._failed_entries = FailedEntriesModel()
        self._rows_model.modified.connect(self._mark_unsaved)
        self._rows_model.rowFieldEdited.connect(self._on_row_field_edited)
        self._csv_delimiter = ";"
        self._update_version = ""
        self._fetcher: _FetchWorker | None = None
        self._fetch_error = ""
        self._activities: list[dict[str, str]] = []
        self._dosen_options: list[str] = []
        self._session: dict | None = None
        self._session_login = ("", "")
        self._fetchLog.connect(self._append_log)
        self.configChanged.connect(self._forget_other_login)

    @pyqtProperty(str, notify=updateChanged)
    def updateVersion(self) -> str:
        return self._update_version

    def check_for_updates(self, current: str) -> None:
        """Ask GitHub for the latest release. Failing is fine: the app works without it."""
        self._network = QNetworkAccessManager(self)
        request = QNetworkRequest(QUrl(f"https://api.github.com/repos/{_REPO}/releases/latest"))
        request.setTransferTimeout(10000)
        reply = self._network.get(request)
        reply.finished.connect(lambda: self._on_release(reply, current))

    def _on_release(self, reply: QNetworkReply, current: str) -> None:
        reply.deleteLater()
        if reply.error() != QNetworkReply.NetworkError.NoError:
            return
        try:
            tag = str(json.loads(bytes(reply.readAll()))["tag_name"])
        except (ValueError, KeyError, TypeError):
            return
        if _is_newer(tag, current):
            self._update_version = tag
            self.updateChanged.emit()

    @pyqtSlot()
    def openDownloadPage(self) -> None:
        QDesktopServices.openUrl(QUrl(f"https://github.com/{_REPO}/releases/latest"))

    @pyqtProperty(bool, notify=portalChanged)
    def fetching(self) -> bool:
        return self._fetcher is not None

    @pyqtProperty(str, notify=portalChanged)
    def fetchError(self) -> str:
        return self._fetch_error

    @pyqtProperty("QVariantList", notify=portalChanged)
    def activities(self) -> list[dict[str, str]]:
        return self._activities

    @pyqtProperty("QStringList", notify=portalChanged)
    def dosenOptions(self) -> list[str]:
        return self._dosen_options

    @pyqtProperty("QStringList", notify=configChanged)
    def selectedDosen(self) -> list[str]:
        return split_dosen(self._config.dosen)

    @pyqtSlot()
    def fetchActivities(self) -> None:
        self._dosen_options = []
        self._fetch("activities")

    @pyqtSlot(str, str, str)
    def selectActivity(self, no: str, semester: str, name: str) -> None:
        self._config = replace(self._config, row_number=no, semester=semester, activity_name=name)
        self.configChanged.emit()
        self._dosen_options = []
        self._fetch("dosen")

    @pyqtSlot(str, bool)
    def toggleDosen(self, name: str, checked: bool) -> None:
        names = [n for n in split_dosen(self._config.dosen) if n != name]
        self.dosen = "; ".join([*names, name] if checked else names)

    def _login_key(self) -> tuple[str, str]:
        return self._config.username.strip(), self._config.password.strip()

    def _forget_other_login(self) -> None:
        """Drop portal data that belongs to a different username or password."""
        if self._session is not None and self._session_login != self._login_key():
            self._session = None
            self._activities = []
            self._dosen_options = []
            self.portalChanged.emit()

    def _activity_url(self, config: LogbookConfig) -> str:
        """Logbook link of the chosen activity, or "" when the list did not give a usable one."""
        wanted = (config.row_number, config.semester, config.activity_name)
        for activity in self._activities:
            if (activity["no"], activity["semester"], activity["nama"]) == wanted:
                url = activity.get("url", "")
                return url if url.startswith(LogbookAutomator.PORTAL_HOME + "Kegiatan/LogAktivitasKampusMerdeka/Index/") else ""
        return ""

    def _fetch(self, what: str) -> None:
        if self._running or self._fetcher is not None:
            return
        config = self._gather_config()
        if not (config.username and config.password):
            self.configValidationFailed.emit()
            return
        self._fetch_error = ""
        self._session_login = self._login_key()
        self._fetcher = _FetchWorker(config, what, self._session, self._fetchLog.emit)
        self._fetcher.automator.known_url = self._activity_url(config)
        self._fetcher.done.connect(self._on_fetched)
        self._fetcher.failed.connect(self._on_fetch_failed)
        self._fetcher.finished.connect(self._on_fetch_finished)
        self._portal.submit(self._fetcher.run)
        self.portalChanged.emit()

    def _on_fetched(self, what: str, items: list) -> None:
        if self._session_login != self._login_key():
            return
        if self._fetcher is not None:
            self._session = self._fetcher.automator.session
        if what == "activities":
            self._activities = items
            if not items:
                self._fetch_error = "Tidak ada aktivitas di portal untuk akun ini."
        else:
            self._dosen_options = items
            wanted = [n.lower() for n in split_dosen(self._config.dosen)]
            kept = [name for name in items if any(w in name.lower() for w in wanted)]
            self.dosen = "; ".join(items if len(items) == 1 else kept)
            if not items:
                self._fetch_error = "Aktivitas ini belum punya Dosen Penggerak di portal."
        self.portalChanged.emit()

    def _on_fetch_failed(self, message: str) -> None:
        self._fetch_error = message
        self.portalChanged.emit()

    def _on_fetch_finished(self) -> None:
        self._fetcher = None
        self.portalChanged.emit()

    @pyqtSlot(str)
    def openData(self, name: str) -> None:
        """Open data.csv, files/ or, with ".", the folder that holds both."""
        folder = Path(resolve_to_absolute_path("."))
        (folder / "files").mkdir(parents=True, exist_ok=True)
        target = folder / name
        if not target.exists():
            self._log(f"⚠ {name} tidak ada di {folder}.")
            target = folder
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))

    def load_settings(self) -> None:
        """Restore the last session's settings. The password is never stored."""
        path = _settings_path()
        config = self._config
        if path.is_file():
            try:
                config = LogbookConfig.load_from_file(str(path))
            except Exception as exc:
                self._log(f"⚠ Pengaturan terakhir tidak bisa dibaca: {exc}")
        self._apply_config(config)

    def save_settings(self) -> None:
        try:
            path = _settings_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            self._gather_config().save_to_file(str(path))
        except OSError as exc:
            self._log(f"⚠ Pengaturan tidak bisa disimpan: {exc}")

    def _apply_config(self, config: LogbookConfig) -> None:
        self._config = config
        self._require_csv = True
        self._dosen_options = []
        self.configChanged.emit()
        self.portalChanged.emit()
        if (
            config.csv_path
            and not self._has_unsaved_changes
            and Path(resolve_to_absolute_path(config.csv_path)).is_file()
        ):
            self.loadCsv()

    @pyqtProperty("QVariantMap", notify=configChanged)
    def configErrors(self) -> dict[str, str]:
        return _config_errors(self._gather_config(), require_csv=self._require_csv)

    @pyqtProperty(QObject, constant=True)
    def rows(self) -> LogbookRowsModel:
        return self._rows_model

    @pyqtProperty(QObject, constant=True)
    def failedEntries(self) -> FailedEntriesModel:
        return self._failed_entries

    # ------------------------------------------------------------------
    # Run state
    # ------------------------------------------------------------------

    @pyqtProperty(bool, notify=runningChanged)
    def running(self) -> bool:
        return self._running

    @pyqtProperty(bool, notify=stoppingChanged)
    def stopping(self) -> bool:
        return self._stopping

    @pyqtProperty(str, notify=statusTextChanged)
    def statusText(self) -> str:
        return self._status_text

    @pyqtProperty(str, notify=statusKindChanged)
    def statusKind(self) -> str:
        return self._status_kind

    @pyqtProperty(int, notify=progressChanged)
    def progressCurrent(self) -> int:
        return self._progress_current

    @pyqtProperty(int, notify=progressChanged)
    def progressTotal(self) -> int:
        return self._progress_total

    @pyqtProperty(str, notify=logTextChanged)
    def logText(self) -> str:
        return self._log_text

    @pyqtProperty(str, notify=dataMessageChanged)
    def dataMessage(self) -> str:
        return self._data_message

    @pyqtProperty(str, notify=dataMessageChanged)
    def dataMessageKind(self) -> str:
        return self._data_message_kind

    @pyqtProperty(str, notify=dataMessageChanged)
    def loadedCsvName(self) -> str:
        return Path(self._loaded_csv_path).name

    @pyqtProperty(bool, notify=unsavedChangesChanged)
    def hasUnsavedChanges(self) -> bool:
        return self._has_unsaved_changes

    @pyqtSlot()
    def clearDataMessage(self) -> None:  # noqa: N802
        self._set_data_message("", "idle")

    # ------------------------------------------------------------------
    # File actions
    # ------------------------------------------------------------------

    # QML's FileDialog needs the Qt.labs.folderlistmodel module, which the
    # PyQt6 wheel does not ship, so file pickers use the QtWidgets dialog.
    def _choose_file(self, title: str, filters: list[str], save_suffix: str = "") -> str:
        """Local path the user picked, or "" if cancelled. save_suffix makes it a save dialog."""
        dialog = QFileDialog(None, title, resolve_to_absolute_path("."))
        dialog.setNameFilters(filters)
        if save_suffix:
            dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
            dialog.setDefaultSuffix(save_suffix)
        if dialog.exec() != QFileDialog.DialogCode.Accepted:
            return ""
        path = next(iter(dialog.selectedFiles()), "")
        if save_suffix == "csv" and Path(path).suffix.lower() == ".xlsx":
            QMessageBox.warning(None, title, "Gunakan ekstensi .csv untuk menyimpan hasil.")
            return ""
        return path

    @pyqtSlot()
    def chooseProofFolder(self) -> None:
        if folder := QFileDialog.getExistingDirectory(None, "Pilih folder bukti", self.proofFolder):
            self.proofFolder = folder

    @pyqtSlot()
    def chooseCsvFile(self) -> None:
        """Pick the CSV for the table and the next run."""
        if self._has_unsaved_changes and not self._confirm(
            "Perubahan di Logbook Data belum disimpan dan akan hilang.\nTetap buka logbook lain?"
        ):
            return
        if path := self._choose_file("Pilih logbook", ["Logbook (*.csv *.xlsx)"]):
            self.csvPath = path
            self.loadCsv()

    def _confirm(self, question: str) -> bool:
        buttons = QMessageBox.StandardButton
        reply = QMessageBox.question(
            None, "IPB Auto Logbook", question, buttons.Yes | buttons.No, buttons.No
        )
        return reply == buttons.Yes

    @pyqtSlot()
    def clearRows(self) -> None:
        if self._rows_model.count and self._confirm(
            "Hapus semua baris dari tabel?\n"
            "Portal tidak berubah, dan file CSV tetap sama sampai kamu klik Simpan CSV."
        ):
            self._rows_model.clear()

    @pyqtSlot()
    def chooseSaveConfig(self) -> None:
        if not (path := self._choose_file("Save config", _JSON_FILTERS, "json")):
            return
        try:
            self._gather_config().save_to_file(path)
            self._log(f"Saved config to {path} (password excluded)")
        except Exception as exc:
            self._log(f"Failed to save config: {exc}")

    @pyqtSlot()
    def chooseLoadConfig(self) -> None:
        if not (path := self._choose_file("Load config", _JSON_FILTERS)):
            return
        try:
            self._apply_config(LogbookConfig.load_from_file(path))
            self.configLoaded.emit()
            self._log(f"Loaded config from {path} (re-enter password)")
        except Exception as exc:
            self._log(f"Failed to load config: {exc}")

    @pyqtSlot()
    def chooseSaveCsv(self) -> None:
        if not (path := self._choose_file("Save CSV", _CSV_FILTERS, "csv")):
            return
        try:
            data = [r for r in self._rows_model.to_rows() if not is_blank_row(r)]
            with open(path, "w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS, delimiter=self._csv_delimiter)
                writer.writeheader()
                writer.writerows(data)
            self.csvPath = path
            numbers = self._rows_model.mark_saved()
            same_file = self._loaded_csv_path == _norm_csv_path(path)
            if same_file and self._loaded_csv_path == self._last_run_csv_path:
                self._failed_entries.remap_rows(numbers)
            elif self._last_run_csv_path == _norm_csv_path(path):
                self._failed_entries.clear()
            self._loaded_csv_path = _norm_csv_path(path)
            self._set_unsaved_changes(False)
            msg = f"Berhasil menyimpan {len(data)} baris ke {path}"
            self._set_data_message(msg, "success")
            self._log(msg)
        except Exception as exc:
            msg = f"Gagal menyimpan CSV: {exc}"
            self._set_data_message(msg, "error")
            self._log(f"❌ {msg}")

    @pyqtSlot(int)
    def chooseRowFile(self, row: int) -> None:
        if path := self._choose_file("Select file", ["All files (*)"]):
            self._rows_model.setField(row, "file", path)

    @pyqtSlot()
    def loadCsv(self) -> None:
        path = self._config.csv_path.strip()
        if not path:
            msg = "Belum ada file logbook yang dipilih."
            self._set_data_message(msg, "warning")
            self._log(f"⚠ {msg}")
            return
        try:
            result = read_csv_rows(path)
            self._rows_model.load(result.rows)
            self._csv_delimiter = result.delimiter
            self._loaded_csv_path = _norm_csv_path(path)
            self._set_unsaved_changes(False)

            if self._last_run_csv_path and self._loaded_csv_path != self._last_run_csv_path:
                self._failed_entries.clear()
            elif self._loaded_csv_path == self._last_run_csv_path:
                self._apply_failed_statuses_to_rows()

            if result.warnings:
                for warning in result.warnings:
                    self._log(f"⚠ {warning}")
                summary = f"Dimuat {len(result.rows)} baris dengan peringatan:\n" + "\n".join(
                    f"• {w}" for w in result.warnings
                )
                self._set_data_message(summary, "warning")
            else:
                msg = f"Berhasil memuat {len(result.rows)} baris dari {path}"
                self._set_data_message(msg, "success")
                self._log(msg)
        except Exception as exc:
            msg = f"Gagal memuat logbook: {exc}"
            self._set_data_message(msg, "error")
            self._log(f"❌ {msg}")

    @pyqtSlot(result=bool)
    def prepareEditFailedInDataTab(self) -> bool:  # noqa: N802
        """Ensure the failed run's CSV is loaded in DataPage with row statuses applied."""
        if not self._last_run_csv_path:
            return True
        if self._loaded_csv_path != self._last_run_csv_path or self._rows_model.count == 0:
            if self._has_unsaved_changes:
                return True
            if self._last_run_raw_csv_path:
                try:
                    result = read_csv_rows(self._last_run_raw_csv_path)
                    self._rows_model.load(result.rows)
                    self._csv_delimiter = result.delimiter
                    self._loaded_csv_path = self._last_run_csv_path
                    self._set_unsaved_changes(False)
                except Exception as exc:
                    self._log(f"❌ Gagal memuat logbook untuk diedit: {exc}")
                    return False
        self._apply_failed_statuses_to_rows()
        return True

    @pyqtSlot()
    def exportFailedCsv(self) -> None:  # noqa: N802
        """Export queued failed/unprocessed entries to a standard CSV file."""
        rows = self._failed_entries.all_rows()
        if not rows:
            return
        if not (path := self._choose_file("Export Failed Entries CSV", _CSV_FILTERS, "csv")):
            return
        try:
            with open(path, "w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
                writer.writeheader()
                writer.writerows(rows)
            self._log(f"Exported {len(rows)} failed/unprocessed entries to {path}")
        except Exception as exc:
            self._log(f"❌ Gagal mengekspor CSV gagal: {exc}")

    # ------------------------------------------------------------------
    # Automation actions
    # ------------------------------------------------------------------

    def _launch_worker(
        self,
        config: LogbookConfig,
        entries: list[tuple[int, dict[str, str]]] | None,
        start_log: str,
    ) -> None:
        self.save_settings()
        self._worker = _RunWorker(config, entries=entries, session=self._session)
        self._worker.automator.known_url = self._activity_url(config)
        self._worker.progress.connect(self._on_progress)
        self._worker.log.connect(self._append_log)
        self._worker.entry_outcome.connect(self._on_entry_outcome)
        self._worker.done.connect(self._on_done)

        self._progress_current = 0
        self._progress_total = len(entries) if entries is not None else 0
        self.progressChanged.emit()

        self._set_running(True)
        self._clear_log()
        self._log(start_log)
        self._portal.submit(self._worker.run)

    def _validated_config(self, *, require_csv: bool) -> LogbookConfig | None:
        # Keep inline feedback in sync with Start (disk) or Retry (queued rows).
        if self._require_csv != require_csv:
            self._require_csv = require_csv
            self.configChanged.emit()
        config = self._gather_config()
        errors = _config_errors(config, require_csv=require_csv)
        if errors:
            self.configValidationFailed.emit()
            self._log("⚠ " + " ".join(errors.values()))
            return None
        return config

    @pyqtSlot()
    def start(self) -> None:
        if self._running or self._fetcher is not None:
            return
        config = self._validated_config(require_csv=True)
        if config is None:
            return

        if self._has_unsaved_changes:
            reply = QMessageBox.question(
                None,
                "Perubahan Belum Disimpan",
                "Ada perubahan di Logbook Data yang belum disimpan.\n"
                "Tetap jalankan menggunakan file yang ada di disk?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        self._failed_entries.clear()
        self._rows_model.clear_statuses()
        self._last_run_raw_csv_path = config.csv_path
        self._last_run_csv_path = _norm_csv_path(config.csv_path)
        self._launch_worker(
            config,
            entries=None,
            start_log=f"Starting automation with {config.csv_path}...",
        )

    @pyqtSlot()
    def retryFailed(self) -> None:  # noqa: N802
        """Re-upload only the selected failed/unprocessed entries."""
        if self._running or self._fetcher is not None:
            return
        entries = self._failed_entries.selected_entries()
        if not entries:
            return
        config = self._validated_config(require_csv=False)
        if config is None:
            return

        self._launch_worker(
            config,
            entries=entries,
            start_log=f"Retrying {len(entries)} selected failed/unprocessed entries...",
        )

    @pyqtSlot()
    def stop(self) -> None:
        if self._worker is None:
            return
        self._worker.automator.stop()
        self._stopping = True
        self.stoppingChanged.emit()
        self._set_status("Stopping...", "running")

    def load_preview_data(self) -> None:
        """Populate realistic mock internship rows and outcomes for offline UI preview."""
        self._preview = True
        self._activities = [
            {"no": str(i), "semester": sem, "nama": nama, "waktu": waktu, "status": status}
            for i, (sem, nama, waktu, status) in enumerate((
                ("2025/2026 Semester Genap", "Studi Independen, Anggota", "6 Feb - 20 Jun 2026", "Disetujui"),
                ("2026/2027 Semester Ganjil", "PT Contoh Lama, Anggota", "7 Sep - 4 Des 2026", "Ditolak"),
                ("2026/2027 Semester Ganjil", "PT Contoh Mitra, Anggota", "7 Sep - 4 Des 2026", "Draft"),
            ), 1)
        ]
        self._dosen_options = ["Dr. Contoh Satu, M.Si.", "Contoh Dua, S.Komp., M.T."]
        self._config = replace(self._config, username="mahasiswa", dosen=self._dosen_options[0])
        self.configChanged.emit()
        self.portalChanged.emit()
        sample_entries = [
            (2, "Onboarding & Pengenalan Tim", "offline", "Kantor Mitra", "kegiatan"),
            (3, "Setup Environment & Repository Project", "offline", "Kantor Mitra", "kegiatan"),
            (4, "Bimbingan Mingguan & Review Target Magang", "online", "Zoom Meeting", "bimbingan"),
            (5, "Analisis Kebutuhan Modul Dashboard", "offline", "Kantor Mitra", "kegiatan"),
            (6, "Implementasi Endpoint REST API", "hybrid", "Kantor Mitra", "kegiatan"),
            (9, "Integrasi Komponen Frontend & Validasi Form", "online", "Google Meet", "kegiatan"),
            (10, "Code Review & Perbaikan Bug", "offline", "Kantor Mitra", "kegiatan"),
            (11, "Penulisan Unit & Integration Test", "offline", "Kantor Mitra", "kegiatan"),
            (12, "Dokumentasi Teknis & Panduan Deployment", "online", "Google Meet", "kegiatan"),
            (13, "Presentasi Progres Magang ke Pembimbing", "hybrid", "Ruang Meeting", "bimbingan"),
        ]
        sample_rows = [
            {
                "tanggal": f"{day:02d}/09/2026",
                "mulai": "09:00",
                "selesai": "17:00",
                "keterangan": title,
                "file": f"files/bukti_{idx + 1}.jpeg",
                "tipe": tipe,
                "lokasi": lokasi,
                "berita": berita,
            }
            for idx, (day, title, tipe, lokasi, berita) in enumerate(sample_entries)
        ]
        self._rows_model.load(sample_rows)
        self._set_unsaved_changes(False)
        self._last_run_raw_csv_path = "preview.csv"
        self._last_run_csv_path = _norm_csv_path("preview.csv")
        self._loaded_csv_path = self._last_run_csv_path

        outcomes = [
            EntryOutcome(0, sample_rows[0], "succeeded"),
            EntryOutcome(1, sample_rows[1], "fill_failed", "File tidak ditemukan: files/bukti_2.jpeg"),
            EntryOutcome(2, sample_rows[2], "save_failed", "Portal gagal memproses penyimpanan data."),
            *(
                EntryOutcome(i, sample_rows[i], "unprocessed", "Dihentikan oleh pengguna")
                for i in range(3, len(sample_rows))
            ),
        ]
        for outcome in outcomes:
            self._on_entry_outcome(outcome)

        self._progress_current = 3
        self._progress_total = len(sample_rows)
        self._on_done(False, RunSummary(outcomes=outcomes, started_entries=True))
        for line in (
            "Starting automation with preview.csv...",
            "Logging in...",
            "✅ Login successful",
            "Navigating to logbook form...",
            "Form opened",
            "[0/10] Filling entry 1/10...",
            "Entry 1/10: Onboarding & Pengenalan Tim",
            "Mengisi tanggal: 02/09/2026 (09:00 - 17:00)",
            "Memilih dosen penggerak & tipe kegiatan: offline",
            "Mengunggah lampiran: files/bukti_1.jpeg",
            "Menyimpan baris #1 ke portal...",
            "✅ Baris #1 tersimpan",
            "[1/10] Filling entry 2/10...",
            "Entry 2/10: Setup Environment & Repository Project",
            "Mengisi tanggal: 03/09/2026 (09:00 - 17:00)",
            "Memilih dosen penggerak & tipe kegiatan: offline",
            "File tidak ditemukan: files/bukti_2.jpeg",
            "Skipped entry 2 due to error",
            "[2/10] Filling entry 3/10...",
            "Entry 3/10: Bimbingan Mingguan & Review Target Magang",
            "Mengisi tanggal: 04/09/2026 (09:00 - 17:00)",
            "Mengunggah lampiran: files/bukti_3.jpeg",
            "Menyimpan baris #3 ke portal...",
            "❌ Portal gagal memproses penyimpanan data.",
            "Periksa baris 3 di portal sebelum menjalankan ulang.",
            "⚠ Selesai dengan 1 berhasil, 9 gagal/belum diupload.",
            "Preview mode aktif: data simulasi dimuat tanpa koneksi portal.",
        ):
            self._log(line)

    @pyqtSlot()
    def shutdown(self) -> None:
        if not self._preview:
            self.save_settings()
        if self._worker is not None:
            self._worker.automator.stop()
        self._portal.quit_after_jobs(3000)

    def warm_up_portal(self) -> None:
        """Start the hidden browser early, so the first portal step does not wait for it."""
        self._portal.submit(_warm_up)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _gather_config(self) -> LogbookConfig:
        """Current config with surrounding whitespace stripped from text fields."""
        c = self._config
        return replace(c, **{k: v.strip() for k, v in asdict(c).items() if isinstance(v, str)})

    def _set_running(self, running: bool) -> None:
        self._running = running
        self._stopping = False
        self.runningChanged.emit()
        self.stoppingChanged.emit()
        if running:
            self._set_status("Running...", "running")
        else:
            self._set_status("Ready", "idle")

    def _mark_unsaved(self) -> None:
        self._set_unsaved_changes(True)

    def _set_unsaved_changes(self, dirty: bool) -> None:
        if self._has_unsaved_changes != dirty:
            self._has_unsaved_changes = dirty
            self.unsavedChangesChanged.emit()

    def _set_data_message(self, text: str, kind: str) -> None:
        if self._data_message != text or self._data_message_kind != kind:
            self._data_message = text
            self._data_message_kind = kind
            self.dataMessageChanged.emit()

    def _set_status(self, text: str, kind: str) -> None:
        if self._status_text != text:
            self._status_text = text
            self.statusTextChanged.emit()
        if self._status_kind != kind:
            self._status_kind = kind
            self.statusKindChanged.emit()

    def _on_row_field_edited(self, row: int, column: str, value: str) -> None:
        if self._loaded_csv_path and self._loaded_csv_path == self._last_run_csv_path:
            self._failed_entries.sync_row_field(row, column, value)

    def _apply_failed_statuses_to_rows(self) -> None:
        for row_idx, status, error in self._failed_entries.items_snapshot():
            self._rows_model.set_row_status(row_idx, status, error)

    def _on_entry_outcome(self, outcome: EntryOutcome) -> None:
        self._failed_entries.apply_outcome(outcome)
        if self._loaded_csv_path and self._loaded_csv_path == self._last_run_csv_path:
            self._rows_model.set_row_status(
                outcome.row_index, outcome.status, outcome.error
            )

    def _on_progress(self, current: int, total: int, message: str) -> None:
        self._progress_current = current
        self._progress_total = total
        self.progressChanged.emit()
        self._log(message)

    def _on_done(self, success: bool, summary: RunSummary) -> None:
        self._set_running(False)
        remaining = self._failed_entries.count
        if success and remaining == 0:
            self._progress_current = self._progress_total or 1
            self._progress_total = self._progress_total or 1
            self._set_status("Completed ✓", "success")
        elif remaining > 0 and (success or summary.started_entries):
            if success:
                self._progress_current = self._progress_total or 1
                self._progress_total = self._progress_total or 1
            self._set_status(
                f"{remaining} baris gagal diupload/disimpan",
                "warning",
            )
        else:
            self._set_status("Failed ✗", "error")
        self.progressChanged.emit()
        self._worker = None

    def _clear_log(self) -> None:
        self._log_text = ""
        self.logTextChanged.emit()

    def _log(self, message: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        self._append_log(f"[{stamp}] {message}")

    def _append_log(self, message: str) -> None:
        self._log_text += f"{message}\n"
        self.logTextChanged.emit()


if __name__ == "__main__":
    import tempfile
    from pathlib import Path as _Path
    from unittest.mock import patch

    from PyQt6.QtWidgets import QApplication

    _app = QApplication([])

    ctrl = AppController()
    assert _is_newer("v3.10.0", "3.9.1") and not _is_newer("v3.7.0", "3.7.0")
    assert not _is_newer("latest", "3.7.0")
    ctrl.username = ctrl.password = ctrl.rowNumber = ctrl.semester = "  "
    assert set(ctrl.configErrors) == {"username", "password", "rowNumber", "semester"}
    ctrl.username = "demo"
    ctrl.password = "test-only"
    ctrl.semester = "Semester Khusus"
    ctrl.rowNumber = " 12 "
    assert not ctrl.configErrors  # Dosen can come from each CSV row.

    ctrl._session, ctrl._session_login = {"cookies": []}, ctrl._login_key()
    with patch.object(ctrl, "_fetch") as fetch:
        ctrl.selectActivity("9", "2026/2027 Semester Ganjil", "PT Contoh")
        fetch.assert_called_once_with("dosen")
    assert (ctrl.rowNumber, ctrl.activityName) == ("9", "PT Contoh")
    ctrl.dosen = "Dosen Lama; budi"
    ctrl._on_fetched("dosen", ["Budi, M.Si.", "Citra, Ph.D."])
    assert ctrl.selectedDosen == ["Budi, M.Si."], "names from another activity are dropped"
    ctrl.toggleDosen("Citra, Ph.D.", True)
    ctrl.toggleDosen("Budi, M.Si.", False)
    assert ctrl.selectedDosen == ["Citra, Ph.D."]
    ctrl._on_fetched("activities", [{"no": "9"}])
    ctrl._session = {"cookies": []}
    ctrl.username = "other"
    assert ctrl._session is None and not ctrl.activities, "another login must not reuse the session"
    ctrl.username = "demo"

    with tempfile.TemporaryDirectory() as tmp:
        data = _Path(tmp)
        (data / "data.csv").touch()
        with (
            patch(f"{__name__}.resolve_to_absolute_path", return_value=str(data)),
            patch.object(QDesktopServices, "openUrl") as opened,
        ):
            for name, expected in (("data.csv", data / "data.csv"), ("files", data / "files"), ("gone.csv", data)):
                ctrl.openData(name)
                assert _Path(opened.call_args[0][0].toLocalFile()) == expected

    with tempfile.TemporaryDirectory() as tmp:
        with patch(f"{__name__}._settings_path", return_value=_Path(tmp) / "new" / "settings.json"):
            ctrl.save_settings()
            assert "test-only" not in (_Path(tmp) / "new" / "settings.json").read_text()
            restored = AppController()
            restored.load_settings()
            assert restored.activityName == "PT Contoh" and restored.password == ""

    rows_sample = [
        {
            "tanggal": f"0{i}/09/2026",
            "mulai": "09:00",
            "selesai": "17:00",
            "keterangan": f"Log {i}",
            "file": f"files/{i}.jpg",
            "tipe": "offline",
            "lokasi": "Bogor",
            "berita": "kegiatan",
        }
        for i in range(1, 5)
    ]

    with tempfile.TemporaryDirectory() as tmp:
        config_path = _Path(tmp) / "config.json"
        config_path.write_text(
            '{"row_number": 4, "username": "demo", "semester": "Genap"}'
        )
        with patch.object(ctrl, "_choose_file", return_value=str(config_path)):
            ctrl.chooseLoadConfig()
        assert ctrl.rowNumber == "4" and set(ctrl.configErrors) == {"password"}
        ctrl.password = "test-only"

        csv_path = _Path(tmp) / "test_data.csv"
        with open(csv_path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
            writer.writeheader()
            writer.writerows(rows_sample)

        ctrl.csvPath = str(csv_path)
        ctrl.loadCsv()
        assert ctrl.rows.count == 4
        assert all(set(r.keys()) == set(CSV_COLUMNS) for r in ctrl.rows.to_rows())

        ctrl._last_run_raw_csv_path = str(csv_path)
        ctrl._last_run_csv_path = _norm_csv_path(str(csv_path))

        # Initial run: row 0 succeeded, row 1 fill_failed, row 2 save_failed, row 3 unprocessed
        ctrl._on_entry_outcome(EntryOutcome(0, rows_sample[0], "succeeded"))
        ctrl._on_entry_outcome(
            EntryOutcome(1, rows_sample[1], "fill_failed", "File tidak ditemukan")
        )
        ctrl._on_entry_outcome(
            EntryOutcome(2, rows_sample[2], "save_failed", "Portal gagal memproses penyimpanan data.")
        )
        ctrl._on_entry_outcome(
            EntryOutcome(3, rows_sample[3], "unprocessed", "Aborted")
        )

        fe = ctrl.failedEntries
        assert fe.count == 3
        assert fe.selectedCount == 2  # fill_failed + unprocessed checked; save_failed unchecked
        assert fe.hasSelectedSaveFailed is False

        # Invalid input must not start a worker or discard the retry queue.
        with patch.object(ctrl, "_launch_worker") as launch:
            ctrl.rowNumber = "1a"
            ctrl.csvPath = " "
            ctrl.start()
            assert set(ctrl.configErrors) == {"rowNumber", "csvPath"}
            ctrl.retryFailed()
            assert set(ctrl.configErrors) == {"rowNumber"}
            launch.assert_not_called()
            assert fe.count == 3 and fe.selectedCount == 2
            assert ctrl.password not in ctrl.logText

            ctrl.rowNumber = "4"
            assert not ctrl.configErrors
            ctrl.start()
            assert set(ctrl.configErrors) == {"csvPath"}
            launch.assert_not_called()
            ctrl.retryFailed()  # Retry uses the queued rows without reading the CSV.
            launch.assert_called_once()
            assert not ctrl.configErrors
            ctrl.csvPath = str(csv_path)
            assert not ctrl.configErrors

        # Edit row 1 in LogbookRowsModel -> syncs into FailedEntriesModel
        ctrl.rows.setField(1, "file", "files/fixed_2.jpg")
        selected = fe.selected_entries()
        assert [idx for idx, _ in selected] == [1, 3]
        assert selected[0][1]["file"] == "files/fixed_2.jpg"

        # Pre-login failure on retry must preserve existing FailedEntriesModel items
        ctrl._on_done(False, RunSummary(started_entries=False, aborted=True))
        assert fe.count == 3
        assert ctrl.statusKind == "error"

        # Partial retry: only row 1 succeeds, row 3 fails again, row 2 untouched
        ctrl._on_entry_outcome(EntryOutcome(1, selected[0][1], "succeeded"))
        ctrl._on_entry_outcome(EntryOutcome(3, selected[1][1], "fill_failed", "Timeout"))
        ctrl._on_done(False, RunSummary(started_entries=True, outcomes=[EntryOutcome(1, selected[0][1], "succeeded")]))
        assert fe.count == 2
        assert ctrl.statusKind == "warning"

        # Check save_failed warning flag
        fe.selectAll()
        assert fe.hasSelectedSaveFailed is True

        # Exported rows strictly match CSV_COLUMNS
        exported = fe.all_rows()
        assert len(exported) == 2
        assert all(list(r.keys()) == CSV_COLUMNS for r in exported)

    def _names(model):
        return [r["keterangan"] for r in model.to_rows()]

    def _numbers(model):
        return [model.data(model.index(i, 0), _ROW_NUMBER_ROLE) for i in range(model.count)]

    def _pick(model, *positions):
        model.selectAll(False)
        for position in positions:
            model.setSelected(position, True)

    table = LogbookRowsModel()
    table.load([
        {"tanggal": f"0{day}/09/2026", "mulai": "08:00", "selesai": "09:00", "keterangan": name}
        for day, name in ((3, "a"), (1, "b"), (2, "c"))
    ])
    _pick(table, 0, 1)
    table.moveSelected(-1)
    assert _names(table) == ["a", "b", "c"] and not table.canUndo, "a block at the top stays"
    table.moveSelected(1)
    assert _names(table) == ["c", "a", "b"]
    table.sortByDate()
    assert _names(table) == ["b", "c", "a"]
    _pick(table, 1)
    table.duplicateSelected()
    assert table.addRow() == 2 and _names(table) == ["b", "c", "", "c", "a"]
    table.setField(2, "keterangan", "d")
    table.setField(2, "keterangan", "de")
    table.undo()
    assert _names(table) == ["b", "c", "", "c", "a"], "typing in one field is one undo step"
    _pick(table, 1, 3)
    table.removeSelected()
    assert _names(table) == ["b", "", "a"] and _numbers(table) == ["1", "2", "3"]
    # CSV order was a, b, c: "c" is deleted, the blank row is not written.
    assert table.mark_saved() == {1: 0, 0: 1} and _numbers(table) == ["1", "2"]
    table.set_row_status(1, "fill_failed", "x")
    assert table.data(table.index(1, 0), _ROW_STATUS_ROLE) == "fill_failed"

    failed = FailedEntriesModel()
    for i in range(3):
        failed.apply_outcome(EntryOutcome(i, {"keterangan": str(i)}, "unprocessed"))
    failed.remap_rows({0: 1, 2: 0})
    assert [(i, row["keterangan"]) for i, row in failed.selected_entries()] == [(0, "2"), (1, "0")]

    with tempfile.TemporaryDirectory() as tmp:
        saved = _Path(tmp) / "semicolon.csv"
        saved.write_text("tanggal;mulai;selesai;keterangan;file;tipe;lokasi;berita\n01/09/2026;08:00;09:00;x;f.png;offline;y;kegiatan\n")
        ctrl.csvPath = str(saved)
        ctrl.loadCsv()
        ctrl.rows.setField(0, "keterangan", "x2")
        with patch.object(ctrl, "_choose_file", return_value=str(saved)):
            ctrl.chooseSaveCsv()
            assert ";x2;" in saved.read_text(encoding="utf-8"), "saving keeps the delimiter"
            assert not ctrl.hasUnsavedChanges
            ctrl.rows.addRow()
            with patch.object(ctrl, "_confirm", return_value=False):
                ctrl.chooseCsvFile()
                ctrl.clearRows()
            assert ctrl.hasUnsavedChanges and ctrl.rows.count == 2, "declining keeps the rows"


    print(
        "self-check OK: config validation, FailedEntriesModel, status sync & retry merge verified"
    )
