#!/usr/bin/env python3
"""Opt-in, offline patch for one pinned land QCRIL build; never talks to a device."""
import argparse
import hashlib
from pathlib import Path
import struct
import sys

INPUT = "18140e4640fe30b283dca61eabcf4ace42dbf6907a461cbbe2e92fc0b601293d"
IDL = "cfd94f0eb2bd3655dd3b84658145a8c7b2237a7a18800f977f6006ca0232cb0a"
OUTPUT = "7b823fdfa39283e8f36e4d70decd31f061785888d70aba5d8ee5705a4dd7781d"
CALL = 0x1365890
GATE = 0x1C87F30
LIMIT = 0x1C88000
# Generated from gate.S at GATE. test-gate.py assembles it independently and
# emulates the exact bytes that are installed.
CODE = bytes.fromhex("fd7bada9fd030091e00701a9e21300f9f475ff9760040035c0040010e1a30091e2031faa2f75ff971f340071a1030054e0a3009141040050a20180520d75ff9700030035e90b40f928c1403908010052e1a30091e90301aa2a0480523f8500f84a050071c1ffff54290080522914043928180439200480520221805203028052e41340f9e51b40b962bbff971f00007148008052e003881afd7bd3a8c0035fd6e00741a9e21340f9fd7bd3a8a1bbff1767736d2e73696d2e7374617465004c4f414445442c414253454e54")


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def patch(blob, idl):
    if digest(idl) != IDL:
        raise ValueError("unexpected libqmiservices.so; no changes")
    if digest(blob) == OUTPUT:
        return blob
    if digest(blob) != INPUT:
        raise ValueError("unexpected libril-qc-hal-qmi.so; no changes")
    elf = bytearray(blob)
    if elf[:6] != b"\x7fELF\x02\x01" or struct.unpack_from("<H", elf, 18)[0] != 183:
        raise ValueError("not a little-endian AArch64 ELF")
    # Verified existing executable LOAD header (same final page, no new LOAD).
    rx = 64 + 2 * 56
    exp = (1, 5, 0xAAB000, 0xAAB000, 0xAAB000, 0x11DCF30, 0x11DCF30, 4096)
    if struct.unpack_from("<IIQQQQQQ", elf, rx) != exp:
        raise ValueError("unexpected executable segment")
    if GATE + len(CODE) > LIMIT or any(elf[GATE:LIMIT]):
        raise ValueError("expected RX tail padding is unavailable")
    if elf[CALL:CALL+4] != bytes.fromhex("74452494"):
        raise ValueError("unexpected registration call")
    struct.pack_into("<I", elf, CALL, 0x94000000 | ((GATE - CALL) // 4))
    elf[GATE:GATE+len(CODE)] = CODE
    struct.pack_into("<QQ", elf, rx+32, GATE+len(CODE)-exp[2], GATE+len(CODE)-exp[2])
    if digest(elf) != OUTPUT:
        raise ValueError("unexpected output hash; no changes")
    return bytes(elf)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ril", type=Path)
    parser.add_argument("idl", type=Path)
    parser.add_argument("output", type=Path, help="new file, never overwrite the checked-in blob")
    args = parser.parse_args()
    try:
        binary = patch(args.ril.read_bytes(), args.idl.read_bytes())
        with args.output.open("xb") as out:
            out.write(binary)
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))
    print(digest(binary), args.output)


if __name__ == "__main__":
    main()
