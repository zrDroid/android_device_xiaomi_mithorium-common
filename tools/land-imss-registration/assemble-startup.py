#!/usr/bin/env python3
"""Reviewer-only reproducible assembler. The patch generator needs no Keystone."""
import re
from pathlib import Path
from keystone import Ks, KS_ARCH_ARM64, KS_MODE_LITTLE_ENDIAN

here = Path(__file__).resolve().parent
ks = Ks(KS_ARCH_ARM64, KS_MODE_LITTLE_ENDIAN)
src = (here / "startup-gate.S").read_text()
src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
src = re.sub(r"//[^\n]*", "", src)

out = bytearray()
chunks = re.split(r"^\.org (\S+)\n", src, flags=re.M)
assert not chunks[0].strip()
for off, body in zip(chunks[1::2], chunks[2::2]):
    offset = int(off, 0)
    if len(out) > offset:
        raise ValueError("gate chunks overlap")
    segment, _ = ks.asm(body, addr=0x1D50400+offset, as_bytes=True)
    out += bytes(offset-len(out)) + segment

(here / "startup-gate.hex").write_text(out.hex() + "\n")
