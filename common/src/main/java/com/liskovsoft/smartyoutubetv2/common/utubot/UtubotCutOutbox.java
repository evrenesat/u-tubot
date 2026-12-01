package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.annotation.SuppressLint;
import android.content.Context;
import android.content.SharedPreferences;
import android.os.Handler;
import android.os.Looper;

import androidx.annotation.Nullable;

import com.liskovsoft.sharedutils.mylogger.Log;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutRequest;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.FilmMeta;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.VideoMeta;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;

/**
 * The cut requests this TV has been asked for and the backend has not confirmed yet. Choosing a preset saves the request here at once
 * (one per video, preset and mode, so a second press is the same request); a background sender delivers it when the backend can be
 * reached, with a growing pause between tries, and the list survives an app restart. An item leaves it only when the backend
 * confirms it or answers with an error that asking again cannot change (the reason stays on the row until the viewer asks again).
 * Once delivered, the request follows the usual cut-ready notice path.
 */
public final class UtubotCutOutbox {
    private static final String TAG = UtubotCutOutbox.class.getSimpleName();
    private static final String PREFS = "utubot_cut_outbox";
    private static final String KEY_ITEMS = "items";
    static final long FIRST_RETRY_MS = 5_000;
    static final long MAX_RETRY_MS = 5 * 60_000;
    static final int RETRY_GROWTH = 3;
    static final int MAX_ITEMS = 50;
    private static final int HTTP_CLIENT_ERROR_FIRST = 400;
    private static final int HTTP_CLIENT_ERROR_LAST = 499;
    private static final int HTTP_UNAUTHORIZED = 401;
    private static final int HTTP_TIMEOUT = 408;
    private static final int HTTP_TOO_MANY = 429;
    @SuppressLint("StaticFieldLeak")
    private static UtubotCutOutbox sInstance;

    /** One request on its way */
    public static final class Item {
        public final String videoId;
        @Nullable public final String presetId;
        @Nullable public final String prompt;
        @Nullable public final String mode;
        /** The model the owner picked in the picker for this request (null follows the server default) */
        @Nullable public final String model;
        public final boolean force;
        @Nullable public final String title;
        @Nullable public final VideoMeta meta;
        public final long createdMs;
        int attempts;
        long nextAttemptMs;
        /** Set when the backend refused the request for good; null while it is still to be sent */
        @Nullable String error;

        public Item(String videoId, @Nullable String presetId, @Nullable String prompt, @Nullable String mode, @Nullable String model, boolean force,
                    @Nullable String title, @Nullable VideoMeta meta, long createdMs) {
            this.videoId = videoId;
            this.presetId = presetId;
            this.prompt = prompt;
            this.mode = mode;
            this.model = model;
            this.force = force;
            this.title = title;
            this.meta = meta;
            this.createdMs = createdMs;
        }

        /** Two presses of one preset in one mode and with one model are one request */
        public String key() {
            return videoId + "|" + (presetId != null ? presetId : "prompt:" + (prompt == null ? "" : prompt)) + "|" + (mode == null ? "" : mode)
                    + "|" + (model == null ? "" : model) + "|" + force;
        }

        public boolean isFailed() {
            return error != null;
        }

        @Nullable
        public String error() {
            return error;
        }

        public int attempts() {
            return attempts;
        }

        public long nextAttemptMs() {
            return nextAttemptMs;
        }
    }

    /** Sends one request to the backend; throws {@link UtubotClient.HttpException} for an answer with an error status */
    public interface Transport {
        CutRequest send(Item item) throws IOException;
    }

    /** What happens to an item; called on the sender's thread */
    public interface Listener {
        void delivered(Item item, CutRequest request);

        void refused(Item item, String reason);
    }

    private final SharedPreferences mPrefs;
    private final Transport mTransport;
    private final Listener mListener;
    private final Object mLock = new Object();
    private final List<Item> mItems = new ArrayList<>();
    @Nullable private ScheduledExecutorService mExecutor;
    private boolean mLoaded;
    private boolean mScheduled;

    /** Whether {@link #kick} sends in the background; tests turn it off and call {@link #process} themselves */
    private final boolean mBackground;

    UtubotCutOutbox(SharedPreferences prefs, Transport transport, Listener listener) {
        this(prefs, transport, listener, true);
    }

    UtubotCutOutbox(SharedPreferences prefs, Transport transport, Listener listener, boolean background) {
        mBackground = background;
        mPrefs = prefs;
        mTransport = transport;
        mListener = listener;
    }

    public static synchronized UtubotCutOutbox instance(Context context) {
        if (sInstance == null) {
            Context app = context.getApplicationContext();
            Handler main = new Handler(Looper.getMainLooper());
            sInstance = new UtubotCutOutbox(app.getSharedPreferences(PREFS, Context.MODE_PRIVATE),
                    item -> {
                        UtubotClient client = UtubotManager.instance(app).newClient().background();

                        return client.requestCut(item.videoId, item.presetId, item.prompt, false, item.meta, item.mode, item.force, false, null,
                                item.model, UtubotCutSession.idFor(item.videoId));
                    },
                    new Listener() {
                        @Override
                        public void delivered(Item item, CutRequest request) {
                            main.post(() -> UtubotCutOutboxEvents.delivered(app, item, request));
                        }

                        @Override
                        public void refused(Item item, String reason) {
                            main.post(() -> UtubotCutOutboxEvents.refused(app, item, reason));
                        }
                    });
        }

        return sInstance;
    }

    /**
     * Saves a request to send. The same request pressed again is not added twice; one that was refused is asked again.
     */
    public Item enqueue(Item item, long nowMs) {
        Item kept;

        synchronized (mLock) {
            load();
            kept = find(item.key());

            if (kept == null) {
                item.nextAttemptMs = nowMs;
                mItems.add(item);
                trim();
                kept = item;
            } else if (kept.isFailed()) {
                kept.error = null;
                kept.attempts = 0;
                kept.nextAttemptMs = nowMs;
            }

            save();
        }

        kick();

        return kept;
    }

    /** The request kept for a preset of a video, in any mode and with the picked model, or null */
    @Nullable
    public Item find(String videoId, @Nullable String presetId, @Nullable String mode, @Nullable String model) {
        synchronized (mLock) {
            load();

            for (Item item : mItems) {
                if (item.videoId.equals(videoId) && java.util.Objects.equals(item.presetId, presetId)
                        && (mode == null || mode.equals(item.mode) || item.mode == null)
                        && java.util.Objects.equals(item.model, model)) {
                    return item;
                }
            }

            return null;
        }
    }

    public List<Item> items() {
        synchronized (mLock) {
            load();

            return new ArrayList<>(mItems);
        }
    }

    /** The viewer let go of a request that was refused */
    public void dismiss(Item item) {
        synchronized (mLock) {
            load();
            mItems.remove(item);
            save();
        }
    }

    /** The pause before the try after the given number of failed ones: grows by a factor each time up to a ceiling */
    static long backoffMs(int failedAttempts) {
        long delay = FIRST_RETRY_MS;

        for (int i = 1; i < failedAttempts && delay < MAX_RETRY_MS; i++) {
            delay *= RETRY_GROWTH;
        }

        return Math.min(delay, MAX_RETRY_MS);
    }

    /** An answer that asking again does not change: a client error, but not a timeout, a rate limit or a sign-in that can be fixed */
    static boolean isPermanent(IOException error) {
        if (!(error instanceof UtubotClient.HttpException)) {
            return false;
        }

        int code = ((UtubotClient.HttpException) error).code;

        return code >= HTTP_CLIENT_ERROR_FIRST && code <= HTTP_CLIENT_ERROR_LAST
                && code != HTTP_UNAUTHORIZED && code != HTTP_TIMEOUT && code != HTTP_TOO_MANY;
    }

    /**
     * Sends every item that is due. Returns when the next one is due (a time in ms), or {@code Long.MAX_VALUE} when nothing is waiting.
     */
    public long process(long nowMs) {
        while (true) {
            Item due = null;
            long next = Long.MAX_VALUE;

            synchronized (mLock) {
                load();

                for (Item item : mItems) {
                    if (item.isFailed()) {
                        continue;
                    }

                    if (item.nextAttemptMs <= nowMs && due == null) {
                        due = item;
                    } else if (item.nextAttemptMs > nowMs) {
                        next = Math.min(next, item.nextAttemptMs);
                    }
                }
            }

            if (due == null) {
                return next;
            }

            try {
                CutRequest request = mTransport.send(due);

                synchronized (mLock) {
                    mItems.remove(due);
                    save();
                }

                mListener.delivered(due, request);
            } catch (IOException e) {
                Log.d(TAG, "Cut request of %s not sent: %s", due.videoId, e.getMessage());

                if (isPermanent(e)) {
                    String reason = e.getMessage() != null ? e.getMessage() : "refused";

                    synchronized (mLock) {
                        due.error = reason;
                        save();
                    }

                    mListener.refused(due, reason);
                } else {
                    synchronized (mLock) {
                        due.attempts++;
                        due.nextAttemptMs = nowMs + backoffMs(due.attempts);
                        save();
                    }
                }
            }
        }
    }

    /** Tries now, in the background, and again when the next item is due */
    public void kick() {
        if (!mBackground) {
            return;
        }

        synchronized (mLock) {
            if (mScheduled) {
                return;
            }

            mScheduled = true;
        }

        executor().execute(this::run);
    }

    private void run() {
        long next;

        try {
            synchronized (mLock) {
                mScheduled = false;
            }

            next = process(System.currentTimeMillis());
        } catch (RuntimeException e) {
            Log.e(TAG, "Cut outbox failed: %s", e.getMessage());
            next = System.currentTimeMillis() + MAX_RETRY_MS;
        }

        if (next != Long.MAX_VALUE) {
            synchronized (mLock) {
                if (mScheduled) {
                    return;
                }

                mScheduled = true;
            }

            executor().schedule(this::run, Math.max(0, next - System.currentTimeMillis()), TimeUnit.MILLISECONDS);
        }
    }

    private synchronized ScheduledExecutorService executor() {
        if (mExecutor == null) {
            mExecutor = Executors.newSingleThreadScheduledExecutor(runnable -> {
                Thread thread = new Thread(runnable, "utubot-cut-outbox");
                thread.setDaemon(true);

                return thread;
            });
        }

        return mExecutor;
    }

    @Nullable
    private Item find(String key) {
        for (Item item : mItems) {
            if (item.key().equals(key)) {
                return item;
            }
        }

        return null;
    }

    /** At most {@link #MAX_ITEMS}: the refused ones go first, then the oldest */
    private void trim() {
        while (mItems.size() > MAX_ITEMS) {
            Item drop = null;

            for (Item item : mItems) {
                if (drop == null || (item.isFailed() && !drop.isFailed())) {
                    drop = item;
                }
            }

            mItems.remove(drop);
        }
    }

    private void load() {
        if (mLoaded) {
            return;
        }

        mLoaded = true;

        try {
            JSONArray array = new JSONArray(mPrefs.getString(KEY_ITEMS, "[]"));

            for (int i = 0; i < array.length(); i++) {
                mItems.add(fromJson(array.getJSONObject(i)));
            }
        } catch (JSONException e) {
            Log.e(TAG, "Cut outbox unreadable: %s", e.getMessage());
        }
    }

    private void save() {
        try {
            JSONArray array = new JSONArray();

            for (Item item : mItems) {
                array.put(toJson(item));
            }

            mPrefs.edit().putString(KEY_ITEMS, array.toString()).commit();
        } catch (JSONException e) {
            Log.e(TAG, "Cut outbox not saved: %s", e.getMessage());
        }
    }

    static JSONObject toJson(Item item) throws JSONException {
        JSONObject json = new JSONObject();
        json.put("videoId", item.videoId);
        json.put("presetId", item.presetId == null ? JSONObject.NULL : item.presetId);
        json.put("prompt", item.prompt == null ? JSONObject.NULL : item.prompt);
        json.put("mode", item.mode == null ? JSONObject.NULL : item.mode);
        json.put("model", item.model == null ? JSONObject.NULL : item.model);
        json.put("force", item.force);
        json.put("title", item.title == null ? JSONObject.NULL : item.title);
        json.put("createdMs", item.createdMs);
        json.put("attempts", item.attempts);
        json.put("nextAttemptMs", item.nextAttemptMs);
        json.put("error", item.error == null ? JSONObject.NULL : item.error);

        if (item.meta != null) {
            json.put("meta", metaToJson(item.meta));
        }

        return json;
    }

    static Item fromJson(JSONObject json) throws JSONException {
        VideoMeta meta = json.has("meta") ? metaFromJson(json.getJSONObject("meta")) : null;
        Item item = new Item(json.getString("videoId"), optString(json, "presetId"), optString(json, "prompt"), optString(json, "mode"),
                optString(json, "model"), json.optBoolean("force"), optString(json, "title"), meta, json.optLong("createdMs"));
        item.attempts = json.optInt("attempts");
        item.nextAttemptMs = json.optLong("nextAttemptMs");
        item.error = optString(json, "error");

        return item;
    }

    /** The facts the cut request URL carries (see {@code UtubotClient.cutUrl}) */
    private static JSONObject metaToJson(VideoMeta meta) throws JSONException {
        JSONObject json = new JSONObject();
        json.put("videoId", meta.videoId);
        json.put("title", meta.title == null ? JSONObject.NULL : meta.title);
        json.put("channel", meta.channel == null ? JSONObject.NULL : meta.channel);
        json.put("channelId", meta.channelId == null ? JSONObject.NULL : meta.channelId);
        json.put("durationSec", meta.durationSec);
        json.put("isLive", meta.isLive);

        if (meta.film != null) {
            FilmMeta film = meta.film;
            JSONObject f = new JSONObject();
            f.put("sourceKey", film.sourceKey);
            f.put("releaseKey", film.releaseKey);
            f.put("releaseDurationMs", film.releaseDurationMs);
            f.put("fileName", film.fileName == null ? JSONObject.NULL : film.fileName);
            f.put("streamSize", film.streamSize);
            f.put("streamFps", (double) film.streamFps);
            f.put("subtitleLanguage", film.subtitleLanguage == null ? JSONObject.NULL : film.subtitleLanguage);
            f.put("poster", film.poster == null ? JSONObject.NULL : film.poster);
            json.put("film", f);
        }

        return json;
    }

    private static VideoMeta metaFromJson(JSONObject json) {
        VideoMeta meta = new VideoMeta();
        meta.videoId = optString(json, "videoId");
        meta.title = optString(json, "title");
        meta.channel = optString(json, "channel");
        meta.channelId = optString(json, "channelId");
        meta.durationSec = json.optLong("durationSec");
        meta.isLive = json.optBoolean("isLive");
        JSONObject f = json.optJSONObject("film");

        if (f != null) {
            FilmMeta film = new FilmMeta();
            film.sourceKey = optString(f, "sourceKey");
            film.releaseKey = optString(f, "releaseKey");
            film.releaseDurationMs = f.optLong("releaseDurationMs");
            film.fileName = optString(f, "fileName");
            film.streamSize = f.optLong("streamSize");
            film.streamFps = (float) f.optDouble("streamFps", 0);
            film.subtitleLanguage = optString(f, "subtitleLanguage");
            film.poster = optString(f, "poster");
            meta.film = film;
        }

        return meta;
    }

    @Nullable
    private static String optString(JSONObject json, String key) {
        return json.isNull(key) || !json.has(key) ? null : json.optString(key);
    }
}
