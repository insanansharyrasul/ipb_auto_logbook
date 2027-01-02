# IPB Auto Logbook

[![Python 3.13](https://img.shields.io/badge/Python-3.13-blue?logo=python&logoColor=white)](https://www.python.org/)
[![Playwright](https://img.shields.io/badge/Playwright-1.57-green?logo=playwright&logoColor=white)](https://playwright.dev/python/)
[![PyQt6](https://img.shields.io/badge/PyQt6-6.11-orange?logo=qt&logoColor=white)](https://www.qt.io/)
[![Code style: black](<https://img.shields.io/badge/code%20style-black-000000.svg>)](https://github.com/psf/black)
[![Build Multiplatform](https://github.com/insanansharyrasul/ipb_auto_logbook/actions/workflows/build.yml/badge.svg)](https://github.com/insanansharyrasul/ipb_auto_logbook/actions)
[![GPL v3 License](https://img.shields.io/badge/License-GPL_v3-blue.svg)](LICENSE)

[![Download for Windows](https://img.shields.io/badge/Download_for_Windows-Setup.exe-0078D4?style=for-the-badge)](https://github.com/insanansharyrasul/ipb_auto_logbook/releases/latest/download/IPB-Auto-Logbook-Setup.exe)

[Other systems and the Chrome extension](#quick-start-no-python-needed)

**Automated logbook filling tool for IPB University Student Portal.** Powered by *Playwright* for browser automation, equipped with an interactive desktop interface (*PyQt6*), and a Chrome Extension (*Manifest V3*).

**Hassle-free daily logbook filling.** This project is designed for IPB students who want to batch fill activity logbooks (such as MBKM, internships, capstone, etc.) using a CSV or XLSX file. You can run it as an interactive desktop GUI application, a fast terminal-based CLI script, or a *Chrome Extension* that runs directly in your active browser window without needing Python.

**Save your time.** Instead of copying daily entries one by one, simply prepare your data file, run the program, and let the system complete the forms and upload proof attachments in minutes.

---

## Table of Contents

- [IPB Auto Logbook](#ipb-auto-logbook)
  - [Table of Contents](#table-of-contents)
  - [Key Features](#key-features)
  - [Quick Start (No Python Needed)](#quick-start-no-python-needed)
  - [Run from Source (Contributors)](#run-from-source-contributors)
    - [Prerequisites](#prerequisites)
    - [Step 1: Clone the Repository](#step-1-clone-the-repository)
    - [Step 2: Install Dependencies](#step-2-install-dependencies)
      - [Method A: Standard Python (venv + pip)](#method-a-standard-python-venv--pip)
      - [Method B: Using `uv` Package Manager (Fast Alternative)](#method-b-using-uv-package-manager-fast-alternative)
  - [Usage](#usage)
    - [Option 1: Desktop GUI (Recommended)](#option-1-desktop-gui-recommended)
      - [Using Standard Python (ensure Virtual Environment is active):](#using-standard-python-ensure-virtual-environment-is-active)
      - [Using `uv`:](#using-uv)
    - [Option 2: Chrome Extension (Recommended)](#option-2-chrome-extension-recommended)
    - [Option 3: Command Line Interface (CLI)](#option-3-command-line-interface-cli)
      - [Using Standard Python (ensure Virtual Environment is active):](#using-standard-python-ensure-virtual-environment-is-active-1)
      - [Using `uv`:](#using-uv-1)
  - [Configuration Guide](#configuration-guide)
  - [CSV Format](#csv-format)
  - [Project Structure](#project-structure)
  - [Maintainers \& Contributors](#maintainers--contributors)
    - [Project Founder](#project-founder)
    - [Contributors](#contributors)
  - [License](#license)

---

## Key Features

- **Accurate Automation.** Fills date, start time, end time, category type, mentor name, location, topic, and uploads proof files with high precision.
- **Three Execution Methods.** Choose the method that fits your workflow: desktop application (GUI), command-line interface (CLI), or Chrome Extension (*Manifest V3*).
- **Isolated & Secure UI.** The Chrome Extension uses a *Shadow DOM* so that the floating automation panel doesn't interfere with the layout of the IPB student portal, and all credentials are kept secure locally inside your browser.
- **Robust CSV Parsing.** Powered by the *PapaParse* library in the extension for flexible parsing that tolerates trailing spaces, empty lines, and special characters.
- **Persistent Memory.** Uses *IndexedDB* in the browser extension to safely store proof files across redirects and page loads.
- **Headless & Save Delay Options.** Set the pause between saves and choose to show or hide the browser window when using the Python version.

---

## Quick Start (No Python Needed)

Download the file for your system from the [latest release](https://github.com/insanansharyrasul/ipb_auto_logbook/releases/latest):

| System           | File                                   |
| :--------------- | :------------------------------------- |
| Windows          | `IPB-Auto-Logbook-Setup.exe`           |
| Windows, no install | `IPB-Auto-Logbook-Windows.zip`      |
| Linux            | `IPB-Auto-Logbook-Linux.tar.gz`        |
| macOS            | `IPB-Auto-Logbook-macOS.zip`           |
| Chrome Extension | `IPB-Auto-Logbook-Chrome-Extension.zip` |

[![Release asset downloads][downloads-badge]][releases] [![Windows installer downloads][windows-badge]][releases] [![Public releases][releases-badge]][releases] [![GitHub stars][stars-badge]][stargazers] [![GitHub forks][forks-badge]][forks]

[downloads-badge]: https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2Finsanansharyrasul%2Fipb_auto_logbook%2Fgithub-statistics%2Fweb%2Fsrc%2Fdata%2Fgithub-stats.json&query=%24.downloads&label=Asset%20downloads
[windows-badge]: https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2Finsanansharyrasul%2Fipb_auto_logbook%2Fgithub-statistics%2Fweb%2Fsrc%2Fdata%2Fgithub-stats.json&query=%24.windowsInstallerDownloads&label=Windows%20installer%20downloads
[releases-badge]: https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2Finsanansharyrasul%2Fipb_auto_logbook%2Fgithub-statistics%2Fweb%2Fsrc%2Fdata%2Fgithub-stats.json&query=%24.releases&label=Public%20releases
[stars-badge]: https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2Finsanansharyrasul%2Fipb_auto_logbook%2Fgithub-statistics%2Fweb%2Fsrc%2Fdata%2Fgithub-stats.json&query=%24.stars&label=GitHub%20stars
[forks-badge]: https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2Finsanansharyrasul%2Fipb_auto_logbook%2Fgithub-statistics%2Fweb%2Fsrc%2Fdata%2Fgithub-stats.json&query=%24.forks&label=GitHub%20forks
[releases]: https://github.com/insanansharyrasul/ipb_auto_logbook/releases
[stargazers]: https://github.com/insanansharyrasul/ipb_auto_logbook/stargazers
[forks]: https://github.com/insanansharyrasul/ipb_auto_logbook/forks

<details>
<summary>GitHub star history</summary>

[![GitHub star history chart for IPB Auto Logbook](https://api.star-history.com/svg?repos=insanansharyrasul/ipb_auto_logbook&type=Date)](https://www.star-history.com/#insanansharyrasul/ipb_auto_logbook&Date)

</details>

For the desktop app:

1. On Windows, run the setup file. For an archive, extract it into its own folder.
2. Open **IPB Auto Logbook**. The app is not signed, so Windows may show a warning first: choose **More info**, then **Run anyway**.
3. In the **Isi Logbook** tab, log in, pick your activity, logbook and proof folder, then press **Start**. **Buka folder data** opens the folder with a sample `data.csv` and `files/`. The setup file puts them in `Documents\IPB Auto Logbook`, and updating or uninstalling leaves that folder alone.

For the Chrome Extension, extract it and follow [Option 2](#option-2-chrome-extension-recommended), selecting the extracted folder.

The desktop app uses Microsoft Edge or Google Chrome. If you have neither, install Playwright's Chromium (this one step needs Python):

```bash
pip install playwright==1.57.0
playwright install chromium
```

---

## Run from Source (Contributors)

### Prerequisites

To run the Python-based version (GUI / CLI), ensure you have installed:

* **Python 3.13+**
* *(Optional)* **`uv`** package manager for faster dependency installation and execution.

### Step 1: Clone the Repository

Clone this repository to your local machine:

```bash
git clone https://github.com/insanansharyrasul/ipb_auto_logbook.git
cd ipb_auto_logbook
```

### Step 2: Install Dependencies

Choose one of the installation methods below (Standard Python or using `uv`).

The app uses Microsoft Edge or Google Chrome if installed. The `playwright install chromium` step is only needed if you have neither.

#### Method A: Standard Python (venv + pip)

Create a virtual environment and install the required packages:

```bash
# Create virtual environment
python3 -m venv .venv

# Activate virtual environment
# On macOS / Linux:
source .venv/bin/activate
# On Windows (Command Prompt):
.venv\Scripts\activate.bat
# On Windows (PowerShell):
.venv\Scripts\Activate.ps1

# Install requirements & Playwright browser driver
pip install -r requirements.txt
playwright install chromium
```

#### Method B: Using `uv` Package Manager (Fast Alternative)

If you have `uv` installed, simply run:

```bash
uv venv
uv pip install -r requirements.txt
uv run playwright install chromium
```

---

## Usage

### Option 1: Desktop GUI (Recommended)

Run the interactive desktop application with:

#### Using Standard Python (ensure Virtual Environment is active):

```bash
python gui_app.py
```

#### Using `uv`:

```bash
uv run python gui_app.py
```

The desktop app will open with 3 main tabs:

| Tab                    | Usage                                                                                          |
| :--------------------- | :--------------------------------------------------------------------------------------------- |
| **Isi Logbook**  | Log in, pick your activity and mentors from the portal's list, select the CSV or XLSX file and proof folder, then start or stop the run and follow its log. |
| **Logbook Data** | Open CSV or XLSX, edit the table and save as CSV: add, copy, move, sort and delete rows. |
| **Tutorial & About** | How to use the app, common problems, project maintainers, and license.                     |

---

### Option 2: Chrome Extension (Recommended)

If you don't want to install Python or Playwright on your computer, you can run the extension directly in your web browser:

1. Open Google Chrome and navigate to `chrome://extensions/`.
2. Enable **Developer mode** in the top-right corner.
3. Click **Load unpacked** in the top-left corner.
4. Select the [`src/chrome-extension/`](./src/chrome-extension/) folder inside this repository.
5. Open the IPB Student Portal in Chrome and navigate to the **Aktivitas Kampus Merdeka** page: `https://studentportal.ipb.ac.id/Kegiatan/AktivitasKampusMerdeka`.
6. Click the floating document icon (📄) in the **top-right corner** of the page to open the control panel. (Refresh/reload the tab if the icon does not appear).
7. Set the Dosen, Row Number, and Semester parameters, upload your CSV or XLSX file, and click **Pilih folder bukti**.
8. Press **Mulai Pengisian**. The extension will automatically open the modal form, fill in fields, upload attachments, submit each entry, and loop through the queue in real-time. It moves to the next entry only after the new row appears in the portal's log list. If a save can't be confirmed, it stops; check the portal, then press **Mulai Pengisian** again to continue.
9. *(Optional)* To remove incorrect or duplicate entries already submitted on the portal, open the **Hapus Log** tab on the logbook list page. You can filter entries, select specific rows or detected duplicates, or delete all deletable rows in batch.

---

### Option 3: Command Line Interface (CLI)

Run the interactive terminal-based script with:

#### Using Standard Python (ensure Virtual Environment is active):

```bash
python main.py
```

#### Using `uv`:

```bash
uv run python main.py
```

The CLI will prompt you for configuration values step-by-step:

* Portal Username & Password (password input is masked for security).
* Mentor name (Dosen Penggerak - must match the portal text exactly; separate multiple names with `;`).
* Row Number of your MBKM activity.
* Academic Semester.
* Path to your logbook CSV file.

---

## Configuration Guide

The desktop app reads these values from the portal after you log in. For the CLI and the Chrome extension, enter them yourself:

| Config Field                 | Where to find it in the Student Portal                                                                                          | Example Input                          |
| :--------------------------- | :------------------------------------------------------------------------------------------------------------------------------ | :------------------------------------- |
| **Dosen**              | Go to Activity details $\rightarrow$ Log $\rightarrow$ Tambah. Copy the full name of each Dosen Penggerak from the checkbox list; separate multiple names with `;`. | `"Jeffrey Einstein, S.Komp., Ph.D."` |
| **Row Number (Baris)** | Indicated in the leftmost column (`No`) of the main Activities table. Enter the ID number, not your manual count.             | `"1"`                                |
| **Semester**           | Indicated in the `Tahun Semester` column of the main Activities table. The word `Semester` is optional.                         | `"2026/2027 Semester Genap"`         |

> [!IMPORTANT]
> Both `Row Number` and `Semester` are required. The automation only opens an activity when exactly one row matches both values: `Row Number` against the `No` cell and `Semester` against the `Tahun Semester` cell.

---

## CSV Format

Desktop and Chrome accept CSV and XLSX with the same headers. For XLSX, put entries on the first worksheet. Desktop saves edits as CSV.

Choose a dedicated proof folder with **Pilih folder bukti**. Put files directly in it and enter just their names, including extensions. Older entries like `files/rapat.jpg` still work. Chrome replaces previously selected proofs with all PNG, JPG, JPEG and PDF files in the folder, stored locally in the browser.

The logbook file must contain **8 columns** with lowercase headers, plus an optional `dosen` column.

> [!NOTE]
> Double quotes around fields are optional. Standard spreadsheet software (like Microsoft Excel or Google Sheets) will automatically wrap values in double quotes only if they contain commas or newlines. Both quoted and unquoted formats are fully supported.

| Column         | Description                                                     | Example Value                               |
| :------------- | :-------------------------------------------------------------- | :------------------------------------------ |
| `tanggal`    | Date of the activity (format DD/MM/YYYY)                        | `04/02/2026`                              |
| `mulai`      | Start time (format HH:MM)                                       | `15:00`                                   |
| `selesai`    | End time (format HH:MM)                                         | `16:00`                                   |
| `keterangan` | Description/topic of the daily activity                         | `"Diskusi project dan pembagian jobdesk"` |
| `file`       | Filename in the selected proof folder  | `bukti_04_02_2026.png`              |
| `tipe`       | Type of activity (`offline` / `online` / `hybrid`)        | `offline`                                 |
| `lokasi`     | Specific location where the activity took place                 | `SC IPB`                                  |
| `berita`     | Category of activity (`kegiatan` / `ujian` / `bimbingan`) | `kegiatan`                                |
| `dosen`      | *Optional.* Extra Dosen Penggerak for this row only, added to the configured one; separate with `;` | `Dr. Tony Irawan, S.E., M.App.Ec.` |

*Supported attachment file formats: `.png`, `.jpeg`, `.jpg`, `.pdf`.*
*You can download a ready-to-use CSV template directly from the Chrome Extension panel, or use the sample [data.csv](./data.csv) file. The app never submits the sample rows: replace their description and proof file with your own.*

---

## Project Structure

```
ipb_auto_logbook/
├── pyproject.toml          # Modern python package configuration (PEP 621)
├── uv.lock                 # Lockfile generated by uv package manager
├── pyrightconfig.json      # VS Code Pyright import paths config
├── gui_app.py              # Entry point for the Desktop GUI app
├── main.py                 # Entry point for the terminal CLI script
├── src/                    # Python and Javascript source code
│   ├── automator.py        # Core Playwright automation engine
│   ├── chrome-extension/   # Chrome Extension source code (Manifest V3)
│   │   ├── manifest.json   # Chrome Extension configuration
│   │   ├── content.js      # Shadow DOM floating UI & auto-fill script
│   │   ├── delete-manager.js # Batch delete manager & SweetAlert2 handler
│   │   ├── page-bridge.js  # MAIN-world bridge for portal Delete() calls
│   │   ├── papaparse.min.js# Third-party CSV parser
│   │   ├── popup.html      # Companion extension popup
│   │   └── popup.js        # Logic for the companion popup
│   └── gui/                # PyQt6 + QtQuick desktop GUI
│       ├── controller.py   # QtQuick-facing app controller and CSV row model
│       └── qml/            # Main window, pages, components, and icons
├── files/                  # Directory where activity proof files should be placed
└── data.csv                # Sample logbook CSV template
```

---

## Maintainers & Contributors

### Project Founder

* **Insan Anshary Rasul** - [@insanansharyrasul](https://github.com/insanansharyrasul)

### Contributors

* **Aghnat Hasya Sayyidina** - [@AghnatHs](https://github.com/AghnatHs)
* **Rafif Farras** - [@Raphcel](https://github.com/Raphcel)
* **Raihan Putra Kirana** - [@raihanpka](https://github.com/raihanpka)
* **Walid Nadirul Ahnaf** - [@walidan-nadilaw](https://github.com/walidan-nadilaw)
* **Naufal Akmal Rizqulloh** - [@naufalarizq](https://github.com/naufalarizq)
* **Aldi Pramudya** - [@stezd](https://github.com/stezd)
* **Berton Adiwidya Wibowo** - [@badiwidya](https://github.com/badiwidya)
* **Adhiya Radhin Fasya** - [@adhiya-r](https://github.com/adhiya-r)

---

## License

Distributed under the **[GNU General Public License v3.0](LICENSE)**.
