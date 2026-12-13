#!/usr/bin/env python3
"""Apply one normal-mode affine transform to all native minimap clip layers."""
from math import isclose
from pathlib import Path

HERE = Path(__file__).resolve().parent
UNIT = HERE / 'generated-native-wait/game_19.c'
FUNCTION = 'void w2c_gta5__native_f35284('
MARK = '  /* normalized minimap bounds adjusted for the phone viewport */\n'
BLUR_STORE = '''\
  var_j0 = var_l0;
  var_j1 = var_l0;
  var_j1 = i64_load_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size, instance->w2c_env_memory, (u64)checked_add_u64(var_j1, 16u));
  i64_store_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size, instance->w2c_env_memory, (u64)checked_add_u64(var_j0, 144u), var_j1);
'''

TRANSFORM = '''\
  /* normalized minimap bounds adjusted for the phone viewport */
  {
    const u32 mode = w2c_gta5__native_f35258(instance);
    if (mode == 0u) {
      const u64 map_state = var_l0;
      const f32 scale = 1.15f;
      const f32 map_x = f32_load_shared(
          wasm_rt_local_memory_base, wasm_rt_local_memory_size,
          instance->w2c_env_memory,
          (u64)checked_add_u64(map_state, 104u));
      const f32 map_y = f32_load_shared(
          wasm_rt_local_memory_base, wasm_rt_local_memory_size,
          instance->w2c_env_memory,
          (u64)checked_add_u64(map_state, 108u));
      const f32 map_width = f32_load_shared(
          wasm_rt_local_memory_base, wasm_rt_local_memory_size,
          instance->w2c_env_memory,
          (u64)checked_add_u64(map_state, 112u));
      const f32 map_height = f32_load_shared(
          wasm_rt_local_memory_base, wasm_rt_local_memory_size,
          instance->w2c_env_memory,
          (u64)checked_add_u64(map_state, 116u));
      const f32 mask_x = f32_load_shared(
          wasm_rt_local_memory_base, wasm_rt_local_memory_size,
          instance->w2c_env_memory,
          (u64)checked_add_u64(map_state, 120u));
      const f32 mask_y = f32_load_shared(
          wasm_rt_local_memory_base, wasm_rt_local_memory_size,
          instance->w2c_env_memory,
          (u64)checked_add_u64(map_state, 124u));
      const f32 mask_width = f32_load_shared(
          wasm_rt_local_memory_base, wasm_rt_local_memory_size,
          instance->w2c_env_memory,
          (u64)checked_add_u64(map_state, 128u));
      const f32 mask_height = f32_load_shared(
          wasm_rt_local_memory_base, wasm_rt_local_memory_size,
          instance->w2c_env_memory,
          (u64)checked_add_u64(map_state, 132u));
      const f32 blur_x = f32_load_shared(
          wasm_rt_local_memory_base, wasm_rt_local_memory_size,
          instance->w2c_env_memory,
          (u64)checked_add_u64(map_state, 136u));
      const f32 blur_y = f32_load_shared(
          wasm_rt_local_memory_base, wasm_rt_local_memory_size,
          instance->w2c_env_memory,
          (u64)checked_add_u64(map_state, 140u));
      const f32 blur_width = f32_load_shared(
          wasm_rt_local_memory_base, wasm_rt_local_memory_size,
          instance->w2c_env_memory,
          (u64)checked_add_u64(map_state, 144u));
      const f32 blur_height = f32_load_shared(
          wasm_rt_local_memory_base, wasm_rt_local_memory_size,
          instance->w2c_env_memory,
          (u64)checked_add_u64(map_state, 148u));
      const f32 new_map_x = map_x - 0.075f;
      const f32 new_map_y = map_y - map_height * (scale - 1.0f);

      f32_store_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size,
          instance->w2c_env_memory,
          (u64)checked_add_u64(map_state, 104u), new_map_x);
      f32_store_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size,
          instance->w2c_env_memory,
          (u64)checked_add_u64(map_state, 108u), new_map_y);
      f32_store_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size,
          instance->w2c_env_memory,
          (u64)checked_add_u64(map_state, 112u), map_width * scale);
      f32_store_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size,
          instance->w2c_env_memory,
          (u64)checked_add_u64(map_state, 116u), map_height * scale);

      f32_store_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size,
          instance->w2c_env_memory,
          (u64)checked_add_u64(map_state, 120u),
          new_map_x + (mask_x - map_x) * scale);
      f32_store_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size,
          instance->w2c_env_memory,
          (u64)checked_add_u64(map_state, 124u),
          new_map_y + (mask_y - map_y) * scale);
      f32_store_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size,
          instance->w2c_env_memory,
          (u64)checked_add_u64(map_state, 128u), mask_width * scale);
      f32_store_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size,
          instance->w2c_env_memory,
          (u64)checked_add_u64(map_state, 132u), mask_height * scale);

      f32_store_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size,
          instance->w2c_env_memory,
          (u64)checked_add_u64(map_state, 136u),
          new_map_x + (blur_x - map_x) * scale);
      f32_store_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size,
          instance->w2c_env_memory,
          (u64)checked_add_u64(map_state, 140u),
          new_map_y + (blur_y - map_y) * scale);
      f32_store_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size,
          instance->w2c_env_memory,
          (u64)checked_add_u64(map_state, 144u), blur_width * scale);
      f32_store_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size,
          instance->w2c_env_memory,
          (u64)checked_add_u64(map_state, 148u), blur_height * scale);
    }
  }
'''


def function_span(source):
    start = source.index(FUNCTION)
    return start, source.index('\n}\n', start)


def strip_transform(body):
    if MARK not in body:
        return body
    assert body.count(MARK) == 1, 'duplicate minimap transform marker'
    start = body.index(MARK)
    open_brace = body.index('{', start)
    depth = 0
    for pos in range(open_brace, len(body)):
        if body[pos] == '{':
            depth += 1
        elif body[pos] == '}':
            depth -= 1
            if depth == 0:
                end = pos + 1
                if end < len(body) and body[end] == '\n':
                    end += 1
                return body[:start] + body[end:]
    raise AssertionError('unterminated minimap transform block')


def patch(source):
    start, end = function_span(source)
    original_body = source[start:end]
    body = strip_transform(original_body)
    assert body.count(BLUR_STORE) == 1, 'blur-size state store changed'
    body = body.replace(BLUR_STORE, BLUR_STORE + TRANSFORM, 1)
    if body == original_body:
        return None
    return source[:start] + body + source[end:]


def self_check():
    scale = 1.15
    map_x, map_y, map_w, map_h = 0.10143593, 0.70, 0.12, 0.22
    mask_x, mask_y, mask_w, mask_h = 0.13, 0.73, 0.11, 0.20
    blur_x, blur_y, blur_w, blur_h = 0.08051288, 0.75, 0.14, 0.24
    new_x = map_x - 0.075
    new_y = map_y - map_h * (scale - 1.0)
    new_mask_x = new_x + (mask_x - map_x) * scale
    new_mask_y = new_y + (mask_y - map_y) * scale
    new_blur_x = new_x + (blur_x - map_x) * scale
    new_blur_y = new_y + (blur_y - map_y) * scale
    assert isclose(new_y + map_h * scale, map_y + map_h)
    assert isclose(new_mask_x - new_x, (mask_x - map_x) * scale)
    assert isclose(new_mask_y - new_y, (mask_y - map_y) * scale)
    assert isclose(new_blur_x - new_x, (blur_x - map_x) * scale)
    assert isclose(new_blur_y - new_y, (blur_y - map_y) * scale)
    assert new_blur_x < blur_x, 'blur layer must move left with the map'
    assert isclose(new_blur_x, 0.0023744225)
    for old, new in ((map_w, map_w * scale), (map_h, map_h * scale),
                     (mask_w, mask_w * scale), (mask_h, mask_h * scale),
                     (blur_w, blur_w * scale), (blur_h, blur_h * scale)):
        assert isclose(new, old * scale)

    header = FUNCTION + 'w2c_gta5__native* instance) {\n'
    sample = header + BLUR_STORE + '\n}\n'
    first = patch(sample)
    assert first is not None and first.index(MARK) > first.index(BLUR_STORE)
    assert first.count(MARK) == 1 and patch(first) is None

    legacy = (header + '  i32_store_shared(...128u);\n' + MARK +
              '  {\n    if (old_mode == 0u) {\n      old_transform();\n    }\n  }\n' +
              BLUR_STORE + '\n}\n')
    upgraded = patch(legacy)
    assert upgraded is not None and upgraded.count(MARK) == 1
    assert upgraded.index(MARK) > upgraded.index(BLUR_STORE)
    assert 'mask_x - 0.075f' not in upgraded
    assert 'blur_x - map_x' in upgraded
    assert patch(upgraded) is None


if __name__ == '__main__':
    self_check()
    source = UNIT.read_text()
    result = patch(source)
    if result is None:
        print('already patched')
    else:
        UNIT.write_text(result)
        print('patched all normal-mode minimap clip layers')
