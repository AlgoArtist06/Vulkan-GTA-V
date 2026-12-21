#!/usr/bin/env python3
"""Count a texture dictionary that no archive provides as loaded.

The scripts are from a 2022 build, but the web build's data lacks the title-update
pack, so some texture dictionaries they request do not exist. The shop menu loader
(barber, Ammu-Nation, Los Santos Customs, clothes and tattoo shops) waits for
CommonMenu, the shop title and MPShopSale; MPShopSale is in no archive, so
graphics_commands::HasStreamedTxdLoaded (f50534) answers "not loaded" forever and
each shop cancels after 8 seconds without opening its menu.
HasStreamedTxdLoaded has one caller, the HAS_STREAMED_TEXTURE_DICT_LOADED script
command. This makes it answer "loaded" when the name has no slot in the texture
dictionary store; a registered dictionary still answers "loaded" only once it is.
Idempotent.
"""
from pathlib import Path

UNIT = Path(__file__).resolve().parent / 'generated-native-wait/game_31.c'
FUNCTION = 'u32 w2c_gta5__native_f50534(w2c_gta5__native* instance, u64 var_p0) {'
NO_BUCKET = """    var_l1 = var_i0;
    var_i1 = 4294967295u;
    var_i0 = var_i0 == var_i1;
    if (var_i0) {goto var_B1;}
    var_j0 = 11097504ull;"""
NO_MATCH = """        if (var_i0) {goto var_L2;}
        goto var_B1;"""
NO_SLOT = """    var_l1 = var_i0;
    var_i1 = 4294967295u;
    var_i0 = var_i0 == var_i1;
    if (var_i0) {goto var_B1;}
    var_j0 = 11097416ull;"""
MISSING = '{var_l2 = 1u; goto var_B1;}'

source = UNIT.read_text()
start = source.index(FUNCTION)
end = source.index('\n}\n', start)
body = source[start:end]
if MISSING in body:
    print('already patched')
else:
    for old in (NO_BUCKET, NO_MATCH, NO_SLOT):
        assert body.count(old) == 1, 'HasStreamedTxdLoaded slot lookup changed'
    body = body.replace(NO_BUCKET, NO_BUCKET.replace('{goto var_B1;}', MISSING))
    body = body.replace(NO_MATCH, NO_MATCH.replace('goto var_B1;', 'var_l2 = 1u; goto var_B1;'))
    body = body.replace(NO_SLOT, NO_SLOT.replace('{goto var_B1;}', MISSING))
    UNIT.write_text(source[:start] + body + source[end:])
    print('patched graphics_commands::HasStreamedTxdLoaded')
