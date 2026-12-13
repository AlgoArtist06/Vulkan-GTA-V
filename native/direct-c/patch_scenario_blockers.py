#!/usr/bin/env python3
"""Stop CScenarioManager::PerformCollisionChecksForScenarioPoint at the end of its 6-entry blocker array.

The function (game_48.c f72580) zeroes a 6-pointer array on the stack, lets CPedPlacement::IsPositionClearForPed
(f41459 -> CGameWorld::FindObjectsKindaColliding) store up to 6 colliding entities in it, and then walks it until
a null entry. With exactly 6 hits there is no null: the walk reads the next stack bytes (a copied position
vector) as an entity pointer and the engine traps on an out-of-bounds access. Seen on the S24 in Story Mode
(Armenian1 cutscene, ped generation at a scenario point, 2026-11-17 02:16:49). The patch ends the walk after
the 6th entry, which gives the same result as a null 7th entry. Re-running converges.
"""
from pathlib import Path

UNIT = Path(__file__).resolve().parent / 'generated-native-wait/game_48.c'
NEXT = '''    var_B4:;
    var_j0 = var_l1;
    var_j1 = var_l2;
    var_j2 = 1ull;
    var_j1 += var_j2;
    var_l2 = var_j1;
'''
BOUNDED = NEXT + '''    /* GTA_SCENARIO_BLOCKERS v1 (patch_scenario_blockers.py): the array holds 6 entries. */
    if (var_l2 >= 6ull) {goto var_B0;}
'''

source = UNIT.read_text()
head = source.index('u32 w2c_gta5__native_f72580(w2c_gta5__native* instance, u64 var_p0) {')
end = source.index('\n}\n', head)
body = source[head:end]
if 'GTA_SCENARIO_BLOCKERS v1' in body:
    print('already patched')
else:
    assert body.count(NEXT) == 1, 'f72580 blocker walk not found'
    assert body.count('w2c_gta5__native_f41459(instance, var_j0, var_f1, var_i2, var_j3)') == 1 and 'var_i2 = 6u;' in body, 'f72580 no longer asks for 6 blockers'
    UNIT.write_text(source[:head] + body.replace(NEXT, BOUNDED) + source[end:])
    print('patched', UNIT.name)
