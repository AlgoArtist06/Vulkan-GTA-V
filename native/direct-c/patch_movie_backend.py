"""Replace only verified movie entry points with the native AV1 adapter."""
from pathlib import Path
import argparse
import hashlib
import json
import re

HERE=Path(__file__).resolve().parent
PREIMAGES=json.loads((HERE/'fixtures/movie_bridge_preimages.json').read_text())
MARKER='/* Native AV1 movie backend; unsupported contexts return zero. */'
CALLS={80958:(4,'0','0'),80969:(2,'0','0'),80987:(3,'var_p1','0'),
       81493:(5,'var_p0','0'),81498:(1,'var_p1','0'),81512:(12,'var_p0','0'),
       10893:(13,'var_p0','0')}
FLOAT_CALLS={10899:(11,'var_p0'),81490:(9,'var_p0'),81508:(6,'var_p0'),81509:(7,'var_p0')}


def body_range(source,index):
    match=re.search(r'^\w+ w2c_gta5__native_f'+str(index)+r'\([^\n]+\) \{',source,re.M)
    assert match,'Movie function missing: '+str(index)
    return match.start(),source.index('\n}\n',match.start())+2,match.group()


def replacement_body(index,signature):
    assert signature==PREIMAGES[str(index)]['signature'],'Movie signature changed'
    lines=[signature,'  '+MARKER,'  FUNC_PROLOGUE;']
    for parameter in re.findall(r'\bvar_p\d+\b',signature):lines.append('  (void)'+parameter+';')
    if index in CALLS or index in FLOAT_CALLS:
        lines.append('  extern u32 gta_native_movie_call(w2c_gta5__native *,u32,u64,u64);')
        if index in FLOAT_CALLS:
            op,a=FLOAT_CALLS[index]
            lines+=['  u32 bits; memcpy(&bits,&var_p1,sizeof(bits));',
                    f'  (void)gta_native_movie_call(instance,{op},{a},bits);']
            result='0.0f' if signature.startswith('f32 ') else None
        else:
            op,a,b=CALLS[index]
            expression=f'gta_native_movie_call(instance,{op},{a},{b})'
            result='result' if signature.startswith('u32 ') else None
            lines.append('  '+('u32 result='+expression+';' if result else '(void)'+expression+';'))
    elif index==50647:
        lines+=['  extern u32 w2c_gta5__native_f81515(w2c_gta5__native *,u32);',
                '  extern f32 w2c_gta5__native_f81507(w2c_gta5__native *,u32);',
                '  f32 result=w2c_gta5__native_f81507(instance,w2c_gta5__native_f81515(instance,var_p0));']
        result='result'
    elif index==81502:
        lines+=['  extern u32 gta_native_movie_begin_draw(w2c_gta5__native *,u32);',
                '  u32 result=gta_native_movie_begin_draw(instance,var_p0);']
        result='result'
    elif index==81501:
        lines+=['  extern void gta_native_movie_end_draw(w2c_gta5__native *);',
                '  gta_native_movie_end_draw(instance);']
        result=None
    else:raise AssertionError(index)
    lines.append('  FUNC_EPILOGUE;')
    if result:lines.append('  return '+result+';')
    lines.append('}')
    return '\n'.join(lines)


def validate_patched(index,body):
    assert body==replacement_body(index,body.split('\n',1)[0]),'Native movie wrapper changed'


def patch_unit(source,unit):
    replacements=[]
    for key,expected in PREIMAGES.items():
        if expected['unit']!=unit:continue
        index=int(key);start,end,signature=body_range(source,index);body=source[start:end]
        if MARKER in body:validate_patched(index,body)
        else:assert hashlib.sha256(body.encode()).hexdigest()==expected['sha256'],'Unexpected movie code: '+key
        replacements.append((start,end,replacement_body(index,signature)))
    for start,end,body in sorted(replacements,reverse=True):source=source[:start]+body+source[end:]
    return source


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--apply',action='store_true');args=parser.parse_args()
    changes=[]
    # Validate every function before writing any unit. Unrelated bytes are
    # preserved verbatim, including the other task's resource/fence changes.
    for unit in sorted({r['unit'] for r in PREIMAGES.values()}):
        path=HERE/'generated-native-wait'/unit;before=path.read_text();after=patch_unit(before,unit)
        changes.append((path,before,after))
    if args.apply:
        for path,before,after in changes:
            if before!=after:
                temporary=path.with_suffix('.movie-patch.tmp');temporary.write_text(after);temporary.replace(path)
    print(json.dumps({'applied':args.apply,'functions':len(PREIMAGES),
                      'changed_units':[p.name for p,b,a in changes if a!=b]},indent=2))


if __name__=='__main__':main()
