#!/usr/bin/env python3
"""Offline review: verify the pinned binary and exercise the actual AArch64 gate."""
import importlib.util
import re
import struct
import sys
from pathlib import Path

from keystone import Ks, KS_ARCH_ARM64, KS_MODE_LITTLE_ENDIAN
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE
from unicorn import arm64_const as R

root = Path(__file__).parent
spec = importlib.util.spec_from_file_location("patch_ril", root / "patch-imss-registration.py")
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


def schemas(blob):
    # VA -> file mapping of the hash-pinned IDL's first/third/fourth PT_LOAD.
    def at(va, length):
        offset = va - 0x1000 if va >= 0x25220 else va
        return blob[offset:offset+length]

    def read(va, fmt):
        return struct.unpack("<"+fmt, at(va, struct.calcsize("<"+fmt)))

    s = 0x253B8
    assert read(s, "4I")[:3] == (6, 1, 0x12)
    table, version = read(s+48, "2Q")
    assert version == 92
    messages = read(table+16, "Q")[0]
    descs = {}
    for direction in (0, 1):
        count = read(s+16+2*direction, "H")[0]
        array = read(s+24+8*direction, "Q")[0]
        for j in range(count):
            mid, index, encoded_max = read(array+j*6, "3H")
            if mid in (0x21, 0x8F):
                assert index >> 12 == 0
                size, descriptor = read(messages+16*index, "2Q")
                descs[direction, mid] = size, encoded_max, descriptor
    assert descs[0, 0x21][:2] == (264, 267)
    assert at(descs[0, 0x21][2], 14) == bytes.fromhex("4210010241115605ffc112800601")
    for mid in (0x21, 0x8F):
        assert descs[1, mid][:2] == (16, 11)
        assert at(descs[1, mid][2], 9) == bytes.fromhex("0207000001c410040c")


def emulate(blob, prop, instance, enabled, transport, use_legacy):
    base = 0x40000000
    call, gate = base+p.CALL, base+p.GATE
    sp = 0x1002000
    req = 0x1003000
    cookie, callback = 0xE9A3, 0x1004000
    calls = []
    machine = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    machine.mem_map(base+0x1000000, 0xD00000)
    machine.mem_map(0x1000000, 0x5000)
    machine.mem_write(call, blob[p.CALL:p.CALL+4])
    machine.mem_write(gate, p.CODE)
    modern_request = bytearray(96)
    modern_request[47:49] = bytes([1, enabled])
    machine.mem_write(req, bytes(modern_request))
    machine.mem_write(sp-320, b"\xcc"*320)
    for reg, value in ((R.UC_ARM64_REG_X0, req), (R.UC_ARM64_REG_X1,cookie),
                       (R.UC_ARM64_REG_X2,callback), (R.UC_ARM64_REG_SP,sp),
                       (R.UC_ARM64_REG_X29,0xF1234)):
        machine.reg_write(reg,value)

    def hooked(uc, pc, _sz, _data):
        x = lambda i: uc.reg_read(getattr(R, "UC_ARM64_REG_X"+str(i)))
        plt = pc-base
        if pc == call+4:
            uc.emu_stop()
            return
        if plt == 0x1C65710:
            ret = instance
        elif plt == 0x1C65410:
            assert uc.mem_read(x(0), 14) == b"gsm.sim.state\0" and x(2) == 0
            uc.mem_write(x(1), prop+b"\0")
            ret = len(prop)
        elif plt == 0x1C653A0:
            ret = int(uc.mem_read(x(0), x(2)) != uc.mem_read(x(1), x(2)))
        elif plt == 0x1C76D40:
            assert uc.reg_read(R.UC_ARM64_REG_SP) % 16 == 0
            assert [x(i) for i in (0,2,3,4,5)] == [0x21,264,16,callback,cookie]
            raw = uc.mem_read(x(1), 264)
            assert raw[:261] == b"\0"*261 and raw[261:264] == bytes([1,1-enabled,0])
            # Known IDL yields exactly one TLV; no P-CSCF or provisioned fields.
            assert bytes([0x12,1,0,raw[262]]) == bytes([0x12,1,0,1-enabled])
            calls.append("legacy")
            ret=transport
        elif plt == 0x1C76E60:
            assert [x(i) for i in range(3)] == [req,cookie,callback]
            assert uc.mem_read(req,96) == modern_request
            calls.append("modern")
            ret=11
        else:
            return
        uc.reg_write(R.UC_ARM64_REG_X0,ret & 0xFFFFFFFF)
        uc.reg_write(R.UC_ARM64_REG_PC,uc.reg_read(R.UC_ARM64_REG_X30))
    machine.hook_add(UC_HOOK_CODE,hooked)
    machine.emu_start(call, 0, count=500)
    assert machine.reg_read(R.UC_ARM64_REG_PC) == call+4
    assert calls == ["legacy" if use_legacy else "modern"]
    assert machine.reg_read(R.UC_ARM64_REG_SP) == sp
    assert machine.reg_read(R.UC_ARM64_REG_X29) == 0xF1234
    assert machine.reg_read(R.UC_ARM64_REG_X0) == ((2 if transport else 0) if use_legacy else 11)


def main():
    ril,idl = (Path(f).read_bytes() for f in sys.argv[1:])
    asm = re.sub(r"/\*.*?\*/", "", (root/"gate.S").read_text(),flags=re.S)
    asm = re.sub(r"//.*","",asm)
    assert Ks(KS_ARCH_ARM64,KS_MODE_LITTLE_ENDIAN).asm(asm,p.GATE,as_bytes=True)[0] == p.CODE
    built=p.patch(ril,idl)
    schemas(idl)
    assert len(built)==len(ril)
    allowed=set(range(p.CALL,p.CALL+4))|set(range(p.GATE,p.GATE+len(p.CODE)))|set(range(208,224))
    assert {i for i,(a,b) in enumerate(zip(ril,built)) if a!=b} <= allowed
    assert p.patch(built,idl)==built
    for a,b in ((ril+b"!",idl),(ril,idl+b"!")):
        try: p.patch(a,b)
        except ValueError: pass
        else: raise AssertionError("incorrect pin was not rejected")
    for value in (0,1):
        for result in (0,-1,-17):
            emulate(built,b"LOADED,ABSENT",0,value,result,True)
    for prop,inst in ((b"LOADED,ABSENT",1),(b"",0),(b"ABSENT,LOADED",0),
                      (b"LOADED,LOADED",0),(b"LOADED,NOT_READY",0),
                      (b"LOADED,ABSENX",0),(b"LOADED,ABSENT,",0)):
        emulate(built,prop,inst,1,0,False)
    print("PASS: both pinned schemas, ELF byte scope, actual ARM64 dispatch, guard, polarity, cookie/callback, immediate failure.")


if __name__=="__main__":
    main()
