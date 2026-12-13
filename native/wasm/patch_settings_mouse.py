"""Add the missing HANDLE_MOUSE_LEFT_RIGHT handler to game.wasm (build 8b0b5899ed).

The pause menu Flash (PAUSE_MENU_SP_CONTENT) calls HANDLE_MOUSE_LEFT_RIGHT(6, ?, dir) when a settings
arrow is clicked. CScaleformMgr::ExecuteCallbackMethod has no case for it, so CPauseMenu's mouse click
direction (sm_iMouseClickDirection, 0x12A904C) stays 0. CPauseMenu::UpdateInput already turns a nonzero
value into SET_INPUT_EVENT 10/11 (left/right). The patch inserts, right after the method hash is
computed (local 5):

    if (hash == atStringHash("HANDLE_MOUSE_LEFT_RIGHT") && argc >= 3 && args[2].IsNumber())
        sm_iMouseClickDirection = (int)args[2].GetNumber();

Usage: patch_mlr.py <in game.wasm> <out game.wasm> [--debug]
--debug also copies argc, args[1] and args[2] into the script mouse-event slots (0x129A33C..) for inspection.
"""
import hashlib, sys

ORIGINAL_SHA256 = '11ca8d2c04c5e843d18ff4aea4899d72c86973c6b031df334e67c446b2ae83e0'  # game.wasm of build 8b0b5899ed
FUNC = 37308  # CScaleformMgr::ExecuteCallbackMethod(int, char const*, GFxValue const*, int)
METHOD_HASH = -2032469817  # atStringHash("HANDLE_MOUSE_LEFT_RIGHT"), the case-folding hash the dispatcher compares
CLICK_DIRECTION = 19566924  # CPauseMenu::sm_iMouseClickDirection
DEBUG_SLOTS = 19505980


def uleb(v):
    out = bytearray()
    while True:
        b = v & 0x7f
        v >>= 7
        out.append(b | (0x80 if v else 0))
        if not v:
            return bytes(out)


def sleb(v):
    out = bytearray()
    while True:
        b = v & 0x7f
        v >>= 7
        done = (v == 0 and not b & 0x40) or (v == -1 and b & 0x40)
        out.append(b | (0 if done else 0x80))
        if done:
            return bytes(out)


def read_uleb(b, p):
    r = s = 0
    while True:
        x = b[p]
        p += 1
        r |= (x & 0x7f) << s
        s += 7
        if x < 0x80:
            return r, p


def sections(data):
    p = 8
    while p < len(data):
        sid = data[p]
        size, q = read_uleb(data, p + 1)
        yield sid, p, q, q + size
        p = q + size


def function_names(data, start, end):
    names = {}
    _, q = read_uleb(data, start)
    q += len(b'name')
    while q < end:
        sub = data[q]
        size, q = read_uleb(data, q + 1)
        if sub == 1:
            n, r = read_uleb(data, q)
            for _ in range(n):
                i, r = read_uleb(data, r)
                ln, r = read_uleb(data, r)
                names[data[r:r + ln].decode('utf8', 'replace')] = i
                r += ln
        q += size
    return names


def handler(debug):
    store_i32 = b'\x36\x02\x00'
    arg_number = lambda k: b'\x20\x02\x2b\x03' + uleb(24 * k + 16) + b'\xfc\x02'  # (int)args[k].value
    code = b'\x20\x05' + b'\x41' + sleb(METHOD_HASH) + b'\x46\x04\x40'  # if (hash == METHOD_HASH)
    code += b'\x20\x03\x41\x03\x4e\x04\x40'  # if (argc >= 3)
    code += b'\x20\x02\x28\x02' + uleb(24 * 2 + 8) + b'\x41\x8f\x01\x71\x41\x03\x46\x04\x40'  # if (args[2] is a number)
    code += b'\x42' + sleb(CLICK_DIRECTION) + arg_number(2) + store_i32
    code += b'\x0b'
    if debug:
        code += b'\x42' + sleb(DEBUG_SLOTS) + b'\x20\x03' + store_i32
        code += b'\x42' + sleb(DEBUG_SLOTS + 4) + arg_number(1) + store_i32
        code += b'\x42' + sleb(DEBUG_SLOTS + 8) + arg_number(2) + store_i32
        code += b'\x42' + sleb(DEBUG_SLOTS + 12) + b'\x20\x02\x28\x02' + uleb(24 + 8) + store_i32
    return code + b'\x0b\x0b'


def patch(data, debug=False):
    secs = list(sections(data))
    names = {}
    for sid, _, s, e in secs:
        if sid == 0 and data[s + 1:s + 5] == b'name':
            names = function_names(data, s, e)
    imports = 0
    for sid, _, s, e in secs:
        if sid == 2:
            n, q = read_uleb(data, s)
            for _ in range(n):
                for _ in range(2):
                    ln, q = read_uleb(data, q)
                    q += ln
                kind = data[q]
                q += 1
                if kind == 0:
                    _, q = read_uleb(data, q)
                    imports += 1
                elif kind == 1:
                    q += 1
                    fl, q = read_uleb(data, q)
                    _, q = read_uleb(data, q)
                    if fl & 1:
                        _, q = read_uleb(data, q)
                elif kind == 2:
                    fl = data[q]
                    _, q = read_uleb(data, q + 1)
                    if fl & 1:
                        _, q = read_uleb(data, q)
                elif kind == 3:
                    q += 2
                else:
                    _, q = read_uleb(data, q + 1)
    compute = names['rage::atHashStringNamespaceSupport::ComputeHash(rage::atHashStringNamespaces, char const*)']
    add = names['rage::atHashStringNamespaceSupport::AddString(rage::atHashStringNamespaces, unsigned int, char const*)']
    assert names['CScaleformMgr::ExecuteCallbackMethod(int, char const*, GFxValue const*, int)'] == FUNC
    code = [x for x in secs if x[0] == 10][0]
    _, hdr, s, e = code
    n, q = read_uleb(data, s)
    for i in range(FUNC - imports):
        size, q = read_uleb(data, q)
        q += size
    size_at = q
    size, body = read_uleb(data, q)
    end = body + size
    anchor = b'\x10' + uleb(compute) + b'\x22\x05\x20\x01\x10' + uleb(add)
    at = data.find(anchor, body, end)
    assert at > 0 and data.find(anchor, at + 1, end) < 0, 'anchor must occur exactly once'
    assert data.find(b'\x41' + sleb(METHOD_HASH), body, end) < 0, 'already patched'
    at += len(anchor)
    new_body = data[body:at] + handler(debug) + data[at:end]
    new_func = uleb(len(new_body)) + new_body
    new_payload = data[s:size_at] + new_func + data[end:e]
    return data[:hdr] + b'\x0a' + uleb(len(new_payload)) + new_payload + data[e:]


if __name__ == '__main__':
    src, dst = sys.argv[1], sys.argv[2]
    data = open(src, 'rb').read()
    if hashlib.sha256(data).hexdigest() != ORIGINAL_SHA256:
        sys.exit('not the game.wasm of build 8b0b5899ed (or already patched); nothing written')
    out = patch(data, '--debug' in sys.argv)
    open(dst, 'wb').write(out)
    print('wrote', dst, len(out) - len(data), 'bytes added')
