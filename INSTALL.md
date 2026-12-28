# Installing GTA V

You need only the phone.
A computer is not necessary.

## Before you start

You need:

- A phone that meets the [phone requirements](README.md#phone-requirements).
- About 24 GB of free storage: 21.9 GB for the game files and about 2 GB for the app. The game files are stored only once. The game reads them directly from the downloaded file and does not unpack a second copy.
- A Wi-Fi connection. The download is 21.2 GB. The app does not check the type of connection, so turn off mobile data if you have a data limit.
- A charger and some time. The download took 2 hours and 20 minutes in our test, including three interruptions.

The game has been tested on only two phones: a Samsung Galaxy S24 and one phone with a Snapdragon chip older than the 8 Gen 1.
There is no iOS or desktop version of the game.

## Install the APK

1. On the phone, open [the 1.0.6 release page](https://github.com/AlgoArtist06/Vulkan-GTA-V/releases/tag/v1.0.6) and download `GTA-V.apk`.
2. Open the downloaded file. Android asks if your browser or file manager may install unknown apps. Allow it, and go back.
3. Tap **Install**. This can take a minute, because the APK is about 1.4 GB. The [README](README.md#why-the-apk-is-about-14-gb) explains the size.
4. Delete the downloaded APK file. You do not need it any more, and this frees 1.4 GB.

If you have a computer with ADB, you can also run `adb install -r GTA-V.apk`.

## First start

1. Open GTA V.
2. The app checks the free storage and starts the download. The green line at the bottom shows the progress, with the speed and the time left.
3. Keep the app open and the phone connected to the charger until the download is complete.
4. The app then installs the game files and shows **Choose Story Mode or Sandbox Mode to continue**. Tap one of them. The game does not start until you choose.
5. If you choose **Sandbox Mode**, also choose a map.

The app downloads the game files only once.
At later starts, you only choose the mode.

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

After most errors, the app tries again by itself after 15 seconds.
Tap **Retry** to try again at once.

- **"Not enough free storage":** the message says how much is missing. Free that much space. The app continues by itself when there is enough. Do not delete the game folder or your saves.
- **"Waiting for a connection: check the phone's internet":** the app has not found anyone who shares the file for 30 seconds. Check the Wi-Fi connection and leave the app open. Some networks block BitTorrent, so try a different network if this message stays.
- **The download is very slow:** the speed depends on how many people share the file. Leave the app open, or continue later.
- **"No progress for ... s":** the game stopped loading. If the message says that the phone is low on memory, close other apps. If the loading does not continue, close the game and open it again.
- **"The game files belong to an earlier installation":** install the same APK again over the app. This repairs the access to the files.
- **"App not installed":** there is not enough free storage for the APK, or another copy of the app with a different signature is installed. Back up your saves before you remove that copy.
- **The game closes after the loading screen:** the GPU driver probably has no Vulkan 1.3. See [Supported chips](README.md#supported-chips).
- **Something else:** [open an issue](https://github.com/AlgoArtist06/Vulkan-GTA-V/issues) with your phone model, the Android version and the error text. Remove personal information first.

Keep your own backup of important saves.
