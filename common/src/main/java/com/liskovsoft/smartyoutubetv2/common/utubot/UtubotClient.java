package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.AutoCutRules;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Captions;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Insight;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.BuildResult;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.OwnCuts;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutRequest;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Me;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ProcessedList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxVideoList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.ShelfList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.PromptList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.PromptSet;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Summary;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Transcript;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Verdict;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.VideoMeta;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.InterruptedIOException;
import java.nio.charset.StandardCharsets;
import java.net.ConnectException;
import java.net.Proxy;
import java.net.UnknownHostException;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;

import javax.net.ssl.SSLException;

import okhttp3.Call;
import okhttp3.ConnectionPool;
import okhttp3.Dns;
import okhttp3.Headers;
import okhttp3.HttpUrl;
import okhttp3.MediaType;
import okhttp3.MultipartBody;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;

/**
 * Blocking calls to the u-tubot backend (ai/CONTRACT.md). Its own OkHttp client: the system's DNS and no proxy, as the backend is the
 * user's own (a LAN address or a tailnet name), and none of the YouTube client's headers or cookies.
 */
public class UtubotClient {
    public static final String API_PREFIX = "/v1";
    private static final MediaType JSON = MediaType.get("application/json; charset=utf-8");
    private static final int CONNECT_TIMEOUT_SEC = 5;
    // Idle connections are dropped before the server's keep-alive (75 s) closes them, so a
    // request never lands on a dead connection ("unexpected end of stream").
    private static final int POOL_MAX_IDLE = 5;
    private static final int POOL_KEEP_ALIVE_SEC = 30;
    private static final int WRITE_TIMEOUT_SEC = 10;
    private static final int LONG_POLL_SLACK_MS = 10_000;
    private static final int IMPORT_TIMEOUT_MS = 30_000;
    private static final int CLIENT_CAPTIONS_TIMEOUT_MS = 30_000;
    private static final int PROGRESS_TIMEOUT_MS = 20_000;
    private static final int MAX_ERROR_CHARS = 120;
    private static final int CHUNK_BYTES = 4096;
    private static final long MAX_SETUP_BYTES = 64 * 1024;
    private static final int DEFAULT_READ_TIMEOUT_SEC = 15;
    /** A recording uploads fast, but the backend's speech-to-text can take a while (its own timeout) */
    private static final int SPEECH_TIMEOUT_MS = 120_000;
    private static final String NO_SPEECH_ERROR = "no_speech";
    private static final int SCREEN_TIMEOUT_MS = 5_000;
    private static final int HTTP_UNAUTHORIZED = 401;
    private static final int HTTP_SERVER_ERROR = 500;
    private static final String LEDGER_PATH = "/ledger";
    private static final String REPORTS_PATH = "/device/reports";
    private static final String SCREEN_PATH = "/device/screen";
    public static final int MAX_SUBTITLE_BYTES = 2 * 1024 * 1024;
    private static final int VIDEO_ID_LENGTH = 11;
    private static final int REQUEST_ID_LENGTH = 12;
    private static final Set<String> ROUTE_WORDS = Set.of("cut-presets", "transcripts");
    private static final UtubotFailureThrottle sThrottle = new UtubotFailureThrottle();
    private static final int HTTP_BAD_REQUEST = 400;
    private static final int HTTP_NOT_FOUND = 404;
    private static final int MAX_ASSESS_VIDEOS = 50;
    private static final int MAX_INBOX_IDS = 200;
    private static final OkHttpClient sBase = new OkHttpClient.Builder()
            .proxy(Proxy.NO_PROXY)
            .dns(Dns.SYSTEM)
            .connectTimeout(CONNECT_TIMEOUT_SEC, TimeUnit.SECONDS)
            .writeTimeout(WRITE_TIMEOUT_SEC, TimeUnit.SECONDS)
            .readTimeout(DEFAULT_READ_TIMEOUT_SEC, TimeUnit.SECONDS)
            .retryOnConnectionFailure(false)
            .connectionPool(new ConnectionPool(POOL_MAX_IDLE, POOL_KEEP_ALIVE_SEC, TimeUnit.SECONDS))
            .build();

    /**
     * The backend answered with an error status
     */
    public static class HttpException extends IOException {
        public final int code;
        /** The machine-readable {@code code} of the backend's own JSON error body ({@code {"error":"...","code":"..."}}), "" for any other answer (a gateway, a proxy) */
        public final String serverCode;

        public HttpException(int code, String message) {
            this(code, message, "");
        }

        public HttpException(int code, String message, String serverCode) {
            super(message);
            this.code = code;
            this.serverCode = serverCode == null ? "" : serverCode;
        }

        public boolean isUnauthorized() {
            return code == HTTP_UNAUTHORIZED;
        }

        /**
         * The backend doesn't know the prompt asked for (e.g. prompt=panel on a backend without the panel prompt)
         */
        public boolean isPromptRejected() {
            return code == HTTP_BAD_REQUEST || code == HTTP_NOT_FOUND;
        }
    }

    public static final class PairResult {
        public final String token;
        public final String user;

        public PairResult(String token, String user) {
            this.token = token;
            this.user = user;
        }
    }

    /**
     * A one-time web sign-in link (`POST /v1/web-login`): the client opens it on the same device to
     * sign the browser into the web admin without a password. Short lived, single use.
     */
    public static final class WebLogin {
        public final String token;
        public final int expiresInS;

        public WebLogin(String token, int expiresInS) {
            this.token = token;
            this.expiresInS = expiresInS;
        }
    }

    /**
     * A short-lived view token for one briefing (`POST /v1/device/briefings/{id}/view`): the token, how long it lives and
     * the viewer path the server suggests. The TV builds its own address from the token and its base (`UtubotBriefingPage`).
     */
    public static final class BriefingView {
        public final String token;
        public final int expiresInS;
        public final String url;

        public BriefingView(String token, int expiresInS, String url) {
            this.token = token;
            this.expiresInS = expiresInS;
            this.url = url;
        }
    }

    /**
     * The Continue watching list with what to cache for the next re-validation (`GET /v1/films/continue`).
     * On a 304 {@link #notModified} is true and {@link #body} is null (the client keeps its stored copy);
     * on a fresh answer {@link #body} is the JSON to store, {@link #etag} the one to send next time.
     */
    public static final class ContinueCache {
        public final String body;
        public final String etag;
        public final boolean notModified;

        public ContinueCache(@Nullable String body, @Nullable String etag, boolean notModified) {
            this.body = body;
            this.etag = etag;
            this.notModified = notModified;
        }
    }

    /**
     * The cut list of a video with what to cache for the next re-validation. On a 304 {@link #notModified}
     * is true and the list is null (the client keeps its copy); {@link #body} is null then too. On a fresh
     * list {@link #body} is the JSON to store on disk, {@link #etag} the one to send next time.
     */
    public static final class CutCache {
        public final CutList cuts;
        public final String body;
        public final String etag;
        public final boolean notModified;

        public CutCache(@Nullable CutList cuts, @Nullable String body, @Nullable String etag, boolean notModified) {
            this.cuts = cuts;
            this.body = body;
            this.etag = etag;
            this.notModified = notModified;
        }
    }

    /**
     * One episode's details the server keeps (`GET /v1/films/episodes/{title_id}/{season}/{episode}`): its synopsis, its
     * score with the source that gave it and its guest stars. A missing value is empty, score 0 and no guests.
     */
    public static final class EpisodeDetails {
        public final String synopsis;
        public final double score;
        public final String scoreSource;
        public final List<GuestStar> guestStars;

        public EpisodeDetails(String synopsis, double score, String scoreSource, List<GuestStar> guestStars) {
            this.synopsis = synopsis == null ? "" : synopsis;
            this.score = score;
            this.scoreSource = scoreSource == null ? "" : scoreSource;
            this.guestStars = guestStars == null ? new ArrayList<>() : guestStars;
        }

        /** The score with its source ("IMDb 8.4", "TVmaze 7.8"), "" when the server names neither */
        public String scoreText() {
            if (score <= 0 || scoreSource.isEmpty()) {
                return "";
            }

            return scoreSource + " " + String.format(java.util.Locale.US, "%.1f", score);
        }

        /** "Guest stars: name (role), ..." up to {@code limit} names, "" when there are none */
        public String guestStarsText(int limit) {
            StringBuilder line = new StringBuilder();
            int count = 0;

            for (GuestStar guest : guestStars) {
                if (guest == null || guest.name.isEmpty() || count >= limit) {
                    continue;
                }

                if (line.length() > 0) {
                    line.append(", ");
                }

                line.append(guest.name);

                if (!guest.role.isEmpty()) {
                    line.append(" (").append(guest.role).append(")");
                }

                count++;
            }

            return count == 0 ? "" : "Guest stars: " + line;
        }
    }

    /** One guest star of an episode: the actor and the role, the role empty when the source names none */
    public static final class GuestStar {
        public final String name;
        public final String role;

        public GuestStar(String name, String role) {
            this.name = name == null ? "" : name;
            this.role = role == null ? "" : role;
        }
    }

    private final String mBaseUrl;
    private final String mToken;
    private final Set<Call> mCalls = ConcurrentHashMap.newKeySet();
    private volatile boolean mIsCancelled;
    private volatile boolean mIsQuiet;
    private volatile boolean mIsBackground;
    @Nullable private String mCutModel;

    /**
     * @param baseUrl the backend address, with or without a trailing slash
     * @param token the user token or empty
     */
    public UtubotClient(String baseUrl, @Nullable String token) {
        mBaseUrl = stripTrailingSlash(baseUrl == null ? "" : baseUrl.trim());
        mToken = token == null ? "" : token.trim();
    }

    public String getBaseUrl() {
        return mBaseUrl;
    }

    /**
     * Both clients talk to the same backend with the same token
     */
    boolean isSameConnectionAs(UtubotClient other) {
        return mBaseUrl.equals(other.mBaseUrl) && mToken.equals(other.mToken);
    }

    /**
     * Cancels the calls of this client in flight, and refuses new ones. Safe from any thread.
     */
    public void cancel() {
        mIsCancelled = true;

        for (Call call : mCalls) {
            call.cancel();
        }
    }

    public boolean isCancelled() {
        return mIsCancelled;
    }

    /**
     * A background client: its calls do not light the working indicator and their failures are not reported to the ledger
     * (the settings sync polls all the time and a server that is down is not a defect to count)
     */
    public UtubotClient quiet() {
        mIsQuiet = true;
        return this;
    }

    /**
     * A request the viewer is not waiting for (a poll for a cut, a prefetch, an upload, a read mark): it is not counted by the
     * working indicator, but its failures are reported like any other's
     */
    public UtubotClient background() {
        mIsBackground = true;
        return this;
    }

    /**
     * The model whose cuts the list shows (`GET /v1/videos/{id}/cuts?model=`); null shows the viewer's default
     */
    public UtubotClient cutModel(@Nullable String model) {
        mCutModel = model;
        return this;
    }

    private boolean isCounted() {
        return !mIsQuiet && !mIsBackground;
    }

    private void busyBegin() {
        if (isCounted()) {
            UtubotBusyTracker.instance().begin();
        }
    }

    private void busyEnd() {
        if (isCounted()) {
            UtubotBusyTracker.instance().end();
        }
    }

    /**
     * The settings this TV should use (ai/CONTRACT.md, "Web settings"): the document, or {@code {"unchanged":true}} when
     * {@code have} is the current version. Answers 404 while the backend has the feature off. With {@code waitMs} above 0 the
     * server may hold the request until the version changes (the long poll); the timeout then also covers the wait.
     */
    public String deviceSettings(int have, int schemaVersion, int waitMs, int timeoutMs) throws IOException {
        HttpUrl.Builder url = urlBuilder("/device/settings").addQueryParameter("schema", String.valueOf(schemaVersion));

        if (have >= 0) {
            url.addQueryParameter("have", String.valueOf(have));

            if (waitMs > 0) {
                url.addQueryParameter("wait_ms", String.valueOf(waitMs));
            }
        }

        return send(authorized(url), timeoutMs + Math.max(0, waitMs));
    }

    /**
     * The user's secrets this TV may hold (Real-Debrid token, add-on address), for this paired TV only: {@code {"rev","secrets":{},
     * "set":[]}} or {@code {"unchanged":true}} when {@code have} is the current revision. 503 while the server has no master key.
     * The answer holds secret values: never log it.
     */
    public String deviceSecrets(int have, int timeoutMs) throws IOException {
        HttpUrl.Builder url = urlBuilder("/device/secrets");

        if (have >= 0) {
            url.addQueryParameter("have", String.valueOf(have));
        }

        return send(authorized(url), timeoutMs);
    }

    /**
     * Keeps this TV's own secret on the server (after its owner agreed on the TV). 409 when the server already has one.
     */
    public void putDeviceSecret(String name, String value, int timeoutMs) throws IOException {
        try {
            send(builder("/device/secrets/" + name, true).put(json(new JSONObject().put("value", value))), timeoutMs);
        } catch (org.json.JSONException e) {
            throw new IOException("bad secret body");
        }
    }

    /**
     * A crash report and player log (ai/CONTRACT.md, "Crash reports and player logs"), gzip of its JSON; the answer holds its id.
     * Not reported to the error ledger when it fails: the uploader retries on its own.
     */
    public String postDeviceReport(byte[] gzipJson, int timeoutMs) throws IOException {
        RequestBody body = RequestBody.create(gzipJson, MediaType.get("application/json; charset=utf-8"));

        return send(builder("/device/reports", true).header("Content-Encoding", "gzip").post(body), timeoutMs);
    }

    /**
     * What this TV shows (ai/CONTRACT.md, "Screen state, frame and asks"): the state document, answered 204. Not reported to the error
     * ledger when it fails: the next change sends it again.
     */
    public void postDeviceScreen(String body) throws IOException {
        send(builder(SCREEN_PATH, true).post(RequestBody.create(body, JSON)), SCREEN_TIMEOUT_MS);
    }

    /**
     * A paired TV asks for a view token for one of its user's briefings (`POST /v1/device/briefings/{id}/view`). The token
     * is bound to this TV and the briefing and expires after the server's view TTL.
     */
    public BriefingView briefingView(String briefingId, int timeoutMs) throws IOException {
        if (!UtubotBriefingPage.isBriefingId(briefingId)) {
            throw new IOException("Bad briefing id");
        }

        return parse(() -> {
            JSONObject answer = new JSONObject(send(
                    authorized(urlBuilder("/device/briefings/" + briefingId + "/view")).post(json(new JSONObject())), timeoutMs));
            return new BriefingView(answer.optString("token", ""), answer.optInt("expires_in_s", 0), answer.optString("url", ""));
        });
    }

    /**
     * The commands queued for this paired TV (`GET /v1/device/commands?wait_ms=`): the long poll is held up to `waitMs` and
     * answers at once when a command arrives.
     */
    public List<UtubotDeviceCommand> deviceCommands(int waitMs) throws IOException {
        HttpUrl.Builder url = urlBuilder("/device/commands");

        if (waitMs > 0) {
            url.addQueryParameter("wait_ms", String.valueOf(waitMs));
        }

        return parse(() -> UtubotDeviceCommand.parseList(send(authorized(url), waitMs + LONG_POLL_SLACK_MS)));
    }

    /**
     * Answers one command this TV was handed (`POST /v1/device/commands/{id}/ack`): done, failed or unsupported.
     */
    public void ackDeviceCommand(String commandId, String state, int timeoutMs) throws IOException {
        if (commandId == null || !commandId.matches("[A-Za-z0-9_-]{1,64}")) {
            throw new IOException("Bad command id");
        }

        parse(() -> send(
                authorized(urlBuilder("/device/commands/" + commandId + "/ack"))
                        .post(json(new JSONObject().put("state", state))),
                timeoutMs));
    }

    /**
     * The subtitles the backend offers for a film's stream ({@code {"subtitles":[{"id","lang","name","score","best"?}]}}): the viewer's
     * language, then English, best release match first. The same client and cache as the film cuts.
     */
    public String filmSubtitles(UtubotFilmPlay film, int timeoutMs) throws IOException {
        return filmSubtitles(film, timeoutMs, false);
    }

    /** {@code fresh}: the add-on is asked again instead of its cached list (the "Request subtitles" of the menu) */
    public String filmSubtitles(UtubotFilmPlay film, int timeoutMs, boolean fresh) throws IOException {
        HttpUrl.Builder url = urlBuilder("/films/subtitles");
        addFilmSubtitleFacts(url, film);

        if (!film.subtitleLanguage().isEmpty()) {
            url.addQueryParameter("lang", film.subtitleLanguage());
        }

        if (fresh) {
            url.addQueryParameter("fresh", "true");
        }

        return send(authorized(url), timeoutMs);
    }

    /** The remembered subtitle choice of the account ({@code GET /films/prefs/subtitles}), as the server's document */
    public String filmSubtitlePrefs(int timeoutMs) throws IOException {
        return send(authorized(urlBuilder("/films/prefs/subtitles")), timeoutMs);
    }

    /** Keeps the whole subtitle document on the server ({@code PUT /films/prefs/subtitles}) */
    public void putFilmSubtitlePrefs(String document, int timeoutMs) throws IOException {
        send(authorized(urlBuilder("/films/prefs/subtitles")).put(RequestBody.create(document, JSON)), timeoutMs);
    }

    /**
     * One of the listed subtitles as WebVTT text, at most {@link #MAX_SUBTITLE_BYTES} long
     */
    public String filmSubtitleFile(UtubotFilmPlay film, String subtitleId, int timeoutMs) throws IOException {
        HttpUrl.Builder url = urlBuilder("/films/subtitles/" + subtitleId + ".vtt");
        addFilmSubtitleFacts(url, film);

        return send(authorized(url), timeoutMs);
    }

    /**
     * Starts a sync job for one of the listed subtitles ({@code POST /films/subtitles/{id}/sync}): the body carries the stream's address,
     * which is never logged, and the release facts go as query parameters like on the list and file routes. Answers the job's state.
     */
    public String filmSubtitleSyncStart(UtubotFilmPlay film, String subtitleId, long durationMs, @Nullable String audioLang,
                                        int timeoutMs) throws IOException {
        HttpUrl.Builder url = urlBuilder("/films/subtitles/" + subtitleId + "/sync");
        addFilmSubtitleFacts(url, film);
        JSONObject body = new JSONObject();

        try {
            body.put("stream_url", film.streamUrl);

            if (durationMs > 0) {
                body.put("duration_ms", durationMs);
            }

            if (audioLang != null && !audioLang.isEmpty()) {
                body.put("audio_lang", audioLang);
            }
        } catch (JSONException e) {
            throw new IOException("bad sync body");
        }

        return send(authorized(url).post(json(body)), timeoutMs);
    }

    /** The state of the sync job ({@code GET /films/subtitles/{id}/sync}): {@link UtubotFilmSubtitleSync} reads the answer */
    public String filmSubtitleSync(UtubotFilmPlay film, String subtitleId, int timeoutMs) throws IOException {
        HttpUrl.Builder url = urlBuilder("/films/subtitles/" + subtitleId + "/sync");
        addFilmSubtitleFacts(url, film);

        return send(authorized(url), timeoutMs);
    }

    /**
     * The details of one episode of a series (`GET /v1/films/episodes/{title_id}/{season}/{episode}`): its synopsis,
     * score with its source and guest stars. The route answers the series' whole list; the episode asked for is returned,
     * null when the list names no such episode.
     */
    @Nullable
    public EpisodeDetails filmEpisodeDetails(String imdb, int season, int episode, int timeoutMs) throws IOException {
        HttpUrl.Builder url = urlBuilder("/films/episodes").addPathSegment(imdb)
                .addPathSegment(String.valueOf(season)).addPathSegment(String.valueOf(episode));

        return parse(() -> {
            JSONArray list = new JSONObject(send(authorized(url), timeoutMs)).optJSONArray("episodes");

            for (int i = 0; list != null && i < list.length(); i++) {
                JSONObject item = list.optJSONObject(i);

                if (item != null && item.optInt("season", 0) == season && item.optInt("episode", 0) == episode) {
                    return parseEpisodeDetails(item);
                }
            }

            return null;
        });
    }

    private static EpisodeDetails parseEpisodeDetails(JSONObject item) {
        String synopsis = string(item, "synopsis").trim();
        double score = item.has("score") && !item.isNull("score") ? item.optDouble("score", 0) : 0;

        if (Double.isNaN(score) || Double.isInfinite(score) || score <= 0 || score > 10) {
            score = 0;
        }

        String source = string(item, "score_source").trim();
        List<GuestStar> guests = new ArrayList<>();
        JSONArray stars = item.optJSONArray("guest_stars");

        for (int i = 0; stars != null && i < stars.length(); i++) {
            JSONObject star = stars.optJSONObject(i);
            String name = star == null ? "" : string(star, "name").trim();

            if (!name.isEmpty()) {
                guests.add(new GuestStar(name, star == null ? "" : string(star, "role").trim()));
            }
        }

        return new EpisodeDetails(synopsis, score, source, guests);
    }

    private static String string(JSONObject object, String key) {
        return object.has(key) && !object.isNull(key) ? object.optString(key, "") : "";
    }

    /** The name of one episode from the server (the meta add-on or its cache); "" when neither has one */
    public String filmEpisodeTitle(String imdb, int season, int episode, int timeoutMs) throws IOException {
        HttpUrl.Builder url = urlBuilder("/films/episode-title")
                .addQueryParameter("imdb", imdb)
                .addQueryParameter("season", String.valueOf(season))
                .addQueryParameter("episode", String.valueOf(episode));
        String body = send(authorized(url), timeoutMs);

        try {
            return new JSONObject(body).optString("name", "");
        } catch (JSONException e) {
            throw new IOException("The episode title answer is not readable");
        }
    }

    /** Keeps a name this TV found for an episode on the server, so the next viewer gets it without a lookup */
    public void rememberFilmEpisodeTitle(String imdb, int season, int episode, String name, int timeoutMs) throws IOException {
        JSONObject body = new JSONObject();

        try {
            body.put("imdb", imdb).put("season", season).put("episode", episode).put("name", name);
        } catch (JSONException e) {
            throw new IOException(e);
        }

        send(authorized(urlBuilder("/films/episode-title")).post(RequestBody.create(body.toString(), JSON)), timeoutMs);
    }

    /**
     * Sends this TV's positions (`PUT /v1/films/progress`, 1 to 50 items); the server keeps the newest of each id. Each item carries the
     * {@code base_updated_ms} it started from (0 for none). Returns the conflicts the server parked in the reply.
     */
    public List<UtubotProgressConflicts.Conflict> putProgress(List<UtubotFilmsProgress.Entry> items) throws IOException {
        JSONArray list = new JSONArray();

        try {
            for (UtubotFilmsProgress.Entry item : items) {
                JSONObject o = new JSONObject().put("id", item.id).put("title_id", item.titleId).put("type", item.type)
                        .put("name", item.name).put("poster", item.poster == null ? "" : item.poster)
                        .put("position_ms", item.positionMs).put("duration_ms", item.durationMs).put("updated_ms", item.updatedAt)
                        .put("device", item.device).put("base_updated_ms", item.baseUpdatedAt);

                if (item.season > 0) {
                    o.put("season", item.season).put("episode", item.episode);
                }

                list.put(o);
            }

            String reply = send(authorized(urlBuilder("/films/progress")).put(json(new JSONObject().put("items", list))), PROGRESS_TIMEOUT_MS);

            return parseConflicts(new JSONObject(reply).optJSONArray("conflicts"));
        } catch (JSONException e) {
            throw new IOException("Bad progress body: " + e.getMessage(), e);
        }
    }

    /** The account's rule for conflicting progress, `ask`, `furthest` or `newest` (`GET /v1/films/prefs/progress`) */
    public String progressConflictMode() throws IOException {
        String body = send(authorized(urlBuilder("/films/prefs/progress")), PROGRESS_TIMEOUT_MS);

        try {
            return new JSONObject(body).getString("progress_conflict");
        } catch (JSONException e) {
            throw new IOException("The progress rule answer is not readable");
        }
    }

    /** Saves the account's rule for conflicting progress (`PUT /v1/films/prefs/progress`); returns the mode the server kept */
    public String setProgressConflictMode(String mode) throws IOException {
        JSONObject body;

        try {
            body = new JSONObject().put("progress_conflict", mode);
        } catch (JSONException e) {
            throw new IOException("Bad progress rule", e);
        }

        String reply = send(authorized(urlBuilder("/films/prefs/progress")).put(json(body)), PROGRESS_TIMEOUT_MS);

        try {
            return new JSONObject(reply).getString("progress_conflict");
        } catch (JSONException e) {
            throw new IOException("The progress rule answer is not readable");
        }
    }

    /** The conflicts the server holds unresolved for this user (`GET /v1/films/progress/conflicts`, at most 50) */
    public List<UtubotProgressConflicts.Conflict> progressConflicts() throws IOException {
        String body = send(authorized(urlBuilder("/films/progress/conflicts")), PROGRESS_TIMEOUT_MS);

        try {
            return parseConflicts(new JSONObject(body).optJSONArray("items"));
        } catch (JSONException e) {
            throw new IOException("The progress conflicts answer is not readable");
        }
    }

    /** Applies the viewer's choice (`POST /v1/films/progress/conflicts/{id}/resolve`); returns the row the server stored */
    public UtubotFilmsProgress.Entry resolveProgressConflict(String id, String choice) throws IOException {
        String reply = send(authorized(urlBuilder("/films/progress/conflicts").addPathSegment(id).addPathSegment("resolve"))
                .post(json(conflictChoice(choice))), PROGRESS_TIMEOUT_MS);

        try {
            return progressItem(new JSONObject(reply).getJSONObject("item"));
        } catch (JSONException e) {
            throw new IOException("The resolve answer is not readable");
        }
    }

    private static JSONObject conflictChoice(String choice) throws IOException {
        try {
            return new JSONObject().put("choice", choice);
        } catch (JSONException e) {
            throw new IOException("Bad conflict choice", e);
        }
    }

    private static List<UtubotProgressConflicts.Conflict> parseConflicts(@Nullable JSONArray list) throws JSONException {
        List<UtubotProgressConflicts.Conflict> conflicts = new ArrayList<>();

        for (int i = 0; list != null && i < list.length(); i++) {
            JSONObject o = list.getJSONObject(i);
            conflicts.add(new UtubotProgressConflicts.Conflict(o.getString("id"), progressItem(o.getJSONObject("mine")),
                    progressItem(o.getJSONObject("theirs")), o.optLong("created_ms", 0)));
        }

        return conflicts;
    }

    /** One progress item of the server's JSON (`mine`, `theirs`, a feed item) */
    static UtubotFilmsProgress.Entry progressItem(JSONObject o) throws JSONException {
        return new UtubotFilmsProgress.Entry(o.getString("id"), o.optString("type", "movie"), o.optString("title_id", o.getString("id")),
                o.optString("name", ""), o.optString("poster", ""), o.optInt("season", 0), o.optInt("episode", 0),
                o.optLong("position_ms", 0), o.optLong("duration_ms", 0), o.optLong("updated_ms", 0), o.optString("device", ""),
                o.optBoolean("removed", false), o.optLong("seq", 0));
    }

    /** The change feed of the progress after {@code since} (`GET /v1/films/progress?since=`), removals included, one page */
    public UtubotFilmProgressSync.Feed progress(long since) throws IOException {
        HttpUrl.Builder url = urlBuilder("/films/progress").addQueryParameter("since", String.valueOf(since));
        String body = send(authorized(url), PROGRESS_TIMEOUT_MS);

        try {
            JSONObject root = new JSONObject(body);
            JSONArray list = root.optJSONArray("items");
            List<UtubotFilmsProgress.Entry> items = new ArrayList<>();

            for (int i = 0; list != null && i < list.length(); i++) {
                items.add(progressItem(list.getJSONObject(i)));
            }

            return new UtubotFilmProgressSync.Feed(root.optLong("seq", Math.max(since, 0)), root.optBoolean("more", false), items);
        } catch (JSONException e) {
            throw new IOException("The progress answer is not readable");
        }
    }

    /** Removes a title from Continue watching on every TV (`DELETE /v1/films/progress/{id}`); the server keeps it as a removal */
    public void deleteProgress(String id) throws IOException {
        send(authorized(urlBuilder("/films/progress").addPathSegment(id)).delete(), PROGRESS_TIMEOUT_MS);
    }

    /**
     * The server's Continue watching list (`GET /v1/films/continue`): a fresh answer with its body and ETag, or a
     * 304 ({@link ContinueCache#notModified} true, no body) when the stored {@code ifNoneMatch} matched and the
     * client keeps its copy. An error status becomes an {@link #send} exception; the stored copy stays.
     *
     * @param ifNoneMatch the ETag of the stored list, or null to always fetch
     */
    public ContinueCache filmsContinue(@Nullable String ifNoneMatch) throws IOException {
        Request.Builder builder = authorized(urlBuilder("/films/continue"));

        if (ifNoneMatch != null) {
            builder.header("If-None-Match", ifNoneMatch);
        }

        try (Response response = sendResponse(builder, PROGRESS_TIMEOUT_MS)) {
            String etag = response.header("ETag");

            if (response.code() == 304) {
                // Nothing changed: the stored copy stays, the ETag to send next time is the one already stored
                return new ContinueCache(null, etag != null ? etag : ifNoneMatch, true);
            }

            String body = response.body() != null ? response.body().string() : "";

            if (!response.isSuccessful()) {
                throw new HttpException(response.code(), "HTTP " + response.code());
            }

            return new ContinueCache(body, etag, false);
        }
    }

    private static void addFilmSubtitleFacts(HttpUrl.Builder url, UtubotFilmPlay film) {
        url.addQueryParameter("source_key", film.sourceKey());
        url.addQueryParameter("file_name", film.streamName);

        if (film.sizeBytes > 0) {
            url.addQueryParameter("size", String.valueOf(film.sizeBytes));
        }
    }

    /**
     * Reports what this TV applied and sends its own changes; the answer is the document plus the result of each change
     */
    public String postDeviceSettings(JSONObject body, int timeoutMs) throws IOException {
        return send(builder("/device/settings", true).post(json(body)), timeoutMs);
    }

    /**
     * @return true when the backend is up (no token needed)
     */
    public boolean health() throws IOException {
        return parse(() -> new JSONObject(send(builder("/health", false), 0)).optBoolean("ok"));
    }

    /**
     * The schema of the cacheable data the backend reports (`GET /v1/health`, no token needed): it changes only when the shape of
     * the answers changes, never with a deploy. A backend that reports none has the first schema.
     */
    public String cacheSchema() throws IOException {
        return parse(() -> new JSONObject(send(builder("/health", false), 0)).optString("cache_schema", "1"));
    }

    /**
     * Exchanges a pairing code for a user token. No token needed.
     */
    public PairResult pair(String code, String device) throws IOException {
        return parse(() -> {
            JSONObject body = new JSONObject().put("code", code).put("device", device);
            JSONObject answer = new JSONObject(send(builder("/pair", false).post(json(body)), 0));
            return new PairResult(answer.getString("token"), answer.optString("user", ""));
        });
    }

    /**
     * Ask the backend for a short-lived, single-use sign-in link to open the web admin on this
     * device (`POST /v1/web-login`). No token needed for the link itself, but the call is made with
     * the caller's bearer token, like every other authenticated route.
     */
    public WebLogin webLogin() throws IOException {
        return parse(() -> {
            JSONObject answer = new JSONObject(
                    send(builder("/web-login", true).post(json(new JSONObject())), 0));
            return new WebLogin(answer.getString("token"), answer.optInt("expires_in_s", 0));
        });
    }

    /**
     * The setup file at an address resolved by {@link UtubotSetup#resolveUrl}. No backend or token needed.
     */
    public static UtubotSetup fetchSetup(String url) throws IOException, UtubotSetup.SetupException {
        Request request = new Request.Builder().url(url).build();
        UtubotBusyTracker.instance().begin();

        try (Response response = sBase.newCall(request).execute()) {
            if (!response.isSuccessful()) {
                throw new HttpException(response.code(), "HTTP " + response.code());
            }

            String body = response.body() != null ? readBounded(response.body().byteStream(), MAX_SETUP_BYTES) : "";

            return UtubotSetup.parse(body);
        } catch (IllegalArgumentException e) {
            throw new UtubotSetup.SetupException("Not a valid address: " + url);
        } finally {
            UtubotBusyTracker.instance().end();
        }
    }

    /**
     * The whole stream as text, which may be shorter than the limit (BufferedSource.readUtf8(n) needs exactly n bytes)
     */
    static String readBounded(InputStream stream, long maxBytes) throws IOException, UtubotSetup.SetupException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] chunk = new byte[CHUNK_BYTES];
        int read;

        while ((read = stream.read(chunk)) != -1) {
            out.write(chunk, 0, read);

            if (out.size() > maxBytes) {
                throw new UtubotSetup.SetupException("The setup file is too large");
            }
        }

        return out.toString(StandardCharsets.UTF_8.name());
    }

    public Me me() throws IOException {
        return parse(() -> UtubotParser.parseMe(send(builder("/me", true), 0)));
    }

    /**
     * @param hardTimeoutMs the whole call is cancelled after it
     */
    public List<Verdict> assess(List<VideoMeta> videos, String section, int waitMs, int hardTimeoutMs) throws IOException {
        if (videos.size() > MAX_ASSESS_VIDEOS) {
            throw new IOException("Too many videos in one assess call: " + videos.size());
        }

        return parse(() -> {
            JSONArray array = new JSONArray();

            for (VideoMeta video : videos) {
                array.put(video.toJson());
            }

            JSONObject body = new JSONObject().put("videos", array).put("section", section).put("wait_ms", waitMs);
            return UtubotParser.parseAssess(send(builder("/assess", true).post(json(body)), hardTimeoutMs));
        });
    }

    public Insight insight(String videoId, @Nullable VideoMeta meta, int waitMs) throws IOException {
        HttpUrl.Builder url = urlBuilder("/videos/" + videoId + "/insight");
        url.addQueryParameter("wait_ms", String.valueOf(waitMs));
        addMeta(url, meta);
        return parse(() -> UtubotParser.parseInsight(send(authorized(url), waitMs + LONG_POLL_SLACK_MS)));
    }

    public Summary summary(String videoId, @Nullable String promptKey, @Nullable VideoMeta meta, int waitMs) throws IOException {
        HttpUrl.Builder url = urlBuilder("/videos/" + videoId + "/summary");
        url.addQueryParameter("wait_ms", String.valueOf(waitMs));

        if (promptKey != null && !promptKey.isEmpty()) {
            url.addQueryParameter("prompt", promptKey);
        }

        addMeta(url, meta);
        return parse(() -> UtubotParser.parseSummary(send(authorized(url), waitMs + LONG_POLL_SLACK_MS)));
    }

    /**
     * Asks the backend to make the transcript of a video without captions in the background
     * (`POST /v1/videos/{id}/transcribe`). The answer says where it stands, like {@link #transcript}.
     */
    public Transcript transcribe(String videoId, @Nullable VideoMeta meta) throws IOException {
        HttpUrl.Builder url = urlBuilder("/videos/" + videoId + "/transcribe");
        addMeta(url, meta);
        return parse(() -> UtubotParser.parseTranscript(send(authorized(url).post(json(new JSONObject())), 0)));
    }

    /**
     * The Retry action (`POST /v1/videos/{id}/retry`): the backend forgets what it remembers about a failure of the video, so the next
     * request really tries again. Stored successes stay.
     */
    public void forgetFailures(String videoId) throws IOException {
        parse(() -> new JSONObject(send(builder("/videos/" + videoId + "/retry", true).post(json(new JSONObject())), 0)).optBoolean("ok"));
    }

    /**
     * Where the transcript of a video stands (`GET /v1/videos/{id}/transcript`): cheap, it never starts any work
     */
    public Transcript transcript(String videoId) throws IOException {
        return parse(() -> UtubotParser.parseTranscript(send(builder("/videos/" + videoId + "/transcript", true), 0)));
    }

    public PromptList prompts() throws IOException {
        return parse(() -> UtubotParser.parsePrompts(send(builder("/prompts", true), 0)));
    }

    public PromptSet importPrompts(String url) throws IOException {
        return parse(() -> UtubotParser.parseImportedSet(
                send(builder("/prompts/import", true).post(json(new JSONObject().put("url", url))), IMPORT_TIMEOUT_MS)));
    }

    public void refreshPrompts() throws IOException {
        send(builder("/prompts/refresh", true).post(json(new JSONObject())), IMPORT_TIMEOUT_MS);
    }

    public void setDefaultPrompt(String key) throws IOException {
        parse(() -> send(builder("/prompts/default", true).put(json(new JSONObject().put("key", key))), 0));
    }

    public Captions captions(String videoId) throws IOException {
        return parse(() -> UtubotParser.parseCaptions(send(builder("/videos/" + videoId + "/captions", true), 0)));
    }

    /**
     * Gives the backend the caption tracks the player already holds (`POST /v1/videos/{id}/captions/client`), so it need not fetch them
     * from YouTube itself. Answers whether the backend kept them.
     */
    public boolean uploadCaptions(String videoId, List<UtubotModels.ClientCaptionTrack> tracks) throws IOException {
        JSONArray array = new JSONArray();

        try {
            for (UtubotModels.ClientCaptionTrack track : tracks) {
                array.put(new JSONObject()
                        .put("lang", track.lang)
                        .put("kind", track.kind)
                        .put("name", track.name)
                        .put("format", track.format)
                        .put("body", track.body)
                        .put("original", track.original));
            }
            return postCaptions(videoId, new JSONObject().put("tracks", array));
        } catch (JSONException e) {
            throw new IOException(e);
        }
    }

    /**
     * Tells the backend the player lists no caption track for the video (`none` with no tracks), so it goes on without YouTube's
     * captions. Answers whether the backend kept something.
     */
    public boolean reportNoCaptions(String videoId) throws IOException {
        try {
            return postCaptions(videoId, new JSONObject().put("tracks", new JSONArray()).put("none", true));
        } catch (JSONException e) {
            throw new IOException(e);
        }
    }

    private boolean postCaptions(String videoId, JSONObject body) throws IOException {
        return parse(() -> new JSONObject(send(builder("/videos/" + videoId + "/captions/client", true)
                .post(json(body)), CLIENT_CAPTIONS_TIMEOUT_MS)).optBoolean("stored"));
    }

    //region Director's cuts

    /**
     * The presets of a video and where their cuts stand (`GET /v1/videos/{id}/cuts`): cheap, it starts nothing
     */
    public CutList cuts(String videoId) throws IOException {
        return cuts(videoId, null);
    }

    /**
     * The presets of a video, with the mode its channel resolves to (`GET /v1/videos/{id}/cuts?channel_id=...`)
     */
    public CutList cuts(String videoId, @Nullable VideoMeta meta) throws IOException {
        return parse(() -> UtubotParser.parseCuts(send(authorized(cutUrl(videoId, meta)), 0)));
    }

    /**
     * Stores a mode for one channel (`PUT /v1/cut-channels/{channel_id}`); null clears it and follows the user default
     */
    public void setChannelMode(String channelId, @Nullable String mode, @Nullable String channelName) throws IOException {
        parse(() -> {
            JSONObject body = new JSONObject();
            body.put("mode", mode == null ? JSONObject.NULL : mode);

            if (channelName != null) {
                body.put("channel_name", channelName);
            }

            return send(authorized(urlBuilder("/cut-channels/" + channelId)).put(json(body)), 0);
        });
    }

    /**
     * Clears a channel's own mode (`DELETE /v1/cut-channels/{channel_id}`), so it follows the user default again
     */
    public void clearChannelMode(String channelId) throws IOException {
        send(authorized(urlBuilder("/cut-channels/" + channelId)).delete(), 0);
    }

    /**
     * The cut list with what to cache for the next re-validation (`GET /v1/videos/{id}/cuts`): a fresh list
     * with its body and ETag, or a 304 (null list, {@code notModified} true) when the {@code ifNoneMatch}
     * matched and the client keeps its cached copy. An error status becomes an {@link #send} exception. The
     * video facts (the channel id) are forwarded, so the served list resolves the picker's default mode the
     * same way the initial fetch does and the cached copy is the one the picker shows.
     *
     * @param ifNoneMatch the ETag of the cached list, or null to always fetch
     * @param meta        the video facts to forward, or null for none
     */
    public CutCache cutsCache(String videoId, @Nullable String ifNoneMatch, @Nullable VideoMeta meta) throws IOException {
        Request.Builder builder = authorized(cutUrl(videoId, meta));

        if (ifNoneMatch != null) {
            builder.header("If-None-Match", ifNoneMatch);
        }

        try (Response response = sendResponse(builder, 0)) {
            String etag = response.header("ETag");

            if (response.code() == 304) {
                // Nothing changed: keep the cached list, the body to cache next time is the one already stored
                return new CutCache(null, null, etag != null ? etag : ifNoneMatch, true);
            }

            String body = response.body() != null ? response.body().string() : "";

            if (!response.isSuccessful()) {
                throw new HttpException(response.code(), "HTTP " + response.code());
            }

            return new CutCache(parse(() -> UtubotParser.parseCuts(body)), body, etag, false);
        }
    }

    /**
     * Asks for a cut (`POST /v1/videos/{id}/cuts`): a preset, a typed prompt, or a waiting request the phone fills. The video facts
     * the caller knows ride along, so the phone queue can show them at once.
     *
     * @param presetId the preset to build, or null
     * @param prompt what to keep, or null (a preset and a prompt are mutually exclusive)
     * @param awaitPrompt true creates a waiting request for the phone instead of building now
     */
    public CutRequest requestCut(String videoId, @Nullable String presetId, @Nullable String prompt, boolean awaitPrompt,
                                 @Nullable VideoMeta meta) throws IOException {
        return requestCut(videoId, presetId, prompt, awaitPrompt, meta, null, false);
    }

    /**
     * The same request with an explicit cut mode (`quick` or `watched`); null follows the caller's default.
     */
    public CutRequest requestCut(String videoId, @Nullable String presetId, @Nullable String prompt, boolean awaitPrompt,
                                 @Nullable VideoMeta meta, @Nullable String mode) throws IOException {
        return requestCut(videoId, presetId, prompt, awaitPrompt, meta, mode, false);
    }

    /**
     * As above; `force` builds from u·tubot's own audio transcript even when the video has captions.
     */
    public CutRequest requestCut(String videoId, @Nullable String presetId, @Nullable String prompt, boolean awaitPrompt,
                                 @Nullable VideoMeta meta, boolean force) throws IOException {
        return requestCut(videoId, presetId, prompt, awaitPrompt, meta, null, force);
    }

    /**
     * The full request: an explicit cut mode and `force`.
     */
    public CutRequest requestCut(String videoId, @Nullable String presetId, @Nullable String prompt, boolean awaitPrompt,
                                 @Nullable VideoMeta meta, @Nullable String mode, boolean force) throws IOException {
        return requestCut(videoId, presetId, prompt, awaitPrompt, meta, mode, force, false);
    }

    /**
     * As above; `rebuild` (a film's cut) builds it again for this release: the stored cut is ignored and the new one replaces it.
     */
    public CutRequest requestCut(String videoId, @Nullable String presetId, @Nullable String prompt, boolean awaitPrompt,
                                  @Nullable VideoMeta meta, @Nullable String mode, boolean force, boolean rebuild) throws IOException {
        return requestCut(videoId, presetId, prompt, awaitPrompt, meta, mode, force, rebuild, null, null, null);
    }

    /**
     * As above; `adjustFrom` (a film's cut) names another release of the title whose ready cut of this preset is carried over by subtitle alignment.
     */
    public CutRequest requestCut(String videoId, @Nullable String presetId, @Nullable String prompt, boolean awaitPrompt,
                                 @Nullable VideoMeta meta, @Nullable String mode, boolean force, boolean rebuild,
                                 @Nullable String adjustFrom) throws IOException {
        return requestCut(videoId, presetId, prompt, awaitPrompt, meta, mode, force, rebuild, adjustFrom, null, null);
    }

    /**
     * As above; `model` names the cut model (null: the server's default) and `sessionId` is the video's model session.
     */
    public CutRequest requestCut(String videoId, @Nullable String presetId, @Nullable String prompt, boolean awaitPrompt,
                                 @Nullable VideoMeta meta, @Nullable String mode, boolean force, boolean rebuild,
                                 @Nullable String adjustFrom, @Nullable String model, @Nullable String sessionId) throws IOException {
        return parse(() -> {
            JSONObject body = new JSONObject();

            if (force) {
                body.put("force", true);
            }

            if (rebuild) {
                body.put("rebuild", true);
            }

            if (adjustFrom != null) {
                body.put("adjust_from", adjustFrom);
            }

            if (awaitPrompt) {
                body.put("await_prompt", true);
            } else if (presetId != null) {
                body.put("preset", presetId);
            } else if (prompt != null) {
                body.put("prompt", prompt);
            } else {
                throw new IOException("A cut needs a preset, a prompt or a waiting request");
            }

            if (mode != null) {
                body.put("mode", mode);
            }

            // A model the owner picked in the picker: build this request with it instead of the server default
            if (model != null) {
                body.put("model", model);
            }

            // Watch it on a film: the server downloads the release itself, so it needs the stream address for this job
            if (UtubotModels.CutMode.WATCHED.equals(mode) && meta != null && meta.film != null && meta.film.streamUrl != null
                    && !meta.film.streamUrl.isEmpty()) {
                body.put("stream_url", meta.film.streamUrl);
            }

            // One id per video: every model call of this cut's build shares it (session affinity at the gateway, prompt cache)
            Request.Builder request = authorized(cutUrl(videoId, meta));
            if (sessionId != null) {
                request.header("x-session-id", sessionId);
            }
            return UtubotParser.parseCutRequest(send(request.post(json(body)), 0));
        });
    }

    /**
     * A film's details opened: asks the server for its Trailer in the background (`POST /v1/videos/{id}/auto-cuts`). The server decides
     * (the account's switch, a film not an episode, once per release); the answer says how many cuts it queued.
     */
    public int askAutoCuts(String videoId, VideoMeta meta) throws IOException {
        return parse(() -> {
            JSONObject answer = new JSONObject(send(authorized(cutBaseUrl(videoId, "/auto-cuts", meta)).post(json(new JSONObject())), 0));
            JSONArray requested = answer.optJSONArray("requested");

            return requested == null ? 0 : requested.length();
        });
    }

    /**
     * The channel rules and the Trailer switch of the account (`GET /v1/auto-cuts/channels`); the web settings edit them
     */
    public AutoCutRules autoCutRules() throws IOException {
        return parse(() -> UtubotParser.parseAutoCutRules(send(authorized(urlBuilder("/auto-cuts/channels")), 0)));
    }

    /**
     * The owner's described cuts ("Your cuts", `GET /v1/own-cuts?video_id=...`): the ones tried on this video and the descriptions of
     * other titles that can be used on it
     */
    public OwnCuts ownCuts(String videoId) throws IOException {
        return parse(() -> UtubotParser.parseOwnCuts(send(authorized(urlBuilder("/own-cuts").addQueryParameter("video_id", videoId)), 0)));
    }

    /**
     * Queues several described cuts on one video at once (`POST /v1/videos/{id}/own-cuts`); each keeps its own request
     */
    public BuildResult buildOwnCuts(String videoId, List<String> keys, @Nullable VideoMeta meta) throws IOException {
        return parse(() -> {
            JSONObject body = new JSONObject().put("keys", new JSONArray(keys));
            return UtubotParser.parseOwnCutsBuild(send(authorized(cutBaseUrl(videoId, "/own-cuts", meta)).post(json(body)), 0));
        });
    }

    /**
     * Names a described cut (`PUT /v1/own-cuts/{key}`); an empty name returns it to the automatic one
     */
    public void renameOwnCut(String key, String name) throws IOException {
        parse(() -> send(authorized(urlBuilder("/own-cuts/" + key)).put(json(new JSONObject().put("name", name))), 0));
    }

    /**
     * Remembers what the viewer chose for a video (`PUT /v1/videos/{id}/cut-choice`): a preset, one of their requests, or off.
     */
    public void chooseCut(String videoId, @Nullable String presetId, @Nullable String requestId, boolean off) throws IOException {
        JSONObject body = new JSONObject();

        try {
            if (off) {
                body.put("off", true);
            } else if (presetId != null) {
                body.put("preset", presetId);
            } else if (requestId != null) {
                body.put("request", requestId);
            } else {
                throw new IOException("A cut choice needs a preset, a request or off");
            }
        } catch (JSONException e) {
            throw new IOException(e.getMessage());
        }

        send(builder("/videos/" + videoId + "/cut-choice", true).put(json(body)), 0);
    }

    /**
     * One cut request, long-polling while it waits or builds (`GET /v1/cuts/{id}`)
     *
     * @param waitMs how long the backend may hold the answer, 0 for its default
     */
    public CutRequest cut(String requestId, int waitMs) throws IOException {
        HttpUrl.Builder url = urlBuilder("/cuts/" + requestId);

        if (waitMs > 0) {
            url.addQueryParameter("wait_ms", String.valueOf(waitMs));
        }

        return parse(() -> UtubotParser.parseCutRequest(send(authorized(url), waitMs + LONG_POLL_SLACK_MS)));
    }

    /**
     * The short address a phone opens straight to a request's cut sheet (`GET /cuts/{id}`, no auth, the backend redirects)
     */
    public String cutRequestUrl(String requestId) {
        return mBaseUrl + "/cuts/" + requestId;
    }

    /**
     * Fills the description of a waiting request and starts the build (`PUT /v1/cut-requests/{id}`)
     *
     * @param requestId the waiting request
     * @param prompt what to keep
     * @param mode the cut mode, or null to follow the request's mode
     */
    public CutRequest fillCutRequest(String requestId, String prompt, @Nullable String mode) throws IOException {
        return parse(() -> {
            JSONObject body = new JSONObject();
            body.put("prompt", prompt);

            if (mode != null) {
                body.put("mode", mode);
            }

            return UtubotParser.parseCutRequest(send(builder("/cut-requests/" + requestId, true).put(json(body)), 0));
        });
    }

    /**
     * The release of a film: its IMDb source key, the stream's file name, size and length, and the subtitle language. Nothing about the
     * viewer; the stream address (it can carry a key) is never sent.
     */
    static void addFilmFacts(HttpUrl.Builder url, UtubotModels.FilmMeta film) {
        for (Map.Entry<String, Object> fact : film.facts().entrySet()) {
            url.addQueryParameter(fact.getKey(), String.valueOf(fact.getValue()));
        }

        if (film.poster != null && !film.poster.isEmpty()) {
            url.addQueryParameter("poster", film.poster);
        }
    }

    private HttpUrl.Builder cutUrl(String videoId, @Nullable VideoMeta meta) throws IOException {
        HttpUrl.Builder url = cutBaseUrl(videoId, "/cuts", meta);

        if (mCutModel != null) {
            url.addQueryParameter("model", mCutModel);
        }

        return url;
    }

    /** A video route with the video facts the cut routes take (`/videos/{id}{suffix}?title=...`) */
    private HttpUrl.Builder cutBaseUrl(String videoId, String suffix, @Nullable VideoMeta meta) throws IOException {
        HttpUrl.Builder url = urlBuilder("/videos/" + videoId + suffix);

        if (meta != null) {
            if (meta.title != null) {
                url.addQueryParameter("title", meta.title);
            }

            if (meta.channel != null) {
                url.addQueryParameter("channel", meta.channel);
            }

            if (meta.channelId != null) {
                url.addQueryParameter("channel_id", meta.channelId);
            }

            if (meta.durationSec > 0) {
                url.addQueryParameter("duration_s", String.valueOf(meta.durationSec));
            }

            if (meta.isLive) {
                url.addQueryParameter("is_live", "true");
            }

            if (meta.film != null) {
                addFilmFacts(url, meta.film);
            }
        }

        return url;
    }

    //endregion

    //region Voice

    /**
     * One recording's text through the backend's speech-to-text (`POST /v1/speech`): the audio is
     * uploaded as multipart and only the text comes back, nothing is stored on the device. The
     * `language` field, when set, is the caller's hint and overrides the server's default.
     *
     * @param audio the recorded bytes, a WAV file for the 16-bit PCM the recorder reads
     * @param filename the recording's file name, so the STT server can pick a decoder
     * @param contentType the recording's MIME type, e.g. "audio/wav"
     * @param languageHint the caller's language, or null to follow the server's default
     */
    public String speech(byte[] audio, String filename, String contentType, @Nullable String languageHint) throws IOException {
        MultipartBody.Builder builder = new MultipartBody.Builder().setType(MultipartBody.FORM);
        builder.addPart(
                new Headers.Builder().add("Content-Disposition", "form-data; name=\"audio\"; filename=\"" + filename + "\"").build(),
                RequestBody.create(audio, MediaType.get(contentType)));

        if (languageHint != null && !languageHint.isEmpty()) {
            builder.addPart(
                    new Headers.Builder().add("Content-Disposition", "form-data; name=\"language\"").build(),
                    RequestBody.create(languageHint.getBytes(StandardCharsets.UTF_8), MediaType.get("text/plain; charset=utf-8")));
        }

        try {
            String response = send(authorized(urlBuilder("/speech")).post(builder.build()), SPEECH_TIMEOUT_MS);
            return new JSONObject(response).optString("text", "");
        } catch (HttpException e) {
            throw new IOException(speechError(e), e);
        } catch (JSONException e) {
            throw new IOException("Invalid speech response: " + e.getMessage(), e);
        }
    }

    //endregion

    //region Processed videos

    /**
     * The caller's recently processed videos (`GET /v1/processed`): cheap, it starts nothing
     *
     * @param limit how many videos, 1 to 200; 0 for the backend's default
     */
    public ProcessedList processed(int limit) throws IOException {
        HttpUrl.Builder url = urlBuilder("/processed");

        if (limit > 0) {
            url.addQueryParameter("limit", String.valueOf(limit));
        }

        return parse(() -> UtubotParser.parseProcessed(send(authorized(url), 0)));
    }

    /**
     * The version history (`GET /v1/changelog`), as the backend sends it: see {@link UtubotChangelog#parse}
     *
     * @param kind {@link UtubotChangelog#KIND_APP} or {@link UtubotChangelog#KIND_BACKEND}
     */
    public String changelogJson(String kind) throws IOException {
        return changelogJson(kind, 0);
    }

    /**
     * @param limit how many of the newest entries to ask for; 0: the backend's default
     */
    public String changelogJson(String kind, int limit) throws IOException {
        HttpUrl.Builder url = urlBuilder("/changelog");
        url.addQueryParameter("kind", kind);

        if (limit > 0) {
            url.addQueryParameter("limit", String.valueOf(limit));
        }

        return send(authorized(url), 0);
    }

    //endregion

    //region Inbox

    /**
     * The caller's results (`GET /v1/inbox`): one item per ready result, newest first, with the unread count. Cheap, it starts nothing
     *
     * @param limit how many items, 1 to 200; 0 for the backend's default
     */
    public InboxList inbox(int limit) throws IOException {
        HttpUrl.Builder url = urlBuilder("/inbox");

        if (limit > 0) {
            url.addQueryParameter("limit", String.valueOf(limit));
        }

        return parse(() -> UtubotParser.parseInbox(send(authorized(url), 0)));
    }

    /**
     * The caller's results grouped one tile per video (`GET /v1/inbox/videos`): deliberate videos first, summary-only
     * videos below, each with all its results and pending work. Cheap, it starts nothing
     *
     * @param limit how many videos, 1 to 200; 0 for the backend's default
     */
    public InboxVideoList inboxVideos(int limit) throws IOException {
        HttpUrl.Builder url = urlBuilder("/inbox/videos");

        if (limit > 0) {
            url.addQueryParameter("limit", String.valueOf(limit));
        }

        return parse(() -> UtubotParser.parseInboxVideos(send(authorized(url), 0)));
    }

    /**
     * Marks items read (`POST /v1/inbox/read`): the state is per user, so any client of the user can set it
     *
     * @param ids the item ids, at most {@link #MAX_INBOX_IDS}
     */
    public void readInbox(List<Long> ids) throws IOException {
        send(builder("/inbox/read", true).post(json(body(ids))), 0);
    }

    /**
     * Marks every item of the caller read (`POST /v1/inbox/read-all`)
     */
    public void readAllInbox() throws IOException {
        send(builder("/inbox/read-all", true).post(json(new JSONObject())), 0);
    }

    /**
     * Hides items (`POST /v1/inbox/dismiss`): a read-only flag, the item can be created again later
     *
     * @param ids the item ids, at most {@link #MAX_INBOX_IDS}
     */
    public void dismissInbox(List<Long> ids) throws IOException {
        send(builder("/inbox/dismiss", true).post(json(body(ids))), 0);
    }

    private static JSONObject body(List<Long> ids) throws IOException {
        if (ids.size() > MAX_INBOX_IDS) {
            throw new IOException("Too many inbox ids in one call: " + ids.size());
        }

        try {
            JSONArray array = new JSONArray();

            for (Long id : ids) {
                array.put(id);
            }

            return new JSONObject().put("ids", array);
        } catch (JSONException e) {
            throw new IOException(e);
        }
    }

    //endregion

    //region Later shelf

    /**
     * The caller's slow pipeline (`GET /v1/shelf`): the waiting, processing and ready videos, in that order. Cheap, it starts nothing
     *
     * @param limit how many videos in all groups, 1 to 200; 0 for the backend's default
     */
    public ShelfList shelf(int limit) throws IOException {
        HttpUrl.Builder url = urlBuilder("/shelf");

        if (limit > 0) {
            url.addQueryParameter("limit", String.valueOf(limit));
        }

        return parse(() -> UtubotParser.parseShelf(send(authorized(url), 0)));
    }

    //endregion

    /**
     * @return the status of the queued job: queued, running, ready or failed
     */
    public String prepareCaptions(String videoId) throws IOException {
        return prepareCaptions(videoId, false);
    }

    public String prepareCaptions(String videoId, boolean force) throws IOException {
        return parse(() -> {
            JSONObject body = new JSONObject().put("lang", "auto").put("translate_to", JSONObject.NULL)
                    .put("force", force);
            return new JSONObject(send(builder("/videos/" + videoId + "/captions", true).post(json(body)), 0)).optString("status", "queued");
        });
    }

    /**
     * The file of a caption track, at most {@link UtubotCaptionStore#MAX_FILE_BYTES} long
     */
    public byte[] captionFile(String trackUrl) throws IOException {
        String url = captionUrl(trackUrl);
        Request.Builder builder;

        try {
            builder = new Request.Builder().url(url);
        } catch (IllegalArgumentException e) {
            throw new IOException("Bad caption address: " + url);
        }

        String authorization = authorizationFor(url);

        if (authorization != null) {
            builder.header("Authorization", authorization);
        }

        if (mIsCancelled) {
            throw new IOException("Cancelled");
        }

        Call call = sBase.newCall(builder.build());
        mCalls.add(call);

        busyBegin();

        try (Response response = call.execute()) {
            if (!response.isSuccessful()) {
                throw new HttpException(response.code(), "HTTP " + response.code());
            }

            return response.body() != null ? readBoundedBytes(response.body().byteStream(), UtubotCaptionStore.MAX_FILE_BYTES) : new byte[0];
        } finally {
            mCalls.remove(call);
            busyEnd();
        }
    }

    private static byte[] readBoundedBytes(InputStream stream, int maxBytes) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] chunk = new byte[CHUNK_BYTES];
        int read;

        while ((read = stream.read(chunk)) != -1) {
            out.write(chunk, 0, read);

            if (out.size() > maxBytes) {
                throw new IOException("The file is too large");
            }
        }

        return out.toByteArray();
    }

    /**
     * The absolute address of a caption file
     */
    public String captionUrl(String trackUrl) {
        return trackUrl.startsWith("http") ? trackUrl : mBaseUrl + trackUrl;
    }

    /**
     * The Authorization header value for an address of the backend, null for anything else or without a token. The token never
     * leaves for a foreign address: scheme, host and port must be the backend's exactly (a prefix of the text is not enough:
     * https://backend.example.com.evil.net/ starts with https://backend.example.com) and the path must lie under the backend's.
     */
    @Nullable
    public String authorizationFor(@Nullable String absoluteUrl) {
        if (mToken.isEmpty() || absoluteUrl == null) {
            return null;
        }

        HttpUrl base = HttpUrl.parse(mBaseUrl);
        HttpUrl target = HttpUrl.parse(absoluteUrl.trim());

        return base != null && target != null && isUnder(base, target) ? "Bearer " + mToken : null;
    }

    private static boolean isUnder(HttpUrl base, HttpUrl target) {
        if (!base.scheme().equals(target.scheme()) || !base.host().equals(target.host()) || base.port() != target.port()) {
            return false;
        }

        List<String> basePath = withoutTrailingEmpty(base.encodedPathSegments());
        List<String> targetPath = target.encodedPathSegments();

        return targetPath.size() >= basePath.size() && targetPath.subList(0, basePath.size()).equals(basePath);
    }

    private static List<String> withoutTrailingEmpty(List<String> segments) {
        int size = segments.size();

        while (size > 0 && segments.get(size - 1).isEmpty()) {
            size--;
        }

        return segments.subList(0, size);
    }

    private interface Parser<T> {
        T parse() throws JSONException, IOException;
    }

    private static <T> T parse(Parser<T> parser) throws IOException {
        try {
            return parser.parse();
        } catch (JSONException e) {
            throw new IOException("Bad answer: " + e.getMessage(), e);
        }
    }

    private static RequestBody json(JSONObject body) {
        return RequestBody.create(body.toString(), JSON);
    }

    private static void addMeta(HttpUrl.Builder url, @Nullable VideoMeta meta) {
        if (meta == null) {
            return;
        }

        if (meta.title != null) {
            url.addQueryParameter("title", meta.title);
        }

        if (meta.channel != null) {
            url.addQueryParameter("channel", meta.channel);
        }

        if (meta.durationSec > 0) {
            url.addQueryParameter("duration_s", String.valueOf(meta.durationSec));
        }
    }

    private Request.Builder builder(String path, boolean auth) throws IOException {
        Request.Builder builder = new Request.Builder().url(urlBuilder(path).build());
        return auth ? withToken(builder) : builder;
    }

    private Request.Builder authorized(HttpUrl.Builder url) {
        return withToken(new Request.Builder().url(url.build()));
    }

    private Request.Builder withToken(Request.Builder builder) {
        return mToken.isEmpty() ? builder : builder.header("Authorization", "Bearer " + mToken);
    }

    /**
     * @param timeoutMs the whole call is cancelled after it, 0 for the client's defaults
     */
    private String send(Request.Builder builder, int timeoutMs) throws IOException {
        OkHttpClient client = timeoutMs > 0 ? sBase.newBuilder()
                .callTimeout(timeoutMs, TimeUnit.MILLISECONDS)
                .readTimeout(timeoutMs, TimeUnit.MILLISECONDS)
                .build() : sBase;
        Request request = builder.build();

        if (mIsCancelled) {
            throw new IOException("Cancelled");
        }

        try {
            try {
                return execute(client, request);
            } catch (IOException e) {
                if (!isDroppedConnection(request, e)) {
                    throw e;
                }

                // The pool handed out an idle connection that the server had closed: the second try opens a fresh one
                return execute(client, request);
            }
        } catch (IOException e) {
            reportFailure(request, e);
            throw e;
        }
    }

    /**
     * Tell the backend's error ledger about a failure of the app's own call (the backend unreachable, a timeout, a 5xx). Fire and
     * forget on its own thread; a rejected, cancelled or unauthorized call is the user's or the setup's business, not a failure
     * to count, and the report call itself is never reported.
     */
    private void reportFailure(Request request, IOException error) {
        String path = request.url().encodedPath();
        boolean clientSide = !(error instanceof HttpException) || ((HttpException) error).code >= HTTP_SERVER_ERROR;

        if (mIsCancelled || mIsQuiet || mToken.isEmpty() || path.endsWith(LEDGER_PATH) || path.endsWith(REPORTS_PATH)
                || path.endsWith(SCREEN_PATH) || !clientSide) {
            return;
        }

        String operation = request.method() + " " + maskIds(path.replaceFirst("^" + API_PREFIX, ""));
        String message = abbreviate(error.getMessage() == null ? error.getClass().getSimpleName() : error.getMessage());

        if (!sThrottle.shouldReport(operation, message, System.currentTimeMillis())) {
            return;
        }

        Request.Builder report;

        try {
            JSONObject body = new JSONObject().put("component", "client").put("operation", operation).put("message", message)
                    .put("detail", error.getClass().getSimpleName());
            report = builder(LEDGER_PATH, true).post(json(body));
        } catch (IOException | JSONException e) {
            return;
        }

        Request built = report.build();
        Thread thread = new Thread(() -> {
            try (Response ignored = sBase.newCall(built).execute()) {
                // The ledger is best effort
            } catch (IOException e) {
                // The backend is the thing that failed; nothing more to do
            }
        }, "utubot-ledger");
        thread.setDaemon(true);
        thread.start();
    }

    /**
     * Like {@link #send} but returns the response itself, so a 304 (not an error status) can be read for its
     * ETag instead of being turned into an {@link #send} exception. The caller owns the response and closes it.
     */
    private Response sendResponse(Request.Builder builder, int timeoutMs) throws IOException {
        OkHttpClient client = timeoutMs > 0 ? sBase.newBuilder()
                .callTimeout(timeoutMs, TimeUnit.MILLISECONDS)
                .readTimeout(timeoutMs, TimeUnit.MILLISECONDS)
                .build() : sBase;
        Request request = builder.build();

        if (mIsCancelled) {
            throw new IOException("Cancelled");
        }

        try {
            return executeResponse(client, request);
        } catch (IOException e) {
            if (!isDroppedConnection(request, e)) {
                throw e;
            }

            // The pool handed out an idle connection that the server had closed: the second try opens a fresh one
            return executeResponse(client, request);
        }
    }

    /**
     * A GET that failed for a reason a second try can cure: the server closed a kept-alive connection (the client doesn't retry
     * by itself, so no request is sent twice by accident). Timeouts, refused or unresolvable hosts, TLS and error statuses are not.
     */
    private boolean isDroppedConnection(Request request, IOException error) {
        return "GET".equals(request.method()) && !mIsCancelled && !(error instanceof HttpException) && !(error instanceof InterruptedIOException) &&
                !(error instanceof UnknownHostException) && !(error instanceof ConnectException) && !(error instanceof SSLException);
    }

    private String execute(OkHttpClient client, Request request) throws IOException {
        Call call = client.newCall(request);
        mCalls.add(call);
        busyBegin();

        try {
            if (mIsCancelled) {
                call.cancel();
            }

            try (Response response = call.execute()) {
                String body = response.body() != null ? response.body().string() : "";

                if (!response.isSuccessful()) {
                    throw new HttpException(response.code(), "HTTP " + response.code() + ": " + abbreviate(body), serverCodeOf(body));
                }

                return body;
            }
        } finally {
            mCalls.remove(call);
            busyEnd();
        }
    }

    /**
     * Executes a request and returns it open, so a 304 can be read for its ETag without being an error status.
     * The caller owns the response and closes it.
     */
    private Response executeResponse(OkHttpClient client, Request request) throws IOException {
        Call call = client.newCall(request);
        mCalls.add(call);
        busyBegin();

        try {
            if (mIsCancelled) {
                call.cancel();
            }

            return call.execute();
        } finally {
            mCalls.remove(call);
            busyEnd();
        }
    }

    private HttpUrl.Builder urlBuilder(String path) throws IOException {
        HttpUrl base = HttpUrl.parse(mBaseUrl + API_PREFIX + path);

        if (base == null) {
            throw new IOException("Bad backend address: " + mBaseUrl);
        }

        return base.newBuilder();
    }

    private static String stripTrailingSlash(String url) {
        return url.endsWith("/") ? url.substring(0, url.length() - 1) : url;
    }

    /** The {@code code} of the backend's JSON error body, "" when the body is not one (an HTML page of a gateway, text of a proxy) */
    static String serverCodeOf(String body) {
        try {
            return new JSONObject(body).optString("code", "");
        } catch (org.json.JSONException e) {
            return "";
        }
    }

    private static String abbreviate(String text) {
        return text.length() > MAX_ERROR_CHARS ? text.substring(0, MAX_ERROR_CHARS) : text;
    }

    /**
     * The path of a ledger report with the ids it may carry hidden: a whole segment that is a video id (11 characters) or a
     * request id (12 lowercase hex characters) becomes `{id}`, and a route word stays as it is, so the admin page can tell one
     * route from another. A word that only looks like an id is masked as well, which is the safe side: no id reaches the ledger.
     * Only whole segments are masked, never a run inside a longer token. It never throws: an empty path gives an empty string.
     */
    static String maskIds(String path) {
        String[] segments = path.split("/", -1);
        StringBuilder masked = new StringBuilder();

        for (int i = 0; i < segments.length; i++) {
            if (i > 0) {
                masked.append('/');
            }

            String segment = segments[i];
            boolean videoId = segment.length() == VIDEO_ID_LENGTH && segment.matches("[0-9A-Za-z_-]+");
            boolean requestId = segment.length() == REQUEST_ID_LENGTH && segment.matches("[0-9a-f]+");

            masked.append(!ROUTE_WORDS.contains(segment) && (videoId || requestId) ? "{id}" : segment);
        }

        return masked.toString();
    }

    /**
     * The backend's own error text for a failed speech upload (`{"error":"..."}`), stripped of the
     * "HTTP <code>:" prefix, so the owner sees the plain reason instead of the JSON wrapper. The
     * `no_speech` answer (silence, too short or filler only) is the same friendly message as an empty transcript.
     */
    private static String speechError(HttpException error) {
        String message = error.getMessage();
        int start = message.indexOf('{');
        String json = start >= 0 ? message.substring(start) : message;

        try {
            String speechError = new JSONObject(json).optString("error");

            if (NO_SPEECH_ERROR.equals(speechError)) {
                return UtubotSpeechInput.ERROR_EMPTY;
            }

            return !speechError.isEmpty() ? speechError : message;
        } catch (JSONException e) {
            return message;
        }
    }
}
