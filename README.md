# GTA V

An unofficial native Android port of GTA V using Vulkan.

Current release: 1.0.6.
You install one APK on the phone and open it.
The app then downloads the game files, and you choose Story Mode or Sandbox Mode.
You do not need a computer.

## Phone requirements

| | Minimum | Recommended |
| --- | --- | --- |
| Android | 12 | 12 or later |
| CPU | 64-bit Snapdragon (ARMv8.2 or later) | Snapdragon 8 Gen 3 |
| GPU | Adreno with Vulkan 1.3 | Adreno 750 |
| RAM | 8 GB | 12 GB |
| Free storage | 24 GB | 26 GB |

The app checks the free storage before it downloads anything.
The GPU must support Vulkan 1.3, BC texture compression, and the Vulkan extensions `VK_EXT_custom_border_color` and `VK_EXT_robustness2`.
Many Mali GPUs do not support BC textures, so the game does not start on them.

The game was tested on a Snapdragon Galaxy S24 with 8 GB of RAM and on one phone with a Snapdragon chip older than the 8 Gen 1.
Other Snapdragon phones that meet these GPU needs should work, but they have not been tested.

### Supported chips

These Snapdragon chips have a 64-bit ARMv8.2 CPU and an Adreno 700 or 800 series GPU.
Their phones ship Vulkan 1.3 drivers, so they are expected to run the game.

| Chip | GPU |
| --- | --- |
| Snapdragon 8 Elite Gen 5 | Adreno 840 |
| Snapdragon 8 Elite | Adreno 830 |
| Snapdragon 8s Gen 4 | Adreno 825 |
| Snapdragon 8 Gen 3 (tested: Galaxy S24) | Adreno 750 |
| Snapdragon 8s Gen 3 | Adreno 735 |
| Snapdragon 8 Gen 2 | Adreno 740 |
| Snapdragon 8+ Gen 1 | Adreno 730 |
| Snapdragon 8 Gen 1 | Adreno 730 |
| Snapdragon 7+ Gen 3 | Adreno 732 |
| Snapdragon 7 Gen 4 | Adreno 722 |
| Snapdragon 7 Gen 3 | Adreno 720 |
| Snapdragon 7s Gen 3 | Adreno 810 |
| Snapdragon 7+ Gen 2 | Adreno 725 |
| Snapdragon 7s Gen 2 | Adreno 710 |
| Snapdragon 6 Gen 1 | Adreno 710 |

Chips with an Adreno 600 series GPU, such as the Snapdragon 7 Gen 1, 888, 870, 865, and 855, work only if the phone's driver reports Vulkan 1.3.
Many of these phones have Vulkan 1.1 or 1.2 drivers, so the game does not start on them.
To check a phone, install a Vulkan information app and look at the reported Vulkan version.
Chips older than the Snapdragon 845 are not supported, because their CPUs are older than ARMv8.2.
Phones with less than 8 GB of RAM are not supported on any chip.
The game uses about 6 GB of RAM, so on 8 GB phones Android can close it when other apps need memory.

## Download and install

1. Check that your phone meets the [requirements](#phone-requirements), and connect it to Wi-Fi.
2. On the phone, download [GTA-V.apk](https://github.com/AlgoArtist06/Vulkan-GTA-V/releases/download/v1.0.6/GTA-V.apk) (about 1.4 GB) from [the 1.0.6 release page](https://github.com/AlgoArtist06/Vulkan-GTA-V/releases/tag/v1.0.6).
3. Open the APK and install it. Android asks once if your browser or file manager may install apps.
4. Open GTA V. The app downloads the 21.2 GB of game files. The bottom of the loading screen shows the progress, the speed and the time left.
5. Keep the app open until the download is complete. If you close it or lose the connection, the download continues where it stopped.
6. Tap **Story Mode** or **Sandbox Mode**. The game does not start until you choose.

**To update from an earlier release, install the new APK over the old app.**
Do not uninstall the old app first, because that deletes your saves and the game files.
Game files that an earlier desktop installer copied to the phone are used as they are and are not downloaded again.

[INSTALL.md](INSTALL.md) has the details and explains every error message.

### Why the APK is about 1.4 GB

Release 1.0.5 was 80 MB.
The new APK also contains the 37 programmes and adverts that play on the TVs in the game, which are 1.33 GB of video.
The torrent of the game files does not contain them, so the TVs stayed black after a normal installation.
The game plays the clips directly from the installed APK, so they are not stored twice.

| Part of the APK | Size |
| --- | --- |
| TV clips | 1.33 GB |
| Game engine, renderer, loading screens and downloader | 88 MB |

## Game files

This repository does not contain game assets.
The app downloads GTA5Webport.zip (21,193,445,535 bytes) with BitTorrent and checks it against the checksums in the torrent.
The game reads its data directly from this file, so there is no second, unpacked copy.

BitTorrent also sends parts of the file to other people while you download, and they can see your IP address.
The download only works while at least one seeder is online.

You can also get the same file on a computer, for example to build the APK yourself:

- [Download the torrent file](https://github.com/AlgoArtist06/Vulkan-GTA-V/releases/download/v1.0.5/GTA5Webport-base.torrent).
- Or paste [this magnet link](https://github.com/AlgoArtist06/Vulkan-GTA-V/releases/download/v1.0.5/GTA5Webport-base.magnet.txt) into your torrent client.

Please keep seeding after your download finishes.

Use only content you have the right to use.
This project's license does not give you any rights to the game or its assets.

## Controls

The game shows Xbox-style touch controls.
Swipe on the right side of the screen to look around.
Hold **MORE**, slide to an item, and release to change the size, opacity, or look speed.

A physical controller works too: built in, USB, or Bluetooth.
It needs no setup and no key-mapping app.
The touch controls hide when you use the controller and come back when you touch the screen.

## Known limitations

- The game has been tested on only two phones. Other phones and GPU drivers may have problems.
- The download on the phone has been tested on one phone, a Galaxy S24.
- The game's text files are older than its scripts. This project supplies the missing texts in English, also when the game runs in another language. A text that is still missing stays empty.
- Some gameplay and graphics bugs remain.
- The APK uses a development package name (`com.algoartist.gta5native.dev`) and debug signing.

## Source

This repository contains the Android app, the native C host, the Rust Vulkan renderer, the input and platform services, and the desktop installer of earlier releases.
It does not contain game assets, game-engine code, or signing keys.

You can build the complete APK yourself from this repository and your own copy of the game files.
The build reads `game.wasm` and the title-screen art from your GTA5Webport.zip or extracted folder.
It generates the engine C code from that `game.wasm` on your computer and checks every generated file against [`native/direct-c/engine-sources.sha256`](native/direct-c/engine-sources.sha256).
The generated code and the APK stay on your computer.
Do not commit or share them.
The build runs on a macOS or Linux computer (Windows through WSL), not on the phone.
[SETUP.md](SETUP.md) is a step-by-step guide from `game.wasm` to a running APK.

Players who do not want to build can use the release APK.

The `installer/` folder holds the desktop installer of releases 1.0.0 to 1.0.5.
Release 1.0.6 does not need it.
The app still uses its list of game files, `installer/manifest.json`.

## License

Project source is under [the MIT license](LICENSE).
Third-party components keep their own licenses; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

GTA V and related names belong to their owners.
This project is not affiliated with or endorsed by Rockstar Games or Take-Two Interactive.
