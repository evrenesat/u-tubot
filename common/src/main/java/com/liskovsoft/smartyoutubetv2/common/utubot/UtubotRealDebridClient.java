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
    private static final int TIMEOUT_MS = 30_000;
    private static final String STREAM_SUFFIX = ".json";

    private final String mAddonUrl;
    private final UtubotRdProxy.Config mProxy;

    public UtubotRealDebridClient(String addonUrl, @Nullable String realDebridToken) {
        this(addonUrl, realDebridToken, UtubotRdProxy.of(false, null, null, null));
    }

    public UtubotRealDebridClient(String addonUrl, @Nullable String realDebridToken, UtubotRdProxy.Config proxy) {
        String url = addonUrl == null ? "" : addonUrl.trim();
        String token = realDebridToken == null ? "" : realDebridToken.trim();
        mAddonUrl = stripTrailingSlash(url.replace(TOKEN_PLACEHOLDER, token));
        mProxy = proxy;
    }

    public UtubotRealDebridClient(UtubotSettings settings) {
        this(settings.getFilmsAddonUrl(), settings.getFilmsRealDebridToken(), UtubotRdProxy.fromSettings(settings));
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
     * The addon's streams for a movie, or for one episode of a series (id {@code tt0000000:season:episode}).
     */
    public List<Stream> streams(String type, String imdbId) throws IOException {
        try {
            return parseStreams(fetch(mAddonUrl, type, imdbId));
        } catch (JSONException e) {
            throw new IOException("The addon answer is not a stream list");
        }
    }

    /** The default of how few cached streams call for the uncached fallback */
    public static final int FEW_STREAMS_DEFAULT = 3;
    /** The Torrentio option that hides the links Real-Debrid has not cached */
    static final String NO_DOWNLOAD_OPTION = "debridoptions=nodownloadlinks";
    /** What the list says of an entry that only starts a download */
    public static final String UNCACHED_NOTE = "Not on Real-Debrid yet: starts a download";

    /**
     * The cached streams first, as {@link #streams}; when there are fewer than {@code fewBelow}, a second request without the
     * nodownloadlinks option adds the uncached entries (and only those), marked, at the end. A failed second request leaves the
     * cached list as it is.
     */
    public List<Stream> streamsWithUncachedFallback(String type, String imdbId, int fewBelow) throws IOException {
        List<Stream> cached = streams(type, imdbId);

        if (cached.size() >= fewBelow) {
            return cached;
        }

        return merge(cached, uncachedStreamsOrEmpty(type, imdbId));
    }

    /** The uncached entries of the title (marked), for a list whose cached streams were few or none played; empty when none or the call failed */
    public List<Stream> uncachedStreamsOrEmpty(String type, String imdbId) {
        String unrestricted = withoutNoDownloadOption(mAddonUrl);

        if (unrestricted == null) {
            return new ArrayList<>(); // the address never hid them: the first answer already had what there is
        }

        try {
            List<Stream> extras = new ArrayList<>();

            for (Stream stream : parseStreams(fetch(unrestricted, type, imdbId), true)) {
                if (stream.isUncached()) {
                    extras.add(stream);
                }
            }

            return extras;
        } catch (IOException | JSONException e) {
            return new ArrayList<>();
        }
    }

    /** The cached list, then the extra uncached entries not already in it, in the add-on's order */
    public static List<Stream> merge(List<Stream> cached, List<Stream> uncached) {
        List<Stream> merged = new ArrayList<>(cached);

        for (Stream extra : uncached) {
            boolean known = false;

            for (Stream stream : merged) {
                known |= stream.url.equals(extra.url);
            }

            if (!known) {
                merged.add(extra);
            }
        }

        return merged;
    }

    /** The address without the nodownloadlinks option; null when it never had it */
    static String withoutNoDownloadOption(String addonUrl) {
        if (!addonUrl.contains(NO_DOWNLOAD_OPTION)) {
            return null;
        }

        String result = addonUrl.replace(NO_DOWNLOAD_OPTION + "|", "").replace("|" + NO_DOWNLOAD_OPTION, "")
                .replace("/" + NO_DOWNLOAD_OPTION, "").replace(NO_DOWNLOAD_OPTION, "");

        return stripTrailingSlash(result);
    }

    private String fetch(String addonUrl, String type, String imdbId) throws IOException {
        if (addonUrl.isEmpty() || imdbId == null || imdbId.trim().isEmpty()) {
            throw new IOException("A stream addon address and an IMDb id are needed");
        }

        OkHttpClient.Builder builder = new OkHttpClient.Builder()
                .connectTimeout(TIMEOUT_MS, TimeUnit.MILLISECONDS)
                .readTimeout(TIMEOUT_MS, TimeUnit.MILLISECONDS);
        UtubotRdProxy.apply(builder, mProxy);
        OkHttpClient client = builder.build();

        Request request;

        try {
            request = new Request.Builder().url(addonUrl + "/stream/" + type + "/" + imdbId.trim() + STREAM_SUFFIX).get().build();
        } catch (IllegalArgumentException e) {
            throw new IOException("The stream addon address is not a valid web address");
        }

        try (Response response = client.newCall(request).execute()) {
            UtubotRdProxy.clearError();

            if (!response.isSuccessful()) {
                throw new IOException("Addon returned HTTP " + response.code());
            }

            return response.body() != null ? response.body().string() : "";
        } catch (IOException e) {
            if (mProxy.enabled && UtubotRdProxy.isConnectFailure(e)) {
                UtubotRdProxy.markUnreachable();
                throw new IOException(UtubotRdProxy.UNREACHABLE);
            }

            // Transport errors can quote the request address, which may hold the key: say only the kind of failure.
            if (e.getMessage() != null && (e.getMessage().startsWith("Addon returned") || e.getMessage().startsWith("A stream addon"))) {
                throw e;
            }

            throw new IOException("The addon could not be reached (" + e.getClass().getSimpleName() + ")");
        }
    }

    /**
     * Asks the add-on's link for an uncached stream, which makes Real-Debrid start downloading the file. The answer is the "downloading"
     * video, so nothing is played. True when the request was made.
     */
    public boolean startDownload(Stream stream) throws IOException {
        OkHttpClient.Builder builder = new OkHttpClient.Builder()
                .followRedirects(false)
                .connectTimeout(TIMEOUT_MS, TimeUnit.MILLISECONDS)
                .readTimeout(TIMEOUT_MS, TimeUnit.MILLISECONDS);
        UtubotRdProxy.apply(builder, mProxy);
        OkHttpClient client = builder.build();

        try (Response response = client.newCall(new Request.Builder().url(stream.url).get().build()).execute()) {
            UtubotRdProxy.clearError();
            return response.code() < 500;
        } catch (IOException e) {
            if (mProxy.enabled && UtubotRdProxy.isConnectFailure(e)) {
                UtubotRdProxy.markUnreachable();
                throw new IOException(UtubotRdProxy.UNREACHABLE);
            }

            return false;
        } catch (IllegalArgumentException e) {
            return false;
        }
    }

    /**
     * The streams of a Stremio addon answer ({@code {"streams": [...]}}, or a bare array). Entries without a direct address are dropped: a
     * torrent-only entry is not playable without a debrid service.
     */
    static List<Stream> parseStreams(String body) throws JSONException {
        return parseStreams(body, false);
    }

    /** @param includeUncached keep the entries that only start a download, marked; they are dropped otherwise */
    static List<Stream> parseStreams(String body, boolean includeUncached) throws JSONException {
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
            Stream stream = parseStream(array.getJSONObject(i), includeUncached);

            if (stream != null) {
                result.add(stream);
            }
        }

        return result;
    }

    /** Torrentio marks a link Real-Debrid has not cached as "[RD download]" (cached ones are "[RD+]"); the option nodownloadlinks hides them */
    private static final Pattern UNCACHED = Pattern.compile("\\[\\s*[a-z]{1,4}\\s*download\\s*\\]|\\brd\\s+download\\b", Pattern.CASE_INSENSITIVE);
    /** Paths of the videos the debrid services answer instead of the file while they still download it */
    private static final String[] PLACEHOLDER_MARKERS = {"/videos/downloading", "/videos/download_failed", "downloading_v2", "download_failed_v2"};

    /** Whether a stream label says the file is not cached: it would only start a download and never play */
    public static boolean isUncachedLabel(String label) {
        return label != null && UNCACHED.matcher(label).find();
    }

    /** Asks whether a stream answers with the placeholder; the client in the app, a fake in tests */
    public interface PlaceholderCheck {
        boolean is(Stream stream) throws IOException;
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

    /** The first stream from {@code from} on that is not a placeholder; {@code skipped} runs for each one passed over. Null when none is left. */
    @Nullable
    public static Stream firstPlayable(List<Stream> streams, int from, PlaceholderCheck isPlaceholder, @Nullable Runnable skipped) throws IOException {
        for (int i = Math.max(0, from); i < streams.size(); i++) {
            if (streams.get(i).isUncached()) {
                continue; // never chosen by itself
            }

            if (!isPlaceholder.is(streams.get(i))) {
                return streams.get(i);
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
    public boolean resolvesToPlaceholder(Stream stream) throws IOException {
        if (isPlaceholderAddress(stream.url)) {
            return true;
        }

        OkHttpClient.Builder builder = new OkHttpClient.Builder()
                .followRedirects(false)
                .connectTimeout(TIMEOUT_MS, TimeUnit.MILLISECONDS)
                .readTimeout(TIMEOUT_MS, TimeUnit.MILLISECONDS);
        UtubotRdProxy.apply(builder, mProxy);
        OkHttpClient client = builder.build();

        try (Response response = client.newCall(new Request.Builder().url(stream.url).get().build()).execute()) {
            UtubotRdProxy.clearError();
            return isPlaceholderAddress(response.header("Location"));
        } catch (IOException e) {
            if (mProxy.enabled && UtubotRdProxy.isConnectFailure(e)) {
                UtubotRdProxy.markUnreachable();
                throw new IOException(UtubotRdProxy.UNREACHABLE);
            }

            return false;
        } catch (IllegalArgumentException e) {
            return false;
        }
    }

    @Nullable
    private static Stream parseStream(JSONObject entry, boolean includeUncached) {
        String url = entry.optString("url", "");

        if (!url.startsWith("http://") && !url.startsWith("https://")) {
            return null;
        }

        String name = entry.optString("name", "");
        String title = entry.optString("title", "");
        String label = name.isEmpty() ? title : title.isEmpty() ? name : name + " " + title;

        boolean uncached = isUncachedLabel(label);

        if (isPlaceholderAddress(url) || uncached && !includeUncached) {
            return null;
        }

        JSONObject hints = entry.optJSONObject("behaviorHints");
        long sizeBytes = hints != null ? hints.optLong("videoSize", 0) : 0;

        return new Stream(label.replace('\n', ' '), url, resolutionPixels(label), sizeBytes, uncached);
    }

    static int resolutionPixels(String text) {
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

    /** The stored default of {@code films_preferred_gb}; the size no longer decides the order (see {@link #sortedFor}) */
    public static final long PREFERRED_SIZE_DEFAULT_BYTES = 25L * 1024 * 1024 * 1024;

    /**
     * The one ranking of a film's streams (details list, player Streams dialog, Cuts question, Play), best first:
     * <ol>
     * <li>cached before uncached (an uncached entry only starts a download);</li>
     * <li>streams this TV can decode in colour before those it cannot (Dolby Vision profile 5 without a decoder, no codec);</li>
     * <li>by how the picture shows: full, then reduced (HDR10 layer of Dolby Vision, HDR on a TV that is not HDR), then Dolby Vision of
     * unknown profile without a decoder (may show wrong colours);</li>
     * <li>the best playable one first ({@link UtubotStreamChoice#compare}): codec, height the display shows, bitrate over the running time,
     * then the higher resolution and the larger file.</li>
     * </ol>
     * Nothing is hidden. The input list is not changed.
     *
     * @param runningSeconds the title's running time for the bitrate check ({@link UtubotStreamChoice#runningSecondsFor})
     */
    public static List<Stream> sortedFor(List<Stream> streams, UtubotFilmFormat.Device device, long runningSeconds) {
        List<Stream> cached = new ArrayList<>();
        List<Stream> uncached = new ArrayList<>();

        for (Stream stream : streams) {
            if (isPlaceholderAddress(stream.url)) {
                continue;
            }

            (stream.isUncached() ? uncached : cached).add(stream);
        }

        UtubotStreamChoice.Limits limits = UtubotStreamChoice.limitsFor(device);
        java.util.Comparator<Stream> order = (a, b) -> {
            int colour = Integer.compare(a.tier(device), b.tier(device));

            return colour != 0 ? colour : UtubotStreamChoice.compare(a, b, limits, runningSeconds);
        };

        Collections.sort(cached, order);
        Collections.sort(uncached, order);
        cached.addAll(uncached);

        return cached;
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

        /** The entry only starts a Real-Debrid download: never best, never chosen by itself */
        private final boolean mUncached;

        public Stream(String name, String url, int resolution, long sizeBytes) {
            this(name, url, resolution, sizeBytes, isUncachedLabel(name));
        }

        public Stream(String name, String url, int resolution, long sizeBytes, boolean uncached) {
            this.mUncached = uncached;
            this.name = name;
            this.url = url;
            this.resolution = resolution;
            this.sizeBytes = sizeBytes;
            this.format = UtubotFilmFormat.parse(name);
        }

        /** 0 for a stream the TV shows in colour, 1 for one it cannot show in colour */
        int tier(UtubotFilmFormat.Device device) {
            return format.verdict(device) == UtubotFilmFormat.Verdict.NO_COLOUR ? 1 : 0;
        }

        /** 0 full, 1 reduced, 2 Dolby Vision of unknown profile on a TV without a Dolby Vision decoder */
        int lookRank(UtubotFilmFormat.Device device) {
            UtubotFilmFormat.Verdict verdict = format.verdict(device);

            if (verdict == UtubotFilmFormat.Verdict.REDUCED && format.hdr == UtubotFilmFormat.Hdr.DOLBY_VISION
                    && !format.hasHdr10Layer && format.dolbyVisionProfile == UtubotFilmFormat.PROFILE_UNKNOWN) {
                return 2;
            }

            return verdict == UtubotFilmFormat.Verdict.FULL ? 0 : 1;
        }

        /** The marking of an uncached entry in the list */
        public static final String UNCACHED_NOTE_TEXT = UNCACHED_NOTE;

        public boolean isUncached() {
            return mUncached;
        }

        /**
         * The size every stream row shows: the add-on's byte count, else the size its description states ("💾 4.5 GB"), else 0. Only for
         * display: {@link #sizeBytes} stays what the add-on said, because the release key of a cut is made from it.
         */
        public long shownSizeBytes() {
            return sizeBytes > 0 ? sizeBytes : UtubotFilmTitle.sizeFromName(name == null ? "" : name);
        }

        public String display() {
            StringBuilder text = new StringBuilder(name == null ? "" : name);

            long shown = shownSizeBytes();

            if (shown > 0) {
                text.append(text.length() > 0 ? "  [" : "[").append(formatSize(shown)).append(']');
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

            long shown = shownSizeBytes();

            if (shown > 0) {
                chips.add(formatSize(shown));
            }

            String line = chips.isEmpty() ? display() : String.join(" · ", chips);

            return mUncached ? UNCACHED_NOTE + " · " + line : line;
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
