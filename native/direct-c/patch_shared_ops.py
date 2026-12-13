#!/usr/bin/env python3
"""Patch generated WABT C for one audited shared linear memory.

WABT 1.0.42 emits shared scalar operations, but its SIMD shared-memory path is
missing.  This postprocess is deliberately narrow: it only accepts calls that
use the generated module's ``instance->w2c_env_memory`` and refuses mixed
memory calls instead of silently changing their semantics.

The patch is applied to ``generated-native-wait`` only.  The original generated
tree is never written.  A JSON manifest records pre/post hashes and the exact
rewrite counts so a later conversion can be audited and compared.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Iterable


ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "native" / "direct-c"
DEFAULT_INPUT = HERE / "generated-native-wait"
DEFAULT_REFERENCE = HERE / "generated"
DEFAULT_EVIDENCE = (
    ROOT / "evidence" / "native-port-2026-10-10" / "direct-c"
    / "shared-ops-patch.json"
)

PATCH_VERSION = 1
MARKER_BEGIN = "/* BEGIN GTA_NATIVE_SHARED_OPS_PATCH v1 */"
MARKER_END = "/* END GTA_NATIVE_SHARED_OPS_PATCH v1 */"


SHARED_BULK_BLOCK = r'''#include <stdatomic.h>
/* Shared-memory bulk operations patched by patch_shared_ops.py.
 * Every byte crosses the C11 atomic boundary with relaxed ordering.  This is
 * required for a shared Wasm memory and also gives memory.copy its specified
 * memmove overlap behavior without a non-atomic temporary view.
 */
static inline uint8_t gta_native_shared_load_byte(
    const wasm_rt_shared_memory_t* mem, u64 addr) {
  return atomic_load_explicit(
      (const volatile _Atomic uint8_t*)MEM_ADDR(mem, addr, 1),
      memory_order_relaxed);
}

static inline void gta_native_shared_store_byte(
    wasm_rt_shared_memory_t* mem, u64 addr, uint8_t value) {
  atomic_store_explicit(
      (volatile _Atomic uint8_t*)MEM_ADDR(mem, addr, 1), value,
      memory_order_relaxed);
}

static inline void memory_fill_shared(wasm_rt_shared_memory_t* mem, u64 d,
                                      u32 val, u64 n) {
  RANGE_CHECK(mem, d, n);
  for (u64 i = 0; i < n; ++i)
    gta_native_shared_store_byte(mem, d + i, (uint8_t)val);
}

static inline void memory_copy_shared(wasm_rt_shared_memory_t* dest,
                                      const wasm_rt_shared_memory_t* src,
                                      u64 dest_addr, u64 src_addr, u64 n) {
  RANGE_CHECK(dest, dest_addr, n);
  RANGE_CHECK(src, src_addr, n);
  if (dest->data == src->data && dest_addr > src_addr &&
      dest_addr - src_addr < n) {
    for (u64 i = n; i != 0; --i) {
      uint8_t value = gta_native_shared_load_byte(src, src_addr + i - 1);
      gta_native_shared_store_byte(dest, dest_addr + i - 1, value);
    }
  } else {
    for (u64 i = 0; i < n; ++i) {
      uint8_t value = gta_native_shared_load_byte(src, src_addr + i);
      gta_native_shared_store_byte(dest, dest_addr + i, value);
    }
  }
}

static inline void memory_init_shared(wasm_rt_shared_memory_t* dest,
                                      const u8* src, u32 src_size,
                                      u64 dest_addr, u32 src_addr, u32 n) {
  if (src_addr + (uint64_t)n > src_size)
    TRAP(OOB);
  RANGE_CHECK(dest, dest_addr, n);
  for (u32 i = 0; i < n; ++i)
    gta_native_shared_store_byte(dest, dest_addr + i, src[src_addr + i]);
}
'''


SHARED_SIMD_MACROS = r'''/* Shared SIMD operations use byte-atomic copies.  SIMD accesses have no
 * alignment requirement; only the byte range is checked by DEF_MEM_CHECKS.
 */
#define gta_native_shared_load_bytes(dst, mem, addr, n)                    \
  do {                                                                      \
    uint8_t* gta_dst = (uint8_t*)(dst);                                    \
    for (u64 gta_i = 0; gta_i < (u64)(n); ++gta_i)                         \
      gta_dst[gta_i] = gta_native_shared_load_byte((mem), (addr) + gta_i); \
  } while (0)

#define gta_native_shared_store_bytes(mem, addr, src, n)                    \
  do {                                                                      \
    const uint8_t* gta_src = (const uint8_t*)(src);                        \
    for (u64 gta_i = 0; gta_i < (u64)(n); ++gta_i)                         \
      gta_native_shared_store_byte((mem), (addr) + gta_i, gta_src[gta_i]); \
  } while (0)

#define DEFINE_SHARED_SIMD_LOAD_FUNC(name, func, t)                        \
  static inline v128 name##_shared##_unchecked(                             \
      uint8_t* const wasm_rt_local_memory_base,                              \
      wasm_rt_shared_memory_t* mem, u64 addr) {                              \
    t simd_mem_value;                                                         \
    gta_native_shared_load_bytes(&simd_mem_value, mem, addr, sizeof(t));      \
    v128 result = func(&simd_mem_value);                                     \
    SIMD_FORCE_READ(result);                                                 \
    return result;                                                           \
  }                                                                          \
  DEF_MEM_CHECKS0(name##_shared, _shared_, t, return, v128);

#define DEFINE_SHARED_SIMD_LOAD_LANE(name, func, t, lane)                   \
  static inline v128 name##_shared##_unchecked(                              \
      uint8_t* const wasm_rt_local_memory_base,                              \
      wasm_rt_shared_memory_t* mem, u64 addr, v128 vec) {                    \
    t simd_mem_value;                                                         \
    gta_native_shared_load_bytes(&simd_mem_value, mem, addr, sizeof(t));      \
    v128 result = func(&simd_mem_value, vec, lane);                          \
    SIMD_FORCE_READ(result);                                                 \
    return result;                                                           \
  }                                                                          \
  DEF_MEM_CHECKS1(name##_shared, _shared_, t, return, v128, v128);

#define DEFINE_SHARED_SIMD_STORE(name, t)                                    \
  static inline void name##_shared##_unchecked(                              \
      uint8_t* const wasm_rt_local_memory_base,                              \
      wasm_rt_shared_memory_t* mem, u64 addr, v128 value) {                  \
    t simd_mem_value;                                                         \
    simde_wasm_v128_store(&simd_mem_value, value);                            \
    gta_native_shared_store_bytes(mem, addr, &simd_mem_value, sizeof(t));     \
  }                                                                          \
  DEF_MEM_CHECKS1(name##_shared, _shared_, t, , void, v128);

#define DEFINE_SHARED_SIMD_STORE_LANE(name, func, t, lane)                   \
  static inline void name##_shared##_unchecked(                              \
      uint8_t* const wasm_rt_local_memory_base,                              \
      wasm_rt_shared_memory_t* mem, u64 addr, v128 value) {                  \
    t simd_mem_value;                                                         \
    func(&simd_mem_value, value, lane);                                       \
    gta_native_shared_store_bytes(mem, addr, &simd_mem_value, sizeof(t));     \
  }                                                                          \
  DEF_MEM_CHECKS1(name##_shared, _shared_, t, , void, v128);
'''


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_text_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    ) as handle:
        temporary = Path(handle.name)
        handle.write(text)
        handle.flush()
    temporary.replace(path)


def _write_json_atomic(path: Path, value: object) -> None:
    _write_text_atomic(path, json.dumps(value, indent=2, sort_keys=True) + "\n")


def _simd_names(header: str) -> set[str]:
    """Return generated SIMD memory-op names, excluding macro definitions."""
    names: set[str] = set()
    for match in re.finditer(
        r"^DEFINE_SIMD_(?:LOAD_FUNC|LOAD_LANE|STORE|STORE_LANE)\((\w+)",
        header,
        re.MULTILINE,
    ):
        names.add(match.group(1))
    if not names:
        raise ValueError("generated header has no SIMD memory operation list")
    return names


def _shared_invocations(header: str) -> str:
    start = header.find("DEFINE_SIMD_LOAD_FUNC(v128_load,")
    if start < 0:
        raise ValueError("cannot find generated SIMD operation list")
    store = header.find("DEFINE_SIMD_STORE_LANE(v128_store64_lane1", start)
    if store < 0:
        raise ValueError("cannot find end of generated SIMD operation list")
    end = header.find("\n\n#if WABT_BIG_ENDIAN", store)
    if end < 0:
        raise ValueError("cannot find SIMD operation list terminator")
    invocation_block = header[start:end]
    if "#define DEFINE_SIMD_" in invocation_block:
        raise ValueError("SIMD operation block selection included definitions")
    return re.sub(
        r"DEFINE_SIMD_(LOAD_FUNC|LOAD_LANE|STORE|STORE_LANE)",
        r"DEFINE_SHARED_SIMD_\1",
        invocation_block,
    )


def patch_header(header: str) -> tuple[str, bool]:
    """Return ``(patched_text, changed)`` for one generated implementation header."""
    if MARKER_BEGIN in header:
        if MARKER_END not in header:
            raise ValueError("shared-ops begin marker has no end marker")
        required = (
            "memory_fill_shared",
            "memory_copy_shared",
            "memory_init_shared",
            "DEFINE_SHARED_SIMD_LOAD_FUNC",
            "DEFINE_SHARED_SIMD_LOAD_FUNC(v128_load",
        )
        missing = [token for token in required if token not in header]
        if missing:
            raise ValueError("existing shared-ops marker is incomplete: " + ", ".join(missing))
        return header, False

    _simd_names(header)
    shared_invocations = _shared_invocations(header)
    atomic_anchor = "#ifndef WASM_RT_C11_AVAILABLE\n#error \"C11 is required for Wasm threads and shared memory support\"\n#endif\n"
    if atomic_anchor not in header:
        raise ValueError("cannot locate C11 shared-memory section")
    macro_anchor = "// clang-format off\n"
    macro_pos = header.find(macro_anchor)
    if macro_pos < 0:
        raise ValueError("cannot locate SIMD macro section")

    # Insert the byte-atomic bulk helpers immediately after stdatomic's C11
    # guard.  They are visible to all generated functions below this header.
    # SIMD invocations occur before WABT's scalar atomic section. Helpers must
    # be declared before the first expanded shared SIMD macro.
    atomic_pos = header.index('#include <simde/wasm/simd128.h>')
    header = (
        header[:atomic_pos]
        + "\n"
        + SHARED_BULK_BLOCK
        + header[atomic_pos:]
    )

    # Re-find the SIMD insertion point after the first insertion shifted offsets.
    macro_pos = header.find(macro_anchor)
    header = (
        header[:macro_pos]
        + "\n"
        + SHARED_SIMD_MACROS
        + header[macro_pos:]
    )

    # Keep WABT's endian lane immediate choices exactly.  Only the macro name
    # changes, so little- and big-endian branches remain source-faithful.
    store = header.find("DEFINE_SIMD_STORE_LANE(v128_store64_lane1")
    end = header.find("\n\n#if WABT_BIG_ENDIAN", store)
    if store < 0 or end < 0:
        raise ValueError("cannot re-find SIMD operation list after insertion")
    header = (
        header[:end]
        + "\n\n/* Shared SIMD operation list; lane immediates mirror WABT output. */\n"
        + shared_invocations
        + "\n"
        + MARKER_END
        + header[end:]
    )

    marker_pos = header.find(SHARED_BULK_BLOCK)
    if marker_pos < 0:
        raise AssertionError("bulk patch was not inserted")
    header = header[:marker_pos] + MARKER_BEGIN + "\n" + header[marker_pos:]
    return header, True


def _first_argument(match: re.Match[str]) -> str:
    return re.sub(r"\s+", " ", match.group(2).strip())


def patch_c_source(source: str, simd_names: Iterable[str]) -> tuple[str, dict[str, object]]:
    """Rewrite calls using the generated shared memory and return audit counts."""
    simd_names = set(simd_names)
    stats: dict[str, object] = {
        "bulk_rewrites": 0,
        "simd_rewrites": 0,
        "mixed_memory_calls": [],
    }

    bulk_call = re.compile(
        r"\b(memory_(?:fill|copy|init))\s*\(\s*([^,\n]+)"
    )

    def bulk_replace(match: re.Match[str]) -> str:
        name = match.group(1)
        argument = _first_argument(match)
        if argument == "instance->w2c_env_memory":
            stats["bulk_rewrites"] = int(stats["bulk_rewrites"]) + 1
            return match.group(0).replace(name, name + "_shared", 1)
        mixed = stats["mixed_memory_calls"]
        assert isinstance(mixed, list)
        mixed.append(name + ":" + argument)
        return match.group(0)

    patched = bulk_call.sub(bulk_replace, source)

    if simd_names:
        names = "|".join(re.escape(name) for name in sorted(simd_names, key=len, reverse=True))
        simd_call = re.compile(
            r"\b(" + names + r")\s*\(\s*wasm_rt_local_memory_base\s*,"
            r"\s*wasm_rt_local_memory_size\s*,\s*instance->w2c_env_memory\b"
        )

        def simd_replace(match: re.Match[str]) -> str:
            name = match.group(1)
            stats["simd_rewrites"] = int(stats["simd_rewrites"]) + 1
            return match.group(0).replace(name, name + "_shared", 1)

        patched = simd_call.sub(simd_replace, patched)

    # A second audit catches already suffixed calls and calls not present in the
    # generated operation list.  Mixed/unshared future modules must fail loudly.
    mixed = stats["mixed_memory_calls"]
    assert isinstance(mixed, list)
    residual_bulk = re.compile(
        r"\b(memory_(?:fill|copy|init))\s*\(\s*([^,\n]+)"
    )
    for match in residual_bulk.finditer(patched):
        argument = _first_argument(match)
        if argument != "instance->w2c_env_memory" and match.group(1) + ":" + argument not in mixed:
            mixed.append(match.group(1) + ":" + argument)

    residual_simd = re.compile(
        r"\b((?:v128|[iu]\d+x\d+)_\w+)\s*\(\s*wasm_rt_local_memory_base\s*,"
        r"\s*wasm_rt_local_memory_size\s*,\s*instance->w2c_env_memory\b"
    )
    for match in residual_simd.finditer(patched):
        if not match.group(1).endswith("_shared"):
            mixed.append("simd:" + match.group(1))
    # Preserve order while removing duplicate diagnostics from the second audit.
    stats["mixed_memory_calls"] = list(dict.fromkeys(mixed))
    return patched, stats


def _json_stats(stats: dict[str, object]) -> dict[str, object]:
    return {
        "bulk_rewrites": int(stats["bulk_rewrites"]),
        "simd_rewrites": int(stats["simd_rewrites"]),
        "mixed_memory_calls": list(stats["mixed_memory_calls"]),
    }


def apply_patch(
    input_dir: Path,
    reference_dir: Path | None,
    evidence_path: Path,
    *,
    check_only: bool = False,
) -> dict[str, object]:
    header_path = input_dir / "game-impl.h"
    if not header_path.is_file():
        raise FileNotFoundError(header_path)
    header_before = header_path.read_text()
    header_after, header_changed = patch_header(header_before)
    simd_names = _simd_names(header_after)
    sources = sorted(input_dir.glob("game_*.c"))
    if not sources:
        raise ValueError("no generated game_*.c sources in " + str(input_dir))

    manifest: dict[str, object] = {
        "patch_version": PATCH_VERSION,
        "status": "planned",
        "input_dir": str(input_dir),
        "reference_dir": str(reference_dir) if reference_dir else None,
        "header": {
            "path": str(header_path),
            "before_sha256": sha256_bytes(header_before.encode()),
            "after_sha256": sha256_bytes(header_after.encode()),
            "changed": header_changed,
        },
        "simd_memory_operation_count": len(simd_names),
        "sources": [],
        "mixed_memory_calls": [],
        "check_only": check_only,
    }
    source_plan: list[dict[str, object]] = []
    all_mixed: list[str] = []
    # Preflight all source files before changing any generated output.
    for path in sources:
        before = path.read_text()
        _, stats = patch_c_source(before, simd_names)
        normalized = _json_stats(stats)
        all_mixed.extend(
            f"{path.name}:{item}" for item in normalized["mixed_memory_calls"]
        )
        source_plan.append(
            {
                "path": str(path),
                "before_sha256": sha256_bytes(before.encode()),
                "stats": normalized,
            }
        )
    if all_mixed:
        manifest["mixed_memory_calls"] = sorted(set(all_mixed))
        raise ValueError(
            "mixed/unshared memory calls are unsupported: "
            + ", ".join(sorted(set(all_mixed))[:12])
        )
    manifest["sources"] = source_plan
    if reference_dir:
        reference_header = reference_dir / "game-impl.h"
        if reference_header.is_file():
            manifest["reference_header_sha256"] = sha256_path(reference_header)

    if check_only:
        manifest["status"] = "check_passed"
        return manifest

    # Write the planned manifest before mutation.  If a process is interrupted,
    # the file still proves which input hashes were considered.
    manifest["status"] = "planned"
    _write_json_atomic(evidence_path, manifest)
    if header_changed:
        _write_text_atomic(header_path, header_after)
    for item in source_plan:
        path = Path(str(item["path"]))
        before = path.read_text()
        after, stats = patch_c_source(before, simd_names)
        if _json_stats(stats) != item["stats"]:
            raise RuntimeError("source changed during patch: " + str(path))
        if after != before:
            _write_text_atomic(path, after)
        item["after_sha256"] = sha256_path(path)
        item["changed"] = after != before
    manifest["status"] = "applied"
    manifest["header"]["after_sha256"] = sha256_path(header_path)  # type: ignore[index]
    _write_json_atomic(evidence_path, manifest)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--reference-dir", type=Path, default=DEFAULT_REFERENCE)
    parser.add_argument("--evidence", type=Path, default=DEFAULT_EVIDENCE)
    parser.add_argument(
        "--check", action="store_true", help="audit and report without changing generated output"
    )
    args = parser.parse_args(argv)
    try:
        manifest = apply_patch(
            args.input_dir,
            args.reference_dir,
            args.evidence,
            check_only=args.check,
        )
    except (OSError, ValueError, RuntimeError) as error:
        print(json.dumps({"status": "failed", "error": str(error)}), file=sys.stderr)
        return 1
    print(
        json.dumps(
            {
                "status": manifest["status"],
                "header_changed": manifest["header"]["changed"],  # type: ignore[index]
                "source_count": len(manifest["sources"]),
                "mixed_memory_calls": manifest["mixed_memory_calls"],
                "evidence": str(args.evidence),
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
