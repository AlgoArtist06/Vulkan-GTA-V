#!/usr/bin/env python3
"""Wait for a resource's in-flight GPU readback before its destructor frees the CPU storage (issue I12).

The null layer's resource destructors (~NullResource for Texture2D, Buffer, Texture1D and Texture3D, with
their deleting and thunk variants) free the storage in the derived body, and only then the inlined
HasGpuId base destructor calls WaitReadback (f311). The renderer finishes a READBACK by copying the pixels
into that storage and clearing the pending flag, so a staging resource released with a readback still in
flight received the copy in freed heap memory. On 17 October that copy (8 KB of BC1 mip 0) overwrote a free
chunk's links in dlmalloc's tree bin 10, and the next malloc trapped (evidence/issue-2026-10-17-1354).
This moves the existing wait in front of the storage free. Re-running converges on this script's version.
"""
import re
from pathlib import Path

UNITS = Path(__file__).resolve().parent / 'generated-native-wait'
MARK = ' /* GTA_WAIT_BEFORE_FREE */'
SITES = 24
FREE = r'(?P<free>  var_j0 = var_l\d+;\n  w2c_gta5__native_f91002\(instance, var_j0\);\n)'
BASE_VTABLE = r'(?P<vtable>  var_j0 = var_p0;\n  var_j1 = 4092096ull;\n  i64_store_shared\([^\n]*\);\n)'
WAIT = r'(?P<wait>  var_j0 = var_p0;\n(?:  var_j1 = \d+ull;\n  var_j0 \+= var_j1;\n)?  w2c_gta5__native_f311\(instance, var_j0\);)'
ORIGINAL = re.compile(FREE + BASE_VTABLE + WAIT + r'\n')
PATCHED = re.compile(WAIT + re.escape(MARK) + r'\n' + FREE + BASE_VTABLE)


def unpatch(source):
    return PATCHED.sub(lambda m: m['free'] + m['vtable'] + m['wait'] + '\n', source)


def patch(source):
    return ORIGINAL.subn(lambda m: m['wait'] + MARK + '\n' + m['free'] + m['vtable'], unpatch(source))


if __name__ == '__main__':
    total = 0
    for unit in sorted(UNITS.glob('game_*.c')):
        source = unit.read_text()
        patched, sites = patch(source)
        assert patch(patched)[0] == patched and unpatch(patched) == unpatch(source), f'{unit.name}: patch is not idempotent'
        total += sites
        if patched != source:
            unit.write_text(patched)
            print(unit.name, f'moved {sites} readback waits before the storage free')
    assert total == SITES, f'expected {SITES} resource destructors, found {total}'
    print('resource destructors patched:', total)
