#!/usr/bin/env python3
"""Stops a commit that would put a key, an email address, a personal path, or a data file into the repo.

Runs by itself before every commit once `git config core.hooksPath scripts/hooks` is set.
Private words (names, project names) go in .git/private-words, one per line: that file stays on this computer."""
import re
import subprocess
import sys
from pathlib import Path

KEYS = {
    "a Claude or OpenAI key": r"sk-[A-Za-z0-9_\-]{16,}",
    "an AWS key": r"\b(AKIA|ASIA)[A-Z0-9]{16}\b",
    "a GitHub token": r"\b(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})",
    "a Google key": r"\bAIza[A-Za-z0-9_\-]{30,}",
    "a Slack token": r"\bxox[abprs]-[A-Za-z0-9\-]{10,}",
    "a Stripe key": r"\b[sr]k_(live|test)_[A-Za-z0-9]{16,}",
    "a Hugging Face token": r"\bhf_[A-Za-z0-9]{25,}",
    "a login token": r"\beyJ[A-Za-z0-9_\-]{12,}\.eyJ[A-Za-z0-9_\-]{12,}\.",
    "a private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "a key or password written out": r"(?i)\b(api[_\-]?key|secret|passw(or)?d|access[_\-]?token|auth[_\-]?token|private[_\-]?key)\b[\"']?\s*[:=]\s*[\"'][A-Za-z0-9+/_\-]{12,}[\"']",
}
EMAIL = re.compile(r"\b[\w.+\-]+@[\w\-]+\.(com|net|org|io|dev|me|co|ai|app|edu|gov)\b", re.I)
EMAIL_OK = re.compile(r"@(users\.noreply\.github\.com|example\.(com|org))$", re.I)
PATHS = re.compile(r"(/Users/(?!you\b|name\b|someone\b)[A-Za-z0-9._\-]+|/Volumes/(?!Drive\b)[A-Za-z0-9._\-]+|/home/(?!you\b|someone\b)[a-z0-9._\-]+/|[A-Z]:\\\\Users\\\\)")
DATA = {".csv", ".tsv", ".psv", ".parquet", ".pq", ".jsonl", ".ndjson", ".xlsx", ".xlsm", ".xls", ".db", ".sqlite", ".sqlite3", ".duckdb", ".gz", ".zip", ".pem", ".key", ".p12", ".env", ".log", ".arrow", ".feather"}
BIG = 3_000_000


def git(*a, text=True):
    return subprocess.run(["git", *a], capture_output=True, text=text, check=True).stdout


def check(name, data, private=()):
    """Everything wrong with one file, as plain sentences. Never prints what it found, only where."""
    out, p = [], Path(name)
    if p.suffix.lower() in DATA or p.name.startswith(".env"):
        return ["is a data or key file"]
    if len(data) > BIG:
        out.append(f"is {len(data) / 1e6:.0f} MB, which looks like data")
    if b"\0" in data[:8000]:
        return out
    built = name.startswith("chart_mcp/web/") or p.name in ("package-lock.json", "uv.lock")
    for i, line in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
        for what, rx in KEYS.items():
            if re.search(rx, line):
                out.append(f"line {i} looks like {what}")
        if any(not EMAIL_OK.search(m.group()) for m in EMAIL.finditer(line)) and not built:
            out.append(f"line {i} has an email address")
        if PATHS.search(line):
            out.append(f"line {i} has a personal folder path")
        for w in private:
            if re.search(rf"(?<![A-Za-z]){re.escape(w)}(?![A-Za-z])", line, re.I):
                out.append(f"line {i} has one of your private words")
    return out


def main():
    everything = "--all" in sys.argv
    root = Path(git("rev-parse", "--show-toplevel").strip())
    f = Path(git("rev-parse", "--absolute-git-dir").strip()) / "private-words"
    private = [w.strip() for w in f.read_text().splitlines() if w.strip()] if f.exists() else []
    if everything:
        names = git("ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0")
        files = [(n, (root / n).read_bytes()) for n in names if n and (root / n).is_file()]
    else:
        names = git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").split("\0")
        files = [(n, git("show", f":{n}", text=False)) for n in names if n]
    bad = [f"  {n}: {w}" for n, d in files for w in check(n, d, private)]
    if bad:
        print("Commit stopped. These would leak something private:\n" + "\n".join(bad[:60]))
        return 1
    print(f"Clean: {len(files)} files, no keys, emails, personal paths or data.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
