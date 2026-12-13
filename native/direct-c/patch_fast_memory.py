#!/usr/bin/env python3
"""Make the engine's shared-memory accesses compile to plain loads and stores.

WABT emits every non-atomic access to the shared memory as a volatile relaxed
atomic behind a bounds check that reads the `_Atomic` memory size (an LDAR on
ARM64), and patch_shared_ops.py copies bulk and SIMD data one atomic byte at a
time. Wasm lets non-atomic accesses to shared memory tear, so plain loads and
stores are enough; V8 and Wasmtime emit exactly that. This rewrite:

* bounds scalar/SIMD accesses by the constant reservation (the memory reserves
  its whole maximum, PROT_NONE past the current size, so a stray access faults);
* loads and stores through a per-function base pointer with memcpy;
* runs memory.copy/fill/init as memmove/memset/memcpy after the exact
  size check.

Atomic instructions keep their C11 atomics. Idempotent: an already patched tree
is reported and left alone.
"""
import argparse
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MARKER = '/* GTA_NATIVE_FAST_MEMORY v1 */'
BASE_NULL = 'uint8_t* const wasm_rt_local_memory_base = NULL;'
BASE_SET = 'uint8_t* const wasm_rt_local_memory_base = (uint8_t*)instance->w2c_env_memory->data;'

HEADER_EDITS = [
    ('''#define MEMCHECK_GENERAL(mem, a, t) \\
  WASM_RT_CHECK_BASE(mem);          \\
  RANGE_CHECK(mem, a, sizeof(t));''',
     MARKER + '''
/* The shared memory reserves its maximum; pages past the current size are
 * PROT_NONE. A constant bound keeps every access inside the reservation. */
#ifndef GTA_NATIVE_MEMORY_RESERVATION
#define GTA_NATIVE_MEMORY_RESERVATION (16ull << 30)
#endif
#define MEMCHECK_GENERAL(mem, a, t) \\
  if (UNLIKELY((a) > GTA_NATIVE_MEMORY_RESERVATION - sizeof(t))) TRAP(OOB);'''),
    ('''    result = atomic_load_explicit(                                            \\
        (_Atomic volatile t1*)MEM_ADDR(mem, addr, sizeof(t1)),                \\
        memory_order_relaxed);                                                \\''',
     '''    wasm_rt_memcpy(&result, &wasm_rt_local_memory_base[addr], sizeof(t1));   \\'''),
    ('''    atomic_store_explicit(                                                    \\
        (_Atomic volatile t1*)MEM_ADDR(mem, addr, sizeof(t1)), wrapped,       \\
        memory_order_relaxed);                                                \\''',
     '''    wasm_rt_memcpy(&wasm_rt_local_memory_base[addr], &wrapped, sizeof(t1));  \\'''),
    ('''static inline void memory_fill_shared(wasm_rt_shared_memory_t* mem, u64 d,
                                      u32 val, u64 n) {
  RANGE_CHECK(mem, d, n);
  for (u64 i = 0; i < n; ++i)
    gta_native_shared_store_byte(mem, d + i, (uint8_t)val);
}''',
     '''static inline void memory_fill_shared(wasm_rt_shared_memory_t* mem, u64 d,
                                      u32 val, u64 n) {
  RANGE_CHECK(mem, d, n);
  memset((uint8_t*)mem->data + d, (int)(uint8_t)val, n);
}'''),
    ('''  RANGE_CHECK(dest, dest_addr, n);
  RANGE_CHECK(src, src_addr, n);
  if (dest->data == src->data && dest_addr > src_addr &&
      dest_addr - src_addr < n) {
    for (u64 i = n; i != 0; --i) {
      uint8_t value = gta_native_shared_load_byte(src, src_addr + i - 1);
      gta_native_shared_store_byte(dest, dest_addr + i - 1, value);
    }
  } else {
    for (u64 i = 0; i < n; ++i) {
      uint8_t value = gta_native_shared_load_byte(src, src_addr + i);
      gta_native_shared_store_byte(dest, dest_addr + i, value);
    }
  }
}''',
     '''  RANGE_CHECK(dest, dest_addr, n);
  RANGE_CHECK(src, src_addr, n);
  memmove((uint8_t*)dest->data + dest_addr, (const uint8_t*)src->data + src_addr, n);
}'''),
    ('''  RANGE_CHECK(dest, dest_addr, n);
  for (u32 i = 0; i < n; ++i)
    gta_native_shared_store_byte(dest, dest_addr + i, src[src_addr + i]);
}''',
     '''  RANGE_CHECK(dest, dest_addr, n);
  if (n) memcpy((uint8_t*)dest->data + dest_addr, src + src_addr, n);
}'''),
    ('''#define gta_native_shared_load_bytes(dst, mem, addr, n)                    \\
  do {                                                                      \\
    uint8_t* gta_dst = (uint8_t*)(dst);                                    \\
    for (u64 gta_i = 0; gta_i < (u64)(n); ++gta_i)                         \\
      gta_dst[gta_i] = gta_native_shared_load_byte((mem), (addr) + gta_i); \\
  } while (0)''',
     '''#define gta_native_shared_load_bytes(dst, mem, addr, n) \\
  wasm_rt_memcpy((dst), &wasm_rt_local_memory_base[(addr)], (n))'''),
    ('''#define gta_native_shared_store_bytes(mem, addr, src, n)                    \\
  do {                                                                      \\
    const uint8_t* gta_src = (const uint8_t*)(src);                        \\
    for (u64 gta_i = 0; gta_i < (u64)(n); ++gta_i)                         \\
      gta_native_shared_store_byte((mem), (addr) + gta_i, gta_src[gta_i]); \\
  } while (0)''',
     '''#define gta_native_shared_store_bytes(mem, addr, src, n) \\
  wasm_rt_memcpy(&wasm_rt_local_memory_base[(addr)], (src), (n))'''),
]


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--tree', type=Path, default=HERE / 'generated-native-wait')
    parser.add_argument('--evidence', type=Path, default=ROOT / 'evidence/native-port-2026-10-10/direct-c/fast-memory-patch.json')
    args = parser.parse_args()
    header = args.tree / 'game-impl.h'
    text = header.read_text()
    report = dict(version=1, header_before=sha(text.encode()), units={})
    if MARKER in text:
        print('header already patched')
    else:
        for old, new in HEADER_EDITS:
            assert text.count(old) == 1, f'expected one match for: {old.splitlines()[0]}'
            text = text.replace(old, new)
        header.write_text(text)
    report['header_after'] = sha(text.encode())
    for unit in sorted(args.tree.glob('game_*.c'), key=lambda p: int(p.stem.split('_')[1])):
        source = unit.read_bytes()
        nulls = source.count(BASE_NULL.encode())
        if nulls:
            assert source.count(b'FUNC_PROLOGUE;') == nulls, f'{unit.name}: base declarations do not match functions'
            source = source.replace(BASE_NULL.encode(), BASE_SET.encode())
            unit.write_bytes(source)
        report['units'][unit.name] = dict(rewritten=nulls, sha256=sha(source))
    args.evidence.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(dict(header=report['header_after'], rewritten=sum(u['rewritten'] for u in report['units'].values()))))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
