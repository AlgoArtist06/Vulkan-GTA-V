#!/usr/bin/env python3
"""Give the engine's shared-memory loads and stores x86 (TSO) ordering on ARM64.

GTA V was written for x86, whose hardware keeps every load and store in order;
lock-free code in it (volatile flags, publish-then-signal) relies on that. The
fast-memory patch turned Wasm's non-atomic shared accesses into plain memcpy,
which neither the compiler nor an ARM core keeps in order. Naturally aligned
1/2/4/8-byte loads become acquire loads (LDAPR with RCpc) and stores become
release stores (STLR); unaligned ones keep memcpy behind a fence. Atomic
instructions already have their own C11 ordering.

-DGTA_NATIVE_PLAIN_MEMORY (build_engine.py --plain-memory) compiles the same
helpers as plain copies with no ordering, to measure what the ordering costs.
Idempotent: a v1 header gains only the switch.
"""
from pathlib import Path

HERE = Path(__file__).resolve().parent
HEADER = HERE / 'generated-native-wait/game-impl.h'
MARKER = '/* GTA_NATIVE_TSO v1 */'

OLD_LOAD = '''    t1 result;                                                                \\
    wasm_rt_memcpy(&result, &wasm_rt_local_memory_base[addr], sizeof(t1));   \\
    t3 ret = (t3)(t2)result;                                                  \\'''
NEW_LOAD = '''    t1 result;                                                                \\
    gta_native_tso_load(&result, &wasm_rt_local_memory_base[addr], sizeof(t1)); \\
    t3 ret = (t3)(t2)result;                                                  \\'''
OLD_STORE = '''    t1 wrapped = (t1)value;                                                   \\
    wasm_rt_memcpy(&wasm_rt_local_memory_base[addr], &wrapped, sizeof(t1));  \\'''
NEW_STORE = '''    t1 wrapped = (t1)value;                                                   \\
    gta_native_tso_store(&wasm_rt_local_memory_base[addr], &wrapped, sizeof(t1)); \\'''
PLAIN_LOAD = '''#ifdef GTA_NATIVE_PLAIN_MEMORY
  memcpy(dst, src, n);
  return;
#endif
'''
PLAIN_STORE = '''#ifdef GTA_NATIVE_PLAIN_MEMORY
  memcpy(dst, src, n);
  return;
#endif
'''
HELPERS = MARKER + '''
/* Acquire/release on every naturally aligned scalar access: x86 ordering. */
static inline void gta_native_tso_load(void* dst, const uint8_t* src, size_t n) {
''' + PLAIN_LOAD + '''  uintptr_t at = (uintptr_t)src;
  switch (n) {
    case 1: { uint8_t v = __atomic_load_n((const uint8_t*)src, __ATOMIC_ACQUIRE); memcpy(dst, &v, 1); return; }
    case 2: if (__builtin_expect((at & 1) == 0, 1)) { uint16_t v = __atomic_load_n((const uint16_t*)src, __ATOMIC_ACQUIRE); memcpy(dst, &v, 2); return; } break;
    case 4: if (__builtin_expect((at & 3) == 0, 1)) { uint32_t v = __atomic_load_n((const uint32_t*)src, __ATOMIC_ACQUIRE); memcpy(dst, &v, 4); return; } break;
    case 8: if (__builtin_expect((at & 7) == 0, 1)) { uint64_t v = __atomic_load_n((const uint64_t*)src, __ATOMIC_ACQUIRE); memcpy(dst, &v, 8); return; } break;
  }
  memcpy(dst, src, n);
  __atomic_thread_fence(__ATOMIC_ACQUIRE);
}

static inline void gta_native_tso_store(uint8_t* dst, const void* src, size_t n) {
''' + PLAIN_STORE + '''  uintptr_t at = (uintptr_t)dst;
  switch (n) {
    case 1: { uint8_t v; memcpy(&v, src, 1); __atomic_store_n((uint8_t*)dst, v, __ATOMIC_RELEASE); return; }
    case 2: if (__builtin_expect((at & 1) == 0, 1)) { uint16_t v; memcpy(&v, src, 2); __atomic_store_n((uint16_t*)dst, v, __ATOMIC_RELEASE); return; } break;
    case 4: if (__builtin_expect((at & 3) == 0, 1)) { uint32_t v; memcpy(&v, src, 4); __atomic_store_n((uint32_t*)dst, v, __ATOMIC_RELEASE); return; } break;
    case 8: if (__builtin_expect((at & 7) == 0, 1)) { uint64_t v; memcpy(&v, src, 8); __atomic_store_n((uint64_t*)dst, v, __ATOMIC_RELEASE); return; } break;
  }
  __atomic_thread_fence(__ATOMIC_RELEASE);
  memcpy(dst, src, n);
}

#define DEFINE_SHARED_LOAD'''

# v2: the aligned (acquire/release) case is marked likely, so it falls through and the rare unaligned
# memcpy-and-fence path is laid out away from the hot code. Ordering is unchanged.
LIKELY = [(f'if ((at & {m}) == 0) {{', f'if (__builtin_expect((at & {m}) == 0, 1)) {{') for m in ('1', '3', '7')]

text = HEADER.read_text()
if MARKER in text and any(old in text for old, _ in LIKELY):
    for old, new in LIKELY:
        assert text.count(old) == 2, f'{old}: expected one load and one store case'
        text = text.replace(old, new)
    HEADER.write_text(text)
    print('marked aligned accesses likely in', HEADER)
elif MARKER in text and PLAIN_LOAD in text:
    print('already patched')
elif MARKER in text:
    # v1 header: add the plain-memory switch to both helpers.
    load_head = 'static inline void gta_native_tso_load(void* dst, const uint8_t* src, size_t n) {\n'
    store_head = 'static inline void gta_native_tso_store(uint8_t* dst, const void* src, size_t n) {\n'
    assert text.count(load_head) == 1 and text.count(store_head) == 1, 'TSO helpers not found'
    text = text.replace(load_head, load_head + PLAIN_LOAD).replace(store_head, store_head + PLAIN_STORE)
    HEADER.write_text(text)
    print('added the plain-memory switch to', HEADER)
else:
    assert text.count(OLD_LOAD) == 1 and text.count(OLD_STORE) == 1, 'fast-memory macros not found'
    text = text.replace(OLD_LOAD, NEW_LOAD).replace(OLD_STORE, NEW_STORE)
    text = text.replace('#define DEFINE_SHARED_LOAD', HELPERS, 1)
    HEADER.write_text(text)
    print('patched', HEADER)
