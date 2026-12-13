#!/usr/bin/env python3
"""Let the host choose the video memory the engine's null D3D adapter reports.

wasm_null_d3d::NullAdapter::GetDesc (f282) hardcodes DedicatedVideoMemory =
4 GiB, and the engine sizes its texture streaming to it. On a phone that memory
is pinned RAM, so the value becomes gta_native_video_memory_bytes (native_host.c).
Idempotent.
"""
from pathlib import Path

UNIT = Path(__file__).resolve().parent / 'generated-native-wait/game_14.c'
OLD = """  var_j1 = 4294967296ull;
  i64_store_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size, instance->w2c_env_memory, (u64)checked_add_u64(var_j0, 528u), var_j1);"""
NEW = """  extern uint64_t gta_native_video_memory_bytes;
  var_j1 = gta_native_video_memory_bytes;
  i64_store_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size, instance->w2c_env_memory, (u64)checked_add_u64(var_j0, 528u), var_j1);"""
source = UNIT.read_text()
if NEW in source:
    print('already patched')
else:
    start = source.index('u32 w2c_gta5__native_f282(')
    end = source.index('\n}\n', start)
    assert source[start:end].count(OLD) == 1, 'GetDesc DedicatedVideoMemory store not found'
    UNIT.write_text(source[:start] + source[start:end].replace(OLD, NEW) + source[end:])
    print('patched NullAdapter::GetDesc')
