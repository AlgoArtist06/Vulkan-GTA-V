#!/usr/bin/env python3
"""Give texture streaming its own memory budget, apart from the reported video memory.

grcResourceCache::UpdateTotalAvailableMemory (f9975) sizes the streaming cache
from the adapter's DedicatedVideoMemory, which the Graphics menu also shows and
checks presets against. On the phone that memory is shared RAM: a 4 GiB cache
gets the game killed for low memory, while the menu must still accept the High
preset. This makes the cache read the shared native budget and refresh it
when the policy changes, including after the engine cached a nonzero limit.
The adapter value used by the menu stays unchanged. Idempotent.
"""
from pathlib import Path

UNIT = Path(__file__).resolve().parent / 'generated-native-wait/game_63.c'
OLD = """  var_j1 = i64_load_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size, instance->w2c_env_memory, (u64)checked_add_u64(var_j1, 48u));
  var_l0 = var_j1;
  i64_store_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size, instance->w2c_env_memory, (u64)(var_j0), var_j1);"""
LEGACY = """  var_j1 = i64_load_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size, instance->w2c_env_memory, (u64)checked_add_u64(var_j1, 48u));
  extern uint64_t gta_native_streaming_memory_bytes;
  if (var_j1 > 0) var_j1 = gta_native_streaming_memory_bytes;
  var_l0 = var_j1;
  i64_store_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size, instance->w2c_env_memory, (u64)(var_j0), var_j1);"""

NEW = OLD.replace('  var_l0 = var_j1;', '''  extern uint64_t gta_native_streaming_budget(void);
  if (var_j1 > 0) var_j1 = gta_native_streaming_budget();
  var_l0 = var_j1;''')

CACHE_OLD = """  var_j0 = 12485456ull;
  var_j0 = i64_load_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size, instance->w2c_env_memory, (u64)(var_j0));
  var_j1 = 0ull;
  var_i0 = var_j0 != var_j1;
  if (var_i0) {goto var_B2;}"""
CACHE_NEW = CACHE_OLD.replace('  if (var_i0) {goto var_B2;}', """  extern uint32_t gta_native_streaming_budget_changed(void);
  if (var_i0 && !gta_native_streaming_budget_changed()) {goto var_B2;}""")

source = UNIT.read_text()
patched = source
for signature, previous, replacement in (
    ('void w2c_gta5__native_f9975(', (LEGACY, OLD), NEW),
    ('u32 w2c_gta5__native_f9983(', (CACHE_OLD,), CACHE_NEW),
):
    start = patched.index(signature)
    end = patched.index('\n}\n', start)
    body = patched[start:end]
    if replacement in body: continue
    match = next((old for old in previous if body.count(old) == 1), None)
    assert match is not None, 'streaming budget seam changed: ' + signature
    patched = patched[:start] + body.replace(match, replacement) + patched[end:]
# Validate every seam before writing anything. Repeated application preserves mtime.
if patched != source:
    UNIT.write_text(patched)
    print('patched shared streaming budget and cached-budget refresh')
else:
    print('already patched')
