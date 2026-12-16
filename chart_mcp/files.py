"""Browse folders for data files. Read-only, and key files are never listed or opened."""
import os
import re

DATA_EXT = {
    ".csv": "csv", ".tsv": "csv", ".txt": "csv", ".psv": "csv",
    ".parquet": "parquet", ".pq": "parquet",
    ".json": "json", ".jsonl": "json", ".ndjson": "json",
    ".xlsx": "excel", ".xlsm": "excel",
    ".db": "sqlite", ".sqlite": "sqlite", ".sqlite3": "sqlite",
}
GZ_OK = {".csv", ".tsv", ".json", ".jsonl", ".ndjson", ".txt"}

# File names that smell like credentials. These never show up and never open.
SECRET_FILE = re.compile(
    r"(^\.|secret|credential|passw|private|api[_\- ]?key|(^|[_\-. ])keys?([_\-. ]|$)|key[_\- ]?id|"
    r"token|\.env|id_rsa|id_ed25519|keychain|wallet|seed[_\- ]?phrase|cookies?([_\-. ]|$)|oauth|service[_\- ]?account)",
    re.I,
)
SECRET_DIR = {"library", "node_modules", "__pycache__", "venv", "site-packages"}


class FileRefused(ValueError):
    pass


def kind_of(name: str):
    stem, ext = os.path.splitext(name.lower())
    if ext == ".gz":
        ext2 = os.path.splitext(stem)[1]
        return DATA_EXT.get(ext2) if ext2 in GZ_OK else None
    return DATA_EXT.get(ext)


def is_secret(name: str) -> bool:
    return bool(SECRET_FILE.search(name))


def check(path: str) -> str:
    """Resolve a path and refuse anything that isn't an ordinary data file."""
    real = os.path.realpath(os.path.expanduser(path))
    if not os.path.isfile(real):
        raise FileRefused("That file doesn't exist.")
    for name in (os.path.basename(path), os.path.basename(real)):
        if is_secret(name):
            raise FileRefused("That looks like a key or password file. Chart-MCP never opens those.")
    if any(p.startswith(".") for p in real.split(os.sep) if p):
        raise FileRefused("That file is inside a hidden folder. Chart-MCP doesn't open those.")
    if not kind_of(real):
        raise FileRefused("Chart-MCP reads CSV, TSV, Parquet, JSON, Excel and SQLite files.")
    return real


def places():
    home = os.path.expanduser("~")
    out = [{"name": "Home", "path": home}]
    for d in ("Desktop", "Documents", "Downloads"):
        p = os.path.join(home, d)
        if os.path.isdir(p):
            out.append({"name": d, "path": p})
    try:
        for v in sorted(os.listdir("/Volumes")):
            p = os.path.join("/Volumes", v)
            if os.path.isdir(p) and not os.path.islink(p) and not v.startswith("."):
                out.append({"name": v, "path": p})
    except OSError:
        pass
    return out


def browse(path: str | None = None, query: str = ""):
    path = os.path.realpath(os.path.expanduser(path or "~"))
    if not os.path.isdir(path):
        raise FileRefused("That folder doesn't exist.")
    if any(p.startswith(".") for p in path.split(os.sep) if p):
        raise FileRefused("Chart-MCP doesn't look inside hidden folders.")
    dirs, files, other = [], [], 0
    q = query.lower()
    try:
        entries = list(os.scandir(path))
    except PermissionError:
        raise FileRefused("macOS won't let Chart-MCP read that folder.")
    for e in entries:
        if e.name.startswith("."):
            continue
        try:
            if e.is_dir():
                if e.name.lower() not in SECRET_DIR and q in e.name.lower():
                    dirs.append({"name": e.name, "path": e.path})
            elif is_secret(e.name) or not kind_of(e.name):
                other += 1
            elif q in e.name.lower():
                st = e.stat()
                files.append({"name": e.name, "path": e.path, "kind": kind_of(e.name),
                              "size": st.st_size, "modified": st.st_mtime})
        except OSError:
            continue
    dirs.sort(key=lambda d: d["name"].lower())
    files.sort(key=lambda d: d["name"].lower())
    return {"path": path, "parent": os.path.dirname(path) if path != "/" else None,
            "places": places(), "dirs": dirs, "files": files, "not_shown": other}
