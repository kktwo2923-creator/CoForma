"""Check that the simulation image matches its ELF32 PT_LOADs, not a flash image."""
from pathlib import Path
import hashlib
import struct
import sys


def check(path):
    elf = path.with_suffix('.elf').read_bytes()
    raw = path.with_suffix('.bin').read_bytes()
    def unpack(fmt, offset):
        return struct.unpack_from('<'+fmt, elf, offset)
    assert elf[:6] == b'\x7fELF\x01\x01'
    assert unpack('HH',16) == (2,40)  # ET_EXEC, EM_ARM
    entry, ptr = unpack('II',24)
    step, count = unpack('HH',42)
    base = 0x20000000
    vectors = struct.unpack_from('<48I', raw)
    assert vectors[0]==base+0x40000 and entry==vectors[1] and entry&1
    pos=0
    entries=[]
    executable=[]
    for i in range(count):
        kind, off, vma, lma, n, mem, flags, _=unpack('8I',ptr+i*step)
        assert kind not in (2,3), 'not a standalone image'
        if kind!=1:continue
        assert n<=mem and lma==vma==base+pos and pos+mem<=0x40000-4096
        assert raw[pos:pos+n]==elf[off:off+n] and len(raw[pos:pos+n])==n
        entries.append([hex(vma),n,mem])
        if flags&1:executable.append((vma,vma+n))
        pos+=n
    assert pos==len(raw)
    for i in (1,2,3,11,14,15):
        assert vectors[i]&1 and any(lo<=vectors[i]-1<hi for lo,hi in executable)
    print('ELF32 ARM EABI reset',hex(entry),'loads [address, image, memory]', entries)
    print('SRAM bytes',len(raw),'SHA-256',hashlib.sha256(raw).hexdigest())


if __name__=='__main__':
    if not __debug__:sys.exit('run without -O')
    check(Path(sys.argv[1]))
