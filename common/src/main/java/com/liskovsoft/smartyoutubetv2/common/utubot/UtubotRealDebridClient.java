package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.regex.Pattern;
import java.util.concurrent.TimeUnit;

import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.Response;

/**
 * A Stremio stream addon (Torrentio, or a self-hosted Comet/MediaFusion) for the Real-Debrid spike: ask it for the streams of an IMDb id
 * ({@link #streams}). No u·tubot backend is involved.
 *
 * <p>The addon answers {@code GET {addonUrl}/stream/movie/{imdbId}.json} with {@code {"streams": [...]}}. With a debrid service configured in
 * the addon, each entry carries a direct {@code url} the player reads as is. The addon address may hold the Real-Debrid key itself (Torrentio:
 * {@code https://host/realdebrid=KEY}); to keep the key out of the address that is shown and stored, the address may hold the placeholder
 * {@value #TOKEN_PLACEHOLDER}, which is replaced by the token entered on the TV. Neither the address nor the token is ever logged or put into an
 * error message.
 */
public class UtubotRealDebridClient {
    public static final String TYPE_MOVIE = "movie";
    public static final String TYPE_SERIES = "series";
    public static final String TOKEN_PLACEHOLDER = "{token}";
    /** The mark of a stream Real-Debrid has not cached yet: choosing it only starts a download */
    public static final String UNCACHED_NOTE = "Not on Real-Debrid yet: starts a download";
    private static final int TIMEOUT_MS = 30_000;
    private static final String STREAM_SUFFIX = ".json";

    private final String mAddonUrl;

    public UtubotRealDebridClient(String addonUrl, @Nullable String realDebridToken) {
        String url = addonUrl == null ? "" : addonUrl.trim();
        String token = realDebridToken == null ? "" : realDebridToken.trim();
        mAddonUrl = stripTrailingSlash(url.replace(TOKEN_PLACEHOLDER, token));
    }

    /**
     * The addon's streams for one title.
     *
     * @throws IOException the addon did not answer, answered with a non-2xx status or an unreadable body; the message never holds the address
     */
    public List<Stream> streams(String imdbId) throws IOException {
        return streams(TYPE_MOVIE, imdbId);
    }

    /**
     * The cached streams for a movie, or for one episode of a series (id {@code tt0000000:season:episode}). Entries the addon marks as
     * "download" are left out: they cannot play, they would only start a download.
     */
    public List<Stream> streams(String type, String imdbId) throws IOException {
        List<Stream> result = new ArrayList<>();

        for (Stream stream : fetch(type, imdbId, mAddonUrl)) {
            if (!stream.isUncached()) {
                result.add(stream);
            }
        }

        return result;
    }

    /**
     * The cached streams, and when fewer than {@code fewStreams} came back, the uncached ones at the end. Choosing an uncached stream
     * starts a download; the caller must ask first. A failed second request leaves the cached list as it was.
     */
    public List<Stream> streamsWithDownloads(String type, String imdbId, int fewStreams) throws IOException {
        List<Stream> cached = streams(type, imdbId);

        if (cached.size() >= Math.max(0, fewStreams)) {
            return cached;
        }

        try {
            return mergeUncached(cached, uncachedStreams(type, imdbId));
        } catch (IOException e) {
            return cached;
        }
    }

    /**
     * The streams the addon marks as not cached yet, from a request without the {@code nodownloadlinks} option. It is only asked when
     * there are too few cached streams or none of them plays.
     */
    public List<Stream> uncachedStreams(String type, String imdbId) throws IOException {
        List<Stream> result = new ArrayList<>();

        for (Stream stream : fetch(type, imdbId, withoutDownloadLinks(mAddonUrl))) {
            if (stream.isUncached()) {
                result.add(stream);
            }
        }

        return result;
    }

    /**
     * Appends the uncached entries of {@code extra} to {@code cached}, in order and without duplicating an address. Cached entries in
     * {@code extra} were already listed, so they are not added again.
     */
    public static List<Stream> mergeUncached(List<Stream> cached, List<Stream> extra) {
        List<Stream> result = new ArrayList<>(cached);
        java.util.Set<String> urls = new java.util.HashSet<>();

        for (Stream stream : cached) {
            urls.add(stream.url);
        }

        for (Stream stream : extra) {
            if (stream.isUncached() && urls.add(stream.url)) {
                result.add(stream);
            }
        }

        return result;
    }

    /**
     * Asks the addon to resolve an uncached stream: Real-Debrid starts downloading it, the stream itself still plays the placeholder.
     */
    public void startDownload(Stream stream) throws IOException {
        if (stream == null || stream.url == null || stream.url.trim().isEmpty()) {
            throw new IOException("A stream address is needed");
        }

        OkHttpClient client = new OkHttpClient.Builder()
                .followRedirects(false)
                .connectTimeout(TIMEOUT_MS, TimeUnit.MILLISECONDS)
                .readTimeout(TIMEOUT_MS, TimeUnit.MILLISECONDS)
                .build();

        Request request;

        try {
            request = new Request.Builder().url(stream.url.trim()).get().build();
        } catch (IllegalArgumentException e) {
            throw new IOException("The stream address is not a valid web address");
        }

        try (Response response = client.newCall(request).execute()) {
            if (response.code() >= 400) {
                throw new IOException("Addon returned HTTP " + response.code());
            }
        } catch (IOException e) {
            if (e.getMessage() != null && e.getMessage().startsWith("Addon returned")) {
                throw e;
            }

            throw new IOException("The addon could not be reached (" + e.getClass().getSimpleName() + ")");
        }
    }

    private List<Stream> fetch(String type, String imdbId, String addonUrl) throws IOException {
        if (addonUrl.isEmpty() || imdbId == null || imdbId.trim().isEmpty()) {
            throw new IOException("A stream addon address and an IMDb id are needed");
        }

        OkHttpClient client = new OkHttpClient.Builder()
                .connectTimeout(TIMEOUT_MS, TimeUnit.MILLISECONDS)
                .readTimeout(TIMEOUT_MS, TimeUnit.MILLISECONDS)
                .build();

        Request request;

        try {
            request = new Request.Builder().url(addonUrl + "/stream/" + type + "/" + imdbId.trim() + STREAM_SUFFIX).get().build();
        } catch (IllegalArgumentException e) {
            throw new IOException("The stream addon address is not a valid web address");
        }

        try (Response response = client.newCall(request).execute()) {
            if (!response.isSuccessful()) {
                throw new IOException("Addon returned HTTP " + response.code());
            }

            return parseStreams(response.body() != null ? response.body().string() : "");
        } catch (JSONException e) {
            throw new IOException("The addon answer is not a stream list");
        } catch (IOException e) {
            // Transport errors can quote the request address, which may hold the key: say only the kind of failure.
            if (e.getMessage() != null && e.getMessage().startsWith("Addon returned")) {
                throw e;
            }

            throw new IOException("The addon could not be reached (" + e.getClass().getSimpleName() + ")");
        }
    }

    /**
     * The streams of a Stremio addon answer ({@code {"streams": [...]}}, or a bare array). Entries without a direct address are dropped: a
     * torrent-only entry is not playable without a debrid service.
     */
    static List<Stream> parseStreams(String body) throws JSONException {
        List<Stream> result = new ArrayList<>();

        if (body == null || body.trim().isEmpty()) {
            return result;
        }

        String text = body.trim();
        JSONArray array;

        if (text.startsWith("[")) {
            array = new JSONArray(text);
        } else {
            array = new JSONObject(text).optJSONArray("streams");

            if (array == null) {
                throw new JSONException("No streams array");
            }
        }

        for (int i = 0; i < array.length(); i++) {
            Stream stream = parseStream(array.getJSONObject(i));

            if (stream != null) {
                result.add(stream);
            }
        }

        return result;
    }

    /** Torrentio marks a link Real-Debrid has not cached as "[RD download]" (cached ones are "[RD+]"); the option nodownloadlinks hides them */
    private static final Pattern UNCACHED = Pattern.compile("\\[\\s*[a-z]{1,4}\\s*download\\s*\\]|\\brd\\s+download\\b", Pattern.CASE_INSENSITIVE);
    /** The addon option that hides the not cached entries: the second request takes it out to list them again */
    private static final Pattern DOWNLOAD_LINKS_OPTION =
            Pattern.compile("(?i)(^|[?&|/,])debridoptions=(?:[^|&/?]*,)?nodownloadlinks(?:,[^|&/?]*)?([|&,]|$)");
    /** Paths of the videos the debrid services answer instead of the file while they still download it */
    private static final String[] PLACEHOLDER_MARKERS = {"/videos/downloading", "/videos/download_failed", "downloading_v2", "download_failed_v2"};

    /** Whether a stream label says the file is not cached: it would only start a download and never play */
    public static boolean isUncachedLabel(String label) {
        return label != null && UNCACHED.matcher(label).find();
    }

    /** Asks whether a stream answers with the placeholder; the client in the app, a fake in tests */
    public interface PlaceholderCheck {
        boolean is(Stream stream);
    }

    /** Whether an address (a redirect target or a stream address) is a "downloading" placeholder video, not the film */
    public static boolean isPlaceholderAddress(@Nullable String url) {
        if (url == null) {
            return false;
        }

        String lower = url.toLowerCase(java.util.Locale.US);

        for (String marker : PLACEHOLDER_MARKERS) {
            if (lower.contains(marker)) {
                return true;
            }
        }

        return false;
    }

    /**
     * The first cached stream from {@code from} on that is not a placeholder; {@code skipped} runs for each cached one passed over.
     * Uncached entries never play, so they are passed over without the message. Null when none is left.
     */
    @Nullable
    public static Stream firstPlayable(List<Stream> streams, int from, PlaceholderCheck isPlaceholder, @Nullable Runnable skipped) {
        for (int i = Math.max(0, from); i < streams.size(); i++) {
            Stream stream = streams.get(i);

            if (stream.isUncached()) {
                continue;
            }

            if (!isPlaceholder.is(stream)) {
                return stream;
            }

            if (skipped != null) {
                skipped.run();
            }
        }

        return null;
    }

    /**
     * Whether the stream's address answers with the placeholder video: the add-on's link redirects to the film's file, or to the placeholder
     * while Real-Debrid is still downloading it. A failed check is not a placeholder (the player then tries the stream itself).
     */
    public boolean resolvesToPlaceholder(Stream stream) {
        if (isPlaceholderAddress(stream.url)) {
            return true;
        }

        OkHttpClient client = new OkHttpClient.Builder()
                .followRedirects(false)
                .connectTimeout(TIMEOUT_MS, TimeUnit.MILLISECONDS)
                .readTimeout(TIMEOUT_MS, TimeUnit.MILLISECONDS)
                .build();

        try (Response response = client.newCall(new Request.Builder().url(stream.url).get().build()).execute()) {
            return isPlaceholderAddress(response.header("Location"));
        } catch (IOException | IllegalArgumentException e) {
            return false;
        }
    }

    @Nullable
    private static Stream parseStream(JSONObject entry) {
        String url = entry.optString("url", "");

        if (!url.startsWith("http://") && !url.startsWith("https://")) {
            return null;
        }

        String name = entry.optString("name", "");
        String title = entry.optString("title", "");
        String label = name.isEmpty() ? title : title.isEmpty() ? name : name + " " + title;

        if (isPlaceholderAddress(url)) {
            return null;
        }

        JSONObject hints = entry.optJSONObject("behaviorHints");
        long sizeBytes = hints != null ? hints.optLong("videoSize", 0) : 0;

        return new Stream(label.replace('\n', ' '), url, resolutionPixels(label), sizeBytes, isUncachedLabel(label));
    }

    private static int resolutionPixels(String text) {
        String lower = text.toLowerCase();

        if (lower.contains("2160") || lower.contains("4k")) {
            return 2160;
        }

        if (lower.contains("1080")) {
            return 1080;
        }

        if (lower.contains("720")) {
            return 720;
        }

        if (lower.contains("480")) {
            return 480;
        }

        return 0;
    }

    /**
     * The streams in the order of the list on this TV: cached ones first (those it shows in colour, then by height and size, so the best
     * stream is first), then the uncached ones, which only start a download. Streams it cannot show in colour come last among the cached.
     * The input list is not changed.
     */
    public static List<Stream> sortedFor(List<Stream> streams, UtubotFilmFormat.Device device) {
        List<Stream> sorted = new ArrayList<>();

        for (Stream stream : streams) {
            if (!isPlaceholderAddress(stream.url)) {
                sorted.add(stream);
            }
        }

        Collections.sort(sorted, (a, b) -> {
            int cached = Boolean.compare(a.isUncached(), b.isUncached());

            if (cached != 0) {
                return cached;
            }

            int verdict = a.format.verdict(device).compareTo(b.format.verdict(device));

            if (verdict != 0) {
                return verdict;
            }

            int resolution = Integer.compare(b.resolution, a.resolution);

            return resolution != 0 ? resolution : Long.compare(b.sizeBytes, a.sizeBytes);
        });

        return sorted;
    }

    /** The same address without the addon's {@code debridoptions=nodownloadlinks} (other options stay): the request then lists the uncached entries too */
    static String withoutDownloadLinks(String url) {
        String result = DOWNLOAD_LINKS_OPTION.matcher(url).replaceAll("$1$2");
        result = result.replaceAll("/([|&])", "/");
        result = result.replaceAll("([|&])/", "/");
        result = result.replaceAll("\\|{2,}", "|");
        result = result.replaceAll("&&+", "&");
        result = result.replaceAll("^[|&]+", "");
        result = result.replaceAll("[|&]+$", "");
        result = result.replaceAll("\\?$", "");
        result = result.replaceAll("\\?&", "?");

        return result;
    }

    private static String stripTrailingSlash(String url) {
        return url.endsWith("/") ? url.substring(0, url.length() - 1) : url;
    }

    /**
     * One playable stream of a Stremio addon answer.
     *
     * @param name       the display text (name and title: quality, codec, size), possibly empty
     * @param url        the direct address the player reads; it may carry a key, so it is never shown or logged
     * @param resolution the height in pixels (2160, 1080, 720, 480), 0 when unknown
     * @param sizeBytes  the file size in bytes, 0 when unknown
     */
    public static final class Stream {
        public final String name;
        public final String url;
        public final int resolution;
        public final long sizeBytes;
        /** What the name says about the picture and sound */
        public final UtubotFilmFormat format;
        private final boolean mUncached;

        public Stream(String name, String url, int resolution, long sizeBytes) {
            this(name, url, resolution, sizeBytes, false);
        }

        public Stream(String name, String url, int resolution, long sizeBytes, boolean uncached) {
            this.name = name;
            this.url = url;
            this.resolution = resolution;
            this.sizeBytes = sizeBytes;
            this.format = UtubotFilmFormat.parse(name);
            mUncached = uncached;
        }

        /** Real-Debrid has not cached this stream yet: playing it would only start a download */
        public boolean isUncached() {
            return mUncached || isUncachedLabel(name);
        }

        public String display() {
            StringBuilder text = new StringBuilder(name == null ? "" : name);

            if (sizeBytes > 0) {
                text.append(text.length() > 0 ? "  [" : "[").append(formatSize(sizeBytes)).append(']');
            }

            return text.length() == 0 ? "(unnamed stream)" : text.toString();
        }

        /**
         * The stream as a short readable line of its chips: resolution, then the format chips (codec, bit depth, HDR, audio, channels, source), then the size.
         * Empty chips are left out, as in the detail page.
         */
        public String chipsLine() {
            List<String> chips = new ArrayList<>();

            if (resolution > 0) {
                chips.add(resolution == 2160 ? "4K" : resolution + "p");
            }

            for (String chip : format.chips()) {
                chips.add(chip);
            }

            if (sizeBytes > 0) {
                chips.add(formatSize(sizeBytes));
            }

            if (isUncached()) {
                chips.add(UNCACHED_NOTE);
            }

            return chips.isEmpty() ? display() : String.join(" · ", chips);
        }

        public static String formatSize(long bytes) {
            if (bytes < 1024L * 1024L) {
                return String.format("%.1f KB", bytes / 1024.0);
            } else if (bytes < 1024L * 1024L * 1024L) {
                return String.format("%.1f MB", bytes / (1024.0 * 1024.0));
            }

            return String.format("%.1f GB", bytes / (1024.0 * 1024.0 * 1024.0));
        }

        @Override
        public String toString() {
            return display();
        }
    }
}
