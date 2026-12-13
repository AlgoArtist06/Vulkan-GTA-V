#!/usr/bin/env python3
"""Fix the Graphics menu's "Video Memory: N MB / 0 MB" line.

CPauseMenu::UpdateMemoryBar (f36178) formats "%s: %d MB / %d MB" with siprintf
but passes the needed and available megabytes as 64-bit values. Wasm varargs
keep each argument at its natural size, so the second %d read the high half of
the first value (0). Store both as 32-bit values in consecutive slots instead.
Idempotent.
"""
from pathlib import Path

UNIT = Path(__file__).resolve().parent / 'generated-native-wait/game_20.c'
STORE = 'store_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size, instance->w2c_env_memory, (u64)checked_add_u64(var_j0, {offset}u), var_{value});'
OLD = """  var_j0 = var_l1;
  var_j1 = var_l2;
  i64_""" + STORE.format(offset=16, value='j1') + """
  var_j0 = var_l1;
  var_j1 = var_l4;
  i64_""" + STORE.format(offset=8, value='j1')
NEW = """  var_j0 = var_l1;
  var_i1 = (u32)var_l2;
  i32_""" + STORE.format(offset=12, value='i1') + """
  var_j0 = var_l1;
  var_i1 = (u32)var_l4;
  i32_""" + STORE.format(offset=8, value='i1')
source = UNIT.read_text()
start = source.index('void w2c_gta5__native_f36178(')
end = source.index('\n}\n', start)
body = source[start:end]
if NEW in body:
    print('already patched')
else:
    assert body.count(OLD) == 1 and '2992751ull' in body, 'UpdateMemoryBar format arguments not found'
    UNIT.write_text(source[:start] + body.replace(OLD, NEW) + source[end:])
    print('patched CPauseMenu::UpdateMemoryBar')
