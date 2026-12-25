# Contributing

Thanks for helping improve IPB Auto Logbook.

## Setup

Fork the repository, then follow [Run from Source](README.md#run-from-source-contributors) in the README.

## Making a change

1. Create a branch from the latest `main`, such as `fix/semester-match` or `feat/new-option`.
2. Keep each pull request to one fix or feature. For a large change, open an issue first.
3. Start commit messages with `feat:`, `fix:`, `docs:`, `refactor:`, `ci:` or `chore:`.
4. Don't change version numbers. The maintainer does that at release time.

## Checks

Run these before opening a pull request. They also run on every pull request.

```bash
playwright install chromium   # first time only
python tests/check_version.py
python -m src.automator
python tests/check_extension.py
```

## Privacy

Never commit or post your IPB username, password, real logbook data or proof files. Hide them in screenshots and logs too.
