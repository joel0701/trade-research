"""Add sections that .env.example has and your .env lacks (e.g. a newly supported vendor).

    cd backend && uv run python -m app.env_sync           # show what would be added
    cd backend && uv run python -m app.env_sync --apply   # add it (backs up .env first)

Only appends: lines already in .env, including your keys and values, are never changed or
reordered. A section counts as present if .env mentions any of its variables, set or commented.
"""
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VAR = re.compile(r"^\s*#?\s*([A-Z][A-Z0-9_]*)\s*=", re.M)


def sections(example: str) -> list[str]:
    """Blocks of the example file, split at blank lines; the header comment above a block of
    variables stays with it."""
    blocks = [b.strip("\n") for b in re.split(r"\n\s*\n", example) if b.strip()]
    merged: list[str] = []
    pending = ""  # comment-only blocks (headings, notes) waiting for the next block of variables
    for b in blocks:
        if VAR.search(b):
            merged.append((pending + "\n\n" + b).strip("\n") if pending else b)
            pending = ""
        else:
            pending = (pending + "\n\n" + b).strip("\n") if pending else b
    return merged


def missing_sections(env: str, example: str) -> list[str]:
    have = set(VAR.findall(env))
    return [s for s in sections(example) if not (set(VAR.findall(s)) & have)]


def log_missing() -> None:
    """At startup: say if .env lacks sections that .env.example has (never changes the file)."""
    import logging

    try:
        env_path = ROOT / ".env"
        if not env_path.exists():
            return
        todo = missing_sections(env_path.read_text(), (ROOT / ".env.example").read_text())
    except OSError:
        return
    if todo:
        names = "; ".join(", ".join(dict.fromkeys(VAR.findall(s))) for s in todo)
        logging.getLogger(__name__).info(
            ".env lacks %d section(s) from .env.example (%s). To add them, keeping your values: "
            "cd backend && uv run python -m app.env_sync --apply", len(todo), names)


def main(argv: list[str]) -> int:
    env_path, example_path = ROOT / ".env", ROOT / ".env.example"
    example = example_path.read_text()
    if not env_path.exists():
        print(f"No .env yet. Create it with:  cp {example_path} {env_path}")
        return 1
    env = env_path.read_text()
    print(f"Checking {env_path} against {example_path.name}")
    todo = missing_sections(env, example)
    if not todo:
        print(".env already has every section in .env.example. Nothing to add.")
        return 0
    names = [", ".join(dict.fromkeys(VAR.findall(s))) for s in todo]
    print(f"{len(todo)} section(s) in .env.example are missing from .env:")
    for n in names:
        print(f"  - {n}")
    if "--apply" not in argv:
        print("\nRun again with --apply to add them (your existing lines stay as they are).")
        return 0
    backup = env_path.with_name(f".env.bak-{datetime.now():%Y%m%d-%H%M%S}")
    shutil.copy2(env_path, backup)
    stamp = f"# ── Added from .env.example on {datetime.now():%Y-%m-%d} ──"
    env_path.write_text(env.rstrip("\n") + "\n\n" + stamp + "\n\n" + "\n\n".join(todo) + "\n")
    print(f"\nAdded at the end of {env_path}. Backup of the previous file: {backup}")
    print("Fill in the keys you use, then restart the backend.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
