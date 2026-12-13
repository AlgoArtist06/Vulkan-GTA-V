#!/usr/bin/env python3
"""Return the interior pages of large freed dlmalloc chunks to Android (gta_native_release_freed in native_host.c).

Like the buddy heaps (patch_release_freed.py), the engine's dlmalloc (emscripten_builtin_free, f91002) keeps every
freed page dirty, because WebAssembly memory never shrinks. Right after free takes the allocator lock, the chunk
still belongs to the caller: its header is 16 bytes before the pointer and its size (low three bits are flags) is
the word just before it. The hook releases the whole pages of [chunk + 64, chunk + size), which skips the free-chunk
bookkeeping dlmalloc writes at the chunk start (up to 60 bytes for tree chunks); the footer it writes lives in the
next chunk. Chunks of 64 KiB or less are left alone. Re-running converges on this script's version.
"""
from pathlib import Path

UNIT = Path(__file__).resolve().parent / 'generated-native-wait/game_63.c'
MARK = '/* GTA_RELEASE_MALLOC */'
INCLUDE = '#include "game-impl.h"\n'
DECLARE = f'void gta_native_release_freed(wasm_rt_shared_memory_t* memory, u64 address, u64 size); {MARK}\n'
HEAD = 'void w2c_gta5__native_f91002(w2c_gta5__native* instance, u64 var_p0) {\n'
LOCKED = """  if (var_i0) {
    var_j0 = 29601704ull;
    var_i0 = w2c_gta5__native_f90887(instance, var_j0);
    if (var_i0) {goto var_B0;}
  }
"""
HOOK = (f'  {{ u64 gta_head = i64_load_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size, instance->w2c_env_memory, (u64)(var_p0 - 8u)); {MARK}\n'
        f'    if ((gta_head & 3u) != 0u && (gta_head & ~7ull) > 65536u) gta_native_release_freed(instance->w2c_env_memory, var_p0 + 48u, (gta_head & ~7ull) - 64u); }} {MARK}\n')


def unpatch(source):
    return ''.join(line for line in source.splitlines(keepends=True) if MARK not in line)


def patch(source):
    source = unpatch(source)
    assert source.count(INCLUDE) == 1 and source.count(HEAD) == 1, 'unit layout changed'
    start = source.index(HEAD)
    end = source.index('\n}\n', start) + 3
    body = source[start:end]
    assert body.count(LOCKED) == 1, 'free lock prologue changed'
    source = source[:start] + body.replace(LOCKED, LOCKED + HOOK) + source[end:]
    return source.replace(INCLUDE, INCLUDE + DECLARE, 1)


if __name__ == '__main__':
    source = UNIT.read_text()
    patched = patch(source)
    assert patch(patched) == patched and unpatch(patched) == unpatch(source), 'patch is not idempotent'
    if patched == source:
        print(UNIT.name, 'already patched')
    else:
        UNIT.write_text(patched)
        print(UNIT.name, 'patched: dlmalloc free releases large chunks')
