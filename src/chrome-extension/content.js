// IndexedDB File Storage Utilities
const DB_NAME = 'IPBLogbookCompanionDB';
const STORE_NAME = 'proof_files';

function openDB() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, 1);
    request.onupgradeneeded = (e) => {
      const db = e.target.result;
      if (!db.objectStoreNames.contains(STORE_NAME)) {
        db.createObjectStore(STORE_NAME);
      }
    };
    request.onsuccess = (e) => resolve(e.target.result);
    request.onerror = (e) => reject(e.target.error);
  });
}

// Run one request against the proof-file store, resolving with its result
async function idb(mode, makeRequest) {
  const db = await openDB();
  return new Promise((resolve, reject) => {
    const req = makeRequest(db.transaction(STORE_NAME, mode).objectStore(STORE_NAME));
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}
const saveFileToDB = (name, file) => idb('readwrite', store => store.put(file, name));
const getFileFromDB = (name) => idb('readonly', store => store.get(name));
const clearDB = () => idb('readwrite', store => store.clear());

function proofName(value) {
  return String(value ?? '').trim().split(/[\\/]/).pop();
}

function parseDate(value) {
  const match = String(value).trim().match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/);
  if (!match) return null;
  const [, day, month, year] = match.map(Number);
  const date = new Date(year, month - 1, day);
  return date.getDate() === day && date.getMonth() === month - 1 ? date : null;
}

function timeInMinutes(value) {
  const match = String(value).trim().match(/^([01]?\d|2[0-3]):([0-5]\d)$/);
  return match ? Number(match[1]) * 60 + Number(match[2]) : NaN;
}

function summarizeQueue(queue) {
  let first, last;
  let minutes = 0;
  let validDates = true;
  for (const row of queue) {
    const date = parseDate(row.tanggal);
    if (date) {
      if (!first || date < first) first = date;
      if (!last || date > last) last = date;
    } else {
      validDates = false;
    }
    const duration = timeInMinutes(row.selesai) - timeInMinutes(row.mulai);
    minutes += duration > 0 ? duration : NaN;
  }

  const dates = new Intl.DateTimeFormat('id-ID', { dateStyle: 'medium' });
  const range = validDates ? dates.formatRange(first, last) : 'Periksa tanggal';
  let total = 'Periksa jam kegiatan';
  if (Number.isFinite(minutes)) {
    total = Math.floor(minutes / 60) + ' jam';
    if (minutes % 60) total += ' ' + minutes % 60 + ' menit';
  }
  return [queue.length + ' kegiatan', total, range];
}

async function readLogbook(file) {
  if (!/\.xlsx$/i.test(file.name)) {
    return Papa.parse(await file.text(), {
      header: true, skipEmptyLines: 'greedy',
      transformHeader: h => h.trim().toLowerCase()
    }).data;
  }
  const [header, ...rows] = await readXlsxFile(file);
  if (!header) return [];
  const keys = header.map(cell => String(cell ?? '').trim().toLowerCase());
  return rows.map(row => Object.fromEntries(keys.map((key, i) => {
    let value = row[i];
    const time = key === 'mulai' || key === 'selesai';
    if (time && typeof value === 'number' && value >= 0 && value < 1) {
      value = new Date(Math.round(value * 86400000));
    }
    if (value instanceof Date) {
      const iso = value.toISOString();
      value = time ? iso.slice(11, 16) : iso.slice(0, 10).split('-').reverse().join('/');
    }
    return [key, String(value ?? '').trim()];
  })));
}

// Trigger CSV Template Download
function downloadCSVTemplate() {
  const headers = '"tanggal","mulai","selesai","keterangan","file","tipe","lokasi","berita","dosen"\n';
  const sampleRow = '"04/02/2026","15:00","16:00","Diskusi project dan pembagian jobdesk","bukti_04_02_2026.png","offline","SC IPB","kegiatan",""\n';

  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([headers + sampleRow], { type: 'text/csv;charset=utf-8;' }));
  link.download = 'data_logbook_template.csv';
  link.click();
}

// Portal inputs are found by placeholder, case-insensitively (like Playwright's get_by_placeholder)
function byPlaceholder(text, selector = 'input, textarea') {
  return Array.from(document.querySelectorAll(selector))
    .find(el => (el.getAttribute('placeholder') || '').toLowerCase().includes(text));
}

function fillByPlaceholder(text, value, selector) {
  const el = byPlaceholder(text, selector);
  if (!el) return;
  el.value = value;
  el.dispatchEvent(new Event('input', { bubbles: true }));
  el.dispatchEvent(new Event('change', { bubbles: true }));
}

const hasDateInput = () => Boolean(byPlaceholder('tanggal', 'input'));

const SAVE_TIMEOUT_MS = 60000;
const TABLE_TIMEOUT_MS = 10000;
const SAVE_DELAY_MS = 1000;
const sleep = (ms) => new Promise(r => setTimeout(r, ms));
const currentUrl = () => location.origin + location.pathname + location.search;
const countPortalLogs = () => window.IPBLogbookDelete.scanPortalLogRows().length;

// Check current page type based on URL
function getPageType() {
  const url = window.location.href;
  if (url.includes('Account/Login')) {
    return 'login';
  }

  // Check Logbook pages first to avoid partial string matching conflict with AktivitasKampusMerdeka
  if (url.includes('LogAktivitasKampusMerdeka') || url.includes('LogBookAktivitas')) {
    if (url.includes('Create') || url.includes('Edit') || hasDateInput()) {
      return 'form';
    }
    return 'log_list';
  }

  if (url.includes('AktivitasKampusMerdeka')) {
    return 'aktivitas';
  }

  // Safe fallback if we see the Tanggal input
  if (hasDateInput()) {
    return 'form';
  }
  return 'other';
}

// Injected UI Setup using Shadow DOM
let shadowRoot = null;
function injectUI() {
  // Prevent duplicate insertion
  if (document.getElementById('ipb-logbook-extension-root')) return;

  const container = document.createElement('div');
  container.id = 'ipb-logbook-extension-root';
  document.body.appendChild(container);

  shadowRoot = container.attachShadow({ mode: 'open' });

  const style = document.createElement('style');
  style.textContent = `
    :host {
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
      font-size: 14px;
      color: #334155;
    }

    /* FAB (Floating Action Button) - IPB Blue Theme */
    .fab {
      position: fixed;
      top: 24px;
      right: 24px;
      width: 56px;
      height: 56px;
      border-radius: 50%;
      background: #003882;
      box-shadow: 0 4px 12px rgba(0, 56, 130, 0.25);
      display: flex;
      align-items: center;
      justify-content: center;
      cursor: pointer;
      z-index: 99999;
      transition: all 0.2s ease-in-out;
      border: 1px solid rgba(255, 255, 255, 0.1);
    }

    .fab:hover {
      background: #002659;
      transform: scale(1.05);
    }

    .fab svg {
      width: 24px;
      height: 24px;
      fill: none;
      stroke: #ffffff;
      stroke-width: 2;
      stroke-linecap: round;
      stroke-linejoin: round;
    }

    /* Main Panel Card - Minimalist White Theme */
    .panel {
      position: fixed;
      top: 96px;
      right: 24px;
      width: 390px;
      max-height: 585px;
      background: #ffffff;
      border: 1px solid #cbd5e1;
      border-radius: 8px;
      box-shadow: 0 4px 20px rgba(0, 0, 0, 0.08);
      z-index: 99999;
      display: flex;
      flex-direction: column;
      overflow: hidden;
      transition: all 0.3s cubic-bezier(0.16, 1, 0.3, 1);
      transform-origin: top right;
      transform: scale(0);
      opacity: 0;
      pointer-events: none;
    }

    .panel.show {
      transform: scale(1);
      opacity: 1;
      pointer-events: auto;
    }

    /* Header - IPB Colors */
    .header {
      padding: 14px 20px;
      background: #f8fafc;
      border-bottom: 1px solid #cbd5e1;
      display: flex;
      align-items: center;
      justify-content: space-between;
    }

    .title {
      font-weight: 700;
      font-size: 15px;
      color: #003882;
      margin: 0;
    }

    .close-btn {
      background: transparent;
      border: none;
      color: #64748b;
      cursor: pointer;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 6px;
      border-radius: 50%;
      transition: all 0.2s;
    }

    .close-btn:hover {
      background: #e2e8f0;
      color: #0f172a;
    }

    /* Tab Bar */
    .tab-bar {
      display: flex;
      background: #f8fafc;
      border-bottom: 1px solid #cbd5e1;
      padding: 0 12px;
      gap: 4px;
    }

    .tab-btn {
      flex: 1;
      background: transparent;
      border: none;
      border-bottom: 2px solid transparent;
      padding: 10px 8px;
      font-family: inherit;
      font-size: 12px;
      font-weight: 600;
      color: #64748b;
      cursor: pointer;
      transition: all 0.2s;
    }

    .tab-btn:hover {
      color: #003882;
    }

    .tab-btn.active {
      color: #003882;
      border-bottom-color: #003882;
    }

    .tab-pane {
      display: flex;
      flex-direction: column;
      gap: 14px;
    }

    .tab-pane.hidden {
      display: none;
    }

    /* Delete Tab UI */
    .delete-meta {
      display: flex;
      align-items: center;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 6px;
      font-size: 11px;
      color: #475569;
    }

    .meta-pill {
      display: inline-flex;
      align-items: center;
      gap: 4px;
      padding: 2px 8px;
      border-radius: 999px;
      background: #f1f5f9;
      color: #334155;
      font-weight: 600;
      font-size: 11px;
    }

    .meta-pill.warn {
      background: #fef3c7;
      color: #b45309;
    }

    .delete-toolbar {
      display: flex;
      gap: 6px;
      flex-wrap: wrap;
    }

    .btn-sm {
      padding: 5px 8px;
      font-size: 11px;
      border-radius: 5px;
      flex: initial;
    }

    .btn-danger-solid {
      background: #dc2626;
      color: #ffffff;
    }

    .btn-danger-solid:hover {
      background: #b91c1c;
    }

    .delete-list {
      max-height: 215px;
      overflow-y: auto;
      border: 1px solid #e2e8f0;
      border-radius: 8px;
      background: #f8fafc;
    }

    .delete-empty {
      padding: 18px 12px;
      text-align: center;
      font-size: 12px;
      color: #64748b;
      line-height: 1.5;
    }

    .delete-item {
      display: flex;
      align-items: flex-start;
      gap: 8px;
      padding: 8px 10px;
      border-bottom: 1px solid #e2e8f0;
      background: #ffffff;
      cursor: pointer;
      transition: background 0.15s;
    }

    .delete-item:last-child {
      border-bottom: none;
    }

    .delete-item:hover {
      background: #f8fafc;
    }

    .delete-item.selected {
      background: #fef2f2;
    }

    .delete-item.locked {
      opacity: 0.55;
      cursor: not-allowed;
      background: #f8fafc;
    }

    .delete-item input[type="checkbox"] {
      margin-top: 2px;
      accent-color: #dc2626;
      cursor: pointer;
      flex-shrink: 0;
    }

    .delete-item-body {
      flex: 1;
      min-width: 0;
      display: flex;
      flex-direction: column;
      gap: 2px;
    }

    .delete-item-top {
      display: flex;
      align-items: center;
      gap: 5px;
      font-size: 11px;
      font-weight: 600;
      color: #0f172a;
    }

    .delete-item-no {
      color: #003882;
      flex-shrink: 0;
    }

    .delete-item-date {
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
      flex: 1;
    }

    .delete-item-desc {
      font-size: 11px;
      color: #334155;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }

    .delete-item-sub {
      font-size: 10px;
      color: #64748b;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }

    .badge-dup {
      background: #fef3c7;
      color: #b45309;
      padding: 1px 5px;
      border-radius: 4px;
      font-size: 9px;
      font-weight: 700;
      text-transform: uppercase;
      flex-shrink: 0;
    }

    .badge-locked {
      background: #e2e8f0;
      color: #475569;
      padding: 1px 5px;
      border-radius: 4px;
      font-size: 9px;
      font-weight: 700;
      text-transform: uppercase;
      flex-shrink: 0;
    }

    .status-banner.deleting {
      background: #fef2f2;
      border-color: rgba(220, 38, 38, 0.25);
      color: #991b1b;
    }

    .deleting .pulse-dot {
      background-color: #dc2626;
      animation: pulse-danger 1.5s infinite;
    }

    @keyframes pulse-danger {
      0% { transform: scale(0.95); box-shadow: 0 0 0 0 rgba(220, 38, 38, 0.7); }
      70% { transform: scale(1); box-shadow: 0 0 0 8px rgba(220, 38, 38, 0); }
      100% { transform: scale(0.95); box-shadow: 0 0 0 0 rgba(220, 38, 38, 0); }
    }

    /* Content Area */
    .content {
      padding: 20px;
      overflow-y: auto;
      flex: 1;
      display: flex;
      flex-direction: column;
      gap: 14px;
      background: #ffffff;
    }

    .section-title {
      font-size: 11px;
      text-transform: uppercase;
      letter-spacing: 0.08em;
      color: #003882;
      font-weight: 700;
      margin-bottom: 4px;
      border-bottom: 1px solid #f1f5f9;
      padding-bottom: 4px;
    }

    .form-group {
      display: flex;
      flex-direction: column;
      gap: 6px;
    }

    .form-group label {
      font-size: 12px;
      font-weight: 600;
      color: #475569;
    }

    input[type="text"], input[type="password"], input[type="file"] {
      background: #ffffff;
      border: 1px solid #cbd5e1;
      border-radius: 6px;
      padding: 8px 12px;
      color: #0f172a;
      font-family: inherit;
      font-size: 13px;
      transition: all 0.2s;
    }

    input[type="text"]:focus, input[type="password"]:focus {
      outline: none;
      border-color: #003882;
      background: #ffffff;
      box-shadow: 0 0 0 2px rgba(0, 56, 130, 0.15);
    }

    /* Custom File Input styling */
    .file-input-wrapper {
      position: relative;
      display: flex;
      flex-direction: column;
      gap: 8px;
    }

    .file-btn {
      background: #f8fafc;
      border: 1px dashed #cbd5e1;
      border-radius: 6px;
      padding: 10px;
      text-align: center;
      cursor: pointer;
      font-size: 12px;
      color: #475569;
      transition: all 0.2s;
      font-weight: 500;
    }

    .file-btn:hover {
      background: rgba(0, 56, 130, 0.04);
      border-color: #003882;
      color: #003882;
    }

    /* Control Buttons */
    .btn-row {
      display: flex;
      gap: 8px;
      margin-top: 5px;
    }

    .btn {
      flex: 1;
      padding: 9px 14px;
      border-radius: 6px;
      font-weight: 600;
      font-size: 13px;
      cursor: pointer;
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 6px;
      transition: all 0.2s;
      border: none;
      font-family: inherit;
    }

    .btn-primary {
      background: #003882;
      color: #ffffff;
    }

    .btn-primary:hover {
      background: #002659;
    }

    .btn-danger {
      background: rgba(239, 68, 68, 0.08);
      color: #ef4444;
      border: 1px solid rgba(239, 68, 68, 0.2);
    }

    .btn-danger:hover {
      background: rgba(239, 68, 68, 0.15);
    }

    .btn-secondary {
      background: #f1f5f9;
      color: #334155;
      border: 1px solid #cbd5e1;
    }

    .btn-secondary:hover {
      background: #e2e8f0;
    }

    .btn-link {
      background: #fdf6e2;
      color: #b37700;
      border: 1px solid #f5e4b2;
    }

    .btn-link:hover {
      background: #fbeed0;
    }

    .btn:disabled {
      opacity: 0.5;
      cursor: not-allowed;
      transform: none !important;
      box-shadow: none !important;
    }

    .logbook-summary {
      padding: 12px;
      margin-bottom: 10px;
      border: 1px solid #dbe5f1;
      border-radius: 8px;
      font-size: 12px;
      color: #475569;
    }

    #summary-stats {
      display: flex;
      justify-content: space-between;
      gap: 8px;
      color: #003882;
      font-size: 14px;
      margin-bottom: 4px;
    }

    #proof-progress:not([hidden]) {
      display: block;
      width: 100%;
      height: 8px;
      margin: 10px 0 4px;
      accent-color: #047857;
    }

    #missing-proofs {
      color: #92400e;
      background: #fffbeb;
      border-radius: 5px;
      padding: 6px 8px;
      margin-top: 8px;
      line-height: 1.6;
      overflow-wrap: anywhere;
      max-height: 96px;
      overflow-y: auto;
    }

    #missing-proofs:empty { display: none; }

    /* Queue Preview list */
    .queue-container {
      max-height: 120px;
      overflow-y: auto;
      border: 1px solid #e2e8f0;
      border-radius: 8px;
      background: #f8fafc;
    }

    .queue-item {
      padding: 6px 10px;
      border-bottom: 1px solid #f1f5f9;
      display: flex;
      align-items: center;
      justify-content: space-between;
      font-size: 11px;
      gap: 10px;
      color: #334155;
    }

    .queue-item:last-child {
      border-bottom: none;
    }

    .queue-item-info {
      flex: 1;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }

    .queue-item-date {
      color: #64748b;
      margin-right: 4px;
      font-weight: 600;
    }

    .status-badge {
      padding: 1px 5px;
      border-radius: 4px;
      font-size: 9px;
      font-weight: 700;
      text-transform: uppercase;
    }

    .status-pending { background: #e2e8f0; color: #475569; }
    .status-filling { background: rgba(0, 76, 151, 0.1); color: #004c97; }
    .status-success { background: #d1fae5; color: #065f46; }
    .status-failed { background: #fee2e2; color: #991b1b; }

    /* Status banner */
    .status-banner {
      background: rgba(0, 76, 151, 0.04);
      border: 1px solid rgba(0, 76, 151, 0.1);
      border-radius: 8px;
      padding: 8px 12px;
      font-size: 12px;
      line-height: 1.4;
      display: flex;
      align-items: center;
      gap: 10px;
      color: #334155;
    }

    .status-banner.running {
      background: #ecfdf5;
      border-color: rgba(16, 185, 129, 0.2);
      color: #065f46;
    }

    .pulse-dot {
      width: 8px;
      height: 8px;
      background-color: #004c97;
      border-radius: 50%;
    }

    .running .pulse-dot {
      background-color: #10b981;
      animation: pulse 1.5s infinite;
    }

    @keyframes pulse {
      0% { transform: scale(0.95); box-shadow: 0 0 0 0 rgba(16, 185, 129, 0.7); }
      70% { transform: scale(1); box-shadow: 0 0 0 8px rgba(16, 185, 129, 0); }
      100% { transform: scale(0.95); box-shadow: 0 0 0 0 rgba(16, 185, 129, 0); }
    }

    .status-banner-text {
      flex: 1;
    }

    /* Small Footer */
    .footer {
      padding: 10px 20px;
      text-align: center;
      font-size: 11px;
      color: #64748b;
      border-top: 1px solid #e2e8f0;
      background: #f8fafc;
    }

    /* Scrollbar */
    ::-webkit-scrollbar {
      width: 6px;
    }
    ::-webkit-scrollbar-track {
      background: transparent;
    }
    ::-webkit-scrollbar-thumb {
      background: rgba(0, 0, 0, 0.1);
      border-radius: 3px;
    }
    ::-webkit-scrollbar-thumb:hover {
      background: rgba(0, 0, 0, 0.2);
    }
  `;

  const fab = document.createElement('div');
  fab.className = 'fab';
  fab.innerHTML = `
    <svg viewBox="0 0 24 24">
      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path>
      <polyline points="14 2 14 8 20 8"></polyline>
      <line x1="16" y1="13" x2="8" y2="13"></line>
      <line x1="16" y1="17" x2="8" y2="17"></line>
      <polyline points="10 9 9 9 8 9"></polyline>
    </svg>
  `;

  const panel = document.createElement('div');
  panel.className = 'panel';
  panel.innerHTML = `
    <div class="header">
      <h3 class="title">IPB Logbook Companion</h3>
      <button class="close-btn" id="close-panel-btn">
        <svg style="width:16px;height:16px" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
          <line x1="18" y1="6" x2="6" y2="18"></line>
          <line x1="6" y1="6" x2="18" y2="18"></line>
        </svg>
      </button>
    </div>

    <div class="tab-bar">
      <button class="tab-btn active" id="tab-btn-fill" data-tab="fill">📝 Isi Logbook</button>
      <button class="tab-btn" id="tab-btn-delete" data-tab="delete">🗑 Hapus Log</button>
    </div>

    <div class="content">
      <div class="tab-pane" id="tab-fill">
      <div class="status-banner" id="status-banner">
        <div class="pulse-dot"></div>
        <div class="status-banner-text" id="status-text">Siap melakukan otomasi. Unggah CSV/XLSX dan bukti untuk memulai.</div>
      </div>



      <div class="form-group">
        <div class="section-title">Parameter Logbook</div>
        <label for="dosen-input">Dosen Penggerak (pisahkan dengan ; jika lebih dari satu)</label>
        <input type="text" id="dosen-input" placeholder="Jeffrey Einstein, S.Komp., Ph.D." />
      </div>

      <div class="btn-row">
        <div class="form-group" style="flex:1">
          <label for="row-input">Nomor Baris</label>
          <input type="text" id="row-input" placeholder="1" />
        </div>
        <div class="form-group" style="flex:2">
          <label for="semester-input">Semester</label>
          <input type="text" id="semester-input" placeholder="2026/2027 Semester Genap" />
        </div>
      </div>

      <div class="form-group">
        <div class="section-title">Sumber Data & Templat</div>

        <div class="btn-row">
          <button class="btn btn-link" id="template-btn" style="flex:1">⬇ Unduh Template CSV</button>
        </div>

        <div class="file-input-wrapper">
          <div class="file-btn" id="csv-btn">📁 Unggah Logbook (CSV/XLSX)</div>
          <input type="file" id="csv-file" accept=".csv,.xlsx" style="display:none" />
        </div>

        <div class="file-input-wrapper">
          <button type="button" class="file-btn" id="folder-btn">📁 Pilih folder bukti</button>
          <input type="file" id="proof-folder" webkitdirectory style="display:none" />
          <small>Semua JPG, PNG dan PDF langsung di folder ini akan mengganti bukti lama di browser. Isi kolom file dengan nama saja, misalnya rapat.jpg.</small>
        </div>
        <div class="file-input-wrapper">
          <div class="file-btn" id="proof-btn">🖼 Pilih Berkas Bukti</div>
          <input type="file" id="proof-files" multiple accept="image/*,application/pdf" style="display:none" />
        </div>
        <div id="file-count" style="font-size:11px;color:#64748b;margin-top:-4px">0 berkas bukti tersimpan di memori</div>
      </div>

      <div class="form-group" id="queue-section" style="display:none">
        <div class="logbook-summary" aria-live="polite">
          <div id="summary-stats"><strong id="entry-count"></strong><strong id="total-time"></strong></div>
          <div id="date-range"></div>
          <progress id="proof-progress" aria-labelledby="proof-status"></progress>
          <div id="proof-status"></div>
          <div id="missing-proofs"></div>
        </div>
        <div class="section-title" id="queue-title">Antrean Logbook (0 baris)</div>
        <div class="queue-container" id="queue-list"></div>
      </div>

      <div class="btn-row">
        <button class="btn btn-primary" id="start-btn" disabled>▶ Mulai Pengisian</button>
        <button class="btn btn-secondary" id="reset-btn">Atur Ulang</button>
      </div>
      </div>

      <div class="tab-pane hidden" id="tab-delete">
        <div class="status-banner" id="delete-status-banner">
          <div class="pulse-dot"></div>
          <div class="status-banner-text" id="delete-status-text">Buka halaman daftar logbook untuk memilih entri yang ingin dihapus.</div>
        </div>

        <div class="delete-meta" id="delete-meta">
          <span class="meta-pill" id="delete-total-pill">0 log ditemukan</span>
          <span class="meta-pill warn" id="delete-dup-pill" style="display:none">0 duplikat</span>
        </div>

        <div class="form-group">
          <input type="text" id="delete-search" placeholder="Filter tanggal, keterangan, lokasi, atau dosen..." />
        </div>

        <div class="delete-toolbar">
          <button class="btn btn-secondary btn-sm" id="delete-select-all-btn">Pilih Semua</button>
          <button class="btn btn-link btn-sm" id="delete-select-dup-btn" disabled>Pilih Duplikat (0)</button>
          <button class="btn btn-secondary btn-sm" id="delete-deselect-btn">Batal Pilih</button>
          <button class="btn btn-secondary btn-sm" id="delete-refresh-btn" title="Muat ulang daftar dari tabel halaman">↻</button>
        </div>

        <div class="delete-list" id="delete-list">
          <div class="delete-empty">Belum ada data logbook terdeteksi di halaman ini.</div>
        </div>

        <div class="btn-row" id="delete-action-row">
          <button class="btn btn-danger-solid" id="delete-selected-btn" disabled>🗑 Hapus Terpilih (0)</button>
          <button class="btn btn-danger" id="delete-all-btn" disabled>⚠ Hapus Semua (0)</button>
        </div>

        <div class="btn-row" id="delete-stop-row" style="display:none">
          <button class="btn btn-danger-solid" id="delete-stop-btn">⏸ Hentikan Penghapusan</button>
        </div>
      </div>
    </div>

    <div class="footer">
      IPB Auto Logbook Companion v${chrome.runtime.getManifest().version}
    </div>
  `;

  shadowRoot.appendChild(style);
  shadowRoot.appendChild(fab);
  shadowRoot.appendChild(panel);

  // Wire up UI toggles
  fab.addEventListener('click', () => {
    const willShow = !panel.classList.contains('show');
    panel.classList.toggle('show');
    if (willShow && activeTab === 'delete' && window.IPBLogbookDelete) {
      window.IPBLogbookDelete.refreshTable();
    }
  });

  shadowRoot.getElementById('close-panel-btn').addEventListener('click', () => {
    panel.classList.remove('show');
  });

  // Tab switching & Delete Manager initialization
  shadowRoot.getElementById('tab-btn-fill').addEventListener('click', () => switchTab('fill'));
  shadowRoot.getElementById('tab-btn-delete').addEventListener('click', () => switchTab('delete'));

  if (window.IPBLogbookDelete) {
    window.IPBLogbookDelete.init(shadowRoot, {
      getPageType,
      onActivateDeleteTab: () => {
        switchTab('delete');
        panel.classList.add('show');
      },
    });
  }

  // Bind input elements, buttons and file pickers
  const csvBtn = shadowRoot.getElementById('csv-btn');
  const csvFileInput = shadowRoot.getElementById('csv-file');
  const proofBtn = shadowRoot.getElementById('proof-btn');
  const proofFilesInput = shadowRoot.getElementById('proof-files');
  const startBtn = shadowRoot.getElementById('start-btn');
  const resetBtn = shadowRoot.getElementById('reset-btn');
  const templateBtn = shadowRoot.getElementById('template-btn');

  const dosenInput = shadowRoot.getElementById('dosen-input');
  const rowInput = shadowRoot.getElementById('row-input');
  const semesterInput = shadowRoot.getElementById('semester-input');

  csvBtn.addEventListener('click', () => csvFileInput.click());
  proofBtn.addEventListener('click', () => proofFilesInput.click());
  templateBtn.addEventListener('click', downloadCSVTemplate);

  let previewQueue = [];
  let proofNames = new Set();

  function showSummary(queue) {
    previewQueue = queue;
    const [count, total, range] = summarizeQueue(queue);
    shadowRoot.getElementById('entry-count').textContent = count;
    shadowRoot.getElementById('total-time').textContent = total;
    shadowRoot.getElementById('date-range').textContent = range;
    showProofCoverage();
  }

  function showProofCoverage() {
    if (!previewQueue.length) return;
    const missing = shadowRoot.getElementById('missing-proofs');
    missing.replaceChildren();
    const progress = shadowRoot.getElementById('proof-progress');
    const status = shadowRoot.getElementById('proof-status');
    progress.hidden = !proofNames;
    if (!proofNames) {
      status.textContent = 'Bukti belum dapat diperiksa';
      return;
    }
    previewQueue.forEach((row, index) => {
      const name = proofName(row.file);
      if (name && proofNames.has(name)) return;
      const line = document.createElement('div');
      line.textContent = 'Baris ' + (index + 1) + ' · ' + (name || 'Kolom file kosong');
      missing.appendChild(line);
    });
    progress.max = previewQueue.length;
    progress.value = previewQueue.length - missing.childElementCount;
    status.textContent =
      progress.value + ' dari ' + progress.max + ' kegiatan memiliki bukti';
    if (missing.childElementCount) {
      const heading = document.createElement('strong');
      heading.textContent = 'Bukti belum ditemukan';
      missing.prepend(heading);
    }
  }

  async function refreshProofs(folder = '') {
    try {
      proofNames = new Set(await idb('readonly', store => store.getAllKeys()));
    } catch (err) {
      proofNames = null;
      shadowRoot.getElementById('file-count').textContent = 'Gagal membaca berkas bukti.';
      showProofCoverage();
      return;
    }
    const source = folder ? ' dari ' + folder : ' tersimpan di memori peramban';
    shadowRoot.getElementById('file-count').textContent = proofNames.size + ' berkas bukti' + source;
    if (proofNames.size) proofBtn.textContent = '🖼 Tambah berkas bukti';
    showProofCoverage();
  }

  // Storage sync on inputs
  dosenInput.addEventListener('input', (e) => {
    chrome.storage.local.set({ dosen: e.target.value });
    checkReadyState();
  });
  rowInput.addEventListener('input', (e) => {
    chrome.storage.local.set({ rowNumber: e.target.value });
  });
  semesterInput.addEventListener('input', (e) => {
    chrome.storage.local.set({ semester: e.target.value });
  });

  csvFileInput.addEventListener('change', async () => {
    const file = csvFileInput.files[0];
    if (!file) return;
    csvFileInput.value = '';
    try {
      const parsed = await readLogbook(file);
      if (!parsed.length || !['tanggal', 'mulai', 'selesai', 'keterangan', 'file'].every(k => Object.hasOwn(parsed[0], k))) {
        throw new Error('Data kosong atau header tidak lengkap.');
      }
      await chrome.storage.local.set({queue: parsed, currentIndex: 0, saving: null, csvFileName: file.name});
      csvBtn.textContent = `📄 ${file.name}`;
      csvBtn.style.borderColor = '#3b82f6';
      csvBtn.style.color = '#3b82f6';
      renderQueue(parsed, 0, false);
      showSummary(parsed);
      checkReadyState();
    } catch (err) {
      alert('Gagal membaca logbook: ' + err.message);
    }
  });

  const folderInput = shadowRoot.getElementById('proof-folder');
  shadowRoot.getElementById('folder-btn').onclick = () => folderInput.click();
  folderInput.onchange = async () => {
    const files = Array.from(folderInput.files).filter(file =>
      file.webkitRelativePath.split('/').length === 2 && /\.(pdf|png|jpe?g)$/i.test(file.name)
    );
    folderInput.value = '';
    if (!files.length) return alert('Pilih folder yang langsung berisi bukti PDF, PNG, atau JPG.');
    try {
      const db = await openDB();
      // Replace proofs atomically so a missing name cannot reuse an old file.
      const tx = db.transaction(STORE_NAME, 'readwrite');
      const store = tx.objectStore(STORE_NAME);
      store.clear();
      for (const file of files) store.put(file, file.name);
      tx.oncomplete = () => refreshProofs(files[0].webkitRelativePath.split('/')[0]);
      tx.onabort = () => alert('Gagal menyimpan folder bukti.');
    } catch (err) {
      alert('Gagal membaca folder: ' + err.message);
    }
  };

  // Proof files picker change event
  proofFilesInput.addEventListener('change', async (e) => {
    const files = e.target.files;
    if (files.length === 0) return;

    const selected = Array.from(files);
    proofFilesInput.value = '';
    for (const file of selected) {
      try {
        await saveFileToDB(file.name, file);
      } catch (err) {
        console.error('Gagal menyimpan berkas ' + file.name, err);
      }
    }
    await refreshProofs();
  });

  // Start Button Event
  startBtn.addEventListener('click', () => {
    chrome.storage.local.get(['automatorActive', 'deleteState', 'currentIndex'], (res) => {
      if (res.deleteState && res.deleteState.active) {
        updateStatusText('⚠️ Hentikan proses Hapus Log terlebih dahulu sebelum memulai pengisian.');
        return;
      }
      if (res.automatorActive) {
        // Stop Automation
        chrome.storage.local.set({ automatorActive: false }, () => {
          setAutomatingUI(false);
          renderQueue(previewQueue, res.currentIndex || 0, false);
          updateStatusText('Otomasi dijeda.');
        });
      } else {
        // Start Automation
        // Forget the open logbook so the row is matched again through Aktivitas
        chrome.storage.local.set({ automatorActive: true, logbook: '' }, () => {
          setAutomatingUI(true);
          renderQueue(previewQueue, res.currentIndex || 0);
          updateStatusText('Otomasi dimulai. Mengalihkan/mengisi formulir...');
          runAutomationStep();
        });
      }
    });
  });

  // Reset Button Event
  resetBtn.addEventListener('click', () => {
    if (confirm('Apakah Anda yakin ingin mengatur ulang semua konfigurasi dan berkas yang telah dimuat?')) {
      chrome.storage.local.clear(() => {
        clearDB().then(() => {
          previewQueue = [];
          proofNames = new Set();
          // Reset UI elements
          dosenInput.value = '';
          rowInput.value = '';
          semesterInput.value = '';
          csvBtn.textContent = '📁 Unggah Logbook (CSV/XLSX)';
          csvBtn.style.borderColor = '';
          csvBtn.style.color = '';
          proofBtn.textContent = '🖼 Pilih Berkas Bukti';
          proofBtn.style.borderColor = '';
          proofBtn.style.color = '';
          shadowRoot.getElementById('file-count').textContent = '0 berkas bukti tersimpan di memori';
          shadowRoot.getElementById('queue-section').style.display = 'none';
          startBtn.disabled = true;
          startBtn.textContent = '▶ Mulai Pengisian';
          setAutomatingUI(false);
          if (window.IPBLogbookDelete) window.IPBLogbookDelete.reset();
          updateStatusText('Siap melakukan otomasi. Unggah CSV/XLSX dan bukti untuk memulai.');
        });
      });
    }
  });

  // Restore State on Load
  chrome.storage.local.get([
    'dosen', 'rowNumber', 'semester', 'queue', 'currentIndex', 'automatorActive', 'csvFileName', 'deleteState'
  ], (res) => {
    if (res.dosen) dosenInput.value = res.dosen;
    if (res.rowNumber) rowInput.value = res.rowNumber;
    if (res.semester) semesterInput.value = res.semester;
    if (res.csvFileName) {
      csvBtn.textContent = `📄 ${res.csvFileName}`;
      csvBtn.style.borderColor = '#3b82f6';
      csvBtn.style.color = '#3b82f6';
    }
    if (res.queue?.length) {
      renderQueue(res.queue, res.currentIndex || 0, res.automatorActive === true);
      showSummary(res.queue);
    }
    refreshProofs();
    checkReadyState();

    const resumedDelete = window.IPBLogbookDelete && window.IPBLogbookDelete.resumeIfActive(res.deleteState);
    if (!resumedDelete && res.automatorActive) {
      switchTab('fill');
      setAutomatingUI(true);
      panel.classList.add('show');
      runAutomationStep();
    }
  });
}

function checkReadyState() {
  const dosen = shadowRoot.getElementById('dosen-input').value.trim();
  const startBtn = shadowRoot.getElementById('start-btn');

  chrome.storage.local.get(['queue'], (res) => {
    if (dosen && res.queue && res.queue.length > 0) {
      startBtn.disabled = false;
    } else {
      startBtn.disabled = true;
    }
  });
}

function setAutomatingUI(active) {
  const startBtn = shadowRoot.getElementById('start-btn');
  const banner = shadowRoot.getElementById('status-banner');
  const fab = shadowRoot.querySelector('.fab');

  if (active) {
    startBtn.textContent = '⏸ Jeda Pengisian';
    startBtn.classList.remove('btn-primary');
    startBtn.classList.add('btn-danger');
    banner.classList.add('running');
    fab.classList.add('active-glow');
  } else {
    startBtn.textContent = '▶ Mulai Pengisian';
    startBtn.classList.remove('btn-danger');
    startBtn.classList.add('btn-primary');
    banner.classList.remove('running');
    fab.classList.remove('active-glow');
  }
}

function updateStatusText(text) {
  const statusText = shadowRoot.getElementById('status-text');
  if (statusText) {
    statusText.textContent = text;
  }
}

function renderQueue(queue, currentIndex, active = true) {
  const container = shadowRoot.getElementById('queue-list');
  const section = shadowRoot.getElementById('queue-section');
  const title = shadowRoot.getElementById('queue-title');

  if (!queue || queue.length === 0) {
    section.style.display = 'none';
    return;
  }

  section.style.display = 'block';
  title.textContent = `Antrean Logbook (${queue.length} baris)`;
  container.innerHTML = '';

  queue.forEach((row, i) => {
    const item = document.createElement('div');
    item.className = 'queue-item';

    let statusClass = 'status-pending';
    let statusLabel = 'Menunggu';

    if (i < currentIndex) {
      statusClass = 'status-success';
      statusLabel = 'Selesai';
    } else if (active && i === currentIndex) {
      statusClass = 'status-filling';
      statusLabel = 'Sedang Diisi';
    }

    item.innerHTML = `
      <span class="queue-item-info">
        <span class="queue-item-date"></span>
        <span></span>
      </span>
      <span class="status-badge ${statusClass}">${statusLabel}</span>
    `;
    item.querySelector('.queue-item-date').textContent = row.tanggal;
    item.querySelector('.queue-item-info span:last-child').textContent = row.keterangan || 'Tanpa Keterangan';
    container.appendChild(item);
  });
}

// Wait for the form's Tanggal input to render
function waitForFormInputs(timeout = 8000) {
  return new Promise((resolve, reject) => {
    if (hasDateInput()) return resolve();

    const observer = new MutationObserver(() => {
      if (hasDateInput()) {
        observer.disconnect();
        resolve();
      }
    });

    observer.observe(document.documentElement, { childList: true, subtree: true });

    setTimeout(() => {
      observer.disconnect();
      if (hasDateInput()) resolve();
      else reject(new Error('Timeout waiting for form inputs to render'));
    }, timeout);
  });
}

// Stop the run, optionally showing why
function halt(text) {
  if (text) updateStatusText(text);
  chrome.storage.local.set({ automatorActive: false }, () => setAutomatingUI(false));
}

// Keep the unconfirmed entry so the next start rechecks the portal before refilling it
function haltUnsaved(saving, text) {
  chrome.storage.local.set({ saving: { ...saving, failed: true } }, () => halt(text));
}

// After Simpan: wait until the portal is done, then reload the list, which decides if it was saved
async function waitForSave(saving, simpanBtn) {
  const deadline = Date.now() + SAVE_TIMEOUT_MS;
  let closedAt = 0;
  while (Date.now() < deadline) {
    await sleep(250);
    const popup = window.IPBLogbookDelete.getVisibleSwal2Popup();
    const info = popup && window.IPBLogbookDelete.inspectSwal2Popup(popup);
    if (info && info.kind === 'error') {
      haltUnsaved(saving, `❌ Portal menolak entri ${saving.idx + 1}: ${info.title} ${info.content}`);
      return;
    }
    if (simpanBtn.getClientRects().length) closedAt = 0;
    else closedAt = closedAt || Date.now();
    // The form may close before the upload ends, so give the new row time to appear
    if (countPortalLogs() > saving.countBefore || (closedAt && Date.now() - closedAt > 5000)) {
      await sleep(SAVE_DELAY_MS);
      location.href = saving.logbook;
      return;
    }
  }
  haltUnsaved(saving, `❌ Entri ${saving.idx + 1} tidak dikonfirmasi portal. Periksa formulir dan daftar log, lalu tekan Mulai untuk mencoba lagi.`);
}

// On a freshly loaded list: did the pending entry add a row?
async function savedRowAppeared(saving) {
  const deadline = Date.now() + TABLE_TIMEOUT_MS;
  while (countPortalLogs() <= saving.countBefore) {
    if (Date.now() > deadline) return false;
    await sleep(250);
  }
  return true;
}

// core automation steps matching Python's Playwright code
async function runAutomationStep() {
  chrome.storage.local.get(['automatorActive', 'queue', 'currentIndex', 'dosen', 'rowNumber', 'semester', 'logbook', 'saving'], async (res) => {
    if (!res.automatorActive || !res.queue || res.currentIndex === undefined) return;

    const queue = res.queue;
    const idx = res.currentIndex;
    const dosenName = res.dosen;

    if (idx >= queue.length) {
      // Completed!
      halt('🎉 Berhasil! Semua entri telah terkirim.');
      renderQueue(queue, idx);
      return;
    }

    const rowNum = (res.rowNumber || '').trim();
    const semName = (res.semester || '').trim();
    if (!rowNum || !semName) {
      halt('⚠️ Nomor Baris dan Semester wajib diisi.');
      return;
    }

    const pageType = getPageType();
    const row = queue[idx];

    // Only fill a logbook that was opened from its matching Aktivitas row
    if (pageType === 'log_list' && res.logbook === 'opening') {
      res.logbook = currentUrl();
      await chrome.storage.local.set({ logbook: res.logbook });
    }
    if ((pageType === 'log_list' && res.logbook !== currentUrl()) || (pageType === 'form' && !res.logbook)) {
      updateStatusText('Membuka halaman Aktivitas untuk mencocokkan logbook...');
      location.href = '/Kegiatan/AktivitasKampusMerdeka';
      return;
    }

    if (pageType === 'login') {
      halt('⚠️ Silakan lakukan login secara manual di halaman ini terlebih dahulu.');
      return;
    } else if (pageType === 'aktivitas') {
      updateStatusText(`[${idx + 1}/${queue.length}] Mencari baris nomor ${rowNum} untuk semester ${semName}...`);

      const rows = Array.from(document.querySelectorAll('table tr'));
      const dataRows = rows.filter(r => r.querySelector('td'));

      if (dataRows.length === 0) {
        halt('❌ Tidak ditemukan tabel data di halaman ini. Pastikan Anda berada di halaman Aktivitas.');
        return;
      }

      const clean = s => s.trim().replace(/\s+/g, ' ').toLowerCase();
      // "2026/2027 Ganjil" also matches "2026/2027 Semester Ganjil".
      const semesterKey = s => clean(s).replace(/\bsemester\s+/g, '');
      const matches = dataRows.filter(r => {
        const cells = Array.from(r.querySelectorAll('td'), c => c.textContent);
        return cells.length >= 3 && clean(cells[0]) === clean(rowNum) && semesterKey(cells[1]) === semesterKey(semName);
      });

      if (matches.length > 1) {
        halt(`❌ Lebih dari satu baris cocok dengan No: "${rowNum}" & Semester: "${semName}".`);
        return;
      }

      const targetRow = matches[0];
      if (targetRow) {
        const links = targetRow.querySelectorAll('a');
        if (links.length >= 3) {
          updateStatusText(`[${idx + 1}/${queue.length}] Membuka halaman daftar logbook...`);
          await chrome.storage.local.set({ logbook: 'opening' });
          const href = links[2].getAttribute('href');
          if (href) {
            window.location.href = new URL(href, window.location.origin).href;
          } else {
            links[2].click();
          }
        } else {
          halt('❌ Baris ditemukan, tetapi tautan logbook tidak ditemukan.');
        }
      } else {
        const availableRows = dataRows.map(r => {
          const cells = Array.from(r.querySelectorAll('td'));
          const noVal = cells[0] ? cells[0].textContent.trim() : '?';
          const semVal = cells[1] ? cells[1].textContent.trim().replace(/\s+/g, ' ') : '';
          return `[No ${noVal}: "${semVal}"]`;
        }).join(', ');

        halt(`❌ Baris No: "${rowNum}" & Semester: "${semName}" tidak ditemukan. Pilihan yang ada: ${availableRows}`);
      }
    } else if (pageType === 'log_list') {
      const saving = res.saving;
      if (saving && saving.idx === idx && saving.logbook === res.logbook) {
        updateStatusText(`[${idx + 1}/${queue.length}] Memastikan entri tersimpan di portal...`);
        if (await savedRowAppeared(saving)) {
          await chrome.storage.local.set({ currentIndex: idx + 1, saving: null });
          renderQueue(queue, idx + 1);
          runAutomationStep();
          return;
        }
        if (!saving.failed) {
          haltUnsaved(saving, `❌ Entri ${idx + 1} tidak muncul di daftar log. Periksa portal, lalu tekan Mulai untuk mencoba lagi.`);
          return;
        }
        // Restarted by the user after that warning: fill the entry again
        await chrome.storage.local.set({ saving: null });
      }

      updateStatusText(`[${idx + 1}/${queue.length}] Membuka formulir pengisian (menekan 'Tambah')...`);

      const tambahBtn = Array.from(document.querySelectorAll('a, button')).find(el => el.textContent.trim() === 'Tambah' || el.textContent.includes('Tambah'));
      if (tambahBtn) {
        const href = tambahBtn.getAttribute('href');
        if (href && href !== '#' && !href.startsWith('javascript:')) {
          window.location.href = new URL(href, window.location.origin).href;
        } else {
          tambahBtn.click();
          // The form opens as a modal on the same page
          waitForFormInputs(15000).then(runAutomationStep, () => halt('❌ Formulir Tambah tidak terbuka.'));
        }
      } else {
        halt('❌ Gagal menemukan tombol "Tambah" di halaman logbook.');
      }

    } else if (pageType === 'form') {
      updateStatusText(`[${idx + 1}/${queue.length}] Menunggu formulir dimuat...`);
      try {
        await waitForFormInputs(10000);
      } catch (err) {
        halt('❌ Gagal memuat formulir: Input Tanggal tidak ditemukan.');
        return;
      }

      updateStatusText(`[${idx + 1}/${queue.length}] Mengisi: ${row.keterangan || 'Entri Kegiatan'}...`);

      try {
        // 1-3. Tanggal, Waktu Selesai, Waktu Mulai
        fillByPlaceholder('tanggal', row.tanggal);
        fillByPlaceholder('selesai', row.selesai);
        fillByPlaceholder('mulai', row.mulai);

        // 4. Berita Acara (Custom Select Dropdown)
        let selectTrigger = document.querySelector('[role="textbox"]') ||
          Array.from(document.querySelectorAll('.select2-selection, .ant-select-selector, .form-control')).find(el => el.textContent.includes('-- Pilih --'));

        if (selectTrigger) {
          selectTrigger.click();
          await new Promise(r => setTimeout(r, 400));

          let optionText = '';
          const beritaClean = row.berita.toLowerCase().replace(/ /g, '');
          if (beritaClean === 'kegiatan') {
            optionText = 'Berita Acara Kegiatan';
          } else if (beritaClean === 'ujian') {
            optionText = 'Berita Acara Ujian';
          } else if (beritaClean === 'bimbingan') {
            optionText = 'Berita Acara Pembimbingan';
          }

          if (optionText) {
            const options = Array.from(document.querySelectorAll('[role="option"], .select2-results__option, option'));
            const targetOption = options.find(opt => opt.textContent.includes(optionText));
            if (targetOption) {
              if (targetOption.tagName === 'OPTION') {
                targetOption.selected = true;
                targetOption.parentElement.dispatchEvent(new Event('change', { bubbles: true }));
              } else {
                targetOption.click();
              }
            } else {
              // Fallback
              const anyOption = Array.from(document.querySelectorAll('*')).find(el => el.textContent.includes(optionText) && el.offsetParent !== null);
              if (anyOption) anyOption.click();
            }
          }
        }

        // 5. Dosen Penggerak (names contain commas, so ';' separates them)
        const labels = Array.from(document.querySelectorAll('label'));
        const dosenNames = `${dosenName || ''};${row.dosen || ''}`.split(';').map(n => n.trim()).filter(Boolean);
        if (!dosenNames.length) throw new Error('Dosen Penggerak belum diisi');
        for (const name of dosenNames) {
          const targetLabel = labels.find(l => l.textContent.toLowerCase().includes(name.toLowerCase()));
          if (!targetLabel) throw new Error(`Dosen Penggerak tidak ditemukan: ${name}`);
          const inputId = targetLabel.getAttribute('for');
          let input = inputId ? document.getElementById(inputId) : targetLabel.querySelector('input[type="checkbox"], input[type="radio"]');
          if (!input) {
            input = targetLabel.parentElement.querySelector('input[type="checkbox"], input[type="radio"]');
          }
          if (input) {
            input.checked = true;
            input.dispatchEvent(new Event('change', { bubbles: true }));
          } else {
            targetLabel.click();
          }
        }

        // 6. Tipe
        const typeClean = row.tipe.toLowerCase().replace(/ /g, '');
        let typeLabelText = '';
        if (typeClean === 'offline') typeLabelText = 'Offline';
        else if (typeClean === 'online') typeLabelText = 'Online';
        else if (typeClean === 'hybrid') typeLabelText = 'Hybrid';

        if (typeLabelText) {
          const typeLabel = labels.find(l => l.textContent.trim() === typeLabelText);
          if (typeLabel) {
            const inputId = typeLabel.getAttribute('for');
            const input = inputId ? document.getElementById(inputId) : typeLabel.querySelector('input[type="radio"], input[type="checkbox"]');
            if (input) {
              input.checked = true;
              input.dispatchEvent(new Event('change', { bubbles: true }));
            } else {
              typeLabel.click();
            }
          }
        }

        // 7-8. Lokasi, Topik (Keterangan)
        fillByPlaceholder('lokasi', row.lokasi, 'input');
        fillByPlaceholder('topik', row.keterangan);

        // 9. File Upload (Programmatic setting using DataTransfer from IndexedDB)
        const fileInput = document.querySelector('#File');
        if (fileInput && row.file) {
          const filename = proofName(row.file);
          const fileObj = await getFileFromDB(filename);
          if (fileObj) {
            const dataTransfer = new DataTransfer();
            dataTransfer.items.add(fileObj);
            fileInput.files = dataTransfer.files;
            fileInput.dispatchEvent(new Event('change', { bubbles: true }));
            updateStatusText(`[${idx + 1}/${queue.length}] Formulir terisi. Mengunggah: ${filename}`);
          } else {
            throw new Error(`Berkas bukti ${filename} belum dipilih`);
          }
        }

        // Wait 1.5 seconds for visual confirmation and inputs to process
        await sleep(1500);

        // Click Simpan (Submit Form)
        const simpanBtn = Array.from(document.querySelectorAll('button, input[type="submit"]')).find(el => el.textContent.trim() === 'Simpan' || el.value === 'Simpan');
        if (simpanBtn) {
          const { automatorActive } = await chrome.storage.local.get('automatorActive');
          if (!automatorActive) return; // paused while filling
          // Recorded before the click because the portal may reload the page immediately
          const saving = { idx, logbook: res.logbook, countBefore: countPortalLogs() };
          await chrome.storage.local.set({ saving });
          updateStatusText(`[${idx + 1}/${queue.length}] Menyimpan, menunggu konfirmasi portal...`);
          simpanBtn.click();
          await waitForSave(saving, simpanBtn);
        } else {
          halt('❌ Gagal menemukan tombol "Simpan".');
        }

      } catch (err) {
        console.error('Gagal mengisi baris data:', err);
        halt(`❌ Gagal mengisi baris data: ${err.message}`);
      }

    } else {
      halt('Silakan buka halaman Aktivitas MBKM atau Logbook Portal Mahasiswa IPB untuk memulai otomasi.');
    }
  });
}

let activeTab = 'fill';

function switchTab(tab) {
  activeTab = tab === 'delete' ? 'delete' : 'fill';
  if (!shadowRoot) return;

  shadowRoot.getElementById('tab-fill').classList.toggle('hidden', activeTab !== 'fill');
  shadowRoot.getElementById('tab-delete').classList.toggle('hidden', activeTab !== 'delete');
  shadowRoot.getElementById('tab-btn-fill').classList.toggle('active', activeTab === 'fill');
  shadowRoot.getElementById('tab-btn-delete').classList.toggle('active', activeTab === 'delete');

  if (activeTab === 'delete' && window.IPBLogbookDelete) {
    window.IPBLogbookDelete.refreshTable();
  }
}

// Initialize on page load
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', injectUI);
} else {
  injectUI();
}
