#!/usr/bin/env python3
"""Prevent text-entry shortcuts and require Debug mode for developer flight."""
from pathlib import Path
import re

UNIT = Path(__file__).resolve().parent / 'generated-native-wait/game_15.c'
MARK = '  /* native debug shortcut isolation */\n'

def patch(source):
    if MARK in source:
        assert source.count(MARK) == 3, 'Incomplete debug input patch'
        return None
    for index in (29291, 29302):
        start = source.index(f'void w2c_gta5__native_f{index}(w2c_gta5__native* instance) {{')
        end = source.index('\n}\n', start)
        body = source[start:end]
        # After local declarations and before any engine state/stack mutation.
        at = re.search(r'^  var_\w+ = ', body, re.M).start()
        cleanup = '    (void)gta_native_debug_flight_allowed(instance);\n' if index == 29291 else ''
        extra = MARK + '''  extern bool gta_native_debug_text_entry(w2c_gta5__native *);
  extern bool gta_native_debug_flight_allowed(w2c_gta5__native *);
  if (gta_native_debug_text_entry(instance)) {
''' + cleanup + '''    FUNC_EPILOGUE;
    return;
  }
'''
        body = body[:at] + extra + body[at:]
        if index == 29291:
            # The engine's F(Debug)/I(Game) flight toggle, before its update block.
            needle = '  var_i0 = 70u;\n  var_i1 = 0u;\n  var_j2 = 332106ull;\n'
            assert body.count(needle) == 1, 'Flight shortcut changed'
            body = body.replace(needle, MARK + '  if (!gta_native_debug_flight_allowed(instance)) goto var_B53;\n' + needle)
        source = source[:start] + body + source[end:]
    assert source.count(MARK) == 3
    return source

if __name__ == '__main__':
    source = UNIT.read_text()
    result = patch(source)
    if result is None:
        print('already patched')
    else:
        UNIT.write_text(result)
        assert patch(result) is None
        print('patched debug flight and text-entry shortcut isolation')
