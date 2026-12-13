#!/usr/bin/env python3
"""Keep tessellation off, as the engine does for a DirectX 10 adapter.

The browser build's shader set has no tessellation shader variants and the
native renderer has no hull/domain stages: with Tessellation above Off the
first tessellated draw names a shader that does not exist and the game stops.
CSettingsManager::ApplySettings (f65672) already computes the effective level
as `DX_Version > 1 ? Tessellation : 0`; this stores and uses 0 instead, so
loaded and requested settings (and settings.xml on save) read Off.
The menu row is removed by patches/patch_menu_tessellation.py. Idempotent.
"""
from pathlib import Path

UNIT = Path(__file__).resolve().parent / 'generated-native-wait/game_43.c'
LOAD = 'i32_load_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size, instance->w2c_env_memory, (u64)(var_j2));'
OLD = """  var_j0 = 7232328ull;
  var_i1 = 2u;
  var_j2 = 19446848ull;
  var_i2 = """ + LOAD
NEW = """  var_j0 = 7232328ull;
  var_i1 = 2u;
  var_j2 = 19446848ull;
  i32_store_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size, instance->w2c_env_memory, (u64)(var_j2), 0u);
  var_i2 = 0u;"""
source = UNIT.read_text()
start = source.index('void w2c_gta5__native_f65672(')
end = source.index('\n}\n', start)
body = source[start:end]
if NEW in body:
    print('already patched')
else:
    assert body.count(OLD) == 1, 'ApplySettings tessellation gate not found'
    UNIT.write_text(source[:start] + body.replace(OLD, NEW) + source[end:])
    print('patched CSettingsManager::ApplySettings')
