# Installing GTA V

You need only the phone.
A computer is not necessary.

## Before you start

You need:

- A phone that meets the [phone requirements](README.md#phone-requirements).
- About 24 GB of free storage. The game files need 21.9 GB. Android also needs room for the APK twice while it installs it.
- A Wi-Fi connection. The download is 21.2 GB. The app does not check the type of connection, so turn off mobile data if you have a data limit.
- A charger and some time. The download took about 2.5 hours in our test at 3 to 5 MB/s.

The game has been tested on only two phones: a Samsung Galaxy S24 and one phone with a Snapdragon chip older than the 8 Gen 1.
There is no iOS or desktop version of the game.

## Install the APK

1. On the phone, open [the 1.0.6 release page](https://github.com/AlgoArtist06/Vulkan-GTA-V/releases/tag/v1.0.6) and download `GTA-V.apk`.
2. Open the downloaded file. Android asks if your browser or file manager may install unknown apps. Allow it, and go back.
3. Tap **Install**. This can take a minute, because the APK is about 1.4 GB. The [README](README.md#why-the-apk-is-about-14-gb) explains the size.
4. You can now delete the downloaded APK file to free 1.4 GB.

If you have a computer with ADB, you can also run `adb install -r GTA-V.apk`.

## First start

1. Open GTA V.
2. The app checks the free storage and starts the download. The green line at the bottom shows the progress, with the speed and the time left.
3. Keep the app open and the phone connected to the charger.
4. When the download is complete, the app installs the game files and starts the game.

You can close the app during the download.
When you open it again, it checks the part that is already there and continues.
Pieces that are damaged are downloaded again.

The app stores the game files in this folder:

```text
/sdcard/Android/obb/com.algoartist.gta5native.dev/
```

## Update from an earlier release

Install the new APK over the old app.
Do not uninstall the old app first: Android then deletes your saves and the game files.

If a desktop installer copied the game files to the phone, the app uses them and does not download them again.
You do not need the desktop installer any more.

## If something stops

- **Not enough free storage:** the message says how much is missing. Free that much space, then tap **Retry**. Do not delete the game folder or your saves.
- **The download does not start or is very slow:** check the Wi-Fi connection. The download needs at least one person who shares the file. Leave the app open, or try again later. Some networks block BitTorrent.
- **"The game files belong to an earlier installation":** install the same APK again over the app. This repairs the access to the files.
- **"App not installed":** there is not enough free storage for the APK, or another copy of the app with a different signature is installed. Back up your saves before you remove that copy.
- **The game closes after the loading screen:** the GPU driver probably has no Vulkan 1.3. See [Supported chips](README.md#supported-chips).
- **Something else:** [open an issue](https://github.com/AlgoArtist06/Vulkan-GTA-V/issues) with your phone model, the Android version and the error text. Remove personal information first.

Keep your own backup of important saves.
