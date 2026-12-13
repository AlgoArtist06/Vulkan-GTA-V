#!/usr/bin/env python3
"""Feed shipped PC shadow-effect locals from the engine's cloud globals.

CCSM ShadowReveal sets gCSMCloudTexture/gCSMSmoothStepTexture/gCSMShadowParams.
The shipped cascadeshadows_rendering effect instead uses local CloudTexture,
SmoothStepTexture and shadowParams2. Unset locals left stale material/depth SRVs
in cloud slots 5/6. Bridge the values after both inlined cloud-parameter updates,
before any reveal draws, for the normal and MS shadow instances. Idempotent.
"""
from pathlib import Path
import re
UNIT = Path(__file__).resolve().parent / 'generated-native-wait/game_27.c'
MARK = '  /* shipped CSM cloud locals compatibility */\n'
PATTERN = re.compile(r'(  var_j0 = 23123608ull;\n.*?  w2c_gta5__native_f9881\(instance, var_i0, var_j1\);\n)(  var_j0 = 23123592ull;\n.*?  w2c_gta5__native_f9881\(instance, var_i0, var_j1\);\n)', re.S)

def patch(source):
    start = source.index('void w2c_gta5__native_f44660(')
    end = source.index('\n}\n', start)
    body = source[start:end]
    if MARK in body:
        assert body.count(MARK) == 2 and body.count("gta_native_csm_locals(instance,") == 4, "Incomplete CSM patch"
        return None
    matches = list(PATTERN.finditer(body))
    assert len(matches) == 2, f'ShadowReveal cloud setup changed: {len(matches)}'
    for n, match in reversed(list(enumerate(matches))):
        extra = f'''  const u64 gta_csm_lookup{n} = var_j1;
'''
        bridge = f'''  {{
    extern void gta_native_csm_locals(w2c_gta5__native *, u64, u64, u64, u64);
    const u64 gta_csm_cloud = var_j1;
    const u64 gta_csm_shader = i64_load_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size, instance->w2c_env_memory, 23123256ull);
    const u64 gta_csm_shader_ms = i64_load_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size, instance->w2c_env_memory, 23123360ull);
    gta_native_csm_locals(instance, gta_csm_shader, gta_csm_cloud, gta_csm_lookup{n}, var_l1 + 64ull);
    gta_native_csm_locals(instance, gta_csm_shader_ms, gta_csm_cloud, gta_csm_lookup{n}, var_l1 + 64ull);
  }}
'''
        body = body[:match.start()] + MARK + match[1] + extra + match[2] + bridge + body[match.end():]
    return source[:start] + body + source[end:]

if __name__ == '__main__':
    source = UNIT.read_text()
    result = patch(source)
    if result is None: print('already patched')
    else:
        UNIT.write_text(result)
        assert patch(result) is None
        print('patched both ShadowReveal cloud input updates')
