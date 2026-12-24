"""IPB Auto Logbook: CLI entry point.

Thin terminal front-end over the shared automation core in src/automator.py.
Run with:  python main.py
"""

from getpass import getpass

from src.automator import LogbookAutomator, LogbookConfig


def _prompt(label: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    value = input(f"{label}{suffix}: ").strip()
    return value or default


def main() -> None:
    print("IPB Auto Logbook (CLI)\n")
    mode = _prompt("Mode (human / experimental)", "human").lower()
    if mode not in ("human", "experimental"):
        print(f"Mode '{mode}' tidak dikenal, menggunakan 'human'.")
        mode = "human"
    skip_existing = _prompt("Skip baris yang sudah ada di portal? (y/n)", "y").lower() != "n"
    config = LogbookConfig(
        username=_prompt("Username"),
        password=getpass("Password: "),
        dosen=_prompt("Dosen Penggerak (exact name, pisahkan dengan ; jika lebih dari satu)"),
        row_number=_prompt("Row Number"),
        semester=_prompt("Semester (e.g. 2026/2027 Semester Genap)"),
        csv_path=_prompt("CSV file", "data.csv"),
        mode=mode,
        skip_existing=skip_existing,
    )

    automator = LogbookAutomator(
        config,
        progress_callback=lambda cur, total, msg: print(f"[{cur}/{total}] {msg}"),
        log_callback=print,
    )

    ok = automator.run()
    print("\n✅ Done." if ok else "\n❌ Failed. See messages above.")


if __name__ == "__main__":
    main()
