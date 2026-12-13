#!/usr/bin/env python3
"""Give single-thread DSP code plain memory accesses instead of x86 (TSO) ordering.

patch_tso.py makes every scalar engine load an acquire load and every store a
release store, because lock-free engine code relies on x86 ordering (without it
the physics task traps within a minute). Code that only computes on memory its
own thread owns needs none of that: the libopus decoder (SILK, CELT, range
decoder, MDCT) runs on the audio mixer thread over its decoder state, the packet
and the output buffer, and the synth, mix and effect leaves process the mixer's
buffers and their own filter state. Its packets arrive and its samples leave through
rage::audDecoderOpus, which keeps TSO, so those acquire loads and release
stores still order the plain accesses here. The ordered accesses also stop the
compiler from keeping values in registers or vectorizing the decoder's loops.

Inside the functions listed in TARGETS, calls to <type>_<load|store>..._shared
become ..._shared_plain, defined at the top of the unit with the same bounds
check and a plain copy. Re-running converges on this script's version.
"""
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent / 'generated-native-wait'
# Unit -> wasm function indices (wasm_names.py) of single-thread DSP code.
# Orchestrators keep TSO: audMixerDevice::MixBuffers and GeneratePcm take locks, signal semaphores and run
# voices' command packets; only leaves that process their own buffers and filter state are listed.
TARGETS = {
    'game_62.c': range(90152, 90208),  # libopus decoder: silk_*, celt_*, opus_*, ec_*, clt_mdct_*, quant_*, ...
    'game_47.c': [7150],               # rage::synthCore::GenerateFrame (modular synth DSP)
    'game_48.c': [7271],               # rage::InterleaveAndMix_1to4<256u>
    'game_42.c': [6463, 6464, 6480, 6488, 6494],  # biquad 4/2-pole, early reflections, reverb, underwater ProcessInterleaved
    'game_49.c': [7299],               # rage::audRateConvertorLinear::Process
    'game_63.c': [90808, 90809, 90814],  # lrint, lrintf, memcmp (compares bytes; no engine code synchronizes through it)
    # Animation jobs of the dependency workers (PS3 SPU-style: read their inputs, write their own pose and frame
    # buffers; completion is published by sysDependencyScheduler, which keeps TSO). Bodies have no atomics.
    'game_18.c': [3311],                         # rage::crBlockStream::EvaluateFrame
    'game_6.c': [17829, 17830, 17838, 17840],    # dependency_blend, dependency_expression, dependency_inversepose, dependency_pose
}
MARK = '/* GTA_PLAIN_DSP v1: plain memory for single-thread DSP functions (patch_plain_dsp.py) */\n'
INCLUDE = '#include "game-impl.h"\n'
LOADS = [('i32_load_shared', 'u32', 'u32', 'u32'), ('i64_load_shared', 'u64', 'u64', 'u64'),
         ('f32_load_shared', 'f32', 'f32', 'f32'), ('f64_load_shared', 'f64', 'f64', 'f64'),
         ('i32_load8_s_shared', 's8', 's32', 'u32'), ('i64_load8_s_shared', 's8', 's64', 'u64'),
         ('i32_load8_u_shared', 'u8', 'u32', 'u32'), ('i64_load8_u_shared', 'u8', 'u64', 'u64'),
         ('i32_load16_s_shared', 's16', 's32', 'u32'), ('i64_load16_s_shared', 's16', 's64', 'u64'),
         ('i32_load16_u_shared', 'u16', 'u32', 'u32'), ('i64_load16_u_shared', 'u16', 'u64', 'u64'),
         ('i64_load32_s_shared', 's32', 's64', 'u64'), ('i64_load32_u_shared', 'u32', 'u64', 'u64')]
STORES = [('i32_store_shared', 'u32', 'u32'), ('i64_store_shared', 'u64', 'u64'), ('f32_store_shared', 'f32', 'f32'),
          ('f64_store_shared', 'f64', 'f64'), ('i32_store8_shared', 'u8', 'u32'), ('i32_store16_shared', 'u16', 'u32'),
          ('i64_store8_shared', 'u8', 'u64'), ('i64_store16_shared', 'u16', 'u64'), ('i64_store32_shared', 'u32', 'u64')]
ACCESS = re.compile(r'\b((?:i32|i64|f32|f64)_(?:load|store)[0-9a-z_]*_shared)\(')
HELPERS = MARK + r'''#define GTA_PLAIN_LOAD(name, t1, t2, t3)                                                    \
  static inline t3 name##_plain(uint8_t* const wasm_rt_local_memory_base,                     \
                                uint64_t wasm_rt_local_memory_size,                           \
                                wasm_rt_shared_memory_t* mem, u64 addr) {                     \
    (void)wasm_rt_local_memory_size; (void)mem;                                               \
    MEMCHECK_GENERAL(mem, addr, t1);                                                          \
    t1 result;                                                                                \
    wasm_rt_memcpy(&result, &wasm_rt_local_memory_base[addr], sizeof(t1));                    \
    return (t3)(t2)result;                                                                    \
  }
#define GTA_PLAIN_STORE(name, t1, t2)                                                       \
  static inline void name##_plain(uint8_t* const wasm_rt_local_memory_base,                   \
                                  uint64_t wasm_rt_local_memory_size,                         \
                                  wasm_rt_shared_memory_t* mem, u64 addr, t2 value) {         \
    (void)wasm_rt_local_memory_size; (void)mem;                                               \
    MEMCHECK_GENERAL(mem, addr, t1);                                                          \
    t1 wrapped = (t1)value;                                                                   \
    wasm_rt_memcpy(&wasm_rt_local_memory_base[addr], &wrapped, sizeof(t1));                   \
  }
''' + ''.join(f'GTA_PLAIN_LOAD({n}, {a}, {b}, {c})\n' for n, a, b, c in LOADS) \
    + ''.join(f'GTA_PLAIN_STORE({n}, {a}, {b})\n' for n, a, b in STORES) + '/* GTA_PLAIN_DSP end */\n'
END = '/* GTA_PLAIN_DSP end */\n'


def unpatch(source):
    if MARK not in source:
        return source
    source = source[:source.index(MARK)] + source[source.index(END) + len(END):]
    return source.replace('_shared_plain(', '_shared(')


def patch(source, indices):
    # Re-insert the helpers where they were: other patches (patch_release_malloc.py) also insert after the include.
    at = source.index(MARK) if MARK in source else None
    source = unpatch(source)
    assert source.count(INCLUDE) == 1, 'unit include line not found'
    names = {n for n, *_ in LOADS} | {n for n, *_ in STORES}
    for index in indices:
        # The parameter list of a long signature wraps; the body starts at the first ') {' after the name.
        match = re.search(rf'^\w[^\n]* w2c_gta5__native_f{index}\(w2c_gta5__native\* instance', source, re.M)
        assert match, f'f{index} not found'
        start = source.index(') {\n', match.end()) + 4
        end = source.index('\n}\n', start)
        body = source[start:end]
        used = {m.group(1) for m in ACCESS.finditer(body)}
        assert used <= names, f'f{index}: accesses without a plain version: {used - names}'
        source = source[:start] + ACCESS.sub(r'\1_plain(', body) + source[end:]
    return source[:at] + HELPERS + source[at:] if at is not None else source.replace(INCLUDE, INCLUDE + HELPERS, 1)


if __name__ == '__main__':
    for unit, indices in TARGETS.items():
        path = HERE / unit
        source = path.read_text()
        patched = patch(source, indices)
        assert patch(patched, indices) == patched, 'patch is not idempotent'
        if patched == source:
            print(unit, 'already patched')
        else:
            path.write_text(patched)
            print(unit, 'patched', len(indices), 'functions,', patched.count('_shared_plain('), 'plain accesses')
