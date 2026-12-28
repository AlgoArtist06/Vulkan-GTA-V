package com.algoartist.gta5native;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicReference;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipInputStream;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import org.libtorrent4j.AddTorrentParams;
import org.libtorrent4j.TorrentInfo;

/**
 * Puts the game files in place. The engine reads data/ straight out of the downloaded archive
 * (native/platform/src/archive.rs), so only the shaders and the few patched files are unpacked and the phone
 * needs room for one copy of the game.
 */
final class GameInstaller {
    /** The engine looks for this name beside data/ (ARCHIVE_NAME in native/platform). */
    static final String ARCHIVE = "GTA5Webport.zip";
    private static final String STAMP = "installed.txt";
    private static final long SPARE_BYTES = 512L << 20;

    /** Progress of the current step, 0 to 100. */
    interface Status {
        void update(double pct, String label);
    }

    interface Storage {
        long free(File directory);
        /** Bytes a file really occupies: a partial download has its full length from the start. */
        long allocated(File file);
    }

    static final class NoSpaceException extends IOException {
        final long needed;

        NoSpaceException(long needed, long free) {
            super(String.format(Locale.ROOT, "Not enough free storage: %.1f GB needed, %.1f GB free. Free up %.1f GB to continue.",
                    needed / 1e9, free / 1e9, Math.max(0.1, (needed - free) / 1e9)));
            this.needed = needed;
        }
    }

    private record Asset(String path, long bytes, String sha256) {}

    /** Files whose checksum matched in this process: a retry does not read them again. */
    private static final Set<String> verified = ConcurrentHashMap.newKeySet();

    private GameInstaller() {}

    static void install(File root, String manifestJson, byte[] patchZip, byte[] torrent, Storage storage, Status status)
            throws Exception {
        List<Asset> assets = parseManifest(manifestJson);
        String version = hex(sha256().digest(manifestJson.getBytes(StandardCharsets.UTF_8)));
        File archive = new File(root, ARCHIVE);
        if (installed(root, archive, assets, version)) return;

        if (!root.isDirectory() && !root.mkdirs()) throw new IOException("Cannot create " + root);
        for (File folder : new File[] { root, new File(root, "data"), new File(root, "shaders") }) {
            // Android gives the folder to the app when it installs the app; one put back later still has the old owner.
            if (folder.exists() && !(folder.canExecute() && folder.canWrite()))
                throw new IOException("The game files belong to an earlier installation. Install this app again to repair them.");
        }
        List<Asset> missing = check(root, assets, status);
        if (missing.isEmpty()) {
            stamp(root, version, 0);
            return;
        }

        status.update(0, "Preparing the download");
        AddTorrentParams params = TorrentDownloader.load(torrent);
        TorrentInfo info = params.getTorrentInfo();
        if (!info.isValid() || info.numFiles() != 1 || !info.name().equals(ARCHIVE)) throw new IOException("The torrent file is damaged");
        long archiveBytes = info.totalSize(), unpacked = 0;
        for (Asset asset : missing) if (!inArchive(asset)) unpacked += asset.bytes;
        long needed = archiveBytes - (archive.isFile() ? storage.allocated(archive) : 0) + unpacked + SPARE_BYTES;
        long free = storage.free(root);
        if (free < needed) throw new NoSpaceException(needed, free);
        TorrentDownloader.download(params, root, null, status);
        unpack(root, archive, missing, patchZip, status);
        stamp(root, version, archiveBytes);
    }

    /** Small and quick: runs at every start. The checksums were compared when the stamp was written. */
    private static boolean installed(File root, File archive, List<Asset> assets, String version) throws IOException {
        File file = new File(root, STAMP);
        if (!file.canRead()) return false;
        String[] stamp = new String(Files.readAllBytes(file.toPath()), StandardCharsets.UTF_8).split("\n");
        if (stamp.length != 2 || !stamp[0].equals(version)) return false;
        boolean archived = !stamp[1].equals("0") && stamp[1].equals(Long.toString(archive.length()));
        for (Asset asset : assets) {
            File own = new File(root, asset.path);
            if (own.isFile() ? own.length() != asset.bytes : !(archived && inArchive(asset))) return false;
        }
        return true;
    }

    private static void stamp(File root, String version, long archiveBytes) throws IOException {
        Path file = root.toPath().resolve(STAMP);
        Files.deleteIfExists(file); // It may belong to an earlier installation.
        Files.write(file, (version + "\n" + archiveBytes).getBytes(StandardCharsets.UTF_8));
    }

    /** The engine reads the game data in place; it needs its file list and the shaders as files. */
    private static boolean inArchive(Asset asset) {
        return asset.path.startsWith("data/") && !asset.path.equals("data/manifest.json");
    }

    private static List<Asset> parseManifest(String json) throws IOException {
        try {
            JSONArray files = new JSONObject(json).getJSONArray("files");
            List<Asset> assets = new ArrayList<>(files.length());
            for (int i = 0; i < files.length(); i++) {
                JSONObject file = files.getJSONObject(i);
                assets.add(new Asset(file.getString("path"), file.getLong("bytes"), file.getString("sha256")));
            }
            return assets;
        } catch (JSONException error) {
            throw new IOException("The list of game files is damaged", error);
        }
    }

    /** The files that are absent or whose checksum differs. */
    private static List<Asset> check(File root, List<Asset> assets, Status status) throws Exception {
        List<Asset> missing = new ArrayList<>(), present = new ArrayList<>();
        long total = 0;
        for (Asset asset : assets) {
            File file = new File(root, asset.path);
            if (!file.isFile() || file.length() != asset.bytes) missing.add(asset);
            else if (!verified.contains(asset.path)) { present.add(asset); total += asset.bytes; }
        }
        long all = Math.max(1, total);
        AtomicInteger next = new AtomicInteger();
        AtomicLong done = new AtomicLong();
        AtomicReference<Exception> failure = new AtomicReference<>();
        Thread[] workers = new Thread[4];
        for (int i = 0; i < workers.length; i++) {
            workers[i] = new Thread(() -> {
                try {
                    byte[] buffer = new byte[1 << 20];
                    for (int at; failure.get() == null && (at = next.getAndIncrement()) < present.size(); ) {
                        Asset asset = present.get(at);
                        MessageDigest digest = sha256();
                        try (InputStream in = new FileInputStream(new File(root, asset.path))) {
                            for (int n; (n = in.read(buffer)) > 0; done.addAndGet(n)) {
                                if (Thread.interrupted()) throw new InterruptedException();
                                digest.update(buffer, 0, n);
                            }
                        }
                        if (hex(digest.digest()).equals(asset.sha256)) verified.add(asset.path);
                    }
                } catch (Exception error) {
                    failure.compareAndSet(null, error);
                }
            }, "game-check-" + i);
            workers[i].start();
        }
        try {
            for (Thread worker : workers) {
                while (worker.isAlive()) {
                    if (total > 0) status.update(100.0 * done.get() / all, "Checking the game files");
                    worker.join(200);
                }
            }
        } catch (InterruptedException stop) {
            for (Thread worker : workers) worker.interrupt();
            throw stop;
        }
        if (failure.get() != null) throw failure.get();
        for (Asset asset : present) if (!verified.contains(asset.path)) missing.add(asset);
        return missing;
    }

    private static void unpack(File root, File archive, List<Asset> missing, byte[] patchZip, Status status) throws Exception {
        Map<String, byte[]> patches = new HashMap<>();
        try (ZipInputStream in = new ZipInputStream(new ByteArrayInputStream(patchZip))) {
            for (ZipEntry entry; (entry = in.getNextEntry()) != null; ) patches.put(entry.getName(), readAll(in));
        }
        try (ZipFile zip = new ZipFile(archive)) {
            String prefix = null;
            for (ZipEntry entry : Collections.list(zip.entries()))
                if (entry.getName().endsWith("/data/manifest.json") || entry.getName().equals("data/manifest.json"))
                    prefix = entry.getName().substring(0, entry.getName().length() - "data/manifest.json".length());
            if (prefix == null) throw new IOException("The archive holds no game data");
            int done = 0;
            for (Asset asset : missing) {
                if (Thread.interrupted()) throw new InterruptedException();
                status.update(100.0 * done++ / missing.size(), "Installing the game files");
                File file = new File(root, asset.path);
                byte[] patch = patches.get(asset.path);
                if (patch != null) {
                    write(file, new ByteArrayInputStream(patch), asset);
                    continue;
                }
                ZipEntry entry = zip.getEntry(prefix + asset.path);
                if (entry == null && asset.path.startsWith("shaders/")) entry = zip.getEntry(prefix + "b/8b0b5899ed/" + asset.path);
                if (entry == null || entry.getSize() != asset.bytes) throw new IOException("Not in the archive: " + asset.path);
                if (!inArchive(asset)) {
                    write(file, zip.getInputStream(entry), asset);
                } else if (entry.getMethod() != ZipEntry.STORED) {
                    throw new IOException("Compressed in the archive: " + asset.path);
                } else if (file.exists() && !file.delete()) {
                    // The engine prefers a file of its own, and this one is damaged.
                    throw new IOException("Cannot delete the damaged file " + file);
                }
            }
        }
    }

    private static void write(File file, InputStream source, Asset asset) throws IOException {
        File parent = file.getParentFile();
        if (!parent.isDirectory() && !parent.mkdirs()) throw new IOException("Cannot create " + parent);
        MessageDigest digest = sha256();
        try (InputStream in = source; OutputStream out = new FileOutputStream(file)) {
            byte[] buffer = new byte[1 << 16];
            for (int n; (n = in.read(buffer)) > 0; ) {
                out.write(buffer, 0, n);
                digest.update(buffer, 0, n);
            }
        }
        if (!hex(digest.digest()).equals(asset.sha256)) {
            file.delete();
            throw new IOException("Wrong checksum: " + asset.path);
        }
    }

    /** InputStream.readAllBytes needs Android 13. */
    static byte[] readAll(InputStream in) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buffer = new byte[1 << 16];
        for (int n; (n = in.read(buffer)) > 0; ) out.write(buffer, 0, n);
        return out.toByteArray();
    }

    private static MessageDigest sha256() {
        try {
            return MessageDigest.getInstance("SHA-256");
        } catch (NoSuchAlgorithmException impossible) {
            throw new AssertionError(impossible);
        }
    }

    private static String hex(byte[] digest) {
        StringBuilder out = new StringBuilder(64);
        for (byte b : digest) out.append(Character.forDigit((b >> 4) & 15, 16)).append(Character.forDigit(b & 15, 16));
        return out.toString();
    }
}
