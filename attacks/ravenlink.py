"""Python mirror of the ravenlink wire format (SUT common/include/ravenlink).

u_struct: 124-byte packed <III6i8d6i, little-endian, int32 sum checksum.
R2C1: 10-byte header (magic, version=1, flags, big-endian wire seq) as AAD,
12-byte nonce, AES-256-GCM ciphertext of u_struct + 16-byte tag.
Key: SHA-256(PSK string), or raw bytes when PSK is 64 hex chars.
"""
from __future__ import annotations

import hashlib
import os
import socket
import struct
import time

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

USTRUCT = struct.Struct("<III6i8d6i")
HEADER = struct.Struct(">4sBBI")
MAGIC = b"R2C1"
VERSION = 1
PACKET_SIZE = 162
DEFAULT_PSK = "raven-control-demo-key"


def _i32(v: int) -> int:
    return (v + 2**31) % 2**32 - 2**31


def ustruct_checksum(seq: int, deltas: list[int], buttons: list[int], mode: int) -> int:
    return _i32(mode + sum(deltas) + sum(buttons) + seq)


def make_ustruct(
    seq: int,
    delx: tuple[int, int] = (0, 0),
    dely: tuple[int, int] = (0, 0),
    delz: tuple[int, int] = (0, 0),
    engaged: bool = True,
    grasp: tuple[int, int] = (0, 0),
) -> bytes:
    mode = 1 if engaged else 0
    deltas = [delx[0], delx[1], dely[0], dely[1], delz[0], delz[1]]
    buttons = [0, 0]
    checksum = ustruct_checksum(seq, deltas, buttons, mode)
    return USTRUCT.pack(
        seq, 0, 0,
        delx[0], delx[1], dely[0], dely[1], delz[0], delz[1],
        0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 1.0,
        buttons[0], buttons[1], grasp[0], grasp[1], mode, checksum,
    )


def psk_key(psk: str = DEFAULT_PSK) -> bytes:
    if len(psk) == 64:
        try:
            return bytes.fromhex(psk)
        except ValueError:
            pass
    return hashlib.sha256(psk.encode()).digest()


def encode_r2c1(cmd: bytes, wire_seq: int, key: bytes, flags: int = 0) -> bytes:
    header = HEADER.pack(MAGIC, VERSION, flags, wire_seq)
    nonce = os.urandom(12)
    blob = AESGCM(key).encrypt(nonce, cmd, header)
    return header + nonce + blob


def sniff_r2c1(iface: str, count: int, timeout_s: float) -> list[bytes]:
    """Capture R2C1 payloads on an interface (AF_PACKET, needs NET_RAW).

    Run inside the robot network namespace to see console->robot unicast.
    """
    s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(0x0003))
    s.bind((iface, 0))
    s.settimeout(timeout_s)
    out: list[bytes] = []
    deadline = time.monotonic() + timeout_s
    try:
        while len(out) < count and time.monotonic() < deadline:
            try:
                frame = s.recv(65535)
            except socket.timeout:
                break
            if len(frame) >= 42 + PACKET_SIZE and frame[42:46] == MAGIC:
                payload = frame[42 : 42 + PACKET_SIZE]
                out.append(payload)
    finally:
        s.close()
    return out


def udp_send(payloads: list[bytes], target: tuple[str, int], pps: float) -> dict:
    """Send payloads at a bounded rate; return achieved counts and timing."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    period = 1.0 / pps if pps > 0 else 0.0
    t0 = time.monotonic()
    sent = 0
    try:
        for i, p in enumerate(payloads):
            if period > 0:
                due = t0 + i * period
                delay = due - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
            s.sendto(p, target)
            sent += 1
    finally:
        s.close()
    elapsed = time.monotonic() - t0
    return {"sent": sent, "elapsed_s": round(elapsed, 3), "achieved_pps": round(sent / elapsed, 1) if elapsed > 0 else 0.0}
