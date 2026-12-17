"""Chart-MCP's local server. Answers only this computer, and only its own page and MCP server."""
import argparse
import asyncio
import contextlib
import hashlib
import json
import math
import mimetypes
import os
import threading
import webbrowser
from pathlib import Path

import numpy as np
import uvicorn
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from . import files
from .data import DataError, Store
from .look import Looker
from .query import Engine
from .state import Session

WEB = Path(__file__).parent / "web"
PORT = int(os.environ.get("CHART_MCP_PORT", "8865"))


def to_json(o):
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.floating):
        return float(o) if np.isfinite(o) else None
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, np.bool_):
        return bool(o)
    raise TypeError(type(o).__name__)


def caller(req):
    return "Claude" if req.headers.get("x-chart-mcp-caller") == "claude" else "you"


def gaps(o):
    if isinstance(o, dict):
        return {k: gaps(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [gaps(v) for v in o]
    return None if isinstance(o, float) and not math.isfinite(o) else o


class J(JSONResponse):
    def render(self, content):
        try:
            return json.dumps(content, default=to_json, separators=(",", ":"), allow_nan=False).encode()
        except ValueError:      # a sum that came out as "not a number" is a gap, not a broken answer
            return json.dumps(gaps(content), default=to_json, separators=(",", ":")).encode()


def build(port=PORT):
    store = Store()
    engine = Engine(store)
    session = Session(store, engine)
    looker = Looker(session, port)
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    origins = {f"http://{h}" for h in hosts}

    def guard(fn, body=True):
        """Refuse other websites: the address must be ours, the caller must be ours, and writes need JSON."""
        async def run(req):
            if req.headers.get("host") not in hosts:
                return J({"error": "wrong address"}, 403)
            org = req.headers.get("origin")
            if org and org not in origins or req.headers.get("sec-fetch-site") in ("cross-site", "same-site"):
                return J({"error": "Chart-MCP only answers its own page."}, 403)
            try:
                if req.method == "POST":
                    if "application/json" not in req.headers.get("content-type", ""):
                        return J({"error": "send JSON"}, 415)
                    return await fn(req, await req.json())
                return await fn(req)
            except (DataError, files.FileRefused) as e:
                return J({"error": str(e)}, 400)
            except KeyError as e:
                return J({"error": f"missing {e}"}, 400)
            except RuntimeError as e:
                return J({"error": str(e)}, 400)
        return run

    async def state(req):
        return J(session.public(caller(req)))

    async def browse(req, b):
        return J(await run_in_threadpool(files.browse, b.get("path"), b.get("query", "")))

    async def act(req, b):
        who = caller(req)
        slow = b.get("do") in ("hunt", "open", "derive", "join", "stack", "select", "tweak", "make", "dig")
        return J(await run_in_threadpool(session.act, b, who) if slow else session.act(b, who))

    async def frames(req, b):
        """Several requests at once; one failing doesn't spoil the others."""
        def work():
            out = []
            for r in b["frames"]:
                try:
                    out.append(engine.frame(r))
                except (DataError, files.FileRefused) as e:
                    out.append({"error": str(e)})
                except Exception as e:  # an analysis that can't handle odd data
                    out.append({"error": f"Couldn't work this out from that data ({type(e).__name__})."})
            return out
        return J(await run_in_threadpool(work))

    async def suggest(req, b):
        session.may(caller(req), b["ds"])
        return J(await run_in_threadpool(session.suggest, b["ds"], b.get("family")))

    async def ways(req, b):
        session.may(caller(req), *session.behind(b))
        return J({"ways": await run_in_threadpool(session.ways, b.get("chart"), b.get("into"))})

    async def sql(req, b):
        who = caller(req)
        session.reads(who, *(store.parse(b["sql"], session.sealed(who))[2] if who == "Claude" else ()))
        return J(await run_in_threadpool(store.sql, b["sql"], min(int(b.get("limit", 200)), 5000), session.sealed(who)))

    async def find(req, b):
        from .patterns.find import find_patterns
        session.reads(caller(req), b.get("ds") or session.s["ds"])
        session.tell("busy", {"text": "Looking for patterns"})
        try:
            r = await run_in_threadpool(find_patterns, engine, b.get("ds") or session.s["ds"], b.get("target"), b.get("filter"))
        finally:
            session.tell("busy", {"text": ""})
        session.s["findings"] = r
        if b.get("show", True):
            session.s["view"] = "findings"
        session.rev += 1
        session.log(caller(req), "looked for patterns")
        session.tell()
        return J(r)

    async def look(req, b):
        session.reads(caller(req), *session.behind(b))
        png, details = await looker.shoot(b)
        return Response(png, media_type="image/png", headers={"x-chart-mcp-details": json.dumps(details)[:30000].encode("ascii", "replace").decode()})

    async def captured(req, b):
        looker.deliver(b["id"], b)
        return J({"ok": True})

    def allowed(path, kinds):
        """Where an export may go: where it was asked for, never inside Chart-MCP or over an existing file."""
        path = os.path.realpath(os.path.expanduser(path))
        home = os.path.realpath(Path(__file__).parent.parent)
        if path == home or path.startswith(home + os.sep):
            raise DataError("Chart-MCP never saves data inside its own folder. Pick somewhere else.")
        if Path(path).suffix.lower() not in kinds:
            raise DataError(f"This exports as {', '.join(kinds)}.")
        if not os.path.isdir(os.path.dirname(path)):
            raise DataError("That folder doesn't exist.")
        if os.path.lexists(path):
            raise DataError("There's already a file with that name. Chart-MCP won't replace it.")
        return path

    def write(path, data):
        try:
            with open(path, "xb") as f:
                f.write(data)
        except FileExistsError:
            raise DataError("There's already a file with that name. Chart-MCP won't replace it.") from None
        except OSError as e:
            raise DataError(f"Couldn't save there: {e.strerror}.") from None
        return {"path": path, "bytes": len(data)}

    async def export(req, b):
        kinds = (".png", ".svg", ".html") if b.get("view") == "board" else (".png", ".svg", ".csv", ".html")
        path = allowed(b["path"], kinds)        # refuse before drawing anything
        session.reads(caller(req), *session.behind(b))
        ext = Path(path).suffix.lower()
        data, _ = await looker.shoot({"chart": b.get("chart"), "view": b.get("view"), "as": ext[1:], "numbers": bool(b.get("numbers")), "by": str(b.get("by") or "")[:80]})
        return J(await run_in_threadpool(write, path, data))

    async def numbers(req, b):
        session.reads(caller(req), *session.behind(b))
        text, _ = await looker.shoot({"chart": b.get("chart"), "as": "json", "limit": min(int(b.get("limit", 200)), 5000)})
        return Response(text, media_type="application/json")

    async def manifest(req):
        return J(session.manifest)

    async def events(req):
        queue = asyncio.Queue()
        session.loop = asyncio.get_running_loop()
        # the hidden browser that draws pictures doesn't count as an open tab
        session.listeners.add(queue)

        async def stream():
            try:
                # a tab left open through an update hears a new build and reloads itself
                build = hashlib.sha1((WEB / "app.js").read_bytes()).hexdigest()[:12]
                yield f'retry: 1000\n\nevent: hello\ndata: {{"build": "{build}"}}\n\nevent: state\ndata: {{}}\n\n'
                while True:
                    try:
                        ev, data = await asyncio.wait_for(queue.get(), 15)
                        yield f"event: {ev}\ndata: {json.dumps(data, default=to_json)}\n\n"
                    except asyncio.TimeoutError:
                        yield ": still here\n\n"
            finally:
                session.listeners.discard(queue)
        return StreamingResponse(stream(), media_type="text/event-stream", headers={"cache-control": "no-store"})

    async def page(req):
        if req.headers.get("host") not in hosts:
            return Response("wrong address", 403)
        rel = req.path_params.get("path") or "index.html"
        f = (WEB / rel).resolve()
        if not f.is_relative_to(WEB.resolve()) or not f.is_file():
            f = WEB / "index.html"
        h = {"cache-control": "no-cache", "x-frame-options": "DENY", "referrer-policy": "no-referrer", "x-content-type-options": "nosniff",
             "content-security-policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'none'"}
        return Response(f.read_bytes(), media_type=mimetypes.guess_type(f.name)[0] or "application/octet-stream", headers=h)


    routes = [Route("/api/state", guard(state)), Route("/api/manifest", guard(manifest)), Route("/api/events", guard(events))]
    for name, fn in {"browse": browse, "act": act, "frames": frames, "suggest": suggest, "ways": ways, "sql": sql, "find": find, "look": look, "captured": captured, "export": export, "numbers": numbers}.items():
        routes.append(Route(f"/api/{name}", guard(fn), methods=["POST"]))
    routes += [Route("/", page), Route("/{path:path}", page)]
    app = Starlette(routes=routes)
    app.state.session, app.state.store, app.state.engine = session, store, engine
    return app


def warm():
    with contextlib.suppress(Exception):
        import ruptures, sklearn.cluster, sklearn.decomposition, sklearn.metrics, statsmodels.tsa.holtwinters, statsmodels.tsa.seasonal  # noqa


def main():
    ap = argparse.ArgumentParser(prog="chart-mcp", description="Open Chart-MCP in your browser. Closing this window stops it.")
    ap.add_argument("files", nargs="*", help="data files to open right away")
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    with contextlib.suppress(OSError):
        os.nice(10)
    app = build(a.port)
    for f in a.files:
        try:
            app.state.session.act({"do": "open", "path": f})
        except (DataError, files.FileRefused) as e:
            print(f"Skipped {os.path.basename(f)}: {e}")
    url = f"http://localhost:{a.port}"
    print(f"\n  Chart-MCP is running at {url}\n  Close this window to stop it. Your data is only in memory and is gone when it stops.\n", flush=True)

    # The maths libraries take a few seconds to load the first time. Do it now, out of the way, so no chart waits for them.
    threading.Thread(target=warm, daemon=True).start()

    class Server(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets)
            if self.started and not a.no_browser:
                webbrowser.open(url)
    # no access log: addresses and file names shouldn't pile up in a terminal
    Server(uvicorn.Config(app, host="127.0.0.1", port=a.port, log_level="warning", access_log=False, timeout_graceful_shutdown=1)).run()


if __name__ == "__main__":
    main()
