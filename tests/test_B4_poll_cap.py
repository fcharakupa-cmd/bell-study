#!/usr/bin/env python3
"""
tests/test_B4_poll_cap.py -- offline test of Amendment B4 (a wall-clock cap on each poll attempt) in gps_allday_collector.py.

Compares the amended collector in this repository with the frozen one (tag bell-prereg-v1.0, read with `git show`).
No request leaves this machine: a local stand-in server on 127.0.0.1 plays the API, and every path the collector
writes (raw, archive, status, log) is redirected to a temp folder.

Server behaviours, one per incoming connection (queue), default "ok":
  ok      200 JSON with the vehicles given, Last-Modified set
  304     Not Modified
  drip    sends the status line, then one header byte every 2 s and never finishes: every socket read returns data
          within 10 s, so timeout=10 never fires (the failure class B4 fixes: a stall the per-read timeout can't see)
  late    drips for 18 s, then completes a valid 200 (to prove an abandoned attempt's answer is never written)

USAGE (from the repository root):  python tests/test_B4_poll_cap.py     (about 2.5 minutes; prints PASS or FAIL per check)
"""
import csv, datetime as dt, importlib.util, io, json, os, socketserver, subprocess, sys, tempfile, threading, time
import requests

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DRAFT = os.path.join(REPO, "gps_allday_collector.py")                  # the amended collector
_V10 = tempfile.mkdtemp(prefix="b4test_v10_")
ORIG = os.path.join(_V10, "gps_allday_collector.py")                   # the frozen collector, read from the tag
with open(ORIG, "wb") as _f:
    _f.write(subprocess.run(["git", "-C", REPO, "show", "bell-prereg-v1.0:gps_allday_collector.py"],
                            check=True, capture_output=True).stdout)

def veh(vid, upd, stop="102"):
    return {"id": vid, "attributes": {"current_status": "STOPPED_AT", "current_stop_sequence": 5, "latitude": 42.36,
            "longitude": -71.09, "bearing": 90, "speed": 0, "direction_id": 1, "updated_at": upd},
            "relationships": {"route": {"data": {"id": "1"}}, "trip": {"data": {"id": "T-" + vid}},
                              "stop": {"data": {"id": stop}}}}
SET_A = [veh("y1001", "2026-11-13T10:00:00-05:00"), veh("y1002", "2026-11-13T10:00:05-05:00", "72")]
SET_LATE = [veh("y9999", "2026-11-13T10:00:09-05:00")]

class Plan:
    lock = threading.Lock(); queue = []; payload = SET_A
    @classmethod
    def next(cls):
        with cls.lock:
            return cls.queue.pop(0) if cls.queue else ("ok", cls.payload)

def http_ok(vehicles):
    body = json.dumps({"data": vehicles}).encode()
    return (b"HTTP/1.1 200 OK\r\nContent-Type: application/vnd.api+json\r\nLast-Modified: Fri, 13 Nov 2026 15:00:00 GMT\r\n"
            b"Content-Length: " + str(len(body)).encode() + b"\r\nConnection: close\r\n\r\n" + body)

class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        s = self.request; buf = b""
        s.settimeout(30)
        try:
            while b"\r\n\r\n" not in buf:
                chunk = s.recv(4096)
                if not chunk: return
                buf += chunk
            mode, vehicles = Plan.next()
            if mode == "ok": s.sendall(http_ok(vehicles))
            elif mode == "304": s.sendall(b"HTTP/1.1 304 Not Modified\r\nConnection: close\r\n\r\n")
            elif mode in ("drip", "late"):
                s.sendall(b"HTTP/1.1 200 OK\r\nX-Drip: ")
                t0 = time.time()
                while True:
                    if mode == "late" and time.time() - t0 >= 18:
                        s.sendall(b"1\r\n" + http_ok(vehicles).split(b"\r\n", 1)[1]); return
                    if time.time() - t0 > 150: return
                    s.sendall(b"x"); time.sleep(2)
        except OSError:
            return

class Server(socketserver.ThreadingTCPServer):
    daemon_threads = True; allow_reuse_address = True

def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m); return m

def run_once(mod, url, queue, payload=SET_A):
    """Run the collector's main() for one poll (--once) with every output path inside a fresh temp folder."""
    tmp = tempfile.mkdtemp(prefix="b4test_")
    mod.URL = url; mod.RAW_DIR = os.path.join(tmp, "raw"); mod.ARCHIVE_DIR = os.path.join(tmp, "archive")
    mod.STATUS = os.path.join(tmp, "status.json"); mod.LOG = os.path.join(tmp, "collector.log")
    for p in (mod.RAW_DIR, mod.ARCHIVE_DIR, mod.STATUS, mod.LOG):
        assert p.startswith(tmp), "refusing to run: an output path is outside the temp folder"
    Plan.queue = list(queue); Plan.payload = payload
    argv = sys.argv; sys.argv = ["collector", "--once", "--allow-sleep"]
    t0 = time.time()
    try: mod.main()
    finally: sys.argv = argv
    el = time.time() - t0
    status = json.load(open(mod.STATUS, encoding="utf-8"))
    rows = []
    if os.path.isdir(mod.RAW_DIR):
        for fn in os.listdir(mod.RAW_DIR):
            rows += list(csv.DictReader(open(os.path.join(mod.RAW_DIR, fn), encoding="utf-8")))
    log = open(mod.LOG, encoding="utf-8").read().splitlines() if os.path.exists(mod.LOG) else []
    return dict(elapsed=el, status=status, rows=rows, log=log, tmp=tmp, mod=mod)

def main():
    srv = Server(("127.0.0.1", 0), Handler); port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/vehicles"
    orig = load(ORIG, "collector_v10"); draft = load(DRAFT, "collector_b4")
    out = io.StringIO(); results = []
    def check(name, ok, detail):
        results.append(ok); line = f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}"; print(line); out.write(line + "\n")

    # T1 -- the bug, on the frozen code: a dripping response holds a plain sess.get(timeout=10) far past 10 s
    Plan.queue = [("drip", SET_A)]
    box = {}
    def frozen_call():
        t0 = time.time()
        try: requests.Session().get(url, timeout=10)
        except Exception as e: box["e"] = e
        box["t"] = time.time() - t0
    th = threading.Thread(target=frozen_call, daemon=True); th.start(); th.join(45)
    check("T1 frozen request, dripping server", th.is_alive(),
          "still blocked after 45 s with timeout=10 (reproduces the B4 failure class)" if th.is_alive()
          else f"returned after {box.get('t', 0):.1f} s ({box.get('e')!r})")

    # T2 -- draft, every attempt stalls: the poll ends at about 2 x 15 s, logged as an error, nothing written
    r = run_once(draft, url, [("drip", SET_A), ("drip", SET_A)])
    s = r["status"]
    ok = 28 <= r["elapsed"] <= 34 and s["errors"] == 1 and s.get("retries") == 1 and s.get("deadline_aborts") == 2 \
         and s.get("session_resets") == 2 and not r["rows"]
    check("T2 draft, both attempts stall", ok,
          f"poll ended in {r['elapsed']:.1f} s; errors={s['errors']} retries={s.get('retries')} "
          f"deadline_aborts={s.get('deadline_aborts')} session_resets={s.get('session_resets')} rows={len(r['rows'])}; "
          f"log: {' | '.join(l[20:90] for l in r['log'][1:3])}")

    # T3 -- draft, first attempt stalls, retry answers: rows written, no error
    r = run_once(draft, url, [("drip", SET_A), ("ok", SET_A)])
    s = r["status"]
    ok = 14 <= r["elapsed"] <= 18 and s["errors"] == 0 and s.get("retries") == 1 and s.get("deadline_aborts") == 1 \
         and len(r["rows"]) == 2
    check("T3 draft, stall then recovery", ok,
          f"poll ended in {r['elapsed']:.1f} s; errors={s['errors']} retries={s.get('retries')} "
          f"deadline_aborts={s.get('deadline_aborts')} rows={len(r['rows'])}")

    # T4 -- draft, the abandoned attempt completes later with different data: it must never be written
    r = run_once(draft, url, [("late", SET_LATE), ("ok", SET_A)])
    time.sleep(8)    # the abandoned attempt finishes at ~18 s, i.e. ~3 s after main() returned
    rows_after = []
    for fn in os.listdir(r["mod"].RAW_DIR):
        rows_after += list(csv.DictReader(open(os.path.join(r["mod"].RAW_DIR, fn), encoding="utf-8")))
    ids = sorted(x["vehicle_id"] for x in rows_after)
    check("T4 draft, abandoned attempt answers late", ids == ["y1001", "y1002"],
          f"rows on disk 8 s after the late answer arrived: {ids} (y9999 = the abandoned attempt's data, must be absent)")

    # T5 -- normal poll: frozen vs draft write identical rows (poll_utc aside) and the same status keys plus 3 new
    a = run_once(orig, url, [("ok", SET_A)]); b = run_once(draft, url, [("ok", SET_A)])
    strip = lambda rows: [{k: v for k, v in x.items() if k != "poll_utc"} for x in rows]
    cols_a = list(a["rows"][0].keys()) if a["rows"] else []; cols_b = list(b["rows"][0].keys()) if b["rows"] else []
    new_keys = sorted(set(b["status"]) - set(a["status"])); lost = sorted(set(a["status"]) - set(b["status"]))
    same_vals = all(a["status"][k] == b["status"][k] for k in a["status"] if k not in ("started", "last_poll_utc"))
    ok = strip(a["rows"]) == strip(b["rows"]) and cols_a == cols_b and len(b["rows"]) == 2 and not lost and same_vals \
         and set(new_keys) <= {"abandoned_attempts_alive", "deadline_aborts", "session_resets"}
    check("T5 normal poll, frozen vs draft", ok,
          f"rows identical except poll_utc ({len(a['rows'])} vs {len(b['rows'])}), same columns; status keys added: "
          f"{new_keys}, none lost; shared values equal; elapsed {a['elapsed']:.2f} s vs {b['elapsed']:.2f} s")

    # T6 -- 304 path unchanged
    r = run_once(draft, url, [("304", SET_A)]); s = r["status"]
    check("T6 draft, 304 Not Modified", s["not_modified"] == 1 and s["errors"] == 0 and not r["rows"],
          f"not_modified={s['not_modified']} errors={s['errors']} rows={len(r['rows'])}")

    # T7 -- the start line names the amendment (so the deploy is visible in collector.log)
    check("T7 draft start line", "amendment=B4 attempt_cap=15s" in r["log"][0], r["log"][0][20:])

    verdict = "ALL PASS" if all(results) else f"{results.count(False)} FAIL"
    print(f"{verdict} ({len(results)} checks); Python {sys.version.split()[0]}, requests {requests.__version__}")
    srv.shutdown()
    return 0 if all(results) else 1

if __name__ == "__main__":
    sys.exit(main())
