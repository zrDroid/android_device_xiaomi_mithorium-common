#!/usr/bin/env python3
"""Exercise the actual AArch64 branch targets and pinned response descriptors."""
import importlib.util
import struct
import sys
from pathlib import Path
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE
from unicorn import arm64_const as R

root = Path(__file__).parent
spec = importlib.util.spec_from_file_location("startup",root/"patch-imss-startup.py")
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


def wire(idl):
    table = 0x2a72
    for mid, want_len, want in (
        (0x54, 188, "02070000014410040c411100114112001341130015411400174415021c44160224"),
        (0x90, 112, "02070000014410040c411100114112001341130015421403184115002142160224"),
    ):
        index = next(k for m,k,_ in struct.iter_unpack("<HHH",idl[table:table+97*6]) if m==mid)
        size,addr = struct.unpack_from("<QQ",idl,0x15be8+16*index)
        b = bytes.fromhex(want)
        assert size == want_len and idl[addr:addr+len(b)] == b


def emu(blob, call, setups, result_sites):
    bias,stk,resp = 0x40000000,0x60002000,0x60004000
    m = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    m.mem_map(bias+0x1000000,0xE00000)
    m.mem_map(stk-0x2000,0x6000)
    m.mem_write(bias+call,blob[call:call+4])
    m.mem_write(bias+p.START,bytes.fromhex((root/"startup-gate.hex").read_text()))
    m.reg_write(R.UC_ARM64_REG_SP,stk)
    m.reg_write(R.UC_ARM64_REG_X29,stk+0x200)
    m.reg_write(R.UC_ARM64_REG_X3,resp)
    m.reg_write(R.UC_ARM64_REG_W4,112)
    m.reg_write(R.UC_ARM64_REG_W0,0x90)
    return bias,stk,resp,m


def get(blob, first, legacy=None, instance=0):
    call=0x136e3dc
    bias,stk,resp,m=emu(blob,call,None,None)
    seen=[]
    def hook(uc,pc,*_):
        addr=pc-bias
        if addr==call+4:
            uc.emu_stop()
        elif addr==0x1c65710:
            uc.reg_write(R.UC_ARM64_REG_W0,instance)
            uc.reg_write(R.UC_ARM64_REG_PC,uc.reg_read(R.UC_ARM64_REG_LR))
        elif addr==0x1c76d00:
            msg=uc.reg_read(R.UC_ARM64_REG_W0)
            buf=uc.reg_read(R.UC_ARM64_REG_X3)
            size=uc.reg_read(R.UC_ARM64_REG_W4)
            assert msg==(0x90 if not seen else 0x54)
            assert size==(112 if not seen else 188)
            tpl=first if not seen else legacy
            assert tpl is not None
            if msg==0x54:
                assert uc.reg_read(R.UC_ARM64_REG_X1)==uc.reg_read(R.UC_ARM64_REG_W2)==0
                assert not any(uc.mem_read(buf,size))
            rc,content=tpl
            uc.mem_write(buf,content)
            seen.append(msg)
            uc.reg_write(R.UC_ARM64_REG_W0,rc & 0xFFFFFFFF)
            uc.reg_write(R.UC_ARM64_REG_PC,uc.reg_read(R.UC_ARM64_REG_LR))
    m.hook_add(UC_HOOK_CODE,hook)
    m.emu_start(bias+call,bias+call+8,count=1000)
    assert m.reg_read(R.UC_ARM64_REG_PC)==bias+call+4
    assert m.reg_read(R.UC_ARM64_REG_SP)==stk
    return seen,m.reg_read(R.UC_ARM64_REG_W0),bytes(m.mem_read(resp,112))


def response(size,result=0,err=0,settings=0,valid=0,legacy_wfc=0,wfc_v=0,pref=0,pref_v=0):
    b=bytearray(size)
    struct.pack_into("<II",b,0,result,err)
    b[8]=valid
    struct.pack_into("<I",b,12,settings)
    if size==188:
        b[0x1a]=wfc_v
        struct.pack_into("<I",b,0x1c,legacy_wfc)
        b[0x22]=pref_v
        struct.pack_into("<I",b,0x24,pref)
    return bytes(b)


def binding(blob, call, frame_off, stack_off, retry, refuse):
    for transport,result,error,terminal in [(0,1,57,True),(0,1,94,False),
                                         (0,0,57,False),(-5,1,57,False),(0,1,3,False)]:
        bias,stk,_,m=emu(blob,call,None,None)
        m.mem_write(stk+0x200+frame_off,struct.pack("<II",result,error))
        m.mem_write(stk+stack_off,struct.pack("<i",transport))
        seen=[]
        def stop(uc,pc,*_):
            if pc in (bias+retry,bias+refuse):
                seen.append(pc-bias)
                uc.emu_stop()
        m.hook_add(UC_HOOK_CODE,stop)
        m.emu_start(bias+call,bias+call+16,count=100)
        assert seen==[refuse if terminal else retry]


def cache(blob, reply, startup_caller, expected_mask, expected_wfc):
    # Execute the linked native cache function, including lock/unlock calls
    # and actual mask/validity stores. Fake only external calls and GOT data.
    call=0x136e5e8
    entry=0x136e7f4
    bias,stk,resp,m=emu(blob,call,None,None)
    cache_ptr=0x60005000
    flag=stk+0x100
    m.mem_write(bias+entry,blob[entry:0x136ee4c])
    for off in (0x1d0c388,0x1d0c390):
        m.mem_write(bias+off,struct.pack("<Q",flag))
    m.mem_write(bias+0x1d11bb0,struct.pack("<Q",cache_ptr))
    m.mem_write(cache_ptr+0xa4,b"\x01")
    m.mem_write(cache_ptr+0xa8,struct.pack("<Q",0xfedcba9876543210))
    m.mem_write(resp,reply)
    m.reg_write(R.UC_ARM64_REG_X0,resp)
    stop=bias+(call+4 if startup_caller else call+8)
    m.reg_write(R.UC_ARM64_REG_LR,stop)
    seen=[]
    def hook(uc,pc,*_):
        addr=pc-bias
        if pc==stop:
            uc.emu_stop()
        elif addr in (0x1c76c80,0x1c76cb0,0x1c76ef0,0x1c76f00,0x1c76f10):
            seen.append(addr)
            if addr in (0x1c76ef0,0x1c76f00):
                # Leave the input enum in w0 as a placeholder for its
                # conversion result. Cache writes themselves run natively.
                pass
            uc.reg_write(R.UC_ARM64_REG_PC,uc.reg_read(R.UC_ARM64_REG_LR))
    m.hook_add(UC_HOOK_CODE,hook)
    m.emu_start(bias+entry,stop,count=500)
    assert m.reg_read(R.UC_ARM64_REG_PC)==stop
    assert m.reg_read(R.UC_ARM64_REG_SP)==stk
    assert seen[0]==0x1c76c80 and seen.count(0x1c76cb0)==1
    assert seen.index(0x1c76cb0) < seen.index(0x1c76f10) if 0x1c76f10 in seen else True
    assert (m.mem_read(cache_ptr+0xa4,1)[0],
            struct.unpack("<Q",m.mem_read(cache_ptr+0xa8,8))[0])==expected_mask
    if expected_wfc:
        assert m.mem_read(cache_ptr+0x8c,1)[0]==1
        assert m.mem_read(cache_ptr+0x94,1)[0]==1
        assert struct.unpack("<I",m.mem_read(cache_ptr+0x98,4))[0]==2
        assert seen==[0x1c76c80,0x1c76ef0,0x1c76f00,0x1c76cb0,0x1c76f10]


def main():
    before,idl=map(lambda f:Path(f).read_bytes(),sys.argv[1:3])
    wire(idl)
    blob=p.patch(before,idl)
    changes={i for i,(a,b) in enumerate(zip(before,blob)) if a!=b}
    allowed=set(range(p.SEG+32,p.SEG+48))
    for off in p.CALLS: allowed.update(range(off,off+4))
    assert changes<=allowed
    for corrupt in ("ril","idl"):
        try:
            p.patch(before+b"\0" if corrupt=="ril" else before,idl+b"\0" if corrupt=="idl" else idl)
        except ValueError:
            pass
        else:
            assert False, "non-pinned input"
    bad=response(112,1,57)
    for rc,initial in [(0,response(112)),(-5,bad),(0,response(112,1,94))]:
        assert get(blob,(rc,initial))==([0x90],rc&0xFFFFFFFF,initial)
    assert get(blob,(0,bad),instance=1)==([0x90],0,bad)
    for rc,l in [(-5,response(188)),(0,response(188,1,54)),(0,response(188,settings=3,valid=1)),
                 (0,response(188,legacy_wfc=1)),(0,response(188,wfc_v=1,legacy_wfc=0))]:
        assert get(blob,(0,bad),(rc,l))==([0x90,0x54],0,bad)
    for status in (1,2):
        for pref,modern in [(1,2),(2,3),(3,1),(4,None),(99,None)]:
            v=response(188,wfc_v=1,legacy_wfc=status,pref_v=1,pref=pref)
            out=bytearray(112)
            out[0x17]=0xa5
            out[0x20:0x22]=bytes((1,2-status))
            if modern is not None:
                out[0x22]=1
                struct.pack_into("<I",out,0x24,modern)
            assert get(blob,(0,bad),(0,v))==([0x90,0x54],0,bytes(out))
    _,_,fallback=get(blob,(0,bad),(0,response(188,wfc_v=1,legacy_wfc=1,pref_v=1,pref=1)))
    cache(blob,fallback,True,(1,0xfedcba9876543210),True)
    modern=bytearray(112)
    modern[0x16]=1
    struct.pack_into("<Q",modern,0x18,0x1234567887654321)
    cache(blob,bytes(modern),True,(1,0x1234567887654321),False)
    cache(blob,bytes(112),True,(0,0),False)
    cache(blob,fallback,False,(0,0),True)
    binding(blob,0x10bb5c0,-0x18,0x50,0x10bb5c4,0x10bb5b4)
    binding(blob,0x10bbb98,-0x20,0x48,0x10bbb9c,0x10bbb88)
    print("PASS: real patched AArch64 callsites, legacy decode/projection, fallback, native cache mask preservation and BIND refusal")


if __name__=="__main__":
    main()
