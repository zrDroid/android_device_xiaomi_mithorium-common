#!/usr/bin/env python3
"""Offline tests of the exact status gate bytes and pinned Qualcomm IDL."""
import importlib.util
import re
import struct
import sys
from pathlib import Path
from keystone import Ks, KS_ARCH_ARM64, KS_MODE_LITTLE_ENDIAN
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE
from unicorn import arm64_const as R

root = Path(__file__).parent
spec = importlib.util.spec_from_file_location("combined", root / "patch-imss-combined.py")
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


def descriptors(blob):
    def get(addr, fmt):
        return struct.unpack_from("<"+fmt, blob, addr-(4096 if addr>=0x25220 else 0))
    def read(addr, n):
        off=addr-(4096 if addr>=0x25220 else 0)
        return blob[off:off+n]
    service=0x253B8
    assert get(service,"4I")[:3]==(6,1,0x12)
    types=get(service+48,"Q")[0]
    messages=get(types+16,"Q")[0]
    wire={
      0x36:(84,"411000014111000341120005"),
      0x50:(148,"41100001"),
      0x53:(172,"411000014111000341120005411300074414020c"),
      0x8f:(96,"411000014111000341120005421303084114001142150214411600194117561b134118003041190032"),
    }
    for direction in (0,1):
        table=get(service+24+8*direction,"Q")[0]
        hits=set()
        for j in range(get(service+16+2*direction,"H")[0]):
            mid,i,_=get(table+6*j,"3H")
            if mid not in wire:
                continue
            assert i>>12==0
            size,d=get(messages+16*i,"2Q")
            exp,descriptor=(16,"0207000001c410040c") if direction else wire[mid]
            v=bytes.fromhex(descriptor)
            assert size==exp and read(d,len(v))==v
            hits.add(mid)
        assert hits==wire.keys()


def emulate(blob, call, modern, expected, replies, done=0, fallback=False, inst=0,
            props=(b"LOADED,ABSENT",), mapper=40):
    bias,sp,req=0x40000000,0x1002000,0x1003000
    cookie,cb=0xACE9A3,0x1004000
    invocations=[]
    logs=[]
    sent=[]
    m=Uc(UC_ARCH_ARM64,UC_MODE_ARM)
    m.mem_map(bias+0x1000000,0xE00000)
    m.mem_map(0x1000000,0x5000)
    m.mem_write(bias+call,blob[call:call+4])
    m.mem_write(bias+p.GATE,bytes.fromhex(p.ASM.read_text()))
    m.mem_write(req,bytes(modern))
    m.mem_write(sp-512,b"\xcc"*512)
    for r,v in ((R.UC_ARM64_REG_X0,req),(R.UC_ARM64_REG_X1,cookie),(R.UC_ARM64_REG_X2,cb),
                (R.UC_ARM64_REG_SP,sp),(R.UC_ARM64_REG_X29,0xDFE10)):
        m.reg_write(r,v)
    count=0
    def hook(uc, pc, _sz, _data):
        nonlocal count
        x=lambda i: uc.reg_read(getattr(R,"UC_ARM64_REG_X"+str(i)))
        plt=pc-bias
        if pc==bias+call+4:
            uc.emu_stop()
            return
        if plt==0x1C65710:
            ret=inst
        elif plt==0x1C65410:
            assert uc.mem_read(x(0),14)==b"gsm.sim.state\0" and not x(2)
            v=props[min(count,len(props)-1)]
            count+=1
            uc.mem_write(x(1),v+b"\0")
            ret=len(v)
        elif plt==0x1C653A0:
            ret=int(uc.mem_read(x(0),x(2))!=uc.mem_read(x(1),x(2)))
        elif plt==0x1C76D00:
            assert uc.reg_read(R.UC_ARM64_REG_SP)%16==0
            mid,buff,n,rsp,rlen=(x(i) for i in range(5))
            assert rlen==16
            assert uc.mem_read(rsp,16)==struct.pack("<iiQ",-1,-1,0)
            sent.append((mid,bytes(uc.mem_read(buff,n))))
            ret,r,e,valid,cause=replies[len(sent)-1]
            if r is not None:
                uc.mem_write(rsp,struct.pack("<iiB3xi",r,e,valid,cause))
        elif plt==0x1C79970:
            logs.append(tuple(x(i)&0xFFFFFFFF for i in range(3,8)))
            ret=0
        elif plt==0x1C66D30:
            assert x(0)==0
            result,error=struct.unpack("<ii",uc.mem_read(x(1),8))
            assert result or error
            ret=mapper
        elif plt==0x1C76E70:
            invocations.append(("finish",x(0),x(1)))
            ret=199
        elif plt==0x1C76E60:
            assert [x(i) for i in range(3)]==[req,cookie,cb]
            assert uc.mem_read(req,96)==modern
            invocations.append(("modern",))
            ret=29
        else:
            return
        uc.reg_write(R.UC_ARM64_REG_X0,ret & 0xFFFFFFFF)
        uc.reg_write(R.UC_ARM64_REG_PC,uc.reg_read(R.UC_ARM64_REG_X30))
    m.hook_add(UC_HOOK_CODE,hook)
    m.emu_start(bias+call, 0, count=5000)
    assert m.reg_read(R.UC_ARM64_REG_PC)==bias+call+4
    assert m.reg_read(R.UC_ARM64_REG_SP)==sp
    assert m.reg_read(R.UC_ARM64_REG_X29)==0xDFE10
    assert invocations==([("modern",)] if fallback else [("finish",cookie&0xFFFF,done)])
    assert m.reg_read(R.UC_ARM64_REG_X0)==(29 if fallback else 0)
    assert sent==expected
    for actual,(transport,result,error,valid,cause) in zip(logs,replies,strict=True):
        expected_log=((-1,-1,-1) if result is None else (result,error,cause if valid==1 else -1))
        assert actual[1:]==tuple(v&0xFFFFFFFF for v in (transport,*expected_log))


def make(off_values):
    b=bytearray(96)
    for off,value in off_values:
        b[off:off+2]=bytes([1,value])
    return b


def leg(mid,n,fields):
    b=bytearray(n)
    for off,v in fields:
        b[off]=v
    return mid,bytes(b)


def main():
    ril,idl=(Path(f).read_bytes() for f in sys.argv[1:])
    asm=re.sub(r"/\*.*?\*/","",(root/"status-gate.S").read_text(),flags=re.S)
    asm=re.sub(r"//.*","",asm)
    assert Ks(KS_ARCH_ARM64,KS_MODE_LITTLE_ENDIAN).asm(asm,p.GATE,as_bytes=True)[0]==bytes.fromhex(p.ASM.read_text())
    descriptors(idl)
    reg=p.registration.patch(ril,idl)
    combined=p.patch(ril,idl)
    assert p.patch(reg,idl)==combined
    # The original registration branch/gate and all original PT_LOAD mappings
    # except the first read-only padding extension remain intact.
    assert reg[p.registration.CALL:p.registration.CALL+4]==combined[p.registration.CALL:p.registration.CALL+4]
    assert reg[p.registration.GATE:p.registration.LIMIT]==combined[p.registration.GATE:p.registration.LIMIT]
    allowed=set(range(32,40))|set(range(56,58))|set(range(p.TABLE,p.TABLE+11*56))
    for loc in p.CALLS: allowed.update(range(loc,loc+4))
    assert {i for i,(a,b) in enumerate(zip(reg,combined)) if a!=b} <= allowed
    headers=[struct.unpack_from(p.PHDR,combined,p.TABLE+i*56) for i in range(11)]
    assert headers[0][2:7]==(p.TABLE,p.TABLE,p.TABLE,616,616)
    loads=[h for h in headers if h[0]==1]
    assert all((h[2]-h[3]) % 4096 == 0 and h[5]<=h[6] and h[1]!=7 for h in loads)
    assert all(a[3]+a[6]<=b[3] for a,b in zip(loads,loads[1:]))
    assert loads[-1][1]==5 and loads[-1][3]==p.GATE
    assert next(h for h in headers if h[0]==0x6474E551)[1]==6
    ok=(0,0,0,0,0)
    for call in p.CALLS:
      for enable in (0,1):
        request=make([(0,enable),(2,enable),(16,enable),(49,enable)])
        ops=[leg(0x50,148,[(0,1),(1,1-enable)]),
             leg(0x53,172,[(8,1),(12,2-enable)]),
             leg(0x36,84,[(0,1),(1,enable),(4,1),(5,enable)])]
        emulate(combined,call,request,ops,[ok]*3)
        emulate(combined,call,request,ops[:1],[(0,1,57,0,0)],done=40)
        emulate(combined,call,request,ops[:2],[ok,(0,1,54,1,3)],done=40)
        emulate(combined,call,request,ops,[ok,ok,(-17,None,None,None,None)],done=2)
        emulate(combined,call,request,ops[:1],[(0,None,None,None,None)],done=40)
        emulate(combined,call,request,ops[:1],[(0,0,0,1,3)],done=2)
        emulate(combined,call,request,ops[:1],[(0,1,26,0,0)],done=2,mapper=0)
        emulate(combined,call,request,ops[:1],[ok],done=2,props=(b"LOADED,ABSENT",b"LOADED,ABSENT",b"ABSENT,LOADED"))
        emulate(combined,call,request,[],[],fallback=True,inst=1)
        emulate(combined,call,request,[],[],fallback=True,props=(b"LOADED,LOADED",))
        emulate(combined,call,request,[],[],fallback=True,props=(b"",))
      emulate(combined,call,make([(2,1)]),[leg(0x36,84,[(0,1),(1,1)])],[ok])
      emulate(combined,call,make([(0,1),(47,1)]),[],[],fallback=True)
      emulate(combined,call,make([(0,2)]),[],[],fallback=True)
    print("PASS: preserved #44 bytes, program headers, both AArch64 callsites, legacy descriptors, all polarities and separate operations, true error/timeout, one completion, and fail-closed routing.")


if __name__=="__main__":
    main()
