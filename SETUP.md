# Setup: from game.wasm to a running APK

This guide builds GTA-V.apk from this repository and your own copy of the game files.
Then it installs the APK on your phone and starts the game.

Part 1 explains which files the build uses.
Part 2 lists the tools to install.
Part 3 builds the APK with one command.
Part 4 installs and starts it.
Part 5 shows each build step as manual commands, for readers who want to see or repeat them.

## Part 1: Your own files only

The repository contains no game code and no game assets.
The build uses only the game files that you supply.
This is GTA5Webport.zip, or the folder you extracted from it. The [README](README.md#game-files) links the torrent.
From that copy, the build reads two things:

- `game.wasm`, with SHA-256 `11ca8d2c04c5e843d18ff4aea4899d72c86973c6b031df334e67c446b2ae83e0` (63,201,802 bytes).
  In the extracted folder it is `playgta5.com/b/8b0b5899ed/game.wasm`.
- The title-screen art in the `title/` folder next to `game.wasm`.

The build converts your `game.wasm` to C code on your computer.
It applies this repository's patches and checks all 66 generated files against [`native/direct-c/engine-sources.sha256`](native/direct-c/engine-sources.sha256).
If your `game.wasm` is different, the build stops before it compiles anything.

The generated code goes to `native/direct-c/generated-native-wait/`.
The APK goes to `out/GTA-V.apk`.
Git ignores both.
Keep them on your computer.
Do not commit, upload, or share them.

Use only content you have the right to use.

## Part 2: What you need

The build runs on a computer, not on the phone.
The phone only installs the finished APK.

| | Needed |
| --- | --- |
| Computer | macOS (Intel or Apple silicon) or Linux x86-64. On Windows, use WSL (Windows Subsystem for Linux). The Android NDK has no Linux ARM64 version. |
| Free disk space | About 5 GB for the build, plus your game files. The generated engine code uses 0.9 GB, `out/` 2.2 GB, Gradle's work folder 0.7 GB, and the Rust and Gradle download caches the rest. |
| RAM | 8 GB or more. Each parallel compiler uses about 1 GB. |
| Time | About 35 minutes for the first build on the Mac used for testing, with 3 parallel compilers. Compiling the engine takes most of it, and its largest file alone takes about 25 minutes. A rebuild after a change to the app, the C host, or the Rust code takes about a minute. |
| Phone | See [Phone requirements](README.md#phone-requirements), with USB debugging enabled. |

Install these tools:

| Tool | Version | How to install |
| --- | --- | --- |
| Python | 3.9 or later | python.org or your package manager |
| Git | any recent version | git-scm.com or your package manager |
| CMake and Ninja | CMake 3.16 or later | `brew install cmake ninja` or `sudo apt install cmake ninja-build` |
| A C++ compiler for your computer | Clang or GCC | `xcode-select --install` on macOS, `sudo apt install g++` on Linux |
| JDK | 17 or 21 | [Adoptium Temurin](https://adoptium.net/) |
| Android SDK | platform 35, build-tools 35 | [Android command-line tools](https://developer.android.com/studio#command-line-tools-only) |
| Android NDK | exactly 30.0.16248370 | `sdkmanager "ndk;30.0.16248370"` |
| Rust | stable | [rustup.rs](https://rustup.rs) |
| ADB | any recent version | included in the SDK `platform-tools` |

After you install the Android command-line tools, install the SDK parts:

```sh
sdkmanager "platform-tools" "platforms;android-35" "build-tools;35.0.0" "ndk;30.0.16248370"
```

Add the Android target to Rust:

```sh
rustup target add aarch64-linux-android
```

The build also downloads three pinned source packages from GitHub: WABT 1.0.42 (for `wasm2c`), PicoSHA2, and SIMDe.
It downloads the engine's CPU profile (78 MB) from the [engine-profile-1 release](https://github.com/AlgoArtist06/Vulkan-GTA-V/releases/tag/engine-profile-1).
Gradle and the Android Gradle plugin are downloaded on the first run.

## Part 3: Build the APK

1. Clone the repository and open its folder:

   ```sh
   git clone https://github.com/AlgoArtist06/Vulkan-GTA-V.git
   cd Vulkan-GTA-V
   ```

2. Run the build.
   Give the path to your game files and to your Android SDK:

   ```sh
   python3 native/build_apk.py --game /path/to/GTA5Webport.zip --sdk /path/to/android-sdk
   ```

   You can give the extracted folder instead of the ZIP.
   If `ANDROID_HOME` is set, you can leave out `--sdk`.
   Use `--jobs N` to run more compilers in parallel if you have more RAM.
   Use `--no-pgo` to build without the engine's CPU profile; the game then runs slower.
   Use `--pgo-profile PATH` to use an `engine.profdata` that you downloaded yourself.
   Use `--out PATH` to put the build folder somewhere other than `out/`.

3. Wait for the line that starts with `Done.`
   The script prints each of its 14 steps and how long each took.
   If it stops, it prints one line that names the problem.
   Fix the problem and run the same command again.
   Finished steps are not repeated.
   The full output of each tool is in `out/logs/`.

The APK is `out/GTA-V.apk`.

## Part 4: Install and start the game

Your APK is signed with the debug key of your computer, `~/.android/debug.keystore`.
The build creates that key if it does not exist.
Keep the same key for later builds, so that each build can update the last one.

1. On the phone, enable Developer options and USB debugging.
   Connect the phone with a USB data cable, unlock it, and accept the USB debugging prompt.
   Check that the computer sees the phone:

   ```sh
   adb devices
   ```

2. If the release app from the GitHub release page is installed, uninstall it first.
   Android refuses an APK signed with a different key.

   ```sh
   adb uninstall com.algoartist.gta5native.dev
   ```

   This deletes the game data and the saves on the phone.
   Skip this step if the app is not installed or if it is your own earlier build.

3. Install the APK:

   ```sh
   adb install -r out/GTA-V.apk
   ```

4. Tap the GTA V icon on the phone.
   At its first start, the app downloads the game files, as described in [INSTALL.md](INSTALL.md).
   The first start also compiles shaders and takes longer than later starts.

To install a later build of your own, run the same `adb install -r` command again.
The game files and the saves stay on the phone.

If the game does not start, save the log and attach it to an issue:

```sh
adb logcat -d > gta-log.txt
```

## Part 5: The build step by step

`native/build_apk.py` runs these 14 steps in this order.
The commands below do the same by hand.
They use these shell variables:

```sh
REPO=$PWD                                  # the repository folder
OUT=$REPO/out                              # the build folder
SDK=/path/to/android-sdk
NDK=$SDK/ndk/30.0.16248370/toolchains/llvm/prebuilt/darwin-x86_64/bin   # linux-x86_64 on Linux
CLANG=$NDK/aarch64-linux-android31-clang
mkdir -p $OUT/input $OUT/tools $OUT/logs
```

On Linux, use `sha256sum` where these commands use `shasum -a 256`.

### Step 1: Find game.wasm in your game files

Copy `game.wasm` and the `title/` folder next to it into `out/input/`.
Check the hash:

```sh
cp /path/to/playgta5.com/b/8b0b5899ed/game.wasm $OUT/input/game.wasm
cp -R /path/to/playgta5.com/b/8b0b5899ed/title $OUT/input/title
shasum -a 256 $OUT/input/game.wasm   # must be 11ca8d2c...c0e83e0
```

The script also reads both directly from the ZIP.

### Step 2: Patch game.wasm

The patch adds the engine's missing handler for clicks on the `<` and `>` arrows in the settings menu.

```sh
python3 -I native/wasm/patch_settings_mouse.py $OUT/input/game.wasm $OUT/input/game-patched.wasm
shasum -a 256 $OUT/input/game-patched.wasm   # must be fdeb3e13...2d9cc6cd
```

### Step 3: Build wasm2c

`wasm2c` from WABT 1.0.42 converts WebAssembly to C.
The patch `native/wasm/wabt-1.0.42-c-writer.patch` makes the generated code call the native host for atomic wait and notify, so engine threads sleep and wake in native code.

```sh
git clone https://github.com/WebAssembly/wabt $OUT/tools/wabt
git -C $OUT/tools/wabt checkout ff0ef7e0009402740c805a9744c09b05be063e48
git -C $OUT/tools/wabt submodule update --init third_party/picosha2
git -C $OUT/tools/wabt apply $REPO/native/wasm/wabt-1.0.42-c-writer.patch
cmake -S $OUT/tools/wabt -B $OUT/tools/wabt-build -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DBUILD_TESTS=OFF -DBUILD_LIBWASM=OFF -DUSE_INTERNAL_SHA256=ON
ninja -C $OUT/tools/wabt-build wasm2c
```

### Step 4: Generate and patch the engine C sources

Convert the patched `game.wasm` into 64 C files and two headers:

```sh
G=$REPO/native/direct-c/generated-native-wait
rm -rf $G && mkdir $G
$OUT/tools/wabt-build/wasm2c --enable-threads --no-debug-names --num-outputs=64 \
  --module-name=gta5_native -o $G/game.c $OUT/input/game-patched.wasm
```

Then run the 32 patch scripts in this exact order.

```sh
cd $REPO/native/direct-c
python3 patch_shared_ops.py --evidence $OUT/logs/shared-ops-patch.json
python3 patch_fast_memory.py --evidence $OUT/logs/fast-memory-patch.json
for p in video_memory tso memory_bar no_tessellation ssao_resize gtadrawblit_passes \
         skipped_thread_pool streaming_budget minimap_layout text_overrides plain_dsp dxvk_emit alloc_guards csm_locals \
         debug_input opus_resample deferred_resource_release unavailable_movies; do
  python3 patch_$p.py
done
python3 patch_movie_backend.py --apply
for p in readback_before_free release_freed virtual_pad no_hang_watchdog shared_table \
         release_malloc skeleton_names scenario_blockers missing_texture_dicts missing_scaleform_movies \
         physical_chunks; do
  python3 patch_$p.py
done
cd generated-native-wait && shasum -a 256 -c ../engine-sources.sha256
cd $REPO
```

All 66 lines must say `OK`.
The patches do these things:

| Patches | What they change |
| --- | --- |
| `shared_ops`, `fast_memory`, `tso`, `plain_dsp`, `shared_table` | Compile shared-memory accesses to direct loads and stores, keep x86 memory ordering where threads share data, and let all engine threads share one function table. |
| `video_memory`, `streaming_budget`, `alloc_guards`, `readback_before_free`, `release_freed`, `release_malloc`, `deferred_resource_release` | Report video memory, give texture streaming its own budget, return freed memory to Android, and free GPU resources only after the GPU is done with them. |
| `memory_bar`, `no_tessellation`, `minimap_layout`, `text_overrides`, `missing_texture_dicts`, `missing_scaleform_movies`, `gtadrawblit_passes`, `csm_locals`, `dxvk_emit` | Fix the menus, the minimap layout, missing text, shop menus that wait for textures and movies the game files lack, shader pass numbers, and shadow effects, and keep tessellation off. |
| `skipped_thread_pool`, `no_hang_watchdog`, `skeleton_names`, `scenario_blockers`, `physical_chunks`, `ssao_resize` | Fix a thread-pool shutdown, stop the web port's hang watchdog, skip a per-frame lookup, bound an array loop, keep a loading resource inside its page map, and stop SSAO from using images that a window resize deleted. |
| `opus_resample`, `unavailable_movies`, `movie_backend` | Faster Opus audio resampling and native AV1 video playback. |
| `debug_input`, `virtual_pad` | Keyboard shortcuts and the touch-screen gamepad. |

Each script describes its change in its first lines.

### Step 5: Fetch SIMDe

SIMDe provides the WebAssembly SIMD functions that the generated code uses.

```sh
git clone https://github.com/simd-everywhere/simde $OUT/tools/simde
git -C $OUT/tools/simde checkout 71fd833d9666141edcd1d3c109a80e228303d8d7
```

### Step 6: Fetch the engine profile

The release APKs are built with profile-guided optimization (PGO).
The profile, `engine.profdata`, records which engine code runs most often in benchmark runs on a Galaxy S24.
It holds function hashes and counters, not game code.
With it, the compiler lays out the hot code together and optimizes it for speed.
On the Galaxy S24, the engine threads used 9 to 10% less CPU per frame in busy scenes, and frames slower than 50 ms dropped by 45%.

```sh
curl -L -o $OUT/tools/engine.profdata \
  https://github.com/AlgoArtist06/Vulkan-GTA-V/releases/download/engine-profile-1/engine.profdata
shasum -a 256 $OUT/tools/engine.profdata   # must be e0a101cf...56cd923245
```

The profile matches the engine sources in `engine-sources.sha256`.
Retrain it when the engine patches change a lot; a function whose code changed is compiled without its profile.

### Step 7: Compile the engine

Compile each of the 64 C files for ARMv8.2 Android.
`game_0.c` holds all the engine data and takes the longest.
`compile_with_large_stack.sh` raises the stack limit, because the compiler needs a large stack for these files.

```sh
FLAGS="-std=c11 -O2 -march=armv8.2-a+rcpc -fPIC -fvisibility=hidden -fno-strict-aliasing \
  -ffunction-sections -fdata-sections -DWASM_RT_USE_MMAP=1 -DWASM_RT_MEMCHECK_BOUNDS_CHECK=1 \
  -DWASM_RT_NONCONFORMING_UNCHECKED_STACK_EXHAUSTION=1 -DWASM_RT_TRAP_HANDLER=gta_native_trap \
  -I$REPO/native/direct-c/generated-native-wait -I$REPO/native/direct-c/support/runtime \
  -I$REPO/native/direct-c/support"
PGO="-fprofile-use=$OUT/tools/engine.profdata -Wno-profile-instr-out-of-date \
  -Wno-profile-instr-unprofiled -Wno-backend-plugin"
mkdir -p $OUT/engine
for i in $(seq 0 63); do
  sh native/direct-c/compile_with_large_stack.sh $CLANG $FLAGS $PGO -I$OUT/tools/simde \
    -c native/direct-c/generated-native-wait/game_$i.c -o $OUT/engine/game_$i.o
done
```

### Step 8: Compile the native C host

The C host starts the engine, runs its threads, and connects it to Android.

```sh
mkdir -p $OUT/host
for s in native_host csm_compat debug_compat opus_resample imports android_jni movie_compat \
         movie_decoder movie_pixels support/native_wait support/runtime/wasm-rt-impl \
         support/runtime/wasm-rt-mem-impl; do
  $CLANG $FLAGS -Werror -c native/direct-c/$s.c -o $OUT/host/$(basename $s).o
done
```

### Step 9: Build the Rust host and the Vulkan renderer

```sh
CARGO_TARGET_DIR=$OUT/cargo \
CARGO_TARGET_AARCH64_LINUX_ANDROID_LINKER=$CLANG \
CC_aarch64_linux_android=$CLANG \
AR_aarch64_linux_android=$NDK/llvm-ar \
RUSTFLAGS="-C target-feature=+lse" \
cargo build --release --target aarch64-linux-android --manifest-path native/direct-host/Cargo.toml
```

The result is `out/cargo/aarch64-linux-android/release/libgta5_native_direct_host.a`.

### Step 10: Link libgta5_direct.so

Link the engine, the C host, and the Rust host into the one library that the app loads.
`-z,keep-text-section-prefix` keeps the hot and cold engine code that PGO separated in their own sections.

```sh
mkdir -p $OUT/jniLibs/arm64-v8a
$CLANG -shared -Wl,--no-undefined -Wl,-z,keep-text-section-prefix -Wl,--gc-sections -Wl,-z,max-page-size=16384 \
  -Wl,-soname,libgta5_direct.so $OUT/engine/game_{0..63}.o $OUT/host/*.o \
  $OUT/cargo/aarch64-linux-android/release/libgta5_native_direct_host.a \
  -landroid -llog -laaudio -lmediandk -lvulkan -ldl -lm \
  -o $OUT/jniLibs/arm64-v8a/libgta5_direct.so
$NDK/llvm-readelf --dyn-syms --wide $OUT/jniLibs/arm64-v8a/libgta5_direct.so | grep NativeBridge_
```

The last command must list the nine `NativeBridge` functions that the app calls: `create`, `boot`, `surface`, `status`, `error`, `input`, `stop`, `destroy`, and `loading`.

### Step 11: Stage the title-screen art

Copy `title/art/*.webp`, `logo.png`, and `spinner.png` from `out/input/title/` to `out/title-assets/title/`.
Android cannot load the WOFF font, so the script converts `chalet.woff` to `chalet.ttf`.
The font tables stay the same; only the file container changes.

### Step 12: Fetch the files the app installs the game with

Copy `installer/manifest.json` to `out/title-assets/installer/`.
Download `GTA5Webport-base.torrent` and `GTA-V-native-patches.zip` from release 1.0.5 into the same folder.
The script checks both against the SHA-256 values in `native/build_apk.py`.

At its first start, the app downloads the game files with this torrent, unless they are already on the phone.
The engine reads the game data straight out of the downloaded archive, so the phone needs about 22 GB of free storage.

### Step 13: Stage the TV clips

The TVs in the game play 37 AV1 clips that the torrent of the game files does not contain.
Pass `--movies FOLDER` with your `<name>.mp4` files; `native/direct-c/movie_names.h` lists the names.
The script copies them to `out/title-assets/movies/`, and Gradle stores them uncompressed in the APK.
Without `--movies`, the APK is about 1.3 GB smaller and the TVs stay black.

### Step 14: Package and sign GTA-V.apk

```sh
ANDROID_HOME=$SDK sh native/direct-android/gradlew -p native/direct-android --no-daemon :app:assembleRelease \
  -PgtaBuildDir=$HOME/.cache/gta5-apk/gradle -PgtaTitleAssets=$OUT/title-assets -PgtaJniLibs=$OUT/jniLibs
cp $HOME/.cache/gta5-apk/gradle/outputs/apk/release/app-release.apk $OUT/GTA-V.apk
$SDK/build-tools/35.0.0/apksigner verify $OUT/GTA-V.apk
```

Gradle keeps its work files in `~/.cache/gta5-apk/gradle`, outside `out/`.
On an exFAT drive, macOS adds hidden `._` files that break Gradle's resource tasks.
Gradle signs the APK with `~/.android/debug.keystore`.
If that file does not exist, create it first:

```sh
keytool -genkeypair -keystore ~/.android/debug.keystore -storepass android -alias androiddebugkey \
  -keypass android -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=Android Debug,O=Android,C=US"
```

## Differences from the release APK

The engine C code is identical to the code of the release APK: all 66 files match `engine-sources.sha256`.
The engine is compiled with the same flags and the same CPU profile as the release APK.
The Rust host is built with the standard Rust compiler instead of the custom one used for the releases.
