# GTA V

An unofficial native Android port of GTA V using Vulkan.

Current release: 1.0.5.
The game runs on the phone.
The desktop installers only prepare the files and install them on the phone over USB.

## Phone requirements

| | Minimum | Recommended |
| --- | --- | --- |
| Android | 12 | 12 or later |
| CPU | 64-bit Snapdragon (ARMv8.2 or later) | Snapdragon 8 Gen 3 |
| GPU | Adreno with Vulkan 1.3 | Adreno 750 |
| RAM | 8 GB | 12 GB |
| Free storage | 22 GB | 25 GB |

The installer checks the Android version, CPU type, Vulkan support, and free storage before it copies anything.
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

## Downloads

Download and extract the installer for your computer from [the 1.0.5 release page](https://github.com/AlgoArtist06/Vulkan-GTA-V/releases/tag/v1.0.5).

| Computer | Installer | Run after extraction |
| --- | --- | --- |
| Windows x64 | [Windows ZIP](https://github.com/AlgoArtist06/Vulkan-GTA-V/releases/download/v1.0.5/GTA-V-Installer-windows.zip) | GTA-V-Installer.exe |
| macOS 12 or later, Intel or Apple silicon | [macOS ZIP](https://github.com/AlgoArtist06/Vulkan-GTA-V/releases/download/v1.0.5/GTA-V-Installer-macOS.zip) | GTA V Installer.app |
| Linux x64 with a desktop browser | [Linux tar.gz](https://github.com/AlgoArtist06/Vulkan-GTA-V/releases/download/v1.0.5/GTA-V-Installer-linux.tar.gz) | ./GTA-V-Installer |

The installer opens in your browser.
It downloads [GTA-V.apk](https://github.com/AlgoArtist06/Vulkan-GTA-V/releases/download/v1.0.5/GTA-V.apk) and the [native menu patches](https://github.com/AlgoArtist06/Vulkan-GTA-V/releases/download/v1.0.5/GTA-V-native-patches.zip), checks your asset files, installs the APK, and copies the game data to the phone through Android Debug Bridge (ADB).
You do not need the Android SDK or a compiler.

The installers are not signed with a paid certificate, and the macOS app is not notarized.
[INSTALL.md](INSTALL.md) explains how to open them.

## Assets

Game assets are not included in this repository.
You need GTA5Webport.zip (21,193,445,535 bytes).
The installer reads the ZIP directly, so you do not need to extract it.

- [Download the torrent file](https://github.com/AlgoArtist06/Vulkan-GTA-V/releases/download/v1.0.5/GTA5Webport-base.torrent).
- Or paste this magnet link into your torrent client ([also available as text](https://github.com/AlgoArtist06/Vulkan-GTA-V/releases/download/v1.0.5/GTA5Webport-base.magnet.txt)):

```text
magnet:?xt=urn:btih:57a4193cc3d3f069ce436fcda040ed4c705b76c7&dn=GTA5Webport.zip&tr=udp://tracker.opentrackr.org:1337/announce&tr=udp://open.stealth.si:80/announce&tr=udp://tracker.torrent.eu.org:451/announce&tr=udp://open.demonii.com:1337/announce&tr=udp://exodus.desync.com:6969/announce&tr=http://tracker2.dler.org:80/announce&tr=http://tracker.dler.com:6969/announce
```

The download only works while at least one seeder is online.
Please keep seeding after your download finishes.

The installer applies the native menu patches and checks all 12,430 required files (21,089,470,607 bytes) against the release manifest.
An extracted folder that contains `data/` and `shaders/` also works.

Use only content you have the right to use.
This project's license does not give you any rights to the game or its assets.

## Install

1. Check that your phone meets the [requirements](#phone-requirements).
2. Enable Developer options and USB debugging. Connect a USB data cable, unlock the phone, and accept the USB debugging prompt.
3. Open the installer. Click **Set up USB tools** if needed, then **Refresh phones**, and select your phone.
4. Paste the path to GTA5Webport.zip or the asset folder. Click **Prepare and install**. Keep the phone connected until the installer says the installation is verified.
5. Click **Open GTA V on phone**.

The installer updates the app without uninstalling it, so your saves are kept.
If a transfer stops, reconnect and run setup again; files that are already correct are not copied again.
See [INSTALL.md](INSTALL.md) for details and offline setup.

## Controls

The game shows Xbox-style touch controls.
Swipe on the right side of the screen to look around.
Hold **MORE**, slide to an item, and release to change the size, opacity, or look speed.

A physical controller works too: built in, USB, or Bluetooth.
It needs no setup and no key-mapping app.
The touch controls hide when you use the controller and come back when you touch the screen.

## Known limitations

- The game has been tested on only two phones. Other phones and GPU drivers may have problems.
- The Windows and Linux installers have not been tested on real Windows or Linux machines yet.
- Some gameplay and graphics bugs remain.
- The APK uses a development package name (`com.algoartist.gta5native.dev`) and debug signing.

## Source

This repository contains the Android app, the native C host, the Rust Vulkan renderer, the input and platform services, and the desktop installer.
It does not contain game assets, game-engine code, or signing keys.

You can build the complete APK yourself from this repository and your own copy of the game files.
The build reads `game.wasm` and the title-screen art from your GTA5Webport.zip or extracted folder.
It generates the engine C code from that `game.wasm` on your computer and checks every generated file against [`native/direct-c/engine-sources.sha256`](native/direct-c/engine-sources.sha256).
The generated code and the APK stay on your computer.
Do not commit or share them.
The build runs on a macOS or Linux computer (Windows through WSL), not on the phone.
[SETUP.md](SETUP.md) is a step-by-step guide from `game.wasm` to a running APK.

Players who do not want to build can use the release APK through the installer.

To build the installer, install [Go 1.23 or later](https://go.dev/) and run:

```sh
cd installer
go build -trimpath -o GTA-V-Installer .
```

## License

Project source is under [the MIT license](LICENSE).
Third-party components keep their own licenses; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

GTA V and related names belong to their owners.
This project is not affiliated with or endorsed by Rockstar Games or Take-Two Interactive.
