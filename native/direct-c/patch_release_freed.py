#!/usr/bin/env python3
"""Return freed rage buddy-heap blocks to Android (gta_native_release_freed in native_host.c).

A browser cannot shrink WebAssembly memory, so the engine's streaming heaps keep every block they ever
touched dirty: on the phone those pages stay in RAM or zram after the block is freed. This patch makes
rage::sysMemBuddyAllocator::Free (f3018) record the block's size with GetSize (f3024) before it takes the
heap lock, and hand the block to the host just before it unlocks, unless Free reported an invalid free.
Releasing inside the lock matters: after the unlock another thread may already own the block.
Re-running converges on this script's version.
"""
from pathlib import Path

UNIT = Path(__file__).resolve().parent / 'generated-native-wait/game_15.c'
MARK = '/* GTA_RELEASE_FREED */'
INCLUDE = '#include "game-impl.h"\n'
DECLARE = f'void gta_native_release_freed(wasm_rt_shared_memory_t* memory, u64 address, u64 size); {MARK}\n'
HEAD = 'void w2c_gta5__native_f3018(w2c_gta5__native* instance, u64 var_p0, u64 var_p1) {\n'
LOCALS = '  u64 var_j0, var_j1, var_j2, var_j3;\n'
CAPTURE = (f'  u64 gta_freed_address = var_p1; {MARK}\n'
           f'  u64 gta_freed_size = var_p1 ? w2c_gta5__native_f3024(instance, var_p0, var_p1) : 0; {MARK}\n')
ERROR = '      w2c_gta5__native_f1552(instance, var_j0, var_j1);\n'
ERROR_LATE = '    w2c_gta5__native_f1552(instance, var_j0, var_j1);\n    var_B1:;\n'
UNLOCK = '    var_B1:;\n    var_j0 = 9784064ull;\n    w2c_gta5__native_f113(instance, var_j0);\n'


def unpatch(source):
    return ''.join(line for line in source.splitlines(keepends=True) if MARK not in line)


def patch(source):
    source = unpatch(source)
    assert source.count(INCLUDE) == 1 and source.count(HEAD) == 1, 'unit layout changed'
    start = source.index(HEAD)
    end = source.index('\n}\n', start) + 3
    body = source[start:end]
    assert body.count(LOCALS) == 1 and body.count(ERROR) == 1 and body.count(ERROR_LATE) == 1 and body.count(UNLOCK) == 1, 'Free layout changed'
    body = body.replace(LOCALS, LOCALS + CAPTURE)
    # Both Errorf calls report an invalid free: nothing was freed, so nothing may be released.
    body = body.replace(ERROR, f'      gta_freed_size = 0; {MARK}\n' + ERROR)
    body = body.replace(ERROR_LATE, f'    gta_freed_size = 0; {MARK}\n' + ERROR_LATE)
    body = body.replace(UNLOCK, '    var_B1:;\n'
                        f'    gta_native_release_freed(instance->w2c_env_memory, gta_freed_address, gta_freed_size); {MARK}\n'
                        '    var_j0 = 9784064ull;\n    w2c_gta5__native_f113(instance, var_j0);\n')
    source = source[:start] + body + source[end:]
    return source.replace(INCLUDE, INCLUDE + DECLARE, 1)


if __name__ == '__main__':
    source = UNIT.read_text()
    patched = patch(source)
    assert patch(patched) == patched and unpatch(patched) == unpatch(source), 'patch is not idempotent'
    if patched == source:
        print(UNIT.name, 'already patched')
    else:
        UNIT.write_text(patched)
        print(UNIT.name, 'patched: rage::sysMemBuddyAllocator::Free releases freed blocks')
