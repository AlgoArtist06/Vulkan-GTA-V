#!/usr/bin/env python3
"""Clear the SSAO shader's references to its images before a window resize deletes them.

The SSAO shader's texture variables keep their value from one frame to the next.
A resize deletes the SSAO images and makes new ones, but a pass binds all the
variables its shader declares, also those the engine sets again only for a later
pass. The first SSAO draw after the resize then calls through a deleted image and
the engine stops with "Invalid call_indirect" (quality Normal and High, through
different variables). SSAO::DeviceLost (f44005) now empties the variables that
name a render target or the offsets texture; the engine skips an empty one until
it is set again. Idempotent.
"""
from pathlib import Path

UNIT = Path(__file__).resolve().parent / 'generated-native-wait/game_26.c'
MEMORY = 'wasm_rt_local_memory_base, wasm_rt_local_memory_size, instance->w2c_env_memory, '
# The first two statements of the branch that deletes the images.
OLD = """    w2c_gta5__native_f43809(instance);
    w2c_gta5__native_f43808(instance);
"""
# grmShader: its grcInstanceData (16 bytes per variable, the texture at 8) at 0, its grcEffect at 8. grcEffect: the
# variables (72 bytes each, the type at 0) at 16, their number at 24. A grcTexture is a render target if byte 50 & 3 is 1.
NEW = f"""    const u64 ssao_shader = i64_load_shared({MEMORY}21395544ull);
    const u64 ssao_effect = ssao_shader ? i64_load_shared({MEMORY}ssao_shader + 8u) : 0u;
    const u32 ssao_variables = ssao_effect ? i32_load16_u_shared({MEMORY}ssao_effect + 24u) : 0u;
    for (u32 v = 0; v < ssao_variables; ++v) {{
      if (i32_load8_u_shared({MEMORY}i64_load_shared({MEMORY}ssao_effect + 16u) + v * 72ull) != 6u) continue;  /* not a texture */
      const u64 texture = i64_load_shared({MEMORY}i64_load_shared({MEMORY}ssao_shader) + v * 16ull + 8u);
      if (texture && ((i32_load8_u_shared({MEMORY}texture + 50u) & 3u) == 1u || texture == i64_load_shared({MEMORY}21395936ull)))
        w2c_gta5__native_f9814(instance, ssao_shader, v + 1u, 0u);  /* grcEffect::SetVar */
    }}
""" + OLD
source = UNIT.read_text()
start = source.index('void w2c_gta5__native_f44005(')
end = source.index('\n}\n', start)
body = source[start:end]
if NEW in body:
    print('already patched')
else:
    assert body.count(OLD) == 1, 'SSAO::DeviceLost image deletion not found'
    UNIT.write_text(source[:start] + body.replace(OLD, NEW) + source[end:])
    print('patched SSAO::DeviceLost')
