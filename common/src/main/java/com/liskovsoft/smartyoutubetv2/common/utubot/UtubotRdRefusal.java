package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.R;

import java.io.IOException;
import java.util.Locale;

/**
 * Why a Real-Debrid stream address is not the film. When the service refuses the request, the stream add-on answers with one of its own
 * short videos under its {@code /videos/} path instead of the file, and the name of that video says why: the account is blocked, its
 * usage limit is reached, the file is still downloading, the download failed, or the add-on holds some other clip there.
 *
 * <p>Every address under that path is one of those clips, whatever its name: playing one is playing a 150 KB notice instead of the film,
 * and caching it or keeping its position would hold the notice for the release. The reason is what the TV shows and logs; the address is
 * never shown or logged, because it can carry the Real-Debrid key.
 *
 * <p>A blocked account and a reached limit end the walk over a film's streams ({@link #stopsAccount}): every further request is refused
 * the same way, so trying the next stream only asks Real-Debrid to refuse again.
 */
public final class UtubotRdRefusal {
    /** The player log event of a refusal: its detail is the reason and never the address */
    public static final String LOG_EVENT = "rd.refused";
    /** The directory of the add-on's own videos: an address under it is never the film */
    private static final String VIDEO_PATH = "/videos/";
    /** The two clips the client recognised before the add-on's whole {@code /videos/} directory does; they stay clips wherever they sit */
    private static final String[] LEGACY_CLIPS = {"downloading_v2", "download_failed_v2"};

    /** What the add-on's clip says; the word is what the player log carries */
    public enum Reason {
        BLOCKED("blocked"),
        LIMIT("limit"),
        DOWNLOADING("downloading"),
        FAILED("failed"),
        OTHER("other");

        private final String mWord;

        Reason(String word) {
            mWord = word;
        }

        /** The word of this reason in the player log */
        public String word() {
            return mWord;
        }
    }

    /** The failure of a film's streams that ended in a refusal of the account; its message holds the reason and nothing else */
    public static final class Refused extends IOException {
        /** Why Real-Debrid refused */
        public final Reason reason;

        public Refused(Reason reason) {
            super("Real-Debrid refused the account (" + reason.word() + ")");
            this.reason = reason;
        }
    }

    private UtubotRdRefusal() {
    }

    /**
     * Why the address is one of the add-on's clips instead of the film, or null when it is a file the player can read. Every address under
     * the add-on's {@code /videos/} path is a clip; its name says which reason it stands for, and a name nobody knows is
     * {@link Reason#OTHER} — still a clip, still not the film.
     */
    @Nullable
    public static Reason of(@Nullable String url) {
        if (url == null) {
            return null;
        }

        String path = pathOf(url.toLowerCase(Locale.US));
        String name = nameOf(path);

        if (path.contains(VIDEO_PATH)) {
            return reasonOf(name);
        }

        for (String legacy : LEGACY_CLIPS) {
            if (name.contains(legacy)) {
                return reasonOf(name);
            }
        }

        return null;
    }

    /** Whether the address is one of the add-on's clips instead of the film */
    public static boolean isClip(@Nullable String url) {
        return of(url) != null;
    }

    /** Whether Real-Debrid refused the account itself: no further stream of the film is tried, each one is refused the same way */
    public static boolean stopsAccount(@Nullable Reason reason) {
        return reason == Reason.BLOCKED || reason == Reason.LIMIT;
    }

    /** The plain message a refusal of the account ends with; 0 for a reason that has none of its own */
    public static int messageRes(@Nullable Reason reason) {
        if (reason == Reason.BLOCKED) {
            return R.string.utubot_rd_blocked;
        }

        return reason == Reason.LIMIT ? R.string.utubot_rd_limit : 0;
    }

    /** The refusal an error carries, also when it is wrapped; null for any other error */
    @Nullable
    public static Reason reasonOf(@Nullable Throwable error) {
        for (Throwable e = error; e != null; e = e.getCause() == e ? null : e.getCause()) {
            if (e instanceof Refused) {
                return ((Refused) e).reason;
            }
        }

        return null;
    }

    /**
     * The player log line of a refusal: the reason only, never the address (it can carry the key) and never the clip's name. Nothing is
     * written when there is no refusal.
     */
    public static void log(@Nullable Reason reason) {
        if (reason != null) {
            UtubotPlayerLog.event(LOG_EVENT, reason.word());
        }
    }

    /** The path of an address: from the first slash after the host to the query or the fragment; the whole address when it has no host */
    private static String pathOf(String lower) {
        int scheme = lower.indexOf("://");
        int start = scheme < 0 ? (lower.startsWith("/") ? 0 : -1) : lower.indexOf('/', scheme + 3);

        if (start < 0) {
            return "/" + lower;
        }

        int end = start;

        while (end < lower.length() && lower.charAt(end) != '?' && lower.charAt(end) != '#') {
            end++;
        }

        return lower.substring(start, end);
    }

    /** The last part of the path: the name of the clip */
    private static String nameOf(String path) {
        int slash = path.lastIndexOf('/');

        return slash < 0 ? path : path.substring(slash + 1);
    }

    /** What the name of the clip says */
    private static Reason reasonOf(String name) {
        if (name.contains("blocked")) {
            return Reason.BLOCKED;
        }

        if (name.contains("limit")) {
            return Reason.LIMIT;
        }

        if (name.contains("downloading")) {
            return Reason.DOWNLOADING;
        }

        return name.contains("failed") ? Reason.FAILED : Reason.OTHER;
    }
}