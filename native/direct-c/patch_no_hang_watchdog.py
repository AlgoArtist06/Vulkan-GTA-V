#!/usr/bin/env python3
"""Stop the web port's rage::HangWatchdog thread (f129) as soon as it starts.

The browser build used it to print freeze reports to the console: every 10 ms it samples the marker stacks of up
to 256 engine threads into histograms. On the phone that is a 100 Hz profiler running for the whole session.
sysIpcCreateThread starts it once; returning ends that thread, and the host reaps finished engine threads.
Re-running converges on this script's version.
"""
from pathlib import Path

UNIT = Path(__file__).resolve().parent / 'generated-native-wait/game_2.c'
MARK = '  FUNC_EPILOGUE; return 0; /* GTA_NO_HANG_WATCHDOG */\n'
HEAD = 'u64 w2c_gta5__native_f129(w2c_gta5__native* instance, u64 var_p0) {\n'
PROLOGUE = '  FUNC_PROLOGUE;\n'


def patch(source):
    source = source.replace(MARK, '')
    start = source.index(HEAD)
    assert source.count(HEAD) == 1 and 'wasm_hang_line_js' in source[start:source.index('\n}\n', start)], 'HangWatchdog layout changed'
    at = source.index(PROLOGUE, start) + len(PROLOGUE)
    return source[:at] + MARK + source[at:]


if __name__ == '__main__':
    source = UNIT.read_text()
    patched = patch(source)
    assert patch(patched) == patched, 'patch is not idempotent'
    if patched == source:
        print(UNIT.name, 'already patched')
    else:
        UNIT.write_text(patched)
        print(UNIT.name, 'patched: rage::HangWatchdog returns at once')
