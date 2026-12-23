// Batch delete manager for IPB Auto Logbook Chrome Extension (ISOLATED world).
// Scans the portal's logbook table, detects duplicates, handles SweetAlert2
// confirmation/success/error dialogs, and coordinates with page-bridge.js (MAIN world).
(function () {
  'use strict';

  const STORAGE_KEY = 'deleteState';
  const DELETE_POLL_MS = 200;
  const DELETE_TIMEOUT_MS = 20000;
  const POST_AJAX_DELAY_MS = 450;
  const PRE_DELETE_DELAY_MS = 350;
  const BRIDGE_TIMEOUT_MS = 3000;
  const SWAL_CLICK_COOLDOWN_MS = 1500;

  let root = null;
  let callbacks = {
    getPageType: () => 'other',
    onActivateDeleteTab: () => {},
  };

  let scannedRows = [];
  let selectedRowNos = new Set();
  let isRunning = false;
  let activeWatcherCleanup = null;
  let lastPortalAlert = '';

  window.addEventListener('ipb-logbook:alert-intercepted', (event) => {
    lastPortalAlert = (event.detail && event.detail.message) || '';
  });

  // -------------------------------------------------------------------------
  // Helpers
  // -------------------------------------------------------------------------

  function escapeHtml(value) {
    return String(value || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function normalizeWhitespace(text) {
    return String(text || '').replace(/\s+/g, ' ').trim();
  }

  function $(id) {
    return root ? root.getElementById(id) : null;
  }

  function setPageDeleteMode(active) {
    window.dispatchEvent(
      new CustomEvent('ipb-logbook:set-delete-mode', {
        detail: { active: Boolean(active) },
      })
    );
  }

  // -------------------------------------------------------------------------
  // Portal Table Scanner & Duplicate Detection
  // -------------------------------------------------------------------------

  function findLogbookTable() {
    const tables = Array.from(document.querySelectorAll('table'));
    const byHeader = tables.find((table) => {
      const headers = Array.from(table.querySelectorAll('thead th')).map((th) =>
        normalizeWhitespace(th.textContent).toLowerCase()
      );
      return headers.includes('waktu') && headers.includes('keterangan');
    });
    if (byHeader) return byHeader;

    return (
      tables.find((table) =>
        Boolean(table.querySelector('a[onclick*="Delete("], button[onclick*="Delete("]'))
      ) || null
    );
  }

  function scanPortalLogRows() {
    const table = findLogbookTable();
    if (!table) return [];

    const rows = [];
    Array.from(table.querySelectorAll('tbody tr')).forEach((tr, idx) => {
      const cells = Array.from(tr.querySelectorAll('td'));
      if (cells.length < 7) return;

      const deleteBtn = tr.querySelector('a[onclick*="Delete("], button[onclick*="Delete("]');
      const onclickAttr = deleteBtn ? deleteBtn.getAttribute('onclick') || '' : '';
      const match = onclickAttr.match(/Delete\(\s*['"]([^'"]+)['"]\s*\)/);
      const deleteId = match ? match[1] : null;

      const parsedNo = parseInt(normalizeWhitespace(cells[0].textContent), 10);
      const no = Number.isFinite(parsedNo) ? parsedNo : idx + 1;
      const waktu = normalizeWhitespace(cells[1].textContent);
      const keterangan = normalizeWhitespace(cells[2].textContent);
      const durasi = cells[3] ? normalizeWhitespace(cells[3].textContent) : '';
      const media = cells[4] ? normalizeWhitespace(cells[4].textContent) : '';
      const jenis = cells[5] ? normalizeWhitespace(cells[5].textContent) : '';
      const dosen = cells[6] ? normalizeWhitespace(cells[6].textContent) : '';
      const docLink = cells[7] ? cells[7].querySelector('a[href]') : null;
      const dokumen = docLink ? docLink.getAttribute('href') || '' : '';
      const status = cells[8] ? normalizeWhitespace(cells[8].textContent) : '';

      rows.push({
        no,
        waktu,
        keterangan,
        durasi,
        media,
        jenis,
        dosen,
        dokumen,
        status,
        deleteId,
        canDelete: Boolean(deleteId),
        dupKey: `${waktu.toLowerCase()}||${keterangan.toLowerCase()}`,
        isDuplicate: false,
        el: tr,
      });
    });

    // Keep the first locked row (if any) or else the first occurrence;
    // mark remaining deletable copies with identical (waktu + keterangan) as duplicates.
    const groups = new Map();
    rows.forEach((row) => {
      if (!groups.has(row.dupKey)) groups.set(row.dupKey, []);
      groups.get(row.dupKey).push(row);
    });

    groups.forEach((group) => {
      if (group.length < 2) return;
      const keeper = group.find((r) => !r.canDelete) || group[0];
      group.forEach((r) => {
        if (r !== keeper && r.canDelete) r.isDuplicate = true;
      });
    });

    return rows;
  }

  function toTargetDescriptor(row) {
    return {
      originalNo: row.no,
      waktu: row.waktu,
      keterangan: row.keterangan,
      media: row.media,
      dosen: row.dosen,
      dokumen: row.dokumen,
    };
  }

  function matchesTarget(row, target) {
    if (!row || !target) return false;
    if (row.waktu !== target.waktu) return false;
    if (row.keterangan !== target.keterangan) return false;
    if (row.media !== target.media) return false;
    if (row.dosen !== target.dosen) return false;
    if (target.dokumen && row.dokumen !== target.dokumen) return false;
    return true;
  }

  function findMatchingRow(deletableRows, target) {
    if (!target) return null;
    // 1) Exact match by original row number + fingerprint (bottom-to-top preserves lower indices)
    const exact = deletableRows.find((r) => r.no === target.originalNo && matchesTarget(r, target));
    if (exact) return exact;
    // 2) Fallback: last row matching fingerprint
    for (let i = deletableRows.length - 1; i >= 0; i--) {
      if (matchesTarget(deletableRows[i], target)) return deletableRows[i];
    }
    return null;
  }

  // -------------------------------------------------------------------------
  // SweetAlert2 Modal Detection
  // -------------------------------------------------------------------------

  function getVisibleSwal2Popup() {
    const popups = Array.from(document.querySelectorAll('.swal2-popup'));
    return (
      popups.find((el) => {
        const style = window.getComputedStyle(el);
        return style.display !== 'none' && style.visibility !== 'hidden' && el.offsetParent !== null;
      }) || null
    );
  }

  function inspectSwal2Popup(popup) {
    const title = normalizeWhitespace(popup.querySelector('#swal2-title, .swal2-title')?.textContent || '');
    const content = normalizeWhitespace(
      popup.querySelector('#swal2-content, #swal2-html-container, .swal2-html-container')?.textContent || ''
    );
    const confirmBtn = popup.querySelector('button.swal2-confirm');
    const confirmText = normalizeWhitespace(confirmBtn?.textContent || '');

    const isVisibleIcon = (cls) => {
      const icon = popup.querySelector(`.swal2-icon.${cls}`);
      if (!icon) return false;
      return icon.classList.contains('swal2-icon-show') || window.getComputedStyle(icon).display !== 'none';
    };

    let kind = 'unknown';
    if (isVisibleIcon('swal2-error')) kind = 'error';
    else if (isVisibleIcon('swal2-success')) kind = 'success';
    else if (isVisibleIcon('swal2-warning') || isVisibleIcon('swal2-question')) kind = 'confirm';
    else if (/ya|hapus|ok|lanjut/i.test(confirmText)) kind = 'confirm';

    const isLoading = popup.classList.contains('swal2-loading');
    const confirmClickable = Boolean(
      confirmBtn &&
        !isLoading &&
        !confirmBtn.disabled &&
        window.getComputedStyle(confirmBtn).display !== 'none' &&
        confirmBtn.offsetParent !== null
    );

    return {
      kind,
      title,
      content,
      confirmBtn,
      confirmText,
      confirmClickable,
      signature: `${kind}|${title}|${content}|${confirmText}`,
    };
  }

  // -------------------------------------------------------------------------
  // UI Rendering
  // -------------------------------------------------------------------------

  function setStatus(text) {
    const el = $('delete-status-text');
    if (el) el.textContent = text;
  }

  function setRunningUI(active) {
    isRunning = Boolean(active);
    if (!root) return;

    $('delete-status-banner').classList.toggle('deleting', isRunning);
    $('delete-action-row').style.display = isRunning ? 'none' : 'flex';
    $('delete-stop-row').style.display = isRunning ? 'flex' : 'none';
    $('delete-search').disabled = isRunning;

    ['delete-select-all-btn', 'delete-select-dup-btn', 'delete-deselect-btn', 'delete-refresh-btn'].forEach((id) => {
      const btn = $(id);
      if (btn) btn.disabled = isRunning;
    });

    renderList();
  }

  function getFilteredRows() {
    const input = $('delete-search');
    const query = input ? normalizeWhitespace(input.value).toLowerCase() : '';
    if (!query) return scannedRows;

    return scannedRows.filter((r) => {
      const haystack = `#${r.no} ${r.waktu} ${r.keterangan} ${r.media} ${r.dosen} ${r.jenis}`.toLowerCase();
      return haystack.includes(query);
    });
  }

  function refreshTable() {
    scannedRows = scanPortalLogRows();
    const validNos = new Set(scannedRows.filter((r) => r.canDelete).map((r) => r.no));
    selectedRowNos = new Set(Array.from(selectedRowNos).filter((no) => validNos.has(no)));

    if (!isRunning) {
      const deletableCount = validNos.size;
      if (scannedRows.length === 0) {
        setStatus('Buka halaman daftar Log Aktivitas di Student Portal untuk menghapus log.');
      } else if (deletableCount === 0) {
        setStatus(`Ditemukan ${scannedRows.length} log, tetapi semuanya terkunci (tidak ada tombol Hapus).`);
      } else {
        setStatus(`Siap menghapus. Pilih log tertentu, pilih duplikat, atau hapus semua (${deletableCount} log tersedia).`);
      }
    }

    renderList();
  }

  function renderList() {
    if (!root) return;

    const listEl = $('delete-list');
    const totalPill = $('delete-total-pill');
    const dupPill = $('delete-dup-pill');
    const dupBtn = $('delete-select-dup-btn');
    const selAllBtn = $('delete-select-all-btn');
    const deselBtn = $('delete-deselect-btn');
    const delSelBtn = $('delete-selected-btn');
    const delAllBtn = $('delete-all-btn');

    const deletableRows = scannedRows.filter((r) => r.canDelete);
    const dupRows = deletableRows.filter((r) => r.isDuplicate);
    const filteredRows = getFilteredRows();

    totalPill.textContent = `${deletableRows.length} dapat dihapus / ${scannedRows.length} log`;
    dupPill.style.display = dupRows.length > 0 ? 'inline-flex' : 'none';
    if (dupRows.length > 0) dupPill.textContent = `${dupRows.length} duplikat`;

    dupBtn.textContent = `Pilih Duplikat (${dupRows.length})`;
    dupBtn.disabled = isRunning || dupRows.length === 0;
    selAllBtn.disabled = isRunning || filteredRows.every((r) => !r.canDelete);
    deselBtn.disabled = isRunning || selectedRowNos.size === 0;

    delSelBtn.textContent = `🗑 Hapus Terpilih (${selectedRowNos.size})`;
    delSelBtn.disabled = isRunning || selectedRowNos.size === 0;

    delAllBtn.textContent = `⚠ Hapus Semua (${deletableRows.length})`;
    delAllBtn.disabled = isRunning || deletableRows.length === 0;

    if (scannedRows.length === 0) {
      listEl.innerHTML =
        '<div class="delete-empty">Tabel logbook tidak ditemukan di halaman ini.<br/>Buka halaman <b>Log Aktivitas Kampus Merdeka</b> lalu tekan <b>↻</b>.</div>';
      return;
    }

    if (filteredRows.length === 0) {
      listEl.innerHTML = '<div class="delete-empty">Tidak ada logbook yang cocok dengan filter pencarian.</div>';
      return;
    }

    listEl.innerHTML = '';
    filteredRows.forEach((row) => {
      const isChecked = row.canDelete && selectedRowNos.has(row.no);
      const item = document.createElement('div');
      item.className = `delete-item${isChecked ? ' selected' : ''}${row.canDelete ? '' : ' locked'}`;
      item.title = `${row.waktu}\n${row.keterangan}\nDosen: ${row.dosen}`;

      const badgeHtml = !row.canDelete
        ? '<span class="badge-locked">Terkunci</span>'
        : row.isDuplicate
          ? '<span class="badge-dup">Duplikat</span>'
          : '';

      item.innerHTML = `
        <input type="checkbox" ${isChecked ? 'checked' : ''} ${!row.canDelete || isRunning ? 'disabled' : ''} />
        <div class="delete-item-body">
          <div class="delete-item-top">
            <span class="delete-item-no">#${row.no}</span>
            <span class="delete-item-date">${escapeHtml(row.waktu)}</span>
            ${badgeHtml}
          </div>
          <div class="delete-item-desc">${escapeHtml(row.keterangan || '(Tanpa keterangan)')}</div>
          <div class="delete-item-sub">${escapeHtml(row.dosen || '-')} · ${escapeHtml(row.media || '-')}</div>
        </div>
      `;

      if (row.canDelete && !isRunning) {
        const checkbox = item.querySelector('input[type="checkbox"]');
        const toggle = (checked) => {
          if (checked) selectedRowNos.add(row.no);
          else selectedRowNos.delete(row.no);
          renderList();
        };
        checkbox.addEventListener('click', (e) => {
          e.stopPropagation();
          toggle(checkbox.checked);
        });
        item.addEventListener('click', () => toggle(!selectedRowNos.has(row.no)));
      }

      listEl.appendChild(item);
    });
  }

  // -------------------------------------------------------------------------
  // Batch Deletion State Machine
  // -------------------------------------------------------------------------

  function clearWatcher() {
    if (typeof activeWatcherCleanup === 'function') {
      activeWatcherCleanup();
      activeWatcherCleanup = null;
    }
  }

  function halt(message) {
    clearWatcher();
    setPageDeleteMode(false);
    chrome.storage.local.remove([STORAGE_KEY], () => {
      setRunningUI(false);
      refreshTable();
      if (message) setStatus(message);
    });
  }

  function dispatchPortalDelete(deleteId) {
    return new Promise((resolve) => {
      const requestId = `del_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
      let settled = false;

      const onDispatched = (event) => {
        const detail = event.detail || {};
        if (detail.requestId !== requestId) return;
        settled = true;
        window.removeEventListener('ipb-logbook:delete-dispatched', onDispatched);
        clearTimeout(timer);
        resolve(detail);
      };

      const timer = setTimeout(() => {
        if (settled) return;
        settled = true;
        window.removeEventListener('ipb-logbook:delete-dispatched', onDispatched);
        resolve({
          ok: false,
          error: 'Bridge halaman tidak merespons. Muat ulang (refresh) halaman Student Portal dan ulangi.',
        });
      }, BRIDGE_TIMEOUT_MS);

      window.addEventListener('ipb-logbook:delete-dispatched', onDispatched);
      window.dispatchEvent(
        new CustomEvent('ipb-logbook:trigger-delete', {
          detail: { id: deleteId, requestId },
        })
      );
    });
  }

  function watchForDeletion(targetRowEl, rowCountBefore) {
    clearWatcher();

    let done = false;
    let lastSwalSig = '';
    let lastSwalClickAt = 0;

    const finish = (removed, customError = '') => {
      if (done) return;
      done = true;
      clearWatcher();

      if (removed) {
        setTimeout(() => {
          chrome.storage.local.get([STORAGE_KEY], (res) => {
            if (res[STORAGE_KEY] && res[STORAGE_KEY].active) runStep();
          });
        }, POST_AJAX_DELAY_MS);
      } else if (customError) {
        halt(`❌ ${customError}`);
      } else {
        const alertInfo = lastPortalAlert ? ` Pesan portal: "${lastPortalAlert}".` : '';
        halt(`❌ Waktu tunggu habis: baris tidak terhapus dari portal.${alertInfo}`);
      }
    };

    const checkState = () => {
      if (done) return;

      // 1) Handle SweetAlert2 confirmation / success / error modals
      const popup = getVisibleSwal2Popup();
      if (popup) {
        const info = inspectSwal2Popup(popup);

        if (info.kind === 'error') {
          const msg = [info.title, info.content].filter(Boolean).join(': ') || 'Portal menampilkan error saat menghapus.';
          finish(false, msg);
          return;
        }

        if ((info.kind === 'confirm' || info.kind === 'success') && info.confirmClickable) {
          const now = Date.now();
          if (info.signature !== lastSwalSig || now - lastSwalClickAt > SWAL_CLICK_COOLDOWN_MS) {
            lastSwalSig = info.signature;
            lastSwalClickAt = now;
            info.confirmBtn.click();
          }
          return;
        }
      }

      // 2) Detect AJAX row removal once any modal has closed
      const detached = targetRowEl && !document.contains(targetRowEl);
      const currentCount = scanPortalLogRows().filter((r) => r.canDelete).length;
      if ((detached || currentCount < rowCountBefore) && !popup) {
        finish(true);
      }
    };

    const observer = new MutationObserver(checkState);
    observer.observe(document.body, { childList: true, subtree: true, attributes: true });

    const pollId = setInterval(checkState, DELETE_POLL_MS);
    const timeoutId = setTimeout(() => finish(false), DELETE_TIMEOUT_MS);

    activeWatcherCleanup = () => {
      observer.disconnect();
      clearInterval(pollId);
      clearTimeout(timeoutId);
    };

    checkState();
  }

  function start(mode) {
    chrome.storage.local.get(['automatorActive', STORAGE_KEY], (res) => {
      if (res.automatorActive) {
        setStatus('⚠️ Hentikan proses Isi Logbook terlebih dahulu sebelum menghapus.');
        return;
      }
      if (res[STORAGE_KEY] && res[STORAGE_KEY].active) return;

      refreshTable();
      const deletableRows = scannedRows.filter((r) => r.canDelete);
      if (deletableRows.length === 0) {
        setStatus('Tidak ada logbook yang dapat dihapus di halaman ini.');
        return;
      }

      let queue = [];
      let totalToDelete = 0;

      if (mode === 'all') {
        totalToDelete = deletableRows.length;
        const ok = confirm(
          `PERINGATAN!\n\nAnda akan menghapus SEMUA (${totalToDelete}) entri logbook pada halaman ini secara permanen dari Student Portal IPB.\n\nTindakan ini tidak dapat dibatalkan. Lanjutkan?`
        );
        if (!ok) return;
      } else {
        const picked = deletableRows
          .filter((r) => selectedRowNos.has(r.no))
          .sort((a, b) => b.no - a.no); // bottom-to-top keeps lower row numbers stable

        if (picked.length === 0) return;

        const previewLines = picked
          .slice()
          .reverse()
          .slice(0, 5)
          .map((r) => `• #${r.no} (${r.waktu})`)
          .join('\n');
        const extra = picked.length > 5 ? `\n...dan ${picked.length - 5} log lainnya` : '';

        const ok = confirm(
          `Hapus ${picked.length} logbook terpilih secara permanen dari Student Portal IPB?\n\n${previewLines}${extra}\n\nTindakan ini tidak dapat dibatalkan. Lanjutkan?`
        );
        if (!ok) return;

        queue = picked.map(toTargetDescriptor);
        totalToDelete = queue.length;
      }

      const state = {
        active: true,
        mode,
        queue,
        inFlight: null,
        deletedCount: 0,
        skippedCount: 0,
        totalToDelete,
      };

      chrome.storage.local.set({ [STORAGE_KEY]: state }, () => {
        selectedRowNos.clear();
        setRunningUI(true);
        setStatus(`Memulai penghapusan ${totalToDelete} log...`);
        runStep();
      });
    });
  }

  function runStep() {
    chrome.storage.local.get([STORAGE_KEY], async (res) => {
      const state = res[STORAGE_KEY];
      if (!state || !state.active) {
        setPageDeleteMode(false);
        return;
      }

      if (callbacks.getPageType() === 'login') {
        halt('⚠️ Sesi login berakhir. Silakan login terlebih dahulu.');
        return;
      }

      const deletableRows = scanPortalLogRows().filter((r) => r.canDelete);

      // 1) Confirm previous in-flight deletion succeeded
      if (state.inFlight) {
        const countDropped = deletableRows.length < state.inFlight.rowCountBefore;
        const targetGone =
          state.mode === 'selected' &&
          state.inFlight.target &&
          !findMatchingRow(deletableRows, state.inFlight.target);

        if (countDropped || targetGone) {
          state.deletedCount += 1;
          state.inFlight = null;
          refreshTable();
        } else {
          const alertInfo = lastPortalAlert ? ` (${lastPortalAlert})` : '';
          halt(`❌ Baris gagal dihapus atau masih ada di tabel${alertInfo}. Proses dihentikan agar tidak berulang.`);
          return;
        }
      }

      // 2) Pick next target row
      let targetRow = null;
      let targetDesc = null;

      if (state.mode === 'all') {
        if (deletableRows.length === 0) {
          halt(`🎉 Selesai! ${state.deletedCount} logbook berhasil dihapus.`);
          return;
        }
        targetRow = deletableRows[deletableRows.length - 1];
        targetDesc = toTargetDescriptor(targetRow);
      } else {
        while (state.queue.length > 0 && !targetRow) {
          const nextTarget = state.queue.shift();
          const found = findMatchingRow(deletableRows, nextTarget);
          if (found) {
            targetRow = found;
            targetDesc = nextTarget;
          } else {
            state.skippedCount += 1;
          }
        }

        if (!targetRow) {
          const skipNote = state.skippedCount > 0 ? ` (${state.skippedCount} dilewati karena sudah tidak ada)` : '';
          halt(`🎉 Selesai! ${state.deletedCount} logbook berhasil dihapus.${skipNote}`);
          return;
        }
      }

      // 3) Save in-flight state BEFORE invoking Delete(id) (page may reload immediately)
      const stepNum = state.deletedCount + 1;
      const totalNum = Math.max(state.totalToDelete, stepNum);
      const rowCountBefore = deletableRows.length;

      state.inFlight = {
        target: targetDesc,
        rowCountBefore,
        startedAt: Date.now(),
      };

      lastPortalAlert = '';
      setPageDeleteMode(true);
      setStatus(`Menghapus [${stepNum}/${totalNum}]: #${targetRow.no} · ${targetRow.waktu}...`);

      chrome.storage.local.set({ [STORAGE_KEY]: state }, async () => {
        await new Promise((r) => setTimeout(r, PRE_DELETE_DELAY_MS));

        chrome.storage.local.get([STORAGE_KEY], async (latest) => {
          if (!latest[STORAGE_KEY] || !latest[STORAGE_KEY].active) {
            setPageDeleteMode(false);
            return;
          }

          const result = await dispatchPortalDelete(targetRow.deleteId);
          if (!result.ok) {
            halt(`❌ Gagal memicu hapus: ${result.error || 'Unknown error'}`);
            return;
          }

          watchForDeletion(targetRow.el, rowCountBefore);
        });
      });
    });
  }

  // -------------------------------------------------------------------------
  // Public API
  // -------------------------------------------------------------------------

  function init(shadowRoot, opts) {
    root = shadowRoot;
    callbacks = Object.assign(callbacks, opts || {});

    $('delete-search').addEventListener('input', renderList);
    $('delete-select-all-btn').addEventListener('click', () => {
      getFilteredRows().forEach((r) => {
        if (r.canDelete) selectedRowNos.add(r.no);
      });
      renderList();
    });
    $('delete-select-dup-btn').addEventListener('click', () => {
      selectedRowNos.clear();
      scannedRows.forEach((r) => {
        if (r.canDelete && r.isDuplicate) selectedRowNos.add(r.no);
      });
      renderList();
    });
    $('delete-deselect-btn').addEventListener('click', () => {
      selectedRowNos.clear();
      renderList();
    });
    $('delete-refresh-btn').addEventListener('click', refreshTable);
    $('delete-selected-btn').addEventListener('click', () => start('selected'));
    $('delete-all-btn').addEventListener('click', () => start('all'));
    $('delete-stop-btn').addEventListener('click', () => halt('⏸ Penghapusan dihentikan oleh pengguna.'));

    refreshTable();
  }

  function resumeIfActive(deleteState) {
    if (!deleteState || !deleteState.active) return false;
    callbacks.onActivateDeleteTab();
    setRunningUI(true);
    runStep();
    return true;
  }

  function reset() {
    clearWatcher();
    setPageDeleteMode(false);
    selectedRowNos.clear();
    setRunningUI(false);
    refreshTable();
  }

  window.IPBLogbookDelete = {
    init,
    refreshTable,
    resumeIfActive,
    reset,
    scanPortalLogRows,
    getVisibleSwal2Popup,
    inspectSwal2Popup,
    // Exposed for unit testing / diagnostics
    _internals: {
      scanPortalLogRows,
      matchesTarget,
      findMatchingRow,
      inspectSwal2Popup,
    },
  };
})();
