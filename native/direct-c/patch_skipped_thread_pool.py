#!/usr/bin/env python3
"""Let a thread pool shut down when its threads were never started.

The web build's sysIpcCreateThread skips network threads ("[RAGE] netThrPool
1-4" and others) and returns the fake handle 1; sysIpcWaitThreadExit already
returns at once for that handle. sysThreadPool::RemoveThread (f2887) also
waits on the thread's semaphore for the thread to acknowledge its exit flag,
and a skipped thread never does, so the game hung on exit (main thread in
sysIpcWaitSema, black screen after a command-line benchmark). This skips that
wait for handle 1. Idempotent.
"""
from pathlib import Path

UNIT = Path(__file__).resolve().parent / 'generated-native-wait/game_14.c'
LOAD = 'i64_load_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size, instance->w2c_env_memory, (u64)checked_add_u64(var_j0, {offset}u));'
WAIT = f"""  var_j0 = var_p1;
  var_j0 = {LOAD.format(offset=24)}
  var_i1 = 1u;
  w2c_gta5__native_f116(instance, var_j0, var_i1);
"""
GUARDED = f"""  var_j0 = var_p1;
  if ({LOAD.format(offset=8).rstrip(';')} != 1ull) {{
  var_j0 = var_p1;
  var_j0 = {LOAD.format(offset=24)}
  var_i1 = 1u;
  w2c_gta5__native_f116(instance, var_j0, var_i1);
  }}
"""

source = UNIT.read_text()
start = source.index('void w2c_gta5__native_f2887(')
end = source.index('\n}\n', start)
body = source[start:end]
if GUARDED in body:
    print('already patched')
else:
    assert body.count(WAIT) == 1, 'RemoveThread semaphore wait not found'
    UNIT.write_text(source[:start] + body.replace(WAIT, GUARDED) + source[end:])
    print('patched sysThreadPool::RemoveThread')
