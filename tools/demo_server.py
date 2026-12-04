#!/usr/bin/env python3
"""
Demo server: the real app against a simulated Mist API, for trying the UI and
taking screenshots. It never contacts Mist - requests.Session is replaced by
an in-memory fake with fictional orgs, and moves/returns only change that
fake.

    python3 tools/demo_server.py               # http://127.0.0.1:5031, ~300 licenses
    python3 tools/demo_server.py --licenses 12 # small set (user-guide screenshots)

Sign in as  demo / demo-password . Everything lives in a temporary folder that
is deleted on exit.
"""

import argparse
import json
import random
import sys
import tempfile
import textwrap
import time
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import requests  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402

import app as webapp  # noqa: E402

BASE = "https://api.eu.mist.com/api/v1"
SRC = "6f0c1a52-3b7e-4c11-9a2d-1e5f00a0b001"
DESTS = {
    "a1d47e90-52c3-4f6b-8e21-77c9b2d0c002": "Acme Retail Stores",
    "c93b2f18-0e44-4d8a-b6f1-3a2e5c7dc003": "Acme Distribution Centres",
    "e57a9c03-91bd-4a7e-a0c4-5d8f1e2bc004": "Globex Head Office",
}
HIDDEN = "0b8e4d27-6c1f-4e93-b5a2-9f3d7c1ec099"   # an org the demo token "can't read"
NAMES = {SRC: "Acme License Master", **DESTS}
TYPES = ["SUB-MAN", "SUB-MAN", "SUB-MAN", "SUB-EX12", "SUB-EX24", "SUB-EX48", "SUB-WAN1",
         "SUB-WAN2", "SUB-VNA", "SUB-AST", "SUB-SRX1", "SUB-PMA"]
DAY = 86400


def build_state(n: int, seed: int = 7) -> dict:
    rnd = random.Random(seed)
    now = time.time()
    licenses, amendments = [], []
    for i in range(n):
        sub = f"SUB-{104400 + i * 7:07d}"
        typ = TYPES[i % len(TYPES)] if n <= 12 else rnd.choice(TYPES)
        qty = rnd.choice([5, 10, 20, 40, 80, 100, 250, 500, 1000, 1200])
        start = now + rnd.randint(-900, 400) * DAY
        end = time.mktime((rnd.choice([2027, 2028, 2029, 2030, 2031]), 6, 30, 0, 0, 0, 0, 0, -1))
        moved = 0
        if rnd.random() < 0.2:
            moved = rnd.randint(1, max(1, qty // 4))
            dst = rnd.choice(list(DESTS) + [HIDDEN] * (1 if rnd.random() < 0.1 else 0))
            amendments.append({"id": f"7d2f4a10-aaaa-4c3e-9e0f-{i:012d}", "subscription_id": sub, "type": typ,
                               "quantity": -moved, "dst_org_id": dst, "start_time": now - rnd.randint(1, 90) * DAY,
                               "end_time": end})
        licenses.append({"subscription_id": sub, "type": typ, "quantity": qty,
                         "remaining_quantity": qty - moved, "start_time": start, "end_time": end})
    # one expired and one fully-used subscription, which the app must hide
    licenses.append({"subscription_id": "SUB-0098120", "type": "SUB-MAN", "quantity": 400,
                     "remaining_quantity": 400, "start_time": now - 900 * DAY, "end_time": now - DAY})
    licenses.append({"subscription_id": "SUB-0098121", "type": "SUB-AST", "quantity": 10,
                     "remaining_quantity": 0, "start_time": now - 90 * DAY, "end_time": now + 900 * DAY})
    return {"licenses": licenses, "amendments": amendments}


def make_fake(state: dict):
    counter = [0]

    def fake(session, method, url, timeout=None, **kwargs):
        resp = requests.Response()
        resp.url, resp.status_code, body = url, 200, {}
        tail = url.split("/orgs/")[-1]
        if method == "GET" and tail.endswith("/licenses"):
            body = state
        elif method == "GET" and tail in NAMES:
            body = {"name": NAMES[tail]}
        elif method == "GET":
            resp.status_code, body = 403, {"detail": "You do not have access to this org"}
        elif method == "PUT":
            p = kwargs["json"]
            if p["op"] == "amend":
                lic = next(x for x in state["licenses"] if x["subscription_id"] == p["subscription_id"])
                lic["remaining_quantity"] -= p["quantity"]
                counter[0] += 1
                state["amendments"].append({
                    "id": f"demo-move-{counter[0]}", "subscription_id": lic["subscription_id"],
                    "type": lic["type"], "quantity": -p["quantity"], "dst_org_id": p["dst_org_id"],
                    "start_time": time.time(), "end_time": lic["end_time"]})
            else:
                amd = next(x for x in state["amendments"] if x["id"] == p["amendment_id"])
                state["amendments"].remove(amd)
                lic = next(x for x in state["licenses"] if x["subscription_id"] == amd["subscription_id"])
                lic["remaining_quantity"] -= amd["quantity"]
        resp._content = json.dumps(body).encode()
        return resp

    return fake


INI = """[mist]
base_url = {base}
api_token = demo-not-a-real-token

[source]
org_id = {src}

[destinations]
org_ids = {dests}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--licenses", type=int, default=300, help="number of demo subscriptions (default 300)")
    parser.add_argument("--port", type=int, default=5031)
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="ltw-demo-") as tmp:
        folder = Path(tmp)
        (folder / "acme.ini").write_text(INI.format(base=BASE, src=SRC, dests=", ".join(DESTS)))
        (folder / "acme-lab.ini").write_text(INI.format(base=BASE, src="11111111-2222-3333-4444-555555555555",
                                                        dests=next(iter(DESTS))))
        (folder / "web.conf").write_text(textwrap.dedent(f"""\
            [web]
            port = {args.port}
            [user demo]
            password_hash = {generate_password_hash('demo-password')}
            configs = *
            """))
        conf = webapp.load_web_conf(folder / "web.conf", config_folder=folder)
        webapp.CHANGE_LOG = folder / "changes.log"
        state = build_state(args.licenses)
        with mock.patch.object(requests.Session, "request", autospec=True, side_effect=make_fake(state)):
            app = webapp.create_app(conf, config_folder=folder, activity_log=folder / "activity.log")
            print(f"Demo (fake Mist API, {args.licenses} licenses): http://127.0.0.1:{args.port}  "
                  f"- sign in as demo / demo-password")
            app.run(host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
