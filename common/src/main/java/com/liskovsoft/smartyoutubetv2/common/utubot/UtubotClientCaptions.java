package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import androidx.annotation.Nullable;
import androidx.annotation.VisibleForTesting;

import com.liskovsoft.googlecommon.common.helpers.DefaultHeaders;
import com.liskovsoft.mediaserviceinterfaces.data.MediaItemFormatInfo;
import com.liskovsoft.mediaserviceinterfaces.data.MediaSubtitle;
import com.liskovsoft.sharedutils.mylogger.Log;
import com.liskovsoft.sharedutils.okhttp.OkHttpManager;
import com.liskovsoft.sharedutils.querystringparser.UrlQueryString;
import com.liskovsoft.sharedutils.querystringparser.UrlQueryStringFactory;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ClientCaptionTrack;

import java.io.IOException;
import java.io.InputStream;
import java.io.ByteArrayOutputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.concurrent.atomic.AtomicInteger;

import io.reactivex.Observable;
import io.reactivex.schedulers.Schedulers;
import okhttp3.Response;

/**
 * Gives the backend the caption tracks the player already got from YouTube, once per video per app session, so the server need not ask
 * YouTube for them itself (its yt-dlp requests are rate limited). A video the player lists no track for is reported as such, so the
 * server goes on to speech to text at once. Runs in the background: a failure is logged and never shown, and a failed upload is
 * retried with a growing pause in the same playback.<br/>
 * No extra YouTube request beyond the timed text of at most two tracks: the original-language one (YouTube's automatic track, else the
 * authored one in the user's language) and the user's caption language.
 */
public final class UtubotClientCaptions {
    private static final String TAG = UtubotClientCaptions.class.getSimpleName();
    private static final String TYPE_ASR = "asr";
    private static final String VSS_AUTO_PREFIX = "a.";
    private static final String PARAM_TRANSLATED = "tlang=";
    private static final String PARAM_VARIANT_DUB = "variant=timing-optimized";
    private static final String PARAM_FORMAT = "fmt";
    /** The backend refuses a track over this (its `[transcripts] client_max_track_bytes` default) */
    public static final int MAX_TRACK_BYTES = 2 * 1024 * 1024;
    /** How many videos an app session remembers it has handed over */
    static final int MAX_REMEMBERED_VIDEOS = 200;
    /** Upload attempts per video in one playback, and the first pause between them; each pause doubles */
    static final int MAX_UPLOAD_ATTEMPTS = 3;
    static final long UPLOAD_RETRY_START_MS = 2_000;
    /** A status at or above this is the backend's own failure: below it the request itself was refused and a second try changes nothing */
    static final int SERVER_ERROR_MIN = 500;
    private static final int CHUNK_BYTES = 8192;
    private static final Set<String> sDone = Collections.synchronizedSet(new LinkedHashSet<>());
    private static final AtomicInteger sUploads = new AtomicInteger();
    private static final AtomicInteger sUploadFailures = new AtomicInteger();
    private static final AtomicInteger sNoTracks = new AtomicInteger();

    /** A track chosen for upload, before its timed text is fetched */
    static final class Pick {
        final String url;
        final String lang;
        final String kind;
        final String name;
        final boolean original;

        Pick(String url, String lang, String kind, String name, boolean original) {
            this.url = url;
            this.lang = lang;
            this.kind = kind;
            this.name = name;
            this.original = original;
        }
    }

    interface BodySource {
        /** The track's timed text, null when it is over the size limit */
        @Nullable
        String fetch(String url) throws IOException;
    }

    interface Uploader {
        void upload(String videoId, List<ClientCaptionTrack> tracks) throws IOException;
    }

    /** The pause between two upload attempts */
    interface Sleeper {
        void sleep(long ms) throws IOException;
    }

    /** What the device report says about caption uploads: tracks kept, failed attempts, videos reported without tracks */
    public static final class Counts {
        public final int uploads;
        public final int failures;
        public final int noTracks;

        Counts(int uploads, int failures, int noTracks) {
            this.uploads = uploads;
            this.failures = failures;
            this.noTracks = noTracks;
        }
    }

    private UtubotClientCaptions() {
    }

    /**
     * Call when the player has the video's caption tracks
     */
    public static void onFormatInfo(Context context, @Nullable String videoId, @Nullable MediaItemFormatInfo formatInfo, @Nullable String userLanguage) {
        if (context == null || videoId == null || formatInfo == null || formatInfo.isLive()) {
            return;
        }

        UtubotSettings settings = UtubotManager.instance(context).getSettings();

        if (!settings.isConfigured() || settings.getToken().isEmpty()) {
            return;
        }

        List<MediaSubtitle> subtitles = formatInfo.getSubtitles();
        boolean noTracks = subtitles == null || subtitles.isEmpty();
        List<Pick> picks = select(subtitles, userLanguage);

        // Tracks the player holds but the picker passes over are the player's business: only a video with no track at all is reported
        if ((!noTracks && picks.isEmpty()) || !claim(videoId)) {
            return;
        }

        UtubotManager manager = UtubotManager.instance(context);

        if (noTracks) {
            sNoTracks.incrementAndGet();
            UtubotRx.fromCallable(() -> manager.newClient().background().reportNoCaptions(videoId))
                    .subscribeOn(Schedulers.io())
                    .subscribe(stored -> Log.d(TAG, "%s: the player lists no caption track", videoId), error -> {
                        // The next play tries again
                        release(videoId);
                        Log.e(TAG, "%s: can't report that there are no captions: %s", videoId, error.getMessage());
                    });

            return;
        }

        UtubotRx.fromCallable(() -> {
                    handOver(videoId, picks, UtubotClientCaptions::download, (id, tracks) -> uploadWithRetry(
                            (uploadId, uploadTracks) -> {
                                if (!manager.newClient().background().uploadCaptions(uploadId, uploadTracks)) {
                                    Log.d(TAG, "%s: the backend kept its own captions", uploadId);
                                }
                            }, id, tracks, UPLOAD_RETRY_START_MS));
                    return true;
                })
                .subscribeOn(Schedulers.io())
                .subscribe(done -> { }, error -> {
                    // The server fetches them itself, and the next play tries again
                    release(videoId);
                    Log.e(TAG, "%s: can't give the captions to the backend: %s", videoId, error.getMessage());
                });
    }

    /**
     * Uploads the tracks, trying a failed attempt again after a pause that doubles, at most {@link #MAX_UPLOAD_ATTEMPTS} attempts.
     * The last error is thrown: the caller logs it and the next play tries again. Only the backend's own failures (a status of
     * {@link #SERVER_ERROR_MIN} or more) and a connection that went away are worth a second try; a request the backend answered and
     * refused (a 400, 401, 403, 413) would be refused again.
     */
    static void uploadWithRetry(Uploader uploader, String videoId, List<ClientCaptionTrack> tracks, long firstPauseMs) throws IOException {
        uploadWithRetry(uploader, videoId, tracks, firstPauseMs, UtubotClientCaptions::sleep);
    }

    static void uploadWithRetry(Uploader uploader, String videoId, List<ClientCaptionTrack> tracks, long firstPauseMs, Sleeper sleeper) throws IOException {
        long pause = firstPauseMs;

        for (int attempt = 1; ; attempt++) {
            try {
                uploader.upload(videoId, tracks);
                sUploads.incrementAndGet();
                return;
            } catch (IOException e) {
                sUploadFailures.incrementAndGet();

                if (attempt >= MAX_UPLOAD_ATTEMPTS || isRefused(e)) {
                    throw e;
                }

                Log.d(TAG, "%s: upload attempt %s failed, trying again: %s", videoId, attempt, e.getMessage());
                sleeper.sleep(pause);
                pause *= 2;
            }
        }
    }

    private static boolean isRefused(IOException error) {
        return error instanceof UtubotClient.HttpException && ((UtubotClient.HttpException) error).code < SERVER_ERROR_MIN;
    }

    private static void sleep(long ms) throws IOException {
        try {
            Thread.sleep(ms);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new IOException("Interrupted", e);
        }
    }

    public static Counts counts() {
        return new Counts(sUploads.get(), sUploadFailures.get(), sNoTracks.get());
    }

    @VisibleForTesting
    public static void resetCounts() {
        sUploads.set(0);
        sUploadFailures.set(0);
        sNoTracks.set(0);
    }

    /**
     * True once per video: the caller that gets it uploads
     */
    static boolean claim(String videoId) {
        synchronized (sDone) {
            if (sDone.contains(videoId)) {
                return false;
            }

            sDone.add(videoId);

            if (sDone.size() > MAX_REMEMBERED_VIDEOS) {
                sDone.remove(sDone.iterator().next());
            }

            return true;
        }
    }

    static void release(String videoId) {
        sDone.remove(videoId);
    }

    static void forgetAll() {
        sDone.clear();
    }

    /**
     * Fetches the picked tracks and uploads what could be read. Nothing is uploaded when no track came.
     */
    static void handOver(String videoId, List<Pick> picks, BodySource source, Uploader uploader) throws IOException {
        List<ClientCaptionTrack> tracks = new ArrayList<>();

        for (Pick pick : picks) {
            String body = source.fetch(pick.url);

            if (body == null || body.trim().isEmpty()) {
                continue;
            }

            tracks.add(new ClientCaptionTrack(pick.lang, pick.kind, pick.name, ClientCaptionTrack.FORMAT_JSON3, body, pick.original));
        }

        if (!tracks.isEmpty()) {
            uploader.upload(videoId, tracks);
        }
    }

    /**
     * At most two tracks of the player's own: the original-language one and the one in the user's caption language. Translated
     * tracks and the automatic captions of a dubbed audio are never taken, they are not what the video says.
     */
    static List<Pick> select(@Nullable List<MediaSubtitle> subtitles, @Nullable String userLanguage) {
        if (subtitles == null) {
            return Collections.emptyList();
        }

        MediaSubtitle auto = null;
        MediaSubtitle userManual = null;
        MediaSubtitle userAuto = null;
        MediaSubtitle firstManual = null;
        String wanted = baseOf(userLanguage);

        for (MediaSubtitle subtitle : subtitles) {
            String url = subtitle.getBaseUrl();

            if (url == null || url.contains(PARAM_TRANSLATED) || url.contains(PARAM_VARIANT_DUB) || subtitle.getLanguageCode() == null) {
                continue;
            }

            boolean isAuto = isAuto(subtitle);
            boolean isUserLanguage = !wanted.isEmpty() && wanted.equals(baseOf(subtitle.getLanguageCode()));

            if (isAuto) {
                auto = auto == null ? subtitle : auto;
                userAuto = isUserLanguage && userAuto == null ? subtitle : userAuto;
            } else {
                firstManual = firstManual == null ? subtitle : firstManual;
                userManual = isUserLanguage && userManual == null ? subtitle : userManual;
            }
        }

        MediaSubtitle original = auto;
        MediaSubtitle user = userManual != null ? userManual : userAuto;
        List<Pick> picks = new ArrayList<>();

        if (original != null) {
            picks.add(pick(original, true));
        } else if (user == null && firstManual != null) {
            // Only authored tracks: the first is the creator's own language
            picks.add(pick(firstManual, false));
        }

        if (user != null && user != original) {
            picks.add(pick(user, false));
        }

        return picks;
    }

    private static Pick pick(MediaSubtitle subtitle, boolean original) {
        UrlQueryString query = UrlQueryStringFactory.parse(subtitle.getBaseUrl());
        query.set(PARAM_FORMAT, ClientCaptionTrack.FORMAT_JSON3);
        String name = subtitle.getName() == null ? "" : subtitle.getName();
        return new Pick(query.toString(), subtitle.getLanguageCode(), isAuto(subtitle) ? ClientCaptionTrack.KIND_AUTO : ClientCaptionTrack.KIND_MANUAL, name, original);
    }

    private static boolean isAuto(MediaSubtitle subtitle) {
        return TYPE_ASR.equals(subtitle.getType()) || (subtitle.getVssId() != null && subtitle.getVssId().startsWith(VSS_AUTO_PREFIX));
    }

    private static String baseOf(@Nullable String language) {
        if (language == null) {
            return "";
        }

        String lower = language.toLowerCase(Locale.ROOT).replace('_', '-');
        int dash = lower.indexOf('-');
        return dash < 0 ? lower : lower.substring(0, dash);
    }

    @Nullable
    private static String download(String url) throws IOException {
        try (Response response = OkHttpManager.instance().doGetRequest(url, Collections.singletonMap("User-Agent", DefaultHeaders.APP_USER_AGENT))) {
            if (response == null || !response.isSuccessful() || response.body() == null) {
                throw new IOException("HTTP " + (response == null ? "none" : response.code()));
            }

            try (InputStream stream = response.body().byteStream()) {
                ByteArrayOutputStream out = new ByteArrayOutputStream();
                byte[] chunk = new byte[CHUNK_BYTES];
                int read;

                while ((read = stream.read(chunk)) != -1) {
                    out.write(chunk, 0, read);

                    if (out.size() > MAX_TRACK_BYTES) {
                        return null;
                    }
                }

                return new String(out.toByteArray(), StandardCharsets.UTF_8);
            }
        }
    }
}
