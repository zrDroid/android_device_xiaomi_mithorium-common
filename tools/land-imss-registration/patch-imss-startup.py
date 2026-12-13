#!/usr/bin/env python3
"""Add the opt-in legacy startup correction to exact combined #44 output."""
import argparse
import hashlib
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent
BASE = "3e8f7d7a27805eec71cddad36f67b33bfcd50a82c5ad4572e08fe41f45386683"
IDL = "cfd94f0eb2bd3655dd3b84658145a8c7b2237a7a18800f977f6006ca0232cb0a"
GATE_HASH = "705acb36538cf0976636ad8703348de1b596dcc95f2fdc0b287c7a058c1a7216"
OUTPUT = "7c157c3d2c0dae652a0b3b0cdb75ba2f67dba13bf6e73e4e51b86776884f1658"
START = 0x1D50400
CAVE = 0x400
SEG = 0xAAA990 + 5 * 56
PHDR = "<IIQQQQQQ"
CALLS = {
    # patched address: (exact original bytes, branch kind, gate entry delta)
    0x136E3DC: ("49222494", 0x94000000, 0x000),
    0x10BB5C0: ("01000014", 0x14000000, 0x180),
    0x10BBB98: ("01000014", 0x14000000, 0x1C0),
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def patch(ril, idl):
    if digest(ril) != BASE or digest(idl) != IDL:
        raise ValueError("expected exact #44 combined RIL and pinned IDL")
    code = bytes.fromhex((HERE / "startup-gate.hex").read_text(encoding="ascii"))
    if digest(code) != GATE_HASH:
        raise ValueError("unexpected machine code")
    old = struct.unpack_from(PHDR, ril, SEG)
    if old != (1, 5, 0x1EE1000, 0x1D50000, 0x1D50000, 791, 791, 4096):
        raise ValueError("unexpected #44 PT_LOAD")
    if len(ril) != old[2]+old[5] or CAVE+len(code)>4096:
        raise ValueError("new code must stay in the existing RX page")
    out = bytearray(ril)
    for off, (original, opcode, entry) in CALLS.items():
        if out[off:off+4] != bytes.fromhex(original):
            raise ValueError("unexpected instructions at 0x%x" % off)
        delta, remainder = divmod(START+entry-off, 4)
        if remainder or not -(1<<25) <= delta < (1<<25):
            raise ValueError("out of range")
        struct.pack_into("<I", out, off, opcode | (delta & 0x3FFFFFF))
    new_size = CAVE+len(code)
    struct.pack_into(PHDR, out, SEG, *old[:5], new_size, new_size, old[7])
    out.extend(bytes(CAVE-old[5]))
    out.extend(code)
    if digest(out) != OUTPUT:
        raise ValueError("unexpected output hash")
    return bytes(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ril", type=Path)
    parser.add_argument("idl", type=Path)
    parser.add_argument("output", type=Path)
    a = parser.parse_args()
    try:
        out = patch(a.ril.read_bytes(), a.idl.read_bytes())
        with a.output.open("xb") as f:
            f.write(out)
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
    print(digest(out), a.output)


if __name__ == "__main__":
    main()
