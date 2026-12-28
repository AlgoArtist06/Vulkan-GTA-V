#!/usr/bin/env python3
"""Supply text labels the shipped text tables lack or word for Windows.

CTextFile::GetInternal (f77480) is the one lookup behind every text label. The
web build's data has only the base language archives, so a label added by a PC
patch shows as "<label> missing" (SG_BNCH_SAVES, the benchmark confirmation).
This ends GetInternal with gta_text_override: a table of label hashes and texts
from text_overrides.txt, sorted by hash, each copied once into engine memory.
A label that neither the game nor the table has shows nothing instead of
"<label> missing"; the probe below logs its hash. With `setprop debug.gta5.text_probe <word>`
it logs each distinct string that contains <word> (several words: a|b), to find the
hash of a label shown on screen.
Re-running replaces an earlier version of the helper, so the unit always
matches this script.
"""
from pathlib import Path
import re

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

TEXTS = Path(__file__).with_name('text_overrides.txt')
LINE = re.compile(r'(\w+) (=|:=|->) (.+)')


def read_texts(source):
    """(label, replace the game's own text, text, label whose text to show instead) for each line."""
    rows = []
    for number, line in enumerate(source.split('\n'), 1):
        if not line.strip() or line.startswith('#'):
            continue
        match = LINE.fullmatch(line)
        assert match, f'{TEXTS.name}:{number}: {line}'
        label, kind, value = match.groups()
        rows.append((label, kind == ':=', None, value) if kind == '->' else (label, kind == ':=', value, None))
    assert len({joaat(row[0]) for row in rows}) == len(rows), 'a label is listed twice'
    return rows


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


def c_string(text):
    assert text.isascii() and '"' not in text and '\\' not in text
    return f'"{text}"'


def helper():
    rows = ''.join(f'    {{0x{joaat(label):08x}u, 0x{joaat(alias) if alias else 0:08x}u, {str(replace).lower()}, {c_string(text) if text else "NULL"}}}, /* {label} */\n'
                   for label, replace, text, alias in sorted(read_texts(TEXTS.read_text()), key=lambda row: joaat(row[0])))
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
  static const struct {{ u32 hash, alias; bool replace; const char* text; }} overrides[] = {{ /* sorted by hash */
{rows}  }};
  static _Atomic u64 copies[sizeof(overrides) / sizeof(overrides[0])];
  uint8_t* const memory = (uint8_t*)(uintptr_t)instance->w2c_env_memory->data;
  size_t low = 0, high = sizeof(overrides) / sizeof(overrides[0]);
  while (low < high) {{
    const size_t middle = (low + high) / 2u;
    if (overrides[middle].hash < hash) low = middle + 1u; else high = middle;
  }}
  if (low < sizeof(overrides) / sizeof(overrides[0]) && overrides[low].hash == hash && (found == 0 || overrides[low].replace)) {{
    if (overrides[low].text == NULL) return w2c_gta5__native_f77480(instance, overrides[low].alias);
    u64 copy = atomic_load_explicit(&copies[low], memory_order_acquire);
    if (copy == 0) {{
      const size_t size = strlen(overrides[low].text) + 1u;
      copy = w2c_gta5__native_f91000(instance, size);
      if (copy == 0) return found;
      memcpy(memory + copy, overrides[low].text, size);
      u64 expected = 0;
      /* ponytail: a thread that loses this race leaks one copy, once per label. */
      if (!atomic_compare_exchange_strong(&copies[low], &expected, copy)) copy = expected;
    }}
    return copy;
  }}
  static char probe[92];
  static _Atomic int probe_state;
  int state = atomic_load_explicit(&probe_state, memory_order_acquire);
  if (state == 0) {{
    state = __system_property_get("debug.gta5.text_probe", probe) > 0 ? 2 : 1;
    atomic_store_explicit(&probe_state, state, memory_order_release);
  }}
  if (state == 2 && found == 0) {{
    if (gta_text_first_sight(hash)) (void)__android_log_print(4, "GtaDirectEngine", "text label %08x: missing", hash);
  }} else if (state == 2) {{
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


# Get(label) and Get(hash, label) print "%s missing" when the lookup fails; the format's own end is an empty string.
FORMAT, NOTHING = 'var_j1 = 1449215ull;', 'var_j1 = 1449225ull;'


def unpatch(source):
    source = source.replace(NOTHING, FORMAT)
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
    source = source[:start] + helper() + body.replace(EPILOGUE, HOOKED) + source[end:]
    assert source.count(FORMAT) == 2, 'the "%s missing" lookups changed'
    return source.replace(FORMAT, NOTHING)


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
