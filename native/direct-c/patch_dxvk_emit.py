#!/usr/bin/env python3
"""Route wasm_gpu::Emit and EmitData to the DXVK bridge when it is active.

The engine serializes its D3D11 calls through wasm_gpu::Emit (f550) and wasm_gpu::EmitData (f552)
into a command ring that the Rust renderer drains. In DXVK mode (debug.gta5.dxvk=1) the host sets
gta_dxvk_emit_hook while wasm_gpu::Init (f549) starts the GPU backend, and each command then goes
to the bridge on the emitting thread instead of the ring. With the hook unset the functions are
unchanged. Re-running converges on this script's version.
"""
from pathlib import Path

UNIT = Path(__file__).resolve().parent / 'generated-native-wait' / 'game_35.c'
MARK = '/* GTA_DXVK_EMIT v1 (patch_dxvk_emit.py) */\n'
DECL = (MARK + 'typedef void (*gta_dxvk_emit_fn)(u32 op, u64 words, u32 count, u64 data, u64 size);\n'
        'extern gta_dxvk_emit_fn gta_dxvk_emit_hook;\n')
INCLUDE = '#include "game-impl.h"\n'
INIT_CHECK = ('  var_i0 = w2c_gta5__native_f549(instance);\n'
              '  var_i0 = !(var_i0);\n'
              '  if (var_i0) {goto var_B0;}\n')
HOOKS = {
    'f550': '(var_p0, var_p1, var_p2, 0u, 0u)',
    'f552': '(var_p0, var_p1, var_p2, var_p3, var_p4)',
}


def hook_line(arguments):
    return ('  { gta_dxvk_emit_fn hook = __atomic_load_n(&gta_dxvk_emit_hook, __ATOMIC_ACQUIRE);\n'
            f'    if (hook) {{ hook{arguments}; goto var_B0; }} }} /* GTA_DXVK_EMIT */\n')


def unpatch(source):
    source = source.replace(DECL, '')
    return ''.join(line for line in source.splitlines(keepends=True)
                   if not line.startswith('  { gta_dxvk_emit_fn hook') and not line.startswith('    if (hook) { hook('))


def patch(source):
    source = unpatch(source)
    assert source.count(INCLUDE) == 1, 'unit include line not found'
    for name, arguments in HOOKS.items():
        start = source.index(f' w2c_gta5__native_{name}(w2c_gta5__native* instance')
        at = source.index(INIT_CHECK, start) + len(INIT_CHECK)
        assert at < source.index('\n}\n', start), f'{name}: Init check not in the function'
        source = source[:at] + hook_line(arguments) + source[at:]
    return source.replace(INCLUDE, INCLUDE + DECL, 1)


if __name__ == '__main__':
    source = UNIT.read_text()
    patched = patch(source)
    assert patch(patched) == patched, 'patch is not idempotent'
    if patched == source:
        print(UNIT.name, 'already patched')
    else:
        UNIT.write_text(patched)
        print(UNIT.name, 'patched Emit and EmitData')
