#!/usr/bin/env python3
"""Count a scaleform movie that no archive provides as loaded, for the script that asked for it.

The barber script (hairdo_shop_sp) loads its menu only after REQUEST_SCALEFORM_MOVIE("COLOUR_SWITCHER_01") and
"COLOUR_SWITCHER_02" report loaded. Those movies come from the title-update pack, which the web build's data lacks,
so CScaleformMgr::CreateMovie (f37290) fails, the request hands the script movie id 0, and
HAS_SCALEFORM_MOVIE_LOADED(0) answers "not loaded" until the shop gives up after 8 seconds.
graphics_commands::CommandRequestScaleformMovieCommon (f50785) now records the name of a script whose request fails,
and the HAS_SCALEFORM_MOVIE_LOADED wrapper (f51266) answers "loaded" for id 0 only in such a script. Every other
script keeps the engine's answer for id 0, so a script that requests a movie when id 0 reports "not loaded" still does.
Idempotent.
"""
from pathlib import Path

GENERATED = Path(__file__).resolve().parent / 'generated-native-wait'
STATE = r'''
/* patch_missing_scaleform_movies.py */
#include <string.h>
/* ponytail: 16 script names; a later script with a missing movie keeps the old 8-second timeout. */
static char gta_missing_movie_scripts[16][64];

void gta_missing_movie_requested(w2c_gta5__native* instance) {
  const char* script = (const char*)instance->w2c_env_memory->data + w2c_gta5__native_f59375(instance);
  for (int i = 0; i < 16; i++) {
    if (!strncmp(gta_missing_movie_scripts[i], script, 63)) return;
    if (!gta_missing_movie_scripts[i][0]) { strncpy(gta_missing_movie_scripts[i], script, 63); return; }
  }
}

u32 gta_missing_movie_script(w2c_gta5__native* instance) {
  const char* script = (const char*)instance->w2c_env_memory->data + w2c_gta5__native_f59375(instance);
  for (int i = 0; i < 16 && gta_missing_movie_scripts[i][0]; i++)
    if (!strncmp(gta_missing_movie_scripts[i], script, 63)) return 1;
  return 0;
}
'''
PATCHES = (
    ('game_31.c', 'u32 w2c_gta5__native_f50785(', STATE,
     """  var_i0 = w2c_gta5__native_f37290(instance, var_j0);
  var_p1 = var_i0;
  var_i1 = 4294967295u;
  var_i0 = var_i0 == var_i1;
  if (var_i0) {
""", "    gta_missing_movie_requested(instance);\n"),
    ('game_32.c', 'void w2c_gta5__native_f51266(',
     '\nu32 gta_missing_movie_script(w2c_gta5__native* instance);\n',
     """  var_l2 = var_i0;
  var_i1 = 1u;
  var_i0 -= var_i1;
  var_i1 = 19u;
""", "  if (var_l2 == 0 && gta_missing_movie_script(instance)) {var_l1 = 1u; goto var_B0;}\n"),
)

for unit, function, prelude, anchor, insert in PATCHES:
    path = GENERATED / unit
    source = path.read_text()
    start = source.index(function)
    end = source.index('\n}\n', start)
    body = source[start:end]
    if insert in body:
        print(f'{unit}: already patched')
        continue
    assert body.count(anchor) == 1, f'{unit}: scaleform anchor changed'
    body = body.replace(anchor, anchor + insert)
    source = source[:start] + prelude.lstrip('\n') + '\n' + body + source[end:]
    path.write_text(source)
    print(f'{unit}: patched')
