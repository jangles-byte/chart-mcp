"""Pictures of charts, so Claude can see them.

First choice: the Chart-MCP tab that's already open draws the chart and hands the picture over, so what Claude
sees is what's on screen. If no tab answers, or the tab can't draw it (it may be left over from an older version),
a hidden browser draws it and closes. Pictures stay in memory."""
import asyncio
import base64
import itertools

_ids = itertools.count(1)


def unpack(r):
    return (r["text"].encode() if "text" in r else base64.b64decode(r["png"].split(",", 1)[1])), r.get("details") or {}


class Looker:
    def __init__(self, session, port):
        self.session, self.port = session, port
        self.waiting: dict[str, asyncio.Future] = {}
        self.lock = asyncio.Lock()

    async def shoot(self, want):
        """want = {chart|view, w, h, as}. `as` is png, svg, csv, html or json. Returns (bytes, details)."""
        if self.session.listeners:
            rid = f"p{next(_ids)}"
            fut = asyncio.get_running_loop().create_future()
            self.waiting[rid] = fut
            self.session.tell("capture", {"id": rid, **want})
            try:
                return await asyncio.wait_for(fut, 9)
            except asyncio.TimeoutError:
                pass
            except RuntimeError as tab:
                try:
                    return await self.hidden(want)
                except Exception:
                    raise tab from None
            finally:
                self.waiting.pop(rid, None)
        return await self.hidden(want)

    def deliver(self, rid, body):
        fut = self.waiting.get(rid)
        if fut and not fut.done():
            if body.get("error"):
                fut.set_exception(RuntimeError(body["error"]))
            else:
                fut.set_result(unpack(body))

    async def hidden(self, want):
        from playwright.async_api import async_playwright
        async with self.lock:
            async with async_playwright() as p:
                browser = None
                for kw in ({}, {"channel": "chrome"}, {"channel": "msedge"}):
                    try:
                        browser = await p.chromium.launch(args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"], **kw)
                        break
                    except Exception:
                        continue
                if not browser:
                    raise RuntimeError("Open Chart-MCP in a browser tab so Claude can see it, or install Chrome.")
                try:
                    page = await browser.new_page(viewport={"width": 1440, "height": 900})
                    await page.goto(f"http://127.0.0.1:{self.port}/?quiet=1")
                    await page.wait_for_function("window.chartReady === true", timeout=20000)
                    r = await page.evaluate("w => window.chartCapture(w)", want)
                    if r.get("error"):
                        raise RuntimeError(r["error"])
                    return unpack(r)
                finally:
                    await browser.close()
