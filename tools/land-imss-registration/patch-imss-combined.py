#!/usr/bin/env python3
"""Build a test-only land RIL with #44 plus the separate SET_SERVICE_STATUS gate."""
import argparse
import importlib.util
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent
S = importlib.util.spec_from_file_location("registration", HERE / "patch-imss-registration.py")
registration = importlib.util.module_from_spec(S)
S.loader.exec_module(registration)
ASM = HERE / "status-gate.hex"
GATE = 0x1D50000
TABLE = 0xAAA990
CALLS = {0x1367790: "b43d2494", 0x1372DAC: "2d102494"}
CODE_HASH = '82c4bfa921b103ba7a39d066b40852e70b6eff40dec4cde063fd8826eb7896cc'
OUTPUT = '3e8f7d7a27805eec71cddad36f67b33bfcd50a82c5ad4572e08fe41f45386683'
PHDR = "<IIQQQQQQ"


def patch(ril, idl):
    base = registration.patch(ril, idl)
    code = bytes.fromhex(ASM.read_text(encoding="ascii"))
    if registration.digest(code) != CODE_HASH:
        raise ValueError("unexpected SET_SERVICE_STATUS machine code")
    out = bytearray(base)
    off = struct.unpack_from("<Q", base, 32)[0]
    entsize, count = struct.unpack_from("<HH", base, 54)
    if (off, entsize, count) != (64, 56, 10):
        raise ValueError("unexpected pinned program header table layout")
    headers = [list(struct.unpack_from(PHDR, base, off + i * entsize)) for i in range(count)]
    table_end = TABLE + (count + 1) * entsize
    if not (headers[1][:5] == [1, 4, 0, 0, 0]
            and headers[1][5:7] == [0xAAA98C, 0xAAA98C]
            and table_end <= 0xAAB000 and not any(base[headers[1][5]:table_end])):
        raise ValueError("expected read-only tail padding unavailable")
    aligned_file_end = (len(base) + 4095) & ~4095
    if max(h[3]+h[6] for h in headers if h[0] == 1) > GATE:
        raise ValueError("new RX segment would overlap existing LOAD")
    headers[0] = [6, 4, TABLE, TABLE, TABLE, table_end-TABLE, table_end-TABLE, 8]
    headers[1][5:7] = [table_end, table_end]
    # LOAD entries must remain ascending by virtual address. Insert after
    # the last old LOAD; leave NOTE, GNU_STACK, RELRO and DYNAMIC unchanged.
    headers.insert(5, [1, 5, aligned_file_end, GATE, GATE, len(code), len(code), 4096])
    struct.pack_into("<Q", out, 32, TABLE)
    struct.pack_into("<H", out, 56, len(headers))
    for j, h in enumerate(headers):
        struct.pack_into(PHDR, out, TABLE+j*entsize, *h)
    for call, before in CALLS.items():
        if out[call:call+4] != bytes.fromhex(before):
            raise ValueError("unexpected capability callsite")
        displacement = (GATE-call)//4
        if not (-(1<<25) <= displacement < (1<<25)):
            raise ValueError("new AArch64 branch out of range")
        struct.pack_into("<I", out, call, 0x94000000 | (displacement & 0x3FFFFFF))
    out += bytes(aligned_file_end-len(out)) + code
    if registration.digest(out) != OUTPUT:
        raise ValueError("unexpected combined output hash")
    return bytes(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ril", type=Path, help="stock ELF or exact #44 registration-only output")
    parser.add_argument("idl", type=Path)
    parser.add_argument("output", type=Path, help="create a new file, never overwrite a blob")
    args = parser.parse_args()
    try:
        combined = patch(args.ril.read_bytes(), args.idl.read_bytes())
        with args.output.open("xb") as f:
            f.write(combined)
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
    print(registration.digest(combined), args.output)


if __name__ == "__main__":
    main()
