"""Corrupt captured R2C1 datagrams and forge wrong-key packets.

Run inside the robot network namespace for capture (see replay.py).
Variants: ciphertext bit-flip, tag bit-flip, nonce bit-flip, header-seq
rewrite (AAD mismatch), truncation, and a fresh command encrypted under a
wrong PSK. Expected defense: AES-GCM and header checks reject all variants;
the simulator sees no attack-attributable packets.
"""
from __future__ import annotations

import argparse
import json
import time

import ravenlink


def flip(b: bytes, pos: int) -> bytes:
    out = bytearray(b)
    out[pos] ^= 0x01
    return bytes(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--iface", default="eth0")
    ap.add_argument("--capture", type=int, default=20)
    ap.add_argument("--capture-timeout", type=float, default=10.0)
    ap.add_argument("--target", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=36010)
    ap.add_argument("--per-variant", type=int, default=50)
    ap.add_argument("--rate", type=float, default=500.0)
    ap.add_argument("--duration", type=float, default=30.0,
                    help="runner window budget; bounds the capture phase")
    args = ap.parse_args()

    captured = ravenlink.sniff_r2c1(args.iface, args.capture,
                                  min(args.capture_timeout, args.duration / 2))
    if not captured:
        print(json.dumps({"attack": "corrupt", "error": "no R2C1 traffic captured"}), flush=True)
        return

    base = captured[0]
    variants: dict[str, bytes] = {
        "ct_flip": flip(base, 30),
        "tag_flip": flip(base, 161),
        "nonce_flip": flip(base, 12),
        "header_seq_rewrite": base[:6] + (999999).to_bytes(4, "big") + base[10:],
        "truncated": base[:100],
    }
    wrong_key = ravenlink.psk_key("attacker-wrong-psk")
    forged = ravenlink.encode_r2c1(
        ravenlink.make_ustruct(950000, delx=(200, -200), engaged=True), 950000, wrong_key
    )
    variants["wrong_key_forgery"] = forged

    t0 = time.time()
    results = {}
    for name, payload in variants.items():
        results[name] = ravenlink.udp_send([payload] * args.per_variant, (args.target, args.port), args.rate)
    print(json.dumps({
        "attack": "corrupt",
        "captured": len(captured),
        "variants": results,
        "sent_total": args.per_variant * len(variants),
        "start_wall": t0,
    }), flush=True)


if __name__ == "__main__":
    main()
