#!/usr/bin/env python3
"""Make indirect calls pass the caller's own instance, so all pthread instances can share one function table.

wasm2c's CALL_INDIRECT passes table.data[x].module_instance, the instance that filled that table copy. Every
call site in this build is `CALL_INDIRECT(instance->table, type, ft, x, instance->table.data[x].module_instance,
args...)` inside a function whose parameter is `instance`, so the macro passes `instance` instead. native_host.c
(gta_native_share_table) then points every instance at the first instance's table. Re-running converges.
"""
from pathlib import Path

HEADER = Path(__file__).resolve().parent / 'generated-native-wait/game-impl.h'
OLD = """#define CALL_INDIRECT(table, t, ft, x, ...) \\
  (CHECK_CALL_INDIRECT(table, ft, x),       \\
   DO_CALL_INDIRECT(table, t, x, __VA_ARGS__))
"""
NEW = """/* GTA_SHARED_TABLE (patch_shared_table.py): the table is shared by every thread's instance. */
#define CALL_INDIRECT(table, t, ft, x, table_instance, ...) \\
  (CHECK_CALL_INDIRECT(table, ft, x),       \\
   DO_CALL_INDIRECT(table, t, x, instance, ##__VA_ARGS__))
"""

if __name__ == '__main__':
    source = HEADER.read_text()
    if NEW in source:
        print(HEADER.name, 'already patched')
    else:
        assert source.count(OLD) == 1, 'CALL_INDIRECT macro changed'
        HEADER.write_text(source.replace(OLD, NEW))
        print(HEADER.name, 'patched: indirect calls pass the caller instance')
