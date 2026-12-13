#!/usr/bin/env python3
"""Feed the touch overlay's virtual gamepad into rage::ioPad 0 after CControlMgr::Update refreshes the pads."""
from pathlib import Path

UNIT = Path(__file__).resolve().parent / 'generated-native-wait/game_43.c'
MARK = '  /* native virtual gamepad */\n'
# CControlMgr::Update (f65444): rage::ioPad::Update (f10454) for the four pads, the last at 12841064.
NEEDLE = '  var_j0 = 12841064ull;\n  w2c_gta5__native_f10454(instance, var_j0);\n'

def patch(source):
    if MARK in source:
        assert source.count(MARK) == 1, 'Incomplete virtual pad patch'
        return None
    start = source.index('void w2c_gta5__native_f65444(w2c_gta5__native* instance) {')
    end = source.index('\n}\n', start)
    body = source[start:end]
    assert body.count(NEEDLE) == 1, 'Pad update sequence changed'
    body = body.replace(NEEDLE, NEEDLE + MARK + '''  {
    extern void gta_native_pad_apply(w2c_gta5__native *);
    gta_native_pad_apply(instance);
  }
''')
    return source[:start] + body + source[end:]

if __name__ == '__main__':
    source = UNIT.read_text()
    result = patch(source)
    if result is None:
        print('already patched')
    else:
        UNIT.write_text(result)
        assert patch(result) is None
        print('patched virtual gamepad into CControlMgr::Update')
