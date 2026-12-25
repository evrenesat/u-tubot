package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import androidx.annotation.Nullable;

import com.google.android.exoplayer2.C;
import com.google.android.exoplayer2.text.Cue;
import com.google.android.exoplayer2.text.TextOutput;
import com.liskovsoft.sharedutils.mylogger.Log;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ClientCaptionTrack;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.VideoMeta;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.LongSupplier;

import io.reactivex.Observable;
import io.reactivex.android.schedulers.AndroidSchedulers;
import io.reactivex.schedulers.Schedulers;

/**
 * A film's own subtitle track, read as the film plays (a background pass over the cues the player
 * renders) and uploaded to the backend as WebVTT, so a film's cut builds from it when the add-on
 * subtitles do not fit the stream's timing (issue 298).
 *
 * <p>This fork of ExoPlayer gives the app only the cues it renders, and its {@link Cue} carries no
 * timing of its own, so each cue's time is the player position when its batch arrived. The file is
 * a direct stream the player already decodes, so its embedded subtitle track flows through the same
 * {@link TextOutput} the on-screen subtitles use: nothing extra is fetched.
 *
 * <p>When the add-on subtitles do not fit, the cut is refused on the TV. The film's track fills that
 * gap: once enough of it has been read it is uploaded to the backend (which uses it before asking the
 * add-on again), and the cut is requested again.
 */
public final class UtubotFilmCaptions {
    private static final String TAG = UtubotFilmCaptions.class.getSimpleName();

    /** A film's cut needs a track that covers the stream, not a partial one */
    private static final int MIN_CUES = 5;

    /** A cue's length when the next one has not arrived yet, so the last cue still ends */
    private static final long DEFAULT_CUE_MS = 3000L;

    /** The most a cue runs: a batch farther than this away leaves the cue at its default length */
    private static final long MAX_CUE_MS = 10000L;

    private static final Map<String, Session> SESSIONS = new ConcurrentHashMap<>();

    /**
     * A film whose cut was refused before it played: the preset to rebuild once its track is read. The
     * cut is often refused on the details screen, before the reader exists, so the flag is kept until
     * the film plays and the reader is created (see {@link #getOrCreate}).
     */
    private static final Map<String, String> PENDING = new ConcurrentHashMap<>();

    private UtubotFilmCaptions() {
    }

    //region Reading the film's track while it plays

    /**
     * A film just started: (re)start reading its own subtitle track. Called once per play, before the
     * first cue can arrive.
     */
    public static Session getOrCreate(UtubotFilmPlay film, Context context, @Nullable VideoMeta meta) {
        // A refusal that came before playback is handed to the reader here, so the cut rebuilds once the
        // track it has been reading is enough.
        String presetId = PENDING.remove(film.videoId());
        return SESSIONS.computeIfAbsent(film.videoId(), key -> new Session(film, context, meta, presetId));
    }

    /**
     * The cues the player is rendering now: each is stored with the player position of its batch,
     * since the fork's {@link Cue} has no timing of its own.
     */
    public static void onCues(UtubotFilmPlay film, List<Cue> cues) {
        Session session = SESSIONS.get(film.videoId());
        if (session != null) {
            session.onCues(cues);
        }
    }

    /**
     * The player moved to this position: the next batch's cues are timed from it.
     */
    public static void setPosition(UtubotFilmPlay film, long positionMs) {
        Session session = SESSIONS.get(film.videoId());
        if (session != null && positionMs >= 0) {
            session.setPosition(positionMs);
        }
    }

    /**
     * The film's cut was refused because the add-on subtitles do not fit: mark it, and upload the
     * track already read (when there is enough of it) so the cut can be built from the film itself.
     */
    public static void onFilmCutNeedsCaptions(UtubotFilmPlay film, String presetId) {
        PENDING.put(film.videoId(), presetId);
        Session session = SESSIONS.get(film.videoId());
        if (session != null) {
            session.needsCaptions = true;
            session.presetId = presetId;
            session.uploadIfNeeded();
        }
    }

    /**
     * The cues of the film read so far, as the screen state's lines (the start in seconds); empty when the film has no reader
     */
    public static List<UtubotScreenState.Line> subtitleLines(String filmVideoId) {
        Session session = SESSIONS.get(filmVideoId);
        return session != null ? session.lines() : Collections.<UtubotScreenState.Line>emptyList();
    }

    /**
     * The film stopped: drop its track so the next play reads it fresh.
     */
    public static void onFilmStopped(String filmVideoId) {
        SESSIONS.remove(filmVideoId);
        PENDING.remove(filmVideoId);
    }

    //endregion

    //region Pure: cues to WebVTT

    /** One cue and the player position its batch arrived at (its start time) */
    public static final class CueEntry {
        public final Cue cue;
        public final long startMs;

        CueEntry(Cue cue, long startMs) {
            this.cue = cue;
            this.startMs = startMs;
        }
    }

    /**
     * The accumulated cues as WebVTT, the format the backend reads for a client upload. Each cue's
     * times are derived from the player positions of its batch and the next: the start is the batch
     * position, the end the next cue's start (or {@link #DEFAULT_CUE_MS} when the next is too close or
     * there is no next).
     */
    public static String vtt(List<CueEntry> entries) {
        StringBuilder out = new StringBuilder("WEBVTT\n\n");

        for (int i = 0; i < entries.size(); i++) {
            CueEntry entry = entries.get(i);
            long start = Math.max(0, entry.startMs);
            long end = start + DEFAULT_CUE_MS;

            if (i + 1 < entries.size()) {
                long next = Math.max(0, entries.get(i + 1).startMs);
                // The next batch arrived within a cue's life: the cue ends where the next one starts.
                // It is farther away than a cue can run: give it a default length instead of a gap.
                if (next <= start + MAX_CUE_MS) {
                    end = next;
                }
            }

            out.append(formatTime(start)).append(" --> ").append(formatTime(end)).append('\n');
            String text = entry.cue.text == null ? "" : entry.cue.text.toString();
            out.append(text.replace("-->", "->")).append("\n\n");
        }

        return out.toString();
    }

    /**
     * True when the film's cut was refused because its subtitles do not fit the stream: the add-on has
     * none that fits, so the film's own track is the fallback. Matches the backend's plain-word
     * refusal ("No subtitle file fits this stream.", "No subtitles were found...").
     */
    public static boolean subtitlesDoNotFit(@Nullable String error) {
        if (error == null || error.isEmpty()) {
            return false;
        }

        String text = error.toLowerCase(Locale.ROOT);
        return text.contains("no subtitle")
                || (text.contains("subtitle") && text.contains("fit"));
    }

    static String formatTime(long ms) {
        long total = Math.max(0, ms);
        return String.format(Locale.US, "%02d:%02d:%02d.%03d",
                total / 3600000, (total / 60000) % 60, (total / 1000) % 60, total % 1000);
    }

    //endregion

    //region The per-film reader

    public static final class Session implements TextOutput {
        private final UtubotFilmPlay film;
        private final Context mContext;
        private final @Nullable VideoMeta mMeta;
        private final List<CueEntry> entries = new ArrayList<>();
        private final AtomicLong positionMs = new AtomicLong(C.TIME_UNSET);
        private LongSupplier positionProvider;
        private boolean needsCaptions;
        private String presetId;
        private volatile boolean uploading;
        private UtubotFilmSubtitleText.Reader mCase;

        Session(UtubotFilmPlay film, Context context, @Nullable VideoMeta meta, @Nullable String presetId) {
            this.film = film;
            this.mContext = context;
            this.mMeta = meta;
            this.presetId = presetId;
            this.needsCaptions = presetId != null;
        }

        @Override
        public void onCues(List<Cue> newCues) {
            long position = positionProvider != null ? positionProvider.getAsLong() : positionMs.get();
            mCase = UtubotFilmSubtitleText.reader(mCase);

            synchronized (entries) {
                for (Cue cue : mCase.cues(newCues)) {
                    String text = cue.text == null ? "" : cue.text.toString().trim();
                    if (text.isEmpty()) {
                        continue;
                    }

                    long start = position == C.TIME_UNSET ? 0 : position;
                    if (hasEntry(start, text)) {
                        continue;
                    }

                    entries.add(new CueEntry(cue, start));
                }
            }

            uploadIfNeeded();
        }

        /** The cues read so far as lines: each start is the batch position in seconds; copied under the lock */
        List<UtubotScreenState.Line> lines() {
            List<UtubotScreenState.Line> lines = new ArrayList<>();

            synchronized (entries) {
                for (CueEntry entry : entries) {
                    lines.add(new UtubotScreenState.Line(Math.max(0, entry.startMs) / 1000.0, entry.cue.text == null ? "" : entry.cue.text.toString()));
                }
            }

            return lines;
        }

        /** A cue is kept once per batch position: several cues of one batch share the position, so the text tells them apart */
        private boolean hasEntry(long start, String text) {
            for (CueEntry entry : entries) {
                if (entry.startMs == start && text.equals(entry.cue.text == null ? "" : entry.cue.text.toString().trim())) {
                    return true;
                }
            }

            return false;
        }

        public void setPosition(long position) {
            positionMs.set(position);
        }

        /**
         * The player's current position, read when a batch of cues is rendered (on the renderer thread):
         * the fork's {@link Cue} has no timing, so the batch's cues are timed from it. The setter is for
         * the app; tests time the batches with {@link #setPosition(long)} instead.
         */
        public void setPositionProvider(LongSupplier positionProvider) {
            this.positionProvider = positionProvider;
        }

        public boolean hasCaptions() {
            return entries.size() >= MIN_CUES;
        }

        boolean needsCaptions() {
            return needsCaptions;
        }

        @Nullable
        String presetId() {
            return presetId;
        }

        int count() {
            return entries.size();
        }

        public String vtt() {
            return UtubotFilmCaptions.vtt(entries);
        }

        void uploadIfNeeded() {
            if (needsCaptions && !uploading && hasCaptions()) {
                upload();
            }
        }

        private void upload() {
            if (uploading || mContext == null) {
                return;
            }

            uploading = true;
            String lang = film.subtitleLanguage();
            ClientCaptionTrack track = new ClientCaptionTrack(
                    lang.isEmpty() ? "en" : lang,
                    ClientCaptionTrack.KIND_MANUAL,
                    film.name,
                    ClientCaptionTrack.FORMAT_VTT,
                    vtt(),
                    false);

            final UtubotManager manager = UtubotManager.instance(mContext);
            UtubotRx.fromCallable(() -> {
                    boolean stored = manager.newClient().background().uploadCaptions(film.videoId(), Collections.singletonList(track));
                    return stored;
                })
                        .subscribeOn(Schedulers.io())
                        .flatMap(stored -> (Boolean.TRUE.equals(stored) && presetId != null && mMeta != null)
                                ? manager.requestCutObserve(film.videoId(), presetId, null, false, mMeta, null, false, false)
                                        .map(request -> Boolean.TRUE)
                                : Observable.just(Boolean.FALSE))
                        .observeOn(AndroidSchedulers.mainThread())
                        .subscribe(result -> {
                            Log.d(TAG, "%s: gave the film its own track to the backend, cut rebuilt=%b", film.videoId(), result);
                        }, error -> {
                            // The add-on subtitles are asked again on the next request; the track is kept
                            Log.e(TAG, "%s: can't give the film its own track to the backend: %s", film.videoId(), error.getMessage());
                        });
        }
    }

    //endregion
}
