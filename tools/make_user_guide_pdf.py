#!/usr/bin/env python3
"""
docs/USER_GUIDE.md -> docs/USER_GUIDE.pdf (A4), via styled HTML printed by
headless Google Chrome over the DevTools protocol.

    pip install markdown websocket-client      # build-time only
    python3 tools/make_user_guide_pdf.py       # version read from app.py

Each numbered section starts on a new page; images and tables aren't split
across pages.
"""
import base64
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import markdown
import websocket

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
OUT = DOCS / "USER_GUIDE.pdf"
CHROME_CANDIDATES = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                     "google-chrome", "chromium", "chromium-browser"]
PORT = 9334

CSS = """
@page { size: A4; margin: 18mm 16mm 20mm 16mm; }
body { font: 10.5pt/1.5 -apple-system, "Helvetica Neue", Arial, sans-serif; color: #1d2733; }
.cover { border-bottom: 3px solid #0a6cbd; padding-bottom: 10px; margin-bottom: 18px; }
.cover h1 { font-size: 24pt; margin: 0; }
.cover .sub { color: #6b7785; font-size: 11pt; margin-top: 4px; }
h2 { font-size: 16pt; color: #0a6cbd; margin: 0 0 8px; padding-top: 2px; }
h2.newpage { break-before: page; }
h2, h3, p:has(+ table) { break-after: avoid; }
h3 { font-size: 12pt; }
p, li { orphans: 3; widows: 3; }
a { color: #0a6cbd; text-decoration: none; }
code { font: 9.5pt ui-monospace, Menlo, monospace; background: #f0f3f6; padding: 1px 4px; border-radius: 3px; }
blockquote { margin: 10px 0; padding: 8px 12px; background: #f4f6f8; border-left: 4px solid #0a6cbd; color: #455260; }
blockquote p { margin: 0; }
img { display: block; max-width: 100%; max-height: 205mm; margin: 8px auto 12px; border: 1px solid #d5dbe2;
      border-radius: 4px; box-shadow: 0 1px 4px rgba(0,0,0,.08); break-inside: avoid; }
img[src*="dry-run"] { max-width: 86%; }
p:has(> img) { break-inside: avoid; }
table { border-collapse: collapse; width: 100%; margin: 8px 0 14px; font-size: 9.5pt; break-inside: avoid; }
tr { break-inside: avoid; }
th, td { border: 1px solid #dde3ea; padding: 5px 8px; text-align: left; vertical-align: top; }
th { background: #f0f3f6; }
"""


def version() -> str:
    m = re.search(r'^__version__ = "([^"]+)"', (ROOT / "app.py").read_text(), re.M)
    return m.group(1)


def chrome() -> str:
    for c in CHROME_CANDIDATES:
        if Path(c).exists() or shutil.which(c):
            return c
    raise SystemExit("Google Chrome / Chromium not found")


def main():
    ver = version()
    md = (DOCS / "USER_GUIDE.md").read_text()
    md = md.replace("](../README.md)", "](https://github.com/keeleyp/mist-license-transfer-web#readme)")
    _title, body_md = md.split("\n", 1)
    body = markdown.markdown(body_md, extensions=["tables", "toc", "sane_lists"]).replace("<hr />", "")
    body = re.sub(r'<h2 id="(\d+-)', r'<h2 class="newpage" id="\1', body)
    html = f"""<!doctype html><html><head><meta charset="utf-8">
<title>Mist License Transfer (web) - User Guide</title><style>{CSS}</style></head><body>
<div class="cover"><h1>Mist License Transfer (web)</h1>
<div class="sub">User Guide &middot; v{ver} &middot; github.com/keeleyp/mist-license-transfer-web</div></div>
{body}</body></html>"""
    html_path = DOCS / "_user_guide_print.html"   # next to images/ so relative paths resolve
    html_path.write_text(html)

    profile = tempfile.mkdtemp()
    proc = subprocess.Popen([chrome(), "--headless=new", f"--remote-debugging-port={PORT}",
                             f"--user-data-dir={profile}", "--no-first-run", "--allow-file-access-from-files",
                             "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        page = None
        for _ in range(50):
            try:
                page = next(t for t in json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json"))
                            if t["type"] == "page")
                break
            except Exception:
                time.sleep(0.2)
        if not page:
            raise SystemExit("Chrome didn't start")
        ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=60)
        n = [0]

        def cdp(method, **params):
            n[0] += 1
            ws.send(json.dumps({"id": n[0], "method": method, "params": params}))
            while True:
                msg = json.loads(ws.recv())
                if msg.get("id") == n[0]:
                    if "error" in msg:
                        raise RuntimeError(msg["error"])
                    return msg.get("result", {})

        cdp("Page.enable")
        cdp("Page.navigate", url=html_path.as_uri())
        for _ in range(100):
            r = cdp("Runtime.evaluate", returnByValue=True, expression=(
                "document.readyState==='complete' && [...document.images].every(i=>i.complete && i.naturalWidth>0)"))
            if r["result"].get("value"):
                break
            time.sleep(0.1)
        else:
            raise SystemExit("images did not load")
        footer = ('<div style="font:8px Helvetica,Arial,sans-serif;color:#8a96a3;width:100%;padding:0 16mm;'
                  'display:flex;justify-content:space-between"><span>Mist License Transfer (web) &mdash; User Guide v'
                  f'{ver}</span><span>Page <span class="pageNumber"></span> of <span class="totalPages"></span>'
                  '</span></div>')
        pdf = cdp("Page.printToPDF", printBackground=True, preferCSSPageSize=True, displayHeaderFooter=True,
                  headerTemplate="<span></span>", footerTemplate=footer)["data"]
        OUT.write_bytes(base64.b64decode(pdf))
        print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB, v{ver})")
    finally:
        proc.terminate()
        html_path.unlink(missing_ok=True)
        shutil.rmtree(profile, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
