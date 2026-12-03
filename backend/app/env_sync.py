"""Bring your .env up to date with .env.example: same sections in the same order (AI models,
then data sources, then app settings), with every value you set kept.

    cd backend && uv run python -m app.env_sync           # show what would change
    cd backend && uv run python -m app.env_sync --apply   # rewrite .env (backs it up first)

How the new file is built: .env.example is copied line by line, and wherever it has a setting
you already have in .env, your line is used instead (your value, set or commented out). Settings
and notes of yours that .env.example doesn't have are kept in a section at the end. Before
writing, the new file is checked to give the app exactly the same values as the old one; if it
doesn't, nothing is written.
"""
import io
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VAR = re.compile(r"^\s*#?\s*(?:export\s+)?([A-Z][A-Z0-9_]*)\s*=", re.M)
ACTIVE = re.compile(r"^\s*(?:export\s+)?([A-Z][A-Z0-9_]*)\s*=")
COMMENTED = re.compile(r"^\s*#\s*(?:export\s+)?([A-Z][A-Z0-9_]*)\s*=")
OLD_STAMP = re.compile(r"^#\s*──\s*Added from \.env\.example on")
EXTRAS_HEADING = "# ═══════════════════ Other settings (kept from your previous .env) ═══════════════════"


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
    """Sections of the example none of whose settings .env mentions (set or commented out)."""
    have = set(VAR.findall(env))
    return [s for s in sections(example) if not (set(VAR.findall(s)) & have)]


def values(text: str) -> dict[str, str | None]:
    """What the app reads from a .env text (python-dotenv: the last line for a name wins)."""
    from dotenv import dotenv_values

    return dict(dotenv_values(stream=io.StringIO(text)))


def changed_settings(old: str, new: str) -> list[str]:
    """Settings the app would read differently from the new text. A setting the old file lacked
    that comes in empty (e.g. `OPENAI_API_KEY=` from a newly added section) isn't a change: an
    empty key counts as not set, as in a fresh copy of .env.example."""
    a, b = values(old), values(new)
    return sorted(k for k in set(a) | set(b)
                  if a.get(k) != b.get(k) and not (k not in a and b.get(k) in ("", None)))


def rebuild(env: str, example: str) -> tuple[str, list[str]]:
    """(new .env text in the example's layout, lines of yours kept in the extras section)."""
    lines = env.splitlines()
    active: dict[str, int] = {}     # name -> index of the line that's in effect (the last one)
    commented: dict[str, int] = {}  # name -> first commented-out line, for names never set
    for i, line in enumerate(lines):
        if m := ACTIVE.match(line):
            active[m.group(1)] = i
        elif (m := COMMENTED.match(line)) and m.group(1) not in commented:
            commented[m.group(1)] = i
    # Where each setting goes: the example's real (uncommented) line for it, else its first
    # mention. Other mentions (e.g. "# SEC_USER_AGENT=TradeResearch your.name@example.com") stay
    # as they are, so a value of yours is placed exactly once.
    ex_lines = example.splitlines()
    home: dict[str, int] = {}
    for j, line in enumerate(ex_lines):
        if m := ACTIVE.match(line):
            home[m.group(1)] = j
    for j, line in enumerate(ex_lines):
        if (m := COMMENTED.match(line)) and m.group(1) not in home:
            home[m.group(1)] = j
    used: set[int] = set()
    out: list[str] = []
    for j, line in enumerate(ex_lines):
        m = VAR.match(line)
        name = m.group(1) if m and home.get(m.group(1)) == j else None
        if name and name in active:
            out.append(lines[active[name]]); used.add(active[name])
        elif name and name in commented:
            out.append(lines[commented[name]]); used.add(commented[name])
        else:
            out.append(line)
    known = {line.strip() for line in example.splitlines()}
    extras: list[str] = []
    for i, line in enumerate(lines):
        if (i in used or not line.strip() or line.strip() in known or OLD_STAMP.match(line)
                or line.strip() == EXTRAS_HEADING):
            continue
        if (m := ACTIVE.match(line)) and active.get(m.group(1)) != i:
            extras.append(f"# (not used: {m.group(1)} is set again later) {line.strip()}")
        elif (m := COMMENTED.match(line)) and (m.group(1) in active or commented.get(m.group(1)) != i):
            continue  # a commented-out copy of a setting that's already placed
        else:
            extras.append(line)
    text = "\n".join(out).rstrip("\n") + "\n"
    if extras:
        text += "\n" + EXTRAS_HEADING + "\n" + "\n".join(extras) + "\n"
    return text, extras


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
    new, extras = rebuild(env, example)
    if new == env:
        print(".env already matches .env.example's sections and order. Nothing to change.")
        return 0
    changed = changed_settings(env, new)
    if changed:  # never write a file that changes what the app reads
        print(f"Stopped: the rewritten file would change these settings: {', '.join(changed)}. Nothing was written.")
        return 1
    todo = missing_sections(env, example)
    print("It will be rewritten in .env.example's order: AI models (cloud and local), then data sources, then app.")
    print(f"All {len([v for v in values(env)])} settings you set keep their values.")
    if todo:
        print(f"Sections added ({len(todo)}): " + "; ".join(", ".join(dict.fromkeys(VAR.findall(s))) for s in todo))
    if extras:
        print(f"{len(extras)} line(s) of yours that .env.example doesn't have go in a section at the end.")
    if "--apply" not in argv:
        print("\nRun again with --apply to rewrite it (a backup is made first).")
        return 0
    backup = env_path.with_name(f".env.bak-{datetime.now():%Y%m%d-%H%M%S}")
    shutil.copy2(env_path, backup)
    env_path.write_text(new)
    print(f"\nRewrote {env_path}. Backup of the previous file: {backup}")
    print("Fill in any keys you use, then restart the backend.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
