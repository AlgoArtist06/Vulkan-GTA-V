#!/usr/bin/env python3
"""Stop the engine when the null D3D11 layer's malloc or calloc returns null (issue I12).

The null layer (wasm_null_d3d, f224-f559) copies a resource's initial data and its upload shadows into
the result of malloc (f91000) or calloc (f91003) without checking it. A failed allocation would write
from guest address 0, which holds dlmalloc's own state (its mutex is at 29601704), and a later malloc
would then trap on the damaged state far from the cause. Each guarded call now passes its sizes to
gta_native_alloc_failed (native_host.c), which logs the function and the size and stops the engine.
Re-running converges on this script's version.
"""
import re
from pathlib import Path

UNITS = Path(__file__).resolve().parent / 'generated-native-wait'
FIRST, LAST = 224, 559  # wasm_null_d3d
MARK = ' /* GTA_ALLOC_GUARD */'
DECL = '/* GTA_ALLOC_GUARD v1 (patch_alloc_guards.py) */\nextern _Noreturn void gta_native_alloc_failed(u32 function, u64 count, u64 size);\n'
INCLUDE = '#include "game-impl.h"\n'
FUNCTION = re.compile(r'^\w+ w2c_gta5__native_f(\d+)\(w2c_gta5__native\* instance[^\n]*\{\n.*?^\}\n', re.M | re.S)
CALL = re.compile(r'^(\s*)(var_j\d+) = w2c_gta5__native_f(91000|91003)\(instance, ([^\n]+)\);$', re.M)
GUARDED = re.compile(r'^(\s*)\{ u64 (gta_n = (\S+), )?gta_s = (\S+); (var_j\d+) = w2c_gta5__native_f(9100[03])\(instance, [^\n]*' + re.escape(MARK) + '$', re.M)


def guard(function, match):
    indent, result, callee, arguments = match.groups()
    if callee == '91003':
        count, size = arguments.split(', ')
        return (f'{indent}{{ u64 gta_n = {count}, gta_s = {size}; {result} = w2c_gta5__native_f91003(instance, gta_n, gta_s); '
                f'if (!{result}) gta_native_alloc_failed({function}u, gta_n, gta_s); }}{MARK}')
    return (f'{indent}{{ u64 gta_s = {arguments}; {result} = w2c_gta5__native_f91000(instance, gta_s); '
            f'if (!{result}) gta_native_alloc_failed({function}u, 1u, gta_s); }}{MARK}')


def unpatch(source):
    def original(match):
        indent, _, count, size, result, callee = match.groups()
        arguments = f'{count}, {size}' if count else size
        return f'{indent}{result} = w2c_gta5__native_f{callee}(instance, {arguments});'
    return GUARDED.sub(original, source.replace(DECL, ''))


def patch(source):
    source = unpatch(source)
    sites = 0

    def function(match):
        nonlocal sites
        number = int(match.group(1))
        if not FIRST <= number <= LAST:
            return match.group(0)
        body, count = CALL.subn(lambda call: guard(number, call), match.group(0))
        sites += count
        return body
    source = FUNCTION.sub(function, source)
    if sites:
        assert source.count(INCLUDE) == 1, 'unit include line not found'
        source = source.replace(INCLUDE, INCLUDE + DECL, 1)
    return source, sites


if __name__ == '__main__':
    total = 0
    for unit in sorted(UNITS.glob('game_*.c')):
        source = unit.read_text()
        patched, sites = patch(source)
        assert patch(patched)[0] == patched and unpatch(patched) == unpatch(source), f'{unit.name}: patch is not idempotent'
        total += sites
        if patched != source:
            unit.write_text(patched)
            print(unit.name, f'guarded {sites} allocations')
    assert total, 'no null-layer allocation found'
    print('null-layer allocations guarded:', total)
