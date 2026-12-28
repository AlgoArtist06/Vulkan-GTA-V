package com.algoartist.gta5native;

import java.io.File;
import java.io.IOException;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.atomic.AtomicLong;
import org.libtorrent4j.AddTorrentParams;
import org.libtorrent4j.AlertListener;
import org.libtorrent4j.SessionManager;
import org.libtorrent4j.SessionParams;
import org.libtorrent4j.SettingsPack;
import org.libtorrent4j.Sha1Hash;
import org.libtorrent4j.TcpEndpoint;
import org.libtorrent4j.TorrentFlags;
import org.libtorrent4j.TorrentHandle;
import org.libtorrent4j.TorrentStatus;
import org.libtorrent4j.Vectors;
import org.libtorrent4j.alerts.Alert;
import org.libtorrent4j.alerts.AlertType;
import org.libtorrent4j.swig.add_torrent_params;
import org.libtorrent4j.swig.error_code;

/**
 * Downloads one torrent into a folder. libtorrent checks every 4 MB piece against the torrent and fetches a damaged
 * one again; after a restart it checks what is already there and continues.
 */
final class TorrentDownloader {
    private static final long SECOND = 1_000_000_000L;

    private TorrentDownloader() {}

    /** Reads a torrent file with its trackers: a TorrentInfo of libtorrent 2.1 leaves them out. */
    static AddTorrentParams load(byte[] torrent) throws IOException {
        error_code error = new error_code();
        AddTorrentParams params = new AddTorrentParams(add_torrent_params.load_torrent_buffer(Vectors.bytes2byte_vector(torrent), error));
        if (error.failed()) throw new IOException("The torrent file is damaged: " + error.message());
        return params;
    }

    static void download(AddTorrentParams params, File folder, List<TcpEndpoint> peers, GameInstaller.Status listener) throws Exception {
        // Read now: the library frees it with params.
        Sha1Hash hash = params.getTorrentInfo().infoHash();
        AtomicLong damagedAt = new AtomicLong(System.nanoTime() - 60 * SECOND);
        SessionManager session = new SessionManager();
        session.addListener(new AlertListener() {
            @Override public int[] types() { return new int[] { AlertType.HASH_FAILED.swig() }; }
            @Override public void alert(Alert<?> alert) { damagedAt.set(System.nanoTime()); }
        });
        try {
            SessionParams settings = new SessionParams(SettingsPack.defaultSettings());
            // The default maps the file into memory and replaces the process's SIGBUS and SIGSEGV handlers, which
            // the Java runtime and the engine need: it crashed at random.
            settings.setPosixDiskIO();
            session.start(settings);
            params.setSavePath(folder.getAbsolutePath());
            params.setFlags(TorrentFlags.AUTO_MANAGED.or_(TorrentFlags.UPDATE_SUBSCRIBE));
            if (peers != null) params.peers(peers);
            session.swig().async_add_torrent(params.swig());
            long started = System.nanoTime(), connectedAt = started;
            for (TorrentHandle handle = null; ; Thread.sleep(500)) {
                long now = System.nanoTime();
                if (handle == null || !handle.isValid()) {
                    handle = session.find(hash);
                    if (now - started > 30 * SECOND && handle == null) throw new IOException("The download did not start");
                    continue;
                }
                TorrentStatus status = handle.status();
                if (status.errorCode() != null && status.errorCode().isError())
                    throw new IOException("The download stopped: " + status.errorCode().getMessage());
                if (status.isFinished()) return;
                if (status.numPeers() > 0) connectedAt = now;
                double fraction = status.total() > 0 ? Math.min(1, status.totalDone() / (double) status.total()) : 0;
                boolean checking = status.state() == TorrentStatus.State.CHECKING_FILES
                        || status.state() == TorrentStatus.State.CHECKING_RESUME_DATA;
                listener.update(100 * (checking ? status.progress() : fraction), checking ? "Checking the downloaded part"
                        : now - connectedAt > 30 * SECOND ? "Waiting for a connection: check the phone's internet"
                        : describe(status.totalDone(), status.total(), status.downloadPayloadRate())
                                + (now - damagedAt.get() < 5 * SECOND ? " - repeating a damaged piece" : ""));
            }
        } finally {
            // Closing the session sometimes waits forever inside the library. The files are written by now: go on.
            Thread close = new Thread(session::stop, "torrent-close");
            close.setDaemon(true);
            close.start();
            close.join(10_000);
        }
    }

    static String describe(long done, long total, int rate) {
        String text = String.format(Locale.ROOT, "Downloading the game: %.2f of %.1f GB", done / 1e9, total / 1e9);
        if (rate < 10_000) return text + " - connecting";
        long minutes = (total - done) / rate / 60;
        return text + String.format(Locale.ROOT, " - %.1f MB/s - ", rate / 1e6)
                + (minutes < 1 ? "less than a minute left" : minutes < 60 ? minutes + " min left"
                        : String.format(Locale.ROOT, "%d h %02d min left", minutes / 60, minutes % 60));
    }
}
