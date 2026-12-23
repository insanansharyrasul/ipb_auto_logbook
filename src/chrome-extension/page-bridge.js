// Runs in the page's MAIN world so it can safely invoke portal's Delete(id)
// and auto-approve its synchronous window.confirm() ONLY while batch delete is active.
(function () {
  if (window.__ipbAutoLogbookBridgeInstalled) return;
  window.__ipbAutoLogbookBridgeInstalled = true;

  const nativeConfirm = window.confirm.bind(window);
  const nativeAlert = window.alert.bind(window);
  let deleteModeActive = false;

  function setDeleteMode(active) {
    deleteModeActive = Boolean(active);
    if (deleteModeActive) {
      window.confirm = function (message) {
        window.dispatchEvent(
          new CustomEvent('ipb-logbook:confirm-intercepted', {
            detail: { message: String(message || '') },
          })
        );
        return true;
      };
      window.alert = function (message) {
        window.dispatchEvent(
          new CustomEvent('ipb-logbook:alert-intercepted', {
            detail: { message: String(message || '') },
          })
        );
      };
    } else {
      window.confirm = nativeConfirm;
      window.alert = nativeAlert;
    }
  }

  window.addEventListener('ipb-logbook:set-delete-mode', (event) => {
    const active = Boolean(event.detail && event.detail.active);
    setDeleteMode(active);
  });

  window.addEventListener('ipb-logbook:trigger-delete', (event) => {
    const detail = event.detail || {};
    const id = detail.id;
    const requestId = detail.requestId || '';

    if (!id) {
      window.dispatchEvent(
        new CustomEvent('ipb-logbook:delete-dispatched', {
          detail: { requestId, ok: false, error: 'ID logbook kosong.' },
        })
      );
      return;
    }

    setDeleteMode(true);

    try {
      if (typeof window.Delete === 'function') {
        window.Delete(id);
      } else {
        const buttons = Array.from(document.querySelectorAll('a[onclick*="Delete("], button[onclick*="Delete("]'));
        const btn = buttons.find((el) => (el.getAttribute('onclick') || '').includes(id));
        if (!btn) {
          throw new Error('Fungsi Delete() dan tombol hapus tidak ditemukan di halaman.');
        }
        btn.click();
      }
      window.dispatchEvent(
        new CustomEvent('ipb-logbook:delete-dispatched', {
          detail: { requestId, ok: true },
        })
      );
    } catch (err) {
      window.dispatchEvent(
        new CustomEvent('ipb-logbook:delete-dispatched', {
          detail: { requestId, ok: false, error: err && err.message ? err.message : String(err) },
        })
      );
    }
  });
})();
