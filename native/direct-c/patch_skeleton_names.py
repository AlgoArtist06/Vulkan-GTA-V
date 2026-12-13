#!/usr/bin/env python3
"""Skip the per-frame name lookup of gameSkeleton update elements while no script array is monitored.

rage::gameSkeleton::updateElement::Update (game_62.c f8987) runs every game system each frame and afterwards
passes the element's name, looked up by hash under a lock (atHashStringNamespaceSupport::TryGetString, f684),
to CScriptArraySizeMonitor::CheckIfMonitoredAddressHasChanged (f16985 -> f16941). That function returns at once
unless a monitored address is set (the pointer at 15411888, a script debug feature), so the lookup is wasted work
in normal play: about 1% of the main thread. The lookup has no side effects; the patch guards both calls with the
same pointer check. Re-running converges.
"""
from pathlib import Path

UNIT = Path(__file__).resolve().parent / 'generated-native-wait/game_62.c'
CALL = '''  var_i0 = 0u;
  var_j1 = var_p0;
  var_i1 = i32_load_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size, instance->w2c_env_memory, (u64)checked_add_u64(var_j1, 16u));
  var_j0 = w2c_gta5__native_f684(instance, var_i0, var_i1);
  w2c_gta5__native_f16985(instance, var_j0);
'''
GUARDED = '''  /* GTA_SKELETON_NAMES v1 (patch_skeleton_names.py): name lookup only while a script array is monitored. */
  var_j0 = 15411888ull;
  var_j0 = i64_load_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size, instance->w2c_env_memory, (u64)(var_j0));
  if (var_j0 != 0ull) {
''' + ''.join('  ' + line + '\n' for line in CALL.splitlines()) + '  }\n'

source = UNIT.read_text()
head = source.index('u64 var_p0) {', source.index('void w2c_gta5__native_f8987(w2c_gta5__native* instance'))
body_end = source.index('\n}\n', head)
body = source[head:body_end]
if 'GTA_SKELETON_NAMES v1' in body:
    print('already patched')
else:
    assert body.count(CALL) == 1, 'f8987 name lookup not found'
    UNIT.write_text(source[:head] + body.replace(CALL, GUARDED) + source[body_end:])
    print('patched', UNIT.name)
