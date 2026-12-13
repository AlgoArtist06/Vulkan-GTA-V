#!/usr/bin/env python3
"""Match the engine's im.fxc "gtadrawblit" pass numbers to the shipped shader data.

The engine was built from source whose gtadrawblit technique has 26 passes; the
shipped PC im.fxc has 24. Up to pass 14 the two agree (13 is BlitColour, 14 is
VS_GTABlit + PS_BlitToAlpha); from pass 15 on the engine's numbers are one
higher than the data's. So the radar's textured-alpha mask (CSprite2d type 28,
engine pass 15) ran PS_BlitDepthToAlpha with the passthrough VS_Blit: the mask
landed at the wrong screen position and the radar kept alpha 0 (invisible).
This maps engine passes 15-24 to data passes 14-23 in CSprite2d::BeginCustomList
(f43670) and in UI3DDrawManager::CompositeToBackbuffer (f44271, the only direct
Bind of a pass above 14). Engine pass 25 has no counterpart in the data and is
left as is. Idempotent.
"""
import re
from pathlib import Path

UNIT = Path(__file__).resolve().parent / 'generated-native-wait/game_26.c'
MARK = '  /* gtadrawblit passes renumbered for the shipped im.fxc */\n'
LOAD = 'i32_load_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size, instance->w2c_env_memory, (u64)(var_j{r}));'
CASE = re.compile(r'(  var_j0 = 21395440ull;\n  var_i0 = ' + re.escape(LOAD.format(r='0')) + r'\n  var_l54 = var_i0;\n  var_i0 = )(\d+)(u;\n  var_l53 = var_i0;\n)')
BIND_OLD = '  var_i1 = 16u;\n  w2c_gta5__native_f9293(instance, var_j0, var_i1);\n'
BIND_NEW = '  var_i1 = 15u;\n  w2c_gta5__native_f9293(instance, var_j0, var_i1);\n'


def data_pass(engine_pass):
    return engine_pass - 1 if 15 <= engine_pass <= 24 else engine_pass


def function_span(source, index):
    start = source.index(f'void w2c_gta5__native_f{index}(')
    return start, source.index('\n}\n', start)


def patch(source):
    start, end = function_span(source, 43670)
    body = source[start:end]
    if MARK in body:
        return None
    passes = [int(m.group(2)) for m in CASE.finditer(body)]
    assert passes == list(range(1, 26)), f'BeginCustomList gtadrawblit cases changed: {passes}'
    body = CASE.sub(lambda m: f'{m.group(1)}{data_pass(int(m.group(2)))}{m.group(3)}', body)
    open_brace = body.index('{\n') + 2
    source = source[:start] + body[:open_brace] + MARK + body[open_brace:] + source[end:]
    start, end = function_span(source, 44271)
    body = source[start:end]
    assert body.count(BIND_OLD) == 1 and '21395440ull' in body, 'CompositeToBackbuffer pass 16 bind not found'
    return source[:start] + body.replace(BIND_OLD, BIND_NEW) + source[end:]


if __name__ == '__main__':
    assert [data_pass(p) for p in (1, 13, 14, 15, 16, 24, 25)] == [1, 13, 14, 14, 15, 23, 25]
    patched = patch(UNIT.read_text())
    if patched is None:
        print('already patched')
    else:
        UNIT.write_text(patched)
        print('patched CSprite2d::BeginCustomList and UI3DDrawManager::CompositeToBackbuffer')
