"""Retire engine releases after its existing CPU render-completion barrier."""
from pathlib import Path

HERE = Path(__file__).resolve().parent/'generated-native-wait'
QUEUE_SIGNATURE = 'void w2c_gta5__native_f9681(w2c_gta5__native* instance, u64 var_p0, u64 var_p1) {'
LEGACY_SAVED = '\n  const u64 gta_release_cache = var_p0;'
LEGACY_TAIL = '''  extern uint32_t gta_native_eager_resource_release;
  /* QueueForCaching relinquishes an engine reference; ClearCacheQueue invokes
   * COM Release, and the renderer retires final destruction after GPU completion.
   * The original function has restored its stack and released its cache lock. */
  if (gta_native_eager_resource_release)
    w2c_gta5__native_f9971(instance, gta_release_cache);
'''

def remove_unsafe_queue_drain(source):
    start = source.index(QUEUE_SIGNATURE)
    end = source.index('\n}\n', start)
    body = source[start:end]
    if LEGACY_TAIL in body:
        assert body.count(LEGACY_SAVED) == 1
        body=body.replace(LEGACY_SAVED,'',1).replace(LEGACY_TAIL,'',1)
    assert 'gta_release_cache' not in body and 'gta_native_eager_resource_release' not in body
    return source[:start]+body+source[end:]

FLUSH_SIGNATURE = 'void w2c_gta5__native_f5315(w2c_gta5__native* instance, u32 var_p0) {'
JOINED = '\n  u32 gta_release_render_joined = 0;'
SIGNAL = '    w2c_gta5__native_f119(instance, var_j0, var_i1);'
POLLED = '''          if (var_i0) {goto var_L8;}
      }
      var_j0 = w2c_gta5__native_f2809(instance);'''
TAIL = '''  extern uint32_t gta_native_eager_resource_release;
  /* A released view may still be borrowed by queued CPU draw lists. Only
   * drain after the last render work signaled by this Flush was joined. */
  if (gta_release_render_joined && gta_native_eager_resource_release &&
      i32_load_shared(wasm_rt_local_memory_base, wasm_rt_local_memory_size,
                     instance->w2c_env_memory, 12616696ull) != 0)
    w2c_gta5__native_f9971(instance, 12485568ull);
'''

def patch_flush(source):
    start=source.index(FLUSH_SIGNATURE)
    end=source.index('\n}\n',start)
    body=source[start:end]
    if TAIL in body:
        assert body.count(JOINED)==1
        assert body.count('    gta_release_render_joined = 0;\n'+SIGNAL)==1
        assert body.count('      gta_release_render_joined = 1;')==1
        return source
    assert JOINED not in body and body.endswith('  FUNC_EPILOGUE;')
    assert body.count(SIGNAL)==1 and body.count(POLLED)==1
    body=body.replace(FLUSH_SIGNATURE,FLUSH_SIGNATURE+JOINED,1)
    body=body.replace(SIGNAL,'    gta_release_render_joined = 0;\n'+SIGNAL,1)
    body=body.replace(POLLED,POLLED.replace('      var_j0 =','      gta_release_render_joined = 1;\n      var_j0 ='),1)
    body=body[:-len('  FUNC_EPILOGUE;')]+TAIL+'  FUNC_EPILOGUE;'
    return source[:start]+body+source[end:]

if __name__ == '__main__':
    changes=[]
    for name,transform in [('game_63.c',remove_unsafe_queue_drain),('game_33.c',patch_flush)]:
        unit=HERE/name
        source=unit.read_text()
        changes.append((unit,source,transform(source)))
    for unit,source,changed in changes:
        if changed!=source:
            unit.write_text(changed)
            print('patched CPU-fenced engine release: '+unit.name)
