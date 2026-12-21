#!/usr/bin/env python3
"""Build a resource's physical (GPU) chunks as the fewest power-of-two blocks.

datResourceInfo::GenerateMap (game_1.c f1176) turns the archive entry's page flags into one chunk per
page. After loading, pgBase map regeneration (f2080) writes one entry per chunk into the resource's own
page map, which the original build sized as VirtualCount + PhysicalCount slots. In the web build's
archives, the flags of about 11,000 resources split the same physical bytes into a different number of
pages than their page map records, and 59 of them into more pages than it has slots. Regeneration
then writes past the page map into the next object. In ch2_07d_fencing_02 (Vinewood Hills, issue 10)
that is the model's texture array, and the next fixup stops the game with "Invalid fixup address".
Physical data is one contiguous run in the resource, so any power-of-two split of it loads the same
bytes. The fewest blocks is the smallest page map any split can use, and it fits all 149,075 resources
in the game data. Virtual pages keep the original split: their counts never exceed the page map.
Idempotent.
"""
from pathlib import Path

UNIT = Path(__file__).resolve().parent / 'generated-native-wait/game_1.c'
FUNCTION = 'void w2c_gta5__native_f1176(w2c_gta5__native* instance, u64 var_p0, u64 var_p1) {'
PHYSICAL = '''  var_j3 = 1610612736ull;
  var_i0 = w2c_gta5__native_f1177(instance, var_j0, var_j1, var_i2, var_j3);
'''
JOINED = '''  var_i0 = gta_physical_chunks(instance, var_l3, var_p1, var_i2);
'''
HELPER = '''/* GTA_PHYSICAL_CHUNKS v1 (patch_physical_chunks.py) */
static u32 gta_physical_chunks(w2c_gta5__native* instance, u32 flags, u64 map, u32 index) {
  static const struct { u32 shift, mask, scale; } groups[] = {
      {4, 1, 8}, {5, 3, 7}, {7, 15, 6}, {11, 63, 5}, {17, 127, 4}, {24, 1, 3}, {25, 1, 2}, {26, 1, 1}, {27, 1, 0}};
  uint8_t* const memory = (uint8_t*)(uintptr_t)instance->w2c_env_memory->data;
  u64 total = 0;
  for (size_t i = 0; i < sizeof(groups) / sizeof(groups[0]); ++i)
    total += (u64)((flags >> groups[i].shift) & groups[i].mask) << groups[i].scale;
  total *= 0x200ull << (flags & 15u);
  u64 source = 0x60000000ull;
  u32 count = 0;
  for (int bit = 63; bit >= 0; --bit) {
    const u64 size = 1ull << bit;
    if (!(total & size)) continue;
    if (index >= 128u) UNREACHABLE;
    const u64 chunk[3] = {source, 0, size};
    memcpy(memory + map + 16u + 24u * index, chunk, sizeof(chunk));
    source += size;
    ++index;
    ++count;
  }
  memory[map + 1u] = (uint8_t)count;
  return index;
}

'''

source = UNIT.read_text()
if 'GTA_PHYSICAL_CHUNKS v1' in source:
    print('already patched')
else:
    start = source.index(FUNCTION)
    end = source.index('\n}\n', start)
    body = source[start:end]
    assert body.count(PHYSICAL) == 1, 'GenerateMap physical page call changed'
    assert body.count('var_l3 = var_i1;') == 1 and 'checked_add_u64(var_j1, 4u));\n  var_l3 = var_i1;' in body, \
        'GenerateMap no longer keeps the physical flags in var_l3'
    UNIT.write_text(source[:start] + HELPER + body.replace(PHYSICAL, JOINED) + source[end:])
    print('patched', UNIT.name)
