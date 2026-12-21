#!/usr/bin/env python3
"""Supply text labels the shipped text tables lack or word for Windows.

CTextFile::GetInternal (f77480) is the one lookup behind every text label. The
web build's data has only the base language archives, so a label added by a PC
patch shows as "<label> missing" (SG_BNCH_SAVES, the benchmark confirmation).
This ends GetInternal with gta_text_override: a fixed table of label hashes and
phone text, copied once into engine memory. With `setprop debug.gta5.text_probe <word>`
it logs each distinct string that contains <word> (several words: a|b), to find the
hash of a label shown on screen.
Re-running replaces an earlier version of the helper, so the unit always
matches this script.
"""
from pathlib import Path

UNIT = Path(__file__).resolve().parent / 'generated-native-wait/game_52.c'
FUNCTION = 'u64 w2c_gta5__native_f77480(w2c_gta5__native* instance, u32 var_p0) {'
MARK = '/* Text labels the shipped tables lack or word for Windows (patch_text_overrides.py). */\n'
EPILOGUE = """  instance->w2c_g0 = var_j0;
  var_j0 = var_l1;
  FUNC_EPILOGUE;
  return var_j0;
}"""
HOOKED = """  instance->w2c_g0 = var_j0;
  var_j0 = gta_text_override(instance, var_p0, var_l1);
  FUNC_EPILOGUE;
  return var_j0;
}"""

# (label or label hash, replace text the tables already have, text). The wording is ours.
OVERRIDES = [
    ('SG_BNCH_SAVES', False, 'Running the benchmark tests will end your current game session. '
                             'Any unsaved progress will be lost. Are you sure you want to continue?'),
    ('PM_QUIT_GAME', True, 'Are you sure you want to exit the game?'),
    ('EXIT_SURE', True, 'Are you sure you want to exit the game?'),
    ('WARNING_EXIT_WINDOWS', True, 'EXIT GAME'),
    # Los Santos Customs: the shop script is newer than the base text tables.
    ('CMOD_MOD_BUMF', False, 'Front Bumpers'),
    ('CMOD_BUMF_T', False, 'FRONT BUMPERS'),
    ('CMOD_MOD_BUMR', False, 'Rear Bumpers'),
    ('CMOD_BUMR_T', False, 'REAR BUMPERS'),
    ('CMOD_MOD_HRN2', False, 'Standard Horns'),
    ('CMOD_HRN2_T', False, 'STANDARD HORNS'),
    ('CMOD_MOD_HRN3', False, 'Musical Horns'),
    ('CMOD_HRN3_T', False, 'MUSICAL HORNS'),
    ('CMOD_MOD_HRN4', False, 'Loop Horns'),
    ('CMOD_HRN4_T', False, 'LOOP HORNS'),
    ('CMOD_MOD_E', False, 'EXIT'),
    ('CMOD_EXIT_CONF', False, 'Are you sure you want to leave the shop?'),
    # Why the pause menu's Replay pages are blocked (pausemenu_sp_repeat, IS_REPEAT_PLAY_BLOCKED).
    ('PM_RPB_SM_1', False, 'You cannot replay Missions while a mission is in progress.'),
    ('PM_RPB_SM_2', False, 'You cannot replay Missions right now. Try again in a moment.'),
    ('PM_RPB_SM_3', False, 'You cannot replay Missions while you are in a shop or a garage.'),
    ('PM_RPB_SM_4', False, 'You cannot replay Missions while the Creator is running.'),
    ('PM_RPB_SM_5', False, 'You cannot replay Missions while you are in this garage.'),
    ('PM_RPB_SM_6', False, 'You cannot replay Missions while Director Mode is running.'),
    ('PM_RPB_RC_1', False, 'You cannot replay encounters with Strangers and Freaks while a mission is in progress.'),
    ('PM_RPB_RC_2', False, 'You cannot replay encounters with Strangers and Freaks right now. Try again in a moment.'),
    ('PM_RPB_RC_3', False, 'You cannot replay encounters with Strangers and Freaks while you are in a shop or a garage.'),
    ('PM_RPB_RC_4', False, 'You cannot replay encounters with Strangers and Freaks while the Creator is running.'),
    ('PM_RPB_RC_5', False, 'You cannot replay encounters with Strangers and Freaks while you are in this garage.'),
    ('PM_RPB_RC_6', False, 'You cannot replay encounters with Strangers and Freaks while Director Mode is running.'),
]


def joaat(label):
    """rage::atStringHash(label, 0): Jenkins one-at-a-time over the lowercased label."""
    value = 0
    for byte in label.lower().encode():
        value = (value + byte) & 0xffffffff
        value = (value + (value << 10)) & 0xffffffff
        value ^= value >> 6
    value = (value + (value << 3)) & 0xffffffff
    value ^= value >> 11
    return (value + (value << 15)) & 0xffffffff


def label_hash(label):
    return joaat(label) if isinstance(label, str) else label


def c_string(text):
    assert text.isascii() and '"' not in text and '\\' not in text
    return f'"{text}"'


def helper():
    rows = ''.join(f'    {{0x{label_hash(label):08x}u, {str(replace).lower()}, {c_string(text)}}}, /* {label if isinstance(label, str) else "hash only"} */\n'
                   for label, replace, text in OVERRIDES)
    return MARK + f"""static bool gta_text_first_sight(u32 hash) {{
  static atomic_flag lock = ATOMIC_FLAG_INIT;
  static u32 seen[256];
  static size_t count;
  bool first = true;
  while (atomic_flag_test_and_set_explicit(&lock, memory_order_acquire)) {{}}
  for (size_t i = 0; i < count && first; ++i) first = seen[i] != hash;
  if (first) {{ if (count < 256u) seen[count++] = hash; else first = false; }}
  atomic_flag_clear_explicit(&lock, memory_order_release);
  return first;
}}

static u64 gta_text_override(w2c_gta5__native* instance, u32 hash, u64 found) {{
  extern int __android_log_print(int, const char*, const char*, ...);
  extern int __system_property_get(const char*, char*);
  static const struct {{ u32 hash; bool replace; const char* text; }} overrides[] = {{
{rows}  }};
  static _Atomic u64 copies[sizeof(overrides) / sizeof(overrides[0])];
  uint8_t* const memory = (uint8_t*)(uintptr_t)instance->w2c_env_memory->data;
  for (size_t i = 0; i < sizeof(overrides) / sizeof(overrides[0]); ++i) {{
    if (overrides[i].hash != hash || (found != 0 && !overrides[i].replace)) continue;
    u64 copy = atomic_load_explicit(&copies[i], memory_order_acquire);
    if (copy == 0) {{
      const size_t size = strlen(overrides[i].text) + 1u;
      copy = w2c_gta5__native_f91000(instance, size);
      if (copy == 0) return found;
      memcpy(memory + copy, overrides[i].text, size);
      u64 expected = 0;
      /* ponytail: a thread that loses this race leaks one copy, once per label. */
      if (!atomic_compare_exchange_strong(&copies[i], &expected, copy)) copy = expected;
    }}
    return copy;
  }}
  if (found == 0) return found;
  static char probe[92];
  static _Atomic int probe_state;
  int state = atomic_load_explicit(&probe_state, memory_order_acquire);
  if (state == 0) {{
    state = __system_property_get("debug.gta5.text_probe", probe) > 0 ? 2 : 1;
    atomic_store_explicit(&probe_state, state, memory_order_release);
  }}
  if (state == 2) {{
    extern void* memmem(const void*, size_t, const void*, size_t);
    const char* text = (const char*)memory + found;
    /* The probe is one word or several separated by '|'. */
    for (const char* word = probe; *word != 0;) {{
      const char* end = strchr(word, '|');
      const size_t length = end != NULL ? (size_t)(end - word) : strlen(word);
      if (length != 0 && memmem(text, strlen(text), word, length) != NULL) {{
        if (gta_text_first_sight(hash)) (void)__android_log_print(4, "GtaDirectEngine", "text label %08x: %s", hash, text);
        break;
      }}
      if (end == NULL) break;
      word = end + 1;
    }}
  }}
  return found;
}}

"""


def unpatch(source):
    if MARK not in source:
        return source
    source = source[:source.index(MARK)] + source[source.index(FUNCTION):]
    assert source.count(HOOKED) == 1
    return source.replace(HOOKED, EPILOGUE)


def patch(source):
    source = unpatch(source)
    start = source.index(FUNCTION)
    end = source.index('\n}\n', start) + 2
    body = source[start:end]
    assert body.count(EPILOGUE) == 1, 'GetInternal epilogue changed'
    return source[:start] + helper() + body.replace(EPILOGUE, HOOKED) + source[end:]


if __name__ == '__main__':
    assert joaat('SG_BNCH_SAVES') == 0xaaf8a990 and joaat('sg_bnch_saves') == joaat('SG_BNCH_SAVES')
    source = UNIT.read_text()
    patched = patch(source)
    assert patch(patched) == patched, 'patch is not idempotent'
    if patched == source:
        print('already patched')
    else:
        UNIT.write_text(patched)
        print('patched CTextFile::GetInternal')
