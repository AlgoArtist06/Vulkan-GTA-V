#!/usr/bin/env python3
"""Raise the priority of the engine's audio mixer thread, which fills the ring that the phone plays."""
from pathlib import Path
UNIT = Path(__file__).resolve().parent / 'generated-native-wait/game_49.c'
HEAD = 'void w2c_gta5__native_f7394(w2c_gta5__native* instance, u64 var_p0) {'  # audMixerDeviceWasmDiscard::MixThread
CALL = '\n  extern void gta_native_audio_thread(void);\n  gta_native_audio_thread();'


def patch(source):
    assert source.count(HEAD) == 1, 'MixThread changed'
    return source if HEAD + CALL in source else source.replace(HEAD, HEAD + CALL)


if __name__ == '__main__':
    source = UNIT.read_text()
    result = patch(source)
    assert patch(result) == result
    UNIT.write_text(result)
    print('already patched' if result == source else 'patched MixThread')
