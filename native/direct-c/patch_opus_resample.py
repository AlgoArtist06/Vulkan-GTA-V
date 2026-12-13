#!/usr/bin/env python3
"""Use a bounded native SIMD loop for Opus interpolation; retain engine fallback."""
from pathlib import Path
UNIT = Path(__file__).resolve().parent / 'generated-native-wait/game_62.c'
MARK = '    /* native Opus interpolation fast path */\n'

def patch(source):
    start = source.index('void w2c_gta5__native_f90161(')
    end = source.index('\n}\n', start)
    body = source[start:end]
    if MARK in body:
        assert body.count(MARK) == 1 and body.count('gta_native_opus_interpolate(instance,') == 1
        return None
    entry = '    if (var_i0) {\n      var_L2: '
    leave = '        if (var_i0) {goto var_L2;}\n    }'
    assert body.count(entry) == 1 and body.count(leave) == 1, 'Opus loop changed'
    body = body.replace(entry, '''    if (var_i0) {
''' + MARK + '''      extern bool gta_native_opus_interpolate(w2c_gta5__native *, u64, u64, u32, u32, u64 *);
      u64 gta_opus_end;
      if (gta_native_opus_interpolate(instance, var_p1, var_l5, var_l15, var_l14, &gta_opus_end)) {
        var_p1 = gta_opus_end;
      } else {
      var_L2: ''')
    body = body.replace(leave, '        if (var_i0) {goto var_L2;}\n      }\n    }')
    return source[:start] + body + source[end:]

if __name__ == '__main__':
    result = patch(UNIT.read_text())
    if result is None: print('already patched')
    else:
        UNIT.write_text(result)
        assert patch(result) is None
        print('patched Opus interpolation with original fallback')
