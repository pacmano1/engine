"""Checks an installed engine through its REST API (Windows and macOS runners, test branch only).

Usage:
  engine_check.py populate <engine home> <channel.xml>   first start: H2 in use, channel deployed, 20 HL7 messages
  engine_check.py after-restart <engine home>            second start: channel back, same messages and metadata, ids go on
  engine_check.py stopped <engine home>                  service stopped: database file there, closed cleanly
  engine_check.py load <engine home> <channel.xml>       any database: channel deployed, 20 HL7 messages (4.7.0 control)
  engine_check.py more <engine home>                     20 more HL7 messages to the deployed channel
"""
import json
import os
import pathlib
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from http.cookiejar import CookieJar

BASE = "https://127.0.0.1:%s/api" % os.environ.get("OIE_API_PORT", "8443")
CHANNEL = "33538c13-5a0c-4399-9aca-b300a92cd712"
COUNT = 20
CONTEXT = ssl.create_default_context()
CONTEXT.check_hostname = False
CONTEXT.verify_mode = ssl.CERT_NONE
OPENER = urllib.request.build_opener(urllib.request.HTTPSHandler(context=CONTEXT),
                                     urllib.request.HTTPCookieProcessor(CookieJar()))
FAILURES = []


def check(ok, what):
    print(("PASS " if ok else "FAIL ") + what, flush=True)
    if not ok:
        FAILURES.append(what)


def api(method, path, body=None, content_type=None, accept="application/json"):
    data = body.encode("utf-8") if isinstance(body, str) else body
    request = urllib.request.Request(BASE + path, data=data, method=method)
    request.add_header("X-Requested-With", "OpenAPI")
    request.add_header("Accept", accept)
    if content_type:
        request.add_header("Content-Type", content_type)
    with OPENER.open(request, timeout=120) as response:
        text = response.read().decode("utf-8")
        return json.loads(text) if text and accept == "application/json" else text


def login():
    deadline = time.time() + 600
    while True:
        try:
            api("POST", "/users/_login", urllib.parse.urlencode({"username": "admin", "password": "admin"}),
                "application/x-www-form-urlencoded")
            print("logged in", flush=True)
            return
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as e:
            if time.time() > deadline:
                raise SystemExit(f"FAIL the engine did not accept a login within 10 minutes: {e}")
            time.sleep(5)


def hl7(i):
    return (f"MSH|^~\\&|APP|FAC{i}|RCV|RFAC|20261214120000||ADT^A01|MSG{i}|P|2.5\r"
            f"PID|1||MRN{i}||DOE^JOHN\r")


def count():
    return api("GET", f"/channels/{CHANNEL}/messages/count")["long"]


def metadata(message_id):
    entries = api("GET", f"/channels/{CHANNEL}/messages/{message_id}?includeContent=false")["message"]["connectorMessages"]["entry"]
    entries = entries if isinstance(entries, list) else [entries]
    source = [e for e in entries if e["int"] == 0][0]["connectorMessage"]
    items = (source.get("metaDataMap") or {}).get("entry", [])
    items = items if isinstance(items, list) else [items]
    found = {}
    for item in items:
        key = item["string"]
        if isinstance(key, list):
            found[key[0]] = key[1]
    return found


def state():
    status = api("GET", f"/channels/{CHANNEL}/status")
    return status.get("dashboardStatus", status).get("state")


def log_lines(home, needle):
    """Lines containing needle in any file under logs/ (the service may send console output to its own file)."""
    found = []
    for log in sorted((home / "logs").rglob("*")) if (home / "logs").is_dir() else []:
        if log.is_file():
            found += [f"{log.name}: {l}" for l in log.read_text(encoding="utf-8", errors="replace").splitlines() if needle in l]
    return found


def main():
    phase, home = sys.argv[1], pathlib.Path(sys.argv[2])
    appdata = home / "appdata"
    if phase in ("populate", "load"):
        login()
        api("PUT", "/users/1/preferences/firstlogin", "false", "text/plain")
        print("startup lines:", log_lines(home, "with charset") or "none found under logs/", flush=True)
        if phase == "populate":
            check((appdata / "mirthdb.mv.db").is_file(), f"{appdata / 'mirthdb.mv.db'} exists")
            check(not (appdata / "mirthdb").exists(), "no Derby database folder appdata/mirthdb")
        api("POST", "/channels", pathlib.Path(sys.argv[3]).read_text(encoding="utf-8"), "application/xml")
        api("POST", f"/channels/{CHANNEL}/_deploy?returnErrors=true")
        for i in range(1, COUNT + 1):
            api("POST", f"/channels/{CHANNEL}/messages", hl7(i), "text/plain")
        check(count() == COUNT, f"{COUNT} messages stored")
        check(metadata(5) == {"SOURCE": "FAC5", "TYPE": "ADT-A01"}, f"message 5 metadata: {metadata(5)}")
    elif phase == "after-restart":
        login()
        check(state() == "STARTED", f"channel redeployed and started: {state()}")
        check(count() == COUNT, f"all {COUNT} messages back: {count()}")
        check(metadata(5) == {"SOURCE": "FAC5", "TYPE": "ADT-A01"}, f"message 5 metadata back: {metadata(5)}")
        new_id = api("POST", f"/channels/{CHANNEL}/messages", hl7(COUNT + 1), "text/plain")
        print("new message:", new_id, flush=True)
        check(count() == COUNT + 1, "a new message is stored after the restart")
        check(api("GET", f"/channels/{CHANNEL}/messages/maxMessageId")["long"] == COUNT + 1,
              f"message ids go on from {COUNT}")
    elif phase == "more":
        login()
        before = count()
        for i in range(before + 1, before + COUNT + 1):
            api("POST", f"/channels/{CHANNEL}/messages", hl7(i), "text/plain")
        check(count() == before + COUNT, f"{COUNT} more messages stored: {count()}")
    elif phase == "stopped":
        files = sorted(p.name for p in appdata.iterdir()) if appdata.is_dir() else []
        print("appdata:", files, flush=True)
        check((appdata / "mirthdb.mv.db").is_file(), "the database file is still there")
        # H2 2.x locks mirthdb.mv.db itself (no .lock.db), and writes clean:1 into the file header when the database
        # is closed; a killed engine leaves the header without it (measured on Linux with a clean stop and a kill).
        header = (appdata / "mirthdb.mv.db").read_bytes()[:4096] if (appdata / "mirthdb.mv.db").is_file() else b""
        print("file header:", header.split(b"\n")[0].decode("ascii", "replace"), flush=True)
        check(b",clean:1," in header, "the database was closed cleanly (clean:1 in the H2 file header)")
        check(not (appdata / "mirthdb.trace.db").exists(), "no H2 trace file: H2 logged no error")
        print("shutdown lines:", log_lines(home, "Database shut down normally") or "none found under logs/", flush=True)
    else:
        raise SystemExit(f"unknown phase {phase}")
    if FAILURES:
        raise SystemExit(f"{len(FAILURES)} check(s) failed: {FAILURES}")


if __name__ == "__main__":
    main()
