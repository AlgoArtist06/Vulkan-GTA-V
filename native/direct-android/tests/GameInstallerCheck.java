package com.algoartist.gta5native;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.security.MessageDigest;
import java.util.*;
import java.util.zip.*;
import org.libtorrent4j.*;

/**
 * Installs a small game over a real torrent from two local peers, one of which sends damaged data.
 * Run on a computer, with org.json, libtorrent4j and libtorrent4j-macos (or -linux) of the version in
 * app/build.gradle on the class path and the last one's library folder in java.library.path.
 */
public final class GameInstallerCheck {
    private static final List<String> labels = new ArrayList<>();
    private static final Map<String, byte[]> game = new LinkedHashMap<>();
    private static byte[] patchZip, torrent;
    private static String manifest;
    private static long free = 1L << 40;
    /** Every run has its own torrent: the library also looks for peers in the local network. */
    private static final long RUN = System.nanoTime();

    private static byte[] random(int seed, int size) {
        byte[] bytes = new byte[size];
        new Random(RUN + seed).nextBytes(bytes);
        return bytes;
    }

    private static void entry(ZipOutputStream zip, String name, byte[] data) throws IOException {
        ZipEntry entry = new ZipEntry(name);
        CRC32 crc = new CRC32();
        crc.update(data);
        entry.setCrc(crc.getValue());
        entry.setSize(data.length);
        entry.setCompressedSize(data.length);
        zip.putNextEntry(entry);
        zip.write(data);
        zip.closeEntry();
    }

    /** By hand: the library's builder replaces the signal handlers of the Java runtime, which then crashes at random. */
    private static byte[] torrentOf(Path file) throws Exception {
        byte[] data = Files.readAllBytes(file);
        int piece = 16 << 10, pieces = (data.length + piece - 1) / piece;
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        out.write(("d4:infod6:lengthi" + data.length + "e4:name" + GameInstaller.ARCHIVE.length() + ":" + GameInstaller.ARCHIVE
                + "12:piece lengthi" + piece + "e6:pieces" + 20 * pieces + ":").getBytes());
        for (int at = 0; at < data.length; at += piece)
            out.write(MessageDigest.getInstance("SHA-1").digest(Arrays.copyOfRange(data, at, Math.min(data.length, at + piece))));
        out.write("ee".getBytes());
        return out.toByteArray();
    }

    /** Shares the archive in a folder on one address of this computer. */
    private static TcpEndpoint seed(String address, Path folder) throws Exception {
        int port;
        try (var probe = new java.net.ServerSocket(0)) { port = probe.getLocalPort(); }
        SettingsPack pack = SettingsPack.defaultSettings();
        pack.listenInterfaces((address.contains(":") ? "[" + address + "]" : address) + ":" + port);
        SessionManager session = new SessionManager();
        SessionParams settings = new SessionParams(pack);
        settings.setPosixDiskIO();
        session.start(settings);
        TorrentInfo info = new TorrentInfo(torrent);
        AddTorrentParams params = new AddTorrentParams();
        params.setTorrentInfo(info);
        params.setSavePath(folder.toString());
        session.swig().async_add_torrent(params.swig());
        for (int i = 0; i < 100; i++, Thread.sleep(100)) {
            TorrentHandle handle = session.find(info.infoHash());
            if (handle != null && handle.isValid() && handle.status().isSeeding()) return new TcpEndpoint(address, port);
        }
        throw new IllegalStateException("the local seed did not start");
    }

    private static void install(File root) throws Exception {
        labels.clear();
        GameInstaller.install(root, manifest, patchZip, torrent, new GameInstaller.Storage() {
            @Override public long free(File directory) { return free; }
            @Override public long allocated(File file) { return 0; }
        }, (pct, label) -> {
            check(pct >= 0 && pct <= 100, "progress " + pct);
            synchronized (labels) { labels.add(label); }
        });
    }

    private static boolean said(String text) { return labels.stream().anyMatch(label -> label.contains(text)); }

    private static void check(boolean good, String what) {
        if (!good) throw new AssertionError(what + "; labels " + new LinkedHashSet<>(labels));
    }

    private static void forgetChecksums() throws Exception {
        var field = GameInstaller.class.getDeclaredField("verified");
        field.setAccessible(true);
        ((Set<?>) field.get(null)).clear();
    }

    public static void main(String[] args) throws Exception {
        Path home = Files.createTempDirectory("gta5-install-check");
        Path good = Files.createDirectories(home.resolve("good")), bad = Files.createDirectories(home.resolve("bad"));
        String patched = "data/common/ui.xml", big = "data/x64/big.rpf", shader = "shaders/pack0.bin";
        game.put("data/manifest.json", "{}".getBytes());
        game.put(big, random(1, 24 << 20));
        game.put(patched, "stock".getBytes());
        game.put(shader, random(2, 300_000));
        Path zipFile = good.resolve(GameInstaller.ARCHIVE);
        try (ZipOutputStream zip = new ZipOutputStream(Files.newOutputStream(zipFile))) {
            zip.setMethod(ZipOutputStream.STORED);
            for (var file : game.entrySet())
                entry(zip, "mirror/site/" + file.getKey().replace("shaders/", "b/8b0b5899ed/shaders/"), file.getValue());
        }
        game.put(patched, "patch".getBytes());
        ByteArrayOutputStream patches = new ByteArrayOutputStream();
        try (ZipOutputStream zip = new ZipOutputStream(patches)) {
            zip.setMethod(ZipOutputStream.STORED);
            entry(zip, patched, game.get(patched));
        }
        patchZip = patches.toByteArray();
        StringBuilder list = new StringBuilder("{\"files\":[");
        for (var file : game.entrySet())
            list.append(list.length() > 10 ? "," : "").append("{\"path\":\"").append(file.getKey()).append("\",\"bytes\":").append(file.getValue().length)
                    .append(",\"sha256\":\"").append(HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(file.getValue()))).append("\"}");
        manifest = list.append("]}").toString();
        torrent = torrentOf(zipFile);
        Files.copy(zipFile, bad.resolve(GameInstaller.ARCHIVE));
        // libtorrent connects to an address once, so the two peers have two.
        List<TcpEndpoint> peers = List.of(seed("127.0.0.1", bad), seed("::1", good));
        try (RandomAccessFile file = new RandomAccessFile(bad.resolve(GameInstaller.ARCHIVE).toFile(), "rw")) {
            file.write(random(3, (int) file.length()));
        }

        AddTorrentParams tracked = TorrentDownloader.load(new String(torrent, StandardCharsets.ISO_8859_1).replaceFirst("^d", "d8:announce16:http://127.0.0.1").getBytes(StandardCharsets.ISO_8859_1));
        check(tracked.getTrackers().equals(List.of("http://127.0.0.1")), "the trackers of the torrent file: " + tracked.getTrackers());
        System.out.println("PASS trackers");

        // The download itself repeats the pieces the damaged peer sent.
        File root = home.resolve("obb").toFile();
        check(root.mkdirs(), "create the folder");
        Set<String> steps = new LinkedHashSet<>();
        TorrentDownloader.download(TorrentDownloader.load(torrent), root, peers, (pct, label) -> steps.add(label));
        File archive = new File(root, GameInstaller.ARCHIVE);
        check(Files.mismatch(archive.toPath(), zipFile) == -1, "downloaded archive equals the source");
        check(steps.stream().anyMatch(label -> label.contains("repeating a damaged piece")), "no damaged piece was seen: " + steps);
        System.out.println("PASS download with a damaged peer");

        // A finished download is checked, not fetched again, and only what the engine needs as files is unpacked.
        install(root);
        check(Files.mismatch(archive.toPath(), zipFile) == -1, "the archive stays");
        check(!new File(root, big).exists(), "game data is not copied out of the archive");
        for (String path : List.of(patched, shader, "data/manifest.json"))
            check(Arrays.equals(Files.readAllBytes(root.toPath().resolve(path)), game.get(path)), path);
        install(root);
        check(labels.isEmpty(), "an installed game starts at once");
        System.out.println("PASS install from the archive, then start without checks");

        check(new File(root, shader).delete(), "delete a shader");
        free = 1000;
        try {
            install(root);
            check(false, "installed without room");
        } catch (GameInstaller.NoSpaceException error) {
            check(error.getMessage().startsWith("Not enough free storage"), error.getMessage());
        }
        free = 1L << 40;
        install(root);
        check(new File(root, shader).isFile(), "the shader is back");
        System.out.println("PASS no room, then a retry");

        // Files copied by the computer installer are used as they are.
        File loose = home.resolve("loose").toFile();
        for (var file : game.entrySet()) {
            Path path = loose.toPath().resolve(file.getKey());
            Files.createDirectories(path.getParent());
            Files.write(path, file.getValue());
        }
        forgetChecksums();
        install(loose);
        check(said("Checking the game files") && !new File(loose, GameInstaller.ARCHIVE).exists(), "no download");
        install(loose);
        check(labels.isEmpty(), "checked once only");
        check(new File(loose, "installed.txt").setReadable(false), "a mark of another owner");
        install(loose);
        install(loose);
        check(labels.isEmpty(), "marked again");
        System.out.println("PASS files from the computer installer");

        // A damaged one gives way to the archive.
        Files.write(loose.toPath().resolve(big), random(4, 24 << 20));
        check(new File(loose, "installed.txt").delete(), "forget the installation");
        Files.copy(zipFile, loose.toPath().resolve(GameInstaller.ARCHIVE));
        forgetChecksums();
        install(loose);
        check(!new File(loose, big).exists(), "the damaged file is gone");
        install(loose);
        check(labels.isEmpty(), "installed");
        System.out.println("PASS a damaged file is read from the archive");

        check(new File(loose, "installed.txt").delete() && new File(loose, "data").setExecutable(false), "lock the folder");
        try {
            install(loose);
            check(false, "installed into a locked folder");
        } catch (IOException error) {
            check(error.getMessage().contains("earlier installation"), error.getMessage());
        }
        new File(loose, "data").setExecutable(true);
        System.out.println("PASS a folder of an earlier installation");

        check(TorrentDownloader.describe(2_000_000_000L, 21_193_445_535L, 8_000_000).equals("Downloading the game: 2.00 of 21.2 GB - 8.0 MB/s - 39 min left"), "label");
        try (var files = Files.walk(home)) { files.sorted(Comparator.reverseOrder()).forEach(path -> path.toFile().delete()); }
        System.out.println("ALL PASS");
        System.out.flush();
        Runtime.getRuntime().halt(0);
    }
}
