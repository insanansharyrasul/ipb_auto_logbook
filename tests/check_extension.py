"""Run the real Chrome extension against a mock portal.

Needs Playwright's Chromium (`playwright install chromium`), because branded
Chrome no longer loads unpacked extensions from the command line.
Run with:  python tests/check_extension.py
"""

import re
import shutil
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, time as clock_time
from pathlib import Path

from openpyxl import Workbook
from playwright.sync_api import sync_playwright

EXTENSION = Path(__file__).parent.parent / "src" / "chrome-extension"
PORTAL = "https://studentportal.ipb.ac.id"
AKTIVITAS = f"{PORTAL}/Kegiatan/AktivitasKampusMerdeka"
LOG = "/Kegiatan/LogAktivitasKampusMerdeka/Index/"
GENAP = "2026/2027 Semester Genap"
CSV = "tanggal,mulai,selesai,keterangan,file,tipe,lokasi,berita\n" + "".join(
    f"0{i}/09/2026,09:00,17:00,Task {i},files/bukti.png,offline,Bogor,kegiatan\n" for i in (1, 2, 3)
)


class Portal:
    """Mock portal. `script` says what each Simpan does; saves succeed once it runs out."""

    def __init__(self, script=(), ajax=False):
        self.logs = {"1": ["Old"], "2": ["Other"]}
        self.script, self.ajax, self.posts = list(script), ajax, 0

    def handle(self, route):
        request = route.request
        path = request.url.removeprefix(PORTAL)
        if not path.startswith(LOG):
            route.fulfill(content_type="text/html", body=self.aktivitas() if "Aktivitas" in path else "home")
            return
        log_id = path.removeprefix(LOG)
        if request.method == "POST":
            self.posts += 1
            action = self.script.pop(0) if self.script else "ok"
            if action != "lost":
                topic = re.search(r'name="topik"\r\n\r\n(.*?)\r\n', (request.post_data_buffer or b"").decode("latin1"))
                self.logs[log_id].append(topic.group(1))
            if action == "slow":
                time.sleep(4)  # longer than the old fixed 2.5 s wait
        route.fulfill(content_type="text/html", body=self.log_list(log_id))

    def aktivitas(self):
        link = "<a href='#'>a</a><a href='#'>b</a><a href='{}'>Log</a>"
        rows = "".join(f"<tr><td>{n}</td><td>{GENAP}</td><td>{link.format(LOG + n)}</td></tr>" for n in ("2", "1"))
        return f"<!doctype html><table><tr><th>No</th></tr>{rows}</table>"

    def log_list(self, log_id):
        rows = "".join(f"<tr><td>{i}</td><td>w</td><td>{t}</td>{'<td></td>' * 6}</tr>" for i, t in enumerate(self.logs[log_id], 1))
        # ajax: the form closes at once and the table is not refreshed in place
        submit = "event.preventDefault();fetch(location,{method:'POST',body:new FormData(this)});this.remove()" if self.ajax else ""
        form = f"""<form method=post enctype=multipart/form-data onsubmit="{submit}"><input placeholder=Tanggal>
          <input placeholder='Waktu Mulai'><input placeholder='Waktu Selesai'><label><input type=checkbox>Dosen A</label>
          <label><input type=radio>Offline</label><input placeholder=Lokasi><textarea name=topik placeholder=Topik></textarea>
          <input type=file id=File><button>Simpan</button></form>"""
        return f"""<!doctype html><table><thead><tr><th>No</th><th>Waktu</th><th>Keterangan</th></tr></thead><tbody>{rows}</tbody></table>
          <a href="#" onclick="setTimeout(()=>document.getElementById('modal').append(document.getElementById('t').content.cloneNode(true)),900)">Tambah</a>
          <div id=modal></div><template id=t>{form}</template>"""


def run_case(portal, start_url=AKTIVITAS, restarts=0, proof="bukti.png", semester=GENAP, xlsx=False):
    """Drive the panel like a user; return the final status text."""
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        extension = Path(tmp) / "extension"
        shutil.copytree(EXTENSION, extension)
        context = p.chromium.launch_persistent_context(
            str(Path(tmp) / "profile"),
            channel="chromium",
            headless=True,
            args=[f"--disable-extensions-except={extension}", f"--load-extension={extension}"],
        )
        context.route("**/*", portal.handle)
        page = context.new_page()
        page.goto(start_url)
        page.locator(".fab").click()
        page.locator("#dosen-input").fill("Dosen A")
        page.locator("#row-input").fill("1")
        page.locator("#semester-input").fill(semester)
        page.locator("#proof-files").set_input_files({"name": proof, "mimeType": "image/png", "buffer": b"x"})
        page.locator("#file-count", has_text="1 berkas").wait_for(state="attached")
        if xlsx:
            folder = Path(tmp) / "proofs"
            folder.mkdir()
            (folder / "rapat.jpg").write_bytes(b"proof")
            (folder / "ignore.txt").touch()
            page.locator("#proof-folder").set_input_files(folder)
            page.locator("#file-count", has_text="1 berkas bukti dari proofs").wait_for(state="attached")
            book = Workbook()
            book.active.append(CSV.splitlines()[0].split(","))
            book.active.append([date(2026, 9, 2), clock_time(8), clock_time(16), "Task 1",
                                "rapat.jpg", "offline", "Bogor", "kegiatan"])
            book.save(Path(tmp) / "log.xlsx")
            page.locator("#csv-file").set_input_files(Path(tmp) / "log.xlsx")
            page.locator(".queue-item-date", has_text="02/09/2026").wait_for(state="attached")
        else:
            page.locator("#csv-file").set_input_files({"name": "d.csv", "mimeType": "text/csv", "buffer": CSV.encode()})
        if xlsx:
            page.locator("#proof-status", has_text="1 dari 1").wait_for()
            assert page.locator("#total-time").inner_text() == "8 jam"
        elif proof != "bukti.png":
            page.locator("#proof-status", has_text="0 dari 3").wait_for()
            assert "Baris 3 · bukti.png" in page.locator("#missing-proofs").inner_text()
        else:
            page.locator("#proof-status", has_text="3 dari 3").wait_for()
            assert page.locator("#total-time").inner_text() == "24 jam"
            assert page.locator("#missing-proofs").is_hidden()
        for _ in range(restarts + 1):
            page.locator("#start-btn:enabled", has_text="Mulai").wait_for()
            # A restart keeps showing the previous result until the click is handled.
            page.locator("#status-text").evaluate("el => { el.textContent = '' }")
            page.locator("#start-btn:enabled", has_text="Mulai").click()
            status = page.locator("#status-text", has_text=re.compile("🎉|❌"))
            status.wait_for(timeout=50000)
            page.locator("#start-btn", has_text="Mulai").wait_for()
            text = status.text_content()
            if "🎉" in text:
                break
        context.close()
        return text


def check(name, portal, done, logs, posts, **kwargs):
    text = run_case(portal, **kwargs)
    result = (("🎉" in text), portal.logs["1"][1:], portal.logs["2"], portal.posts)
    ok = result == (done, logs, ["Other"], posts)
    print("ok  " if ok else "FAIL", name, "" if ok else f"{result} {text}", flush=True)
    return ok


ALL = ["Task 1", "Task 2", "Task 3"]
CASES = [
    ("xlsx and proof folder", Portal(), True, ["Task 1"], 1, {"xlsx": True}),
    ("page reload saves", Portal(), True, ALL, 3, {}),
    ("ajax saves", Portal(ajax=True), True, ALL, 3, {}),
    ("slow save is not skipped", Portal(["ok", "slow"]), True, ALL, 3, {}),
    ("lost save stops the run", Portal(["ok", "lost"]), False, ["Task 1"], 2, {}),
    ("restart retries the lost entry", Portal(["ok", "lost"]), True, ALL, 4, {"restarts": 1}),
    ("start inside another logbook", Portal(), True, ALL, 3, {"start_url": PORTAL + LOG + "2"}),
    ("semester without the word Semester", Portal(), True, ALL, 3, {"semester": "2026/2027 genap"}),
    ("other semester is not opened", Portal(), False, [], 0, {"semester": "2026/2027 Ganjil"}),
    ("missing proof is not submitted", Portal(), False, [], 0, {"proof": "other.png"}),
]

if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        jobs = [pool.submit(check, *case[:5], **case[5]) for case in CASES]
        results = [job.result() for job in jobs]
    raise SystemExit(0 if all(results) else 1)
