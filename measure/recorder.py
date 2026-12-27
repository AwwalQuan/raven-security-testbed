"""Poll simulator /state and link health endpoints; write timestamped JSONL.

Runs inside the recorder container on the isolated bridge. One line per
sample: {t: monotonic, wall: epoch, kind, ok, rtt_ms, data}. A final
{kind: "stop"} line marks clean shutdown. Gaps > 1 s are a harness-failure
criterion in the protocol.
"""
from __future__ import annotations

import argparse
import json
import threading
import time
import urllib.request
from typing import Any

T0 = time.monotonic()


def fetch(url: str, timeout: float = 1.0) -> tuple[bool, float, Any]:
    start = time.monotonic()
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            data = json.loads(resp.read().decode())
        return True, (time.monotonic() - start) * 1000.0, data
    except Exception as exc:
        return False, (time.monotonic() - start) * 1000.0, {"error": str(exc)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--duration", type=float, default=60.0)
    ap.add_argument("--state-hz", type=float, default=50.0)
    ap.add_argument("--sim", default="http://10.213.0.20:8090/state")
    ap.add_argument("--robot", default="http://10.213.0.20:8088/health")
    ap.add_argument("--console", default="http://10.213.0.10:8089/health")
    args = ap.parse_args()

    stop = threading.Event()
    lock = threading.Lock()
    fh = open(args.out, "w", buffering=1)

    def emit(kind: str, ok: bool, rtt: float, data: Any) -> None:
        line = json.dumps({
            "t": round(time.monotonic() - T0, 6),
            "wall": time.time(),
            "kind": kind,
            "ok": ok,
            "rtt_ms": round(rtt, 3),
            "data": data,
        })
        with lock:
            fh.write(line + "\n")

    def health_loop() -> None:
        while not stop.is_set():
            for kind, url in (("robot", args.robot), ("console", args.console)):
                ok, rtt, data = fetch(url)
                emit(kind, ok, rtt, data)
            stop.wait(1.0)

    threading.Thread(target=health_loop, daemon=True).start()

    period = 1.0 / args.state_hz
    i = 0
    deadline = T0 + args.duration
    while time.monotonic() < deadline:
        due = T0 + i * period
        delay = due - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        ok, rtt, data = fetch(args.sim)
        emit("state", ok, rtt, data)
        i += 1

    stop.set()
    time.sleep(1.1)
    with lock:
        fh.write(json.dumps({"kind": "stop", "t": round(time.monotonic() - T0, 6), "wall": time.time()}) + "\n")
        fh.close()


if __name__ == "__main__":
    main()
