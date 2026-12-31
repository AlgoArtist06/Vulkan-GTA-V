#!/usr/bin/env python3
"""Build GTA-V.apk from this repository and your own copy of the game files.

The engine C sources are generated on this computer from the game.wasm in your
game files. They stay on this computer: never commit or share them, or the APK.

Usage: python3 native/build_apk.py --game PATH [--sdk PATH] [--out PATH] [--jobs N]
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import struct
import subprocess
import sys
import time
import urllib.request
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor

REPO = Path(__file__).resolve().parents[1]
DIRECT_C = REPO / 'native/direct-c'
GENERATED = DIRECT_C / 'generated-native-wait'
ANDROID = REPO / 'native/direct-android'

GAME_WASM_SHA256 = '11ca8d2c04c5e843d18ff4aea4899d72c86973c6b031df334e67c446b2ae83e0'
GAME_WASM_BYTES = 63201802
PATCHED_WASM_SHA256 = 'fdeb3e13eeec8a5a661acee79da0ec7dbd266afc1c74f298934a2de62d9cc6cd'
TITLE_FILES = ('logo.png', 'spinner.png', 'chalet.woff')

WABT = ('https://github.com/WebAssembly/wabt', 'ff0ef7e0009402740c805a9744c09b05be063e48')
PICOSHA2 = ('https://github.com/okdshin/PicoSHA2', '27fcf6979298949e8a462e16d09a0351c18fcaf2')
SIMDE = ('https://github.com/simd-everywhere/simde', '71fd833d9666141edcd1d3c109a80e228303d8d7')
NDK_VERSION = '30.0.16248370'
# LLVM profile of the engine from benchmark runs on a Galaxy S24 (function hashes and counters, no game code).
PGO_PROFILE_URL = 'https://github.com/AlgoArtist06/Vulkan-GTA-V/releases/download/engine-profile-1/engine.profdata'
PGO_PROFILE_SHA256 = 'e0a101cfb4a68acbed98be8bb4491feefd2896893054b598f1cc1b56cd923245'
# What the app installs the game from: the torrent of the game files, and the files patched for the phone.
INSTALLER_URL = 'https://github.com/AlgoArtist06/Vulkan-GTA-V/releases/download/v1.0.5/'
INSTALLER_FILES = {
    'GTA5Webport-base.torrent': '645aa8ee105542d4733cca989323e173172df816e167216f5b204e543376562d',
    'GTA-V-native-patches.zip': '5599b5814868330d9a70586ebaf967b4cd3f99658a1c0684af60927ce96e41bb',
}
PGO_FLAGS = ['-Wno-profile-instr-out-of-date', '-Wno-profile-instr-unprofiled', '-Wno-backend-plugin']

# The order the engine patches were developed and applied in. The result is checked
# against native/direct-c/engine-sources.sha256, so a change here shows up at once.
ENGINE_PATCHES = (
    'shared_ops', 'fast_memory', 'video_memory', 'tso', 'memory_bar', 'no_tessellation',
    'ssao_resize',
    'gtadrawblit_passes', 'skipped_thread_pool', 'streaming_budget', 'minimap_layout',
    'text_overrides', 'plain_dsp', 'dxvk_emit', 'alloc_guards', 'csm_locals', 'debug_input',
    'opus_resample', 'deferred_resource_release', 'unavailable_movies', 'movie_backend',
    'readback_before_free', 'release_freed', 'virtual_pad', 'no_hang_watchdog', 'shared_table',
    'release_malloc', 'skeleton_names', 'scenario_blockers', 'missing_texture_dicts',
    'missing_scaleform_movies', 'physical_chunks',
)

COMMON_FLAGS = [
    '-std=c11', '-O2', '-march=armv8.2-a+rcpc', '-fPIC', '-fvisibility=hidden',
    '-fno-strict-aliasing', '-ffunction-sections', '-fdata-sections',
    '-DWASM_RT_USE_MMAP=1', '-DWASM_RT_MEMCHECK_BOUNDS_CHECK=1',
    '-DWASM_RT_NONCONFORMING_UNCHECKED_STACK_EXHAUSTION=1',
    '-DWASM_RT_TRAP_HANDLER=gta_native_trap',
    '-I' + str(GENERATED), '-I' + str(DIRECT_C / 'support/runtime'), '-I' + str(DIRECT_C / 'support'),
]
HOST_SOURCES = [
    'native_host.c', 'csm_compat.c', 'debug_compat.c', 'opus_resample.c', 'imports.c', 'android_jni.c',
    'movie_compat.c', 'movie_decoder.c', 'movie_pixels.c', 'support/native_wait.c',
    'support/runtime/wasm-rt-impl.c', 'support/runtime/wasm-rt-mem-impl.c',
]
JNI_METHODS = ('create', 'boot', 'surface', 'status', 'error', 'input', 'stop', 'destroy', 'loading')


class BuildError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise BuildError(message)


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def remove_tree(path):
    """rmtree that tolerates files vanishing during removal: on exFAT, macOS deletes ._ files with their partner."""
    def ignore_vanished(function, name, error):
        if not issubclass(error[0], FileNotFoundError):
            raise error[1]
    shutil.rmtree(path, onerror=ignore_vanished)


def run(command, cwd=None, env=None, log=None):
    command = [str(part) for part in command]
    if log is None:
        result = subprocess.run(command, cwd=cwd, env=env)
    else:
        with open(log, 'w') as stream:
            result = subprocess.run(command, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT)
    if result.returncode:
        where = '; see ' + str(log) if log else ''
        raise BuildError(Path(command[0]).name + ' failed with exit code ' + str(result.returncode) + where)


def tool(name, hint):
    path = shutil.which(name)
    require(path, name + ' is missing. ' + hint)
    return path


def visible(path):
    return not path.name.startswith('._')


class Build:
    def __init__(self, args):
        self.game = args.game.expanduser().resolve()
        self.out = args.out.expanduser().resolve()
        self.jobs = args.jobs
        self.movies = args.movies.expanduser().resolve() if args.movies else None
        self.pgo = args.pgo
        self.pgo_source = args.pgo_profile
        self.profile = self.out / 'tools' / ('engine-' + PGO_PROFILE_SHA256[:12] + '.profdata')
        self.input = self.out / 'input'
        self.sdk = self.find_sdk(args.sdk)
        self.ndk = self.sdk / 'ndk' / NDK_VERSION
        host = {'Darwin': 'darwin-x86_64', 'Linux': 'linux-x86_64'}.get(platform.system())
        require(host, 'Build on macOS or Linux. On Windows, use WSL (Windows Subsystem for Linux).')
        self.ndk_bin = self.ndk / 'toolchains/llvm/prebuilt' / host / 'bin'
        self.clang = self.ndk_bin / 'aarch64-linux-android31-clang'
        require(self.clang.is_file(), 'Android NDK ' + NDK_VERSION + ' is missing. Install it with: '
                'sdkmanager "ndk;' + NDK_VERSION + '"')

    @staticmethod
    def find_sdk(given):
        candidates = [given, os.environ.get('ANDROID_HOME'), os.environ.get('ANDROID_SDK_ROOT')]
        for candidate in candidates:
            if candidate and Path(candidate).expanduser().is_dir():
                return Path(candidate).expanduser().resolve()
        raise BuildError('Android SDK not found. Pass --sdk PATH or set ANDROID_HOME.')


def find_game_files(build):
    """Copy game.wasm and the title art from the player's zip or folder into out/input."""
    wasm = build.input / 'game.wasm'
    title = build.input / 'title'
    if wasm.is_file() and sha256_file(wasm) == GAME_WASM_SHA256 and (title / 'logo.png').is_file():
        return 'already copied'
    require(build.game.exists(), 'Game files not found: ' + str(build.game))
    if title.exists():
        remove_tree(title)
    (title / 'art').mkdir(parents=True)
    temporary = wasm.with_suffix('.part')
    if build.game.is_file():
        with zipfile.ZipFile(build.game) as archive:
            names = [info.filename for info in archive.infolist()
                     if info.filename.endswith('game.wasm') and info.file_size == GAME_WASM_BYTES]
            found = None
            for name in names:
                with archive.open(name) as source, open(temporary, 'wb') as target:
                    shutil.copyfileobj(source, target, 1 << 20)
                if sha256_file(temporary) == GAME_WASM_SHA256:
                    found = name
                    break
            require(found, 'No game.wasm with SHA-256 ' + GAME_WASM_SHA256 + ' in ' + str(build.game) + '.')
            prefix = found[:-len('game.wasm')] + 'title/'
            members = [n for n in archive.namelist() if n.startswith(prefix) and not n.endswith('/')]
            for name in members:
                relative = name[len(prefix):]
                if Path(relative).name.startswith('._'):
                    continue
                destination = title / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(name) as source, open(destination, 'wb') as target:
                    shutil.copyfileobj(source, target, 1 << 20)
    else:
        found = None
        for candidate in build.game.rglob('game.wasm'):
            if visible(candidate) and candidate.stat().st_size == GAME_WASM_BYTES and sha256_file(candidate) == GAME_WASM_SHA256:
                found = candidate
                break
        require(found, 'No game.wasm with SHA-256 ' + GAME_WASM_SHA256 + ' under ' + str(build.game) + '.')
        shutil.copyfile(found, temporary)
        source_title = found.parent / 'title'
        for path in source_title.rglob('*'):
            if path.is_file() and visible(path):
                destination = title / path.relative_to(source_title)
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, destination)
    missing = [name for name in TITLE_FILES if not (title / name).is_file()]
    require(not missing and any((title / 'art').glob('*.webp')),
            'The title folder next to game.wasm is incomplete (missing ' + ', '.join(missing or ['art/*.webp']) + ').')
    temporary.replace(wasm)
    return 'game.wasm verified'


def patch_wasm(build):
    patched = build.input / 'game-patched.wasm'
    if patched.is_file() and sha256_file(patched) == PATCHED_WASM_SHA256:
        return 'already patched'
    run([sys.executable, '-I', REPO / 'native/wasm/patch_settings_mouse.py', build.input / 'game.wasm', patched])
    require(sha256_file(patched) == PATCHED_WASM_SHA256, 'The patched game.wasm has an unexpected SHA-256.')
    return 'patched'


def fetch_git(url, commit, destination):
    """Check out one exact commit; reuse the checkout when it is already there."""
    if (destination / '.git').exists():
        head = subprocess.run(['git', '-C', str(destination), 'rev-parse', 'HEAD'],
                              capture_output=True, text=True).stdout.strip()
        if head == commit:
            return
        remove_tree(destination)
    destination.mkdir(parents=True, exist_ok=True)
    git = tool('git', 'Install Git.')
    run([git, 'init', '-q', destination])
    run([git, '-C', destination, 'fetch', '-q', '--depth', '1', url, commit])
    run([git, '-C', destination, 'checkout', '-q', 'FETCH_HEAD'])


def build_wasm2c(build):
    source = build.out / 'tools/wabt'
    binary = build.out / 'tools/wabt-build/wasm2c'
    patch = REPO / 'native/wasm/wabt-1.0.42-c-writer.patch'
    stamp = binary.with_name('wasm2c.stamp')
    key = WABT[1] + sha256_file(patch)
    if binary.is_file() and stamp.is_file() and stamp.read_text() == key:
        return 'already built'
    cmake = tool('cmake', 'Install CMake 3.16 or later.')
    ninja = tool('ninja', 'Install Ninja.')
    if source.exists():
        remove_tree(source)
    fetch_git(*WABT, source)
    fetch_git(*PICOSHA2, source / 'third_party/picosha2')
    run(['git', '-C', source, 'apply', patch])
    logs = build.out / 'logs'
    run([cmake, '-S', source, '-B', binary.parent, '-G', 'Ninja', '-DCMAKE_BUILD_TYPE=Release',
         '-DBUILD_TESTS=OFF', '-DBUILD_LIBWASM=OFF', '-DUSE_INTERNAL_SHA256=ON'], log=logs / 'wabt-cmake.log')
    run([ninja, '-C', binary.parent, 'wasm2c'], log=logs / 'wabt-build.log')
    stamp.write_text(key)
    return 'built'


def expected_engine_sources():
    lines = (DIRECT_C / 'engine-sources.sha256').read_text().split('\n')
    return {name: digest for digest, name in (line.split('  ', 1) for line in lines if line)}


def engine_sources_match():
    expected = expected_engine_sources()
    present = {p.name for p in GENERATED.iterdir() if visible(p)} if GENERATED.is_dir() else set()
    if present != set(expected):
        return False
    return all(sha256_file(GENERATED / name) == digest for name, digest in expected.items())


def generate_engine(build):
    if engine_sources_match():
        return 'already generated'
    if GENERATED.exists():
        remove_tree(GENERATED)
    GENERATED.mkdir()
    run([build.out / 'tools/wabt-build/wasm2c', '--enable-threads', '--no-debug-names', '--num-outputs=64',
         '--module-name=gta5_native', '-o', GENERATED / 'game.c', build.input / 'game-patched.wasm'])
    evidence = build.out / 'logs'
    for name in ENGINE_PATCHES:
        extra = {'shared_ops': ['--evidence', evidence / 'shared-ops-patch.json'],
                 'fast_memory': ['--evidence', evidence / 'fast-memory-patch.json'],
                 'movie_backend': ['--apply']}.get(name, [])
        print('  patch_' + name, flush=True)
        run([sys.executable, DIRECT_C / ('patch_' + name + '.py'), *extra], cwd=DIRECT_C,
            log=evidence / ('patch_' + name + '.log'))
    require(engine_sources_match(), 'The generated engine sources do not match native/direct-c/engine-sources.sha256.')
    return '66 files match engine-sources.sha256'


def fetch_simde(build):
    destination = build.out / 'tools/simde'
    fetch_git(*SIMDE, destination)
    require((destination / 'simde/wasm/simd128.h').is_file(), 'SIMDe checkout is incomplete.')
    return 'ready'


def compile_objects(build, sources, flags, folder):
    """Compile in parallel; an object is reused while its source and flags are unchanged."""
    folder.mkdir(parents=True, exist_ok=True)
    headers = [GENERATED / 'game.h', GENERATED / 'game-impl.h', DIRECT_C / 'support/native_wait.h']
    headers += sorted(p for p in (DIRECT_C / 'support/runtime').iterdir() if p.suffix in ('.h', '.inc') and visible(p))
    common = hashlib.sha256(json.dumps([str(build.clang), flags]).encode())
    for header in headers:
        common.update(header.read_bytes())
    common = common.hexdigest()
    wrapper = DIRECT_C / 'compile_with_large_stack.sh'

    def compile_one(source):
        target = folder / (source.stem + '.o')
        stamp = target.with_suffix('.key')
        key = hashlib.sha256((sha256_file(source) + common).encode()).hexdigest()
        if target.is_file() and stamp.is_file() and stamp.read_text() == key:
            return target
        started = time.monotonic()
        run(['sh', wrapper, build.clang, *flags, '-c', source, '-o', target],
            log=build.out / 'logs' / (source.stem + '.log'))
        stamp.write_text(key)
        print('  ' + source.name + ' ' + str(round(time.monotonic() - started)) + ' s', flush=True)
        return target

    with ThreadPoolExecutor(max_workers=build.jobs) as pool:
        return list(pool.map(compile_one, sources))


def engine_sources():
    return sorted(GENERATED.glob('game_*.c'), key=lambda p: int(p.stem.split('_')[1]))


def fetch_profile(build):
    if not build.pgo:
        return 'skipped (--no-pgo)'
    if build.profile.is_file() and sha256_file(build.profile) == PGO_PROFILE_SHA256:
        return 'already downloaded'
    temporary = build.profile.with_suffix('.part')
    if build.pgo_source:
        shutil.copyfile(build.pgo_source.expanduser(), temporary)
    else:
        try:
            with urllib.request.urlopen(PGO_PROFILE_URL, timeout=60) as source, open(temporary, 'wb') as target:
                shutil.copyfileobj(source, target, 1 << 20)
        except OSError as error:
            raise BuildError('Could not download the engine profile (' + str(error) + '). '
                             'Download ' + PGO_PROFILE_URL + ' yourself and pass --pgo-profile PATH, or build with --no-pgo.')
    require(sha256_file(temporary) == PGO_PROFILE_SHA256, 'The engine profile has an unexpected SHA-256.')
    temporary.replace(build.profile)
    return 'SHA-256 verified'


def compile_engine(build):
    flags = COMMON_FLAGS + ['-I' + str(build.out / 'tools/simde')]
    if build.pgo:
        flags += ['-fprofile-use=' + str(build.profile)] + PGO_FLAGS
    compile_objects(build, engine_sources(), flags, build.out / 'engine')
    return '64 objects'


def compile_host(build):
    compile_objects(build, [DIRECT_C / s for s in HOST_SOURCES], COMMON_FLAGS + ['-Werror'], build.out / 'host')
    return str(len(HOST_SOURCES)) + ' objects'


def build_rust(build):
    cargo = tool('cargo', 'Install Rust from https://rustup.rs and run: rustup target add aarch64-linux-android')
    rustup = shutil.which('rustup')
    if rustup:
        installed = subprocess.run([rustup, 'target', 'list', '--installed'], capture_output=True, text=True).stdout
        require('aarch64-linux-android' in installed.split(), 'Run: rustup target add aarch64-linux-android')
    env = dict(os.environ,
               CARGO_TARGET_DIR=str(build.out / 'cargo'),
               CARGO_TARGET_AARCH64_LINUX_ANDROID_LINKER=str(build.clang),
               CC_aarch64_linux_android=str(build.clang),
               AR_aarch64_linux_android=str(build.ndk_bin / 'llvm-ar'),
               RUSTFLAGS='-C target-feature=+lse')
    run([cargo, 'build', '--release', '--target', 'aarch64-linux-android',
         '--manifest-path', REPO / 'native/direct-host/Cargo.toml'], env=env, log=build.out / 'logs/cargo.log')
    return 'built'


def link(build):
    engine = [build.out / 'engine' / (p.stem + '.o') for p in engine_sources()]
    host = [build.out / 'host' / (Path(s).stem + '.o') for s in HOST_SOURCES]
    rust = build.out / 'cargo/aarch64-linux-android/release/libgta5_native_direct_host.a'
    response = build.out / 'link.rsp'
    response.write_text('\n'.join('"' + str(p) + '"' for p in [*engine, *host, rust]) + '\n')
    library = build.out / 'jniLibs/arm64-v8a/libgta5_direct.so'
    library.parent.mkdir(parents=True, exist_ok=True)
    hot_cold = ['-Wl,-z,keep-text-section-prefix'] if build.pgo else []
    # Memory-mapped output can reach an exFAT drive as zeros on macOS, after this step's own check has passed.
    run([build.clang, '-shared', '-Wl,--no-undefined', '-Wl,--no-mmap-output-file', *hot_cold, '-Wl,--gc-sections', '-Wl,--strip-all',
         '-Wl,-z,max-page-size=16384', '-Wl,-soname,libgta5_direct.so', '@' + str(response),
         '-landroid', '-llog', '-laaudio', '-lmediandk', '-lvulkan', '-ldl', '-lm', '-o', library],
        log=build.out / 'logs/link.log')
    symbols = subprocess.run([str(build.ndk_bin / 'llvm-readelf'), '--dyn-syms', '--wide', str(library)],
                             capture_output=True, text=True).stdout
    missing = [m for m in JNI_METHODS if 'Java_com_algoartist_gta5native_NativeBridge_' + m not in symbols]
    require(not missing, 'libgta5_direct.so lacks the JNI functions: ' + ', '.join(missing))
    return str(library.stat().st_size // (1 << 20)) + ' MiB'


def woff_to_sfnt(woff):
    signature, flavor, length, count = struct.unpack_from('>4sIIH', woff)
    require(signature == b'wOFF' and length == len(woff), 'chalet.woff is not a complete WOFF 1.0 font')
    tables = []
    for index in range(count):
        tag, offset, compressed, size, checksum = struct.unpack_from('>4sIIII', woff, 44 + index * 20)
        data = woff[offset:offset + compressed]
        if compressed < size:
            data = zlib.decompress(data)
        require(len(data) == size, 'chalet.woff table ' + tag.decode('latin-1') + ' is damaged')
        tables.append((tag, checksum, data))
    power = 1 << (count.bit_length() - 1)
    out = bytearray(struct.pack('>IHHHH', flavor, count, power * 16, power.bit_length() - 1, count * 16 - power * 16))
    offset = 12 + count * 16
    for tag, checksum, data in tables:
        out += struct.pack('>4sIII', tag, checksum, offset, len(data))
        offset += (len(data) + 3) & ~3
    for _, _, data in tables:
        out += data + b'\0' * (-len(data) % 4)
    return bytes(out)


def stage_title(build):
    source = build.input / 'title'
    title = build.out / 'title-assets/title'
    if title.exists():
        remove_tree(title)
    (title / 'art').mkdir(parents=True)
    for art in sorted((source / 'art').glob('*.webp')):
        if visible(art):
            shutil.copyfile(art, title / 'art' / art.name)
    for name in ('logo.png', 'spinner.png'):
        shutil.copyfile(source / name, title / name)
    (title / 'chalet.ttf').write_bytes(woff_to_sfnt((source / 'chalet.woff').read_bytes()))
    return 'staged'


def stage_installer(build):
    folder = build.out / 'title-assets/installer'
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(REPO / 'installer/manifest.json', folder / 'manifest.json')
    for name, digest in INSTALLER_FILES.items():
        target = folder / name
        if target.is_file() and sha256_file(target) == digest:
            continue
        temporary = build.out / (name + '.part')
        try:
            with urllib.request.urlopen(INSTALLER_URL + name, timeout=60) as source, open(temporary, 'wb') as out:
                shutil.copyfileobj(source, out, 1 << 20)
        except OSError as error:
            raise BuildError('Could not download ' + INSTALLER_URL + name + ' (' + str(error) + ').')
        require(sha256_file(temporary) == digest, name + ' has an unexpected SHA-256.')
        temporary.replace(target)
    return 'SHA-256 verified'


def stage_movies(build):
    """The TV clips go into the APK: the torrent of the game files does not have them."""
    folder = build.out / 'title-assets/movies'
    if folder.exists():
        remove_tree(folder)
    if not build.movies:
        return 'skipped (no --movies): the TVs in the game stay black'
    names = re.findall(r'"([^"]+)"', (DIRECT_C / 'movie_names.h').read_text())
    missing = [name for name in names if not (build.movies / (name + '.mp4')).is_file()]
    require(not missing, 'TV clips missing in ' + str(build.movies) + ': ' + ', '.join(missing))
    folder.mkdir(parents=True)
    for name in names:
        shutil.copyfile(build.movies / (name + '.mp4'), folder / (name + '.mp4'))
    return str(len(names)) + ' clips'


def debug_keystore():
    keystore = Path.home() / '.android/debug.keystore'
    if not keystore.is_file():
        keystore.parent.mkdir(parents=True, exist_ok=True)
        keytool = tool('keytool', 'Install JDK 17 or 21.')
        run([keytool, '-genkeypair', '-keystore', keystore, '-storepass', 'android', '-alias', 'androiddebugkey',
             '-keypass', 'android', '-keyalg', 'RSA', '-keysize', '2048', '-validity', '10000',
             '-dname', 'CN=Android Debug,O=Android,C=US'])
    return keystore


def package(build):
    debug_keystore()
    # Outside --out: on exFAT, macOS adds ._ files that break Gradle's resource and dex tasks.
    gradle_dir = Path.home() / '.cache/gta5-apk/gradle'
    built = gradle_dir / 'outputs/apk/release/app-release.apk'
    if built.exists():
        built.unlink()
    env = dict(os.environ, ANDROID_HOME=str(build.sdk))
    run(['sh', ANDROID / 'gradlew', '-p', ANDROID, '--no-daemon', ':app:assembleRelease',
         '-PgtaBuildDir=' + str(gradle_dir), '-PgtaTitleAssets=' + str(build.out / 'title-assets'),
         '-PgtaJniLibs=' + str(build.out / 'jniLibs')], env=env, log=build.out / 'logs/gradle.log')
    apk = build.out / 'GTA-V.apk'
    shutil.copyfile(built, apk)
    with zipfile.ZipFile(apk) as archive:
        names = archive.namelist()
        require('lib/arm64-v8a/libgta5_direct.so' in names, 'The APK has no libgta5_direct.so')
        with archive.open('lib/arm64-v8a/libgta5_direct.so') as library:
            require(library.read(4) == b'\x7fELF', 'libgta5_direct.so in the APK is damaged. Run the build again.')
    require('assets/title/chalet.ttf' in names, 'The APK has no title assets')
    require(all('assets/installer/' + name in names for name in ('manifest.json', *INSTALLER_FILES)), 'The APK has no installer files')
    with zipfile.ZipFile(apk) as archive:
        packed = [i.filename for i in archive.infolist() if i.filename.startswith('assets/movies/') and i.compress_type]
    require(not packed, 'The APK must store the TV clips uncompressed: the game plays them from there')
    apksigner = sorted((build.sdk / 'build-tools').glob('*/apksigner'))
    if apksigner:
        run([apksigner[-1], 'verify', apk], log=build.out / 'logs/apksigner.log')
    return str(apk)


STEPS = (
    ('Find game.wasm in your game files', find_game_files),
    ('Apply the settings-menu patch to game.wasm', patch_wasm),
    ('Build wasm2c 1.0.42 with the native wait patch', build_wasm2c),
    ('Generate and patch the engine C sources', generate_engine),
    ('Fetch SIMDe', fetch_simde),
    ('Fetch the engine profile for PGO', fetch_profile),
    ('Compile the engine', compile_engine),
    ('Compile the native C host', compile_host),
    ('Build the Rust host and Vulkan renderer', build_rust),
    ('Link libgta5_direct.so', link),
    ('Stage the title-screen art', stage_title),
    ('Fetch the files the app installs the game with', stage_installer),
    ('Stage the TV clips', stage_movies),
    ('Package and sign GTA-V.apk', package),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--game', type=Path, required=True,
                        help='your GTA5Webport.zip, or the extracted folder that contains game.wasm')
    parser.add_argument('--sdk', help='Android SDK folder (default: ANDROID_HOME or ANDROID_SDK_ROOT)')
    parser.add_argument('--out', type=Path, default=REPO / 'out', help='build folder (default: out/ in this repository)')
    parser.add_argument('--movies', type=Path, help='folder with the TV clips (<name>.mp4, AV1) to put into the APK')
    parser.add_argument('--jobs', type=int, default=3, help='parallel compilers; each needs about 1 GB of RAM')
    parser.add_argument('--no-pgo', dest='pgo', action='store_false',
                        help='compile the engine without its CPU profile (slower game, no profile download)')
    parser.add_argument('--pgo-profile', type=Path, help='use this local copy of engine.profdata instead of downloading it')
    args = parser.parse_args()
    try:
        build = Build(args)
        (build.out / 'logs').mkdir(parents=True, exist_ok=True)
        build.input.mkdir(parents=True, exist_ok=True)
        for number, (title, step) in enumerate(STEPS, 1):
            print('[' + str(number) + '/' + str(len(STEPS)) + '] ' + title, flush=True)
            started = time.monotonic()
            result = step(build)
            print('      ' + result + ' (' + str(round(time.monotonic() - started)) + ' s)', flush=True)
    except BuildError as error:
        print('error: ' + str(error), file=sys.stderr)
        return 1
    print('Done. Install ' + str(build.out / 'GTA-V.apk') + ' on the phone (see SETUP.md).')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
