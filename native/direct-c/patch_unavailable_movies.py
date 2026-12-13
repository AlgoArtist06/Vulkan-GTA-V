"""Reject movie loads before allocating work for the absent Bink worker."""
from pathlib import Path
import hashlib

UNIT = Path(__file__).resolve().parent/'generated-native-wait/game_55.c'
SIGNATURE = 'u32 w2c_gta5__native_f81498('
ORIGINAL_SHA256 = 'bae93860296159d3e308b1f03451cd69d97a6e8298f6be4b2a250bf7a21508d1'
ANCHOR = '  (void)wasm_rt_local_memory_size;\n'
GUARD = '''  /* shortcut: Bink playback is unavailable; remove this guard when a
   * decoder, video assets and its worker are integrated. A queued request
   * otherwise reports a handle that cannot finish loading. */
  FUNC_EPILOGUE;
  return 0u;
'''


def patch(source):
    start = source.index(SIGNATURE)
    end = source.index('\n}\n', start)+2
    body = source[start:end]
    if 'Native AV1 movie backend;' in body:
        import importlib.util
        spec=importlib.util.spec_from_file_location('native_movie_backend',Path(__file__).with_name('patch_movie_backend.py'))
        backend=importlib.util.module_from_spec(spec);spec.loader.exec_module(backend)
        backend.validate_patched(81498,body)
        return source
    assert body.count(GUARD) <= 1, 'Duplicate movie availability guard'
    original = body.replace(GUARD, '')
    assert hashlib.sha256(original.encode()).hexdigest() == ORIGINAL_SHA256, 'Movie load function changed'
    assert original.count(ANCHOR) == 1
    changed = original.replace(ANCHOR, ANCHOR+GUARD, 1)
    return source[:start]+changed+source[end:]


if __name__ == '__main__':
    source = UNIT.read_text()
    changed = patch(source)
    if changed != source:
        UNIT.write_text(changed)
        print('patched unavailable movie loads')
    else:
        print('already patched')
