package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.annotation.SuppressLint;
import android.content.Context;
import android.content.SharedPreferences;

import com.liskovsoft.smartyoutubetv2.common.BuildConfig;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.other.FilmBufferPlan;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.CopyOnWriteArrayList;

/**
 * The u-tubot settings, shared by every account. The backend address and token are empty until a setup is imported or the user
 * types them; private builds can bake defaults (-PutubotUrl, -PutubotToken).
 */
public class UtubotSettings {
    public static final int DEFAULT_WAIT_MS = 1200;
    public static final int MAX_WAIT_MS = 3000;
    public static final int NETWORK_SLACK_MS = 500;
    /** How long a card keeps the focus before the passive panel asks for its summary (Settings choices) */
    public static final int DEFAULT_PANEL_DELAY_MS = 1800;
    public static final int MAX_PANEL_DELAY_MS = 10_000;
    public static final int[] PANEL_DELAY_CHOICES_MS = {1000, DEFAULT_PANEL_DELAY_MS, 3000, 5000};
    /** How long the prompt highlight rests in the Summary view before its summary loads */
    public static final int VIEW_PROMPT_DELAY_MS = 400;
    /** The keys that jump between the kept parts of an applied cut */
    public static final int CUT_JUMP_OFF = 0;
    public static final int CUT_JUMP_LEFT_RIGHT = 1;
    public static final int CUT_JUMP_UP_DOWN = 2;
    public static final int[] CUT_JUMP_CHOICES = {CUT_JUMP_LEFT_RIGHT, CUT_JUMP_UP_DOWN, CUT_JUMP_OFF};

    /** Reading pace of the self-scrolling summary/answer text, in pixels per second (Settings choices) */
    public static final int DEFAULT_AUTO_SCROLL_SPEED_PX_PER_SEC = 45;
    public static final int[] AUTO_SCROLL_SPEEDS_PX_PER_SEC = {30, DEFAULT_AUTO_SCROLL_SPEED_PX_PER_SEC, 60};
    private static final String PREFS_NAME = "utubot_settings";
    private static final String KEY_URL = "url";
    private static final String KEY_TOKEN = "token";
    private static final String KEY_ASSESS = "assess";
    private static final String KEY_MARK_ONLY = "mark_only";
    private static final String KEY_ANSWER_IN_MENU = "answer_in_menu";
    private static final String KEY_CONTEXT_KEYS = "context_menu_keys";
    private static final String KEY_PANEL = "summary_panel";
    private static final String KEY_AUTO_CAPTIONS = "auto_captions";
    private static final String KEY_AUTO_CUTS = "auto_cuts";
    private static final String KEY_AUTO_TRAILER = "auto_trailer";
    private static final String KEY_SUBTITLE_CASE = "subtitle_case";
    private static final String KEY_CUT_JUMP = "cut_jump";
    private static final String KEY_CUT_LEGEND_SHOWN = "cut_legend_shown";
    private static final String KEY_CUT_INDICATOR = "cut_indicator";
    private static final String KEY_WAIT_MS = "wait_ms";
    private static final String KEY_PANEL_DELAY_MS = "panel_delay_ms";
    private static final String KEY_AUTO_SCROLL_SPEED = "auto_scroll_speed";
    private static final String KEY_BROWSE_REFRESH_MINUTES = "browse_refresh_minutes";
    private static final String KEY_SCREEN_SHARE = "screen_share";
    private static final String KEY_PAIR_PROMPT_DONE = "pair_prompt_done";
    private static final String KEY_SETUP_PROMPT_DONE = "setup_prompt_done";
    private static final String KEY_UPDATE_URL = "update_url";
    private static final String KEY_DISMISSED_UPDATE = "dismissed_update";
    private static final String KEY_DISMISSED_UPDATE_CODE = "dismissed_update_code";
    private static final String KEY_UPDATE_INTERVAL_MINUTES = "update_interval_minutes";
    private static final String KEY_DEVELOPMENT_MODE = "development_mode";
    private static final String KEY_UPDATE_CHECKS = "update_checks";
    private static final String KEY_FILMS_SHOW_DISLIKED = "films_show_disliked";
    private static final String KEY_FILMS_CLOCK = "films_clock";
    private static final String KEY_FILMS_ADDON = "films_addon_url";
    private static final String KEY_FILMS_RD_TOKEN = "films_rd_token";
    private static final String KEY_FILMS_RD_PROXY_URL = "films_rd_proxy_url";
    private static final String KEY_FILMS_RD_PROXY_USER = "films_rd_proxy_user";
    private static final String KEY_FILMS_RD_PROXY_PASSWORD = "films_rd_proxy_password";
    /** The server said this TV must use the proxy (kept across restarts: a TV told to use it never goes direct without it) */
    private static final String KEY_FILMS_RD_PROXY_REQUIRED = "films_rd_proxy_required";
    /** The server has answered about the secrets at least once since this TV was paired: whether a proxy is required is known */
    private static final String KEY_RD_PROXY_KNOWN = "rd_proxy_known";
    private static final String KEY_FILMS_FEW_STREAMS = "films_few_streams";
    private static final String KEY_FILMS_PROGRESS_CONFLICT = "films_progress_conflict";
    private static final String KEY_FILMS_PREFERRED_GB = "films_preferred_gb";
    private static final String KEY_FILMS_STREAM_PREFS = "films_stream_prefs";
    private static final String KEY_SEARCH_FIXTURE = "search_fixture_url";
    private static final String KEY_FILMS_IMDB = "films_imdb_id";
    private static final String KEY_FILMS_CATALOG = "films_catalog_url";
    private static final String KEY_FILM_CACHE = "film_cache";
    private static final String KEY_FILM_CACHE_GB = "film_cache_gb";
    private static final String KEY_FILM_BUFFER = "film_buffer";
    private static final String KEY_PENDING_PROMPT_SETS = "pending_prompt_sets";
    private static final String LIST_SEPARATOR = "\n";
    @SuppressLint("StaticFieldLeak")
    private static UtubotSettings sInstance;
    /** This TV is paired and the server has not answered about the proxy yet, with no address held: a film waits for that answer */
    private static volatile boolean sAwaitingServer;
    private final SharedPreferences mPrefs;
    private final List<Runnable> mPanelListeners = new CopyOnWriteArrayList<>();
    private final List<Runnable> mConnectionListeners = new CopyOnWriteArrayList<>();
    private final ThreadLocal<Boolean> mIsRemote = new ThreadLocal<>();
    private volatile ChangeListener mChangeListener;

    /**
     * Told when the user changes one of the settings that follow the server (a local change, not one the sync applied)
     */
    public interface ChangeListener {
        /**
         * @param prefKey the preference key, also the schema's {@code tv_pref}
         */
        void onChanged(String prefKey);
    }

    private UtubotSettings(Context context) {
        mPrefs = context.getApplicationContext().getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
        refreshRdProxy();
    }

    public static synchronized UtubotSettings instance(Context context) {
        if (sInstance == null) {
            sInstance = new UtubotSettings(context);
        }

        return sInstance;
    }

    /**
     * The flavor has the u-tubot layer built in (see the stutubot flavor)
     */
    public static boolean isBuiltIn() {
        return BuildConfig.UTUBOT_ENABLED;
    }

    public String getUrl() {
        return mPrefs.getString(KEY_URL, BuildConfig.UTUBOT_URL);
    }

    public void setUrl(String url) {
        String previous = getUrl();
        String value = url != null ? url.trim() : "";

        mPrefs.edit().putString(KEY_URL, value).apply();

        if (!previous.equals(value)) {
            clearDismissedUpdate();
            notifyConnectionChanged();
        }
    }

    /**
     * Called when the backend address or the token changes: what was fetched from the old connection is no longer valid.
     * Held strongly, for the life of the process.
     */
    public void addConnectionListener(Runnable listener) {
        mConnectionListeners.add(listener);
    }

    public void removeConnectionListener(Runnable listener) {
        mConnectionListeners.remove(listener);
    }

    private void notifyConnectionChanged() {
        refreshRdProxy(); // whether this TV waits for its server's answer follows the address and the token
        for (Runnable listener : mConnectionListeners) {
            listener.run();
        }
    }

    /**
     * A backend address typed in Advanced. It must pass the same rules as an imported one (https, or http for private hosts).
     * The token belongs to its host: it is dropped when the host changes. Without an update address of an imported setup,
     * the backend's own is used.
     */
    public void setUrlManually(String input) throws UtubotSetup.SetupException {
        String text = input == null ? "" : input.trim();
        String previous = getUrl();

        if (text.isEmpty()) {
            if (!previous.isEmpty()) {
                setToken("");
                setPairPromptDone(false);
            }
            setUrl("");
            // The update address of that backend, imported or derived, goes with it
            mPrefs.edit().remove(KEY_UPDATE_URL).apply();
            clearDismissedUpdate();
            return;
        }

        String url = UtubotSetup.requireUrl(text, "backend address");
        String update = getUpdateUrl();
        boolean derivedBefore = false;
        boolean sameOrigin = false;

        if (!previous.isEmpty()) {
            try {
                derivedBefore = update.equals(UtubotSetup.deriveUpdateUrl(previous));
                sameOrigin = UtubotSetup.originOf(previous).equals(UtubotSetup.originOf(url));
            } catch (UtubotSetup.SetupException e) {
                // A stored address that doesn't parse is not a trusted origin
            }
        }

        if (!sameOrigin) {
            setToken("");
            setPairPromptDone(false);
        }

        setUrl(url);

        if (update.isEmpty() || derivedBefore) {
            setUpdateUrl(UtubotSetup.deriveUpdateUrl(url));
        }
    }

    /**
     * Where the update checker looks for new versions: the update_url of the imported setup. Empty means no update checks.
     * A device whose backend was typed by hand before the update address was derived (0.2.0) never stored one: it follows the backend,
     * the same way a backend typed now does. An address that was stored empty (a setup without update_url) stays empty.
     */
    public String getUpdateUrl() {
        if (mPrefs.contains(KEY_UPDATE_URL)) {
            return mPrefs.getString(KEY_UPDATE_URL, "");
        }

        return deriveUpdateUrlOfBackend();
    }

    private String deriveUpdateUrlOfBackend() {
        String backend = getUrl();

        if (backend.isEmpty()) {
            return "";
        }

        try {
            return UtubotSetup.deriveUpdateUrl(UtubotSetup.requireUrl(backend, "backend address"));
        } catch (UtubotSetup.SetupException e) {
            return "";
        }
    }

    public void setUpdateUrl(String url) {
        String previous = getUpdateUrl();
        String value = url != null ? url.trim() : "";

        mPrefs.edit().putString(KEY_UPDATE_URL, value).apply();

        if (!previous.equals(value)) {
            clearDismissedUpdate();
        }
    }

    /**
     * The version of the last update notification the user dismissed: it isn't offered again until a newer version comes.
     * Empty when none was dismissed.
     */
    public String getDismissedUpdateVersion() {
        return mPrefs.getString(KEY_DISMISSED_UPDATE, "");
    }

    public int getDismissedUpdateVersionCode() {
        return mPrefs.getInt(KEY_DISMISSED_UPDATE_CODE, 0);
    }

    public void setDismissedUpdateVersion(String versionName) {
        setDismissedUpdate(versionName, 0);
    }

    public void setDismissedUpdate(String versionName, int versionCode) {
        mPrefs.edit()
                .putString(KEY_DISMISSED_UPDATE, versionName != null ? versionName.trim() : "")
                .putInt(KEY_DISMISSED_UPDATE_CODE, versionCode)
                .apply();
    }

    private void clearDismissedUpdate() {
        mPrefs.edit().remove(KEY_DISMISSED_UPDATE).remove(KEY_DISMISSED_UPDATE_CODE).apply();
    }

    /**
     * True while the version the channel offers is the one the user dismissed (until a newer one).
     */
    public boolean isUpdateDismissed(String versionName) {
        return isUpdateDismissed(versionName, 0);
    }

    public boolean isUpdateDismissed(String versionName, int versionCode) {
        String dismissed = getDismissedUpdateVersion();

        if (dismissed.isEmpty() || !dismissed.equals(versionName != null ? versionName.trim() : "")) {
            return false;
        }

        int dismissedCode = getDismissedUpdateVersionCode();

        if (dismissedCode > 0 && versionCode > 0) {
            return dismissedCode == versionCode;
        }

        return true;
    }

    /**
     * Stores what an imported setup says. The token of a previous backend is dropped when the backend address changes,
     * unless the setup carries one (a one-time enrollment link), which is then used as is.
     *
     * @return true when the device has no token for this backend and needs the pairing
     */
    public boolean applySetup(UtubotSetup setup) {
        String previous = getUrl();
        boolean enrolled = setup.token != null && !setup.token.isEmpty();

        if (!previous.equals(setup.backendUrl)) {
            // Clear the old token before the address changes, so no listener sends it to another server
            setToken("");
            setPairPromptDone(false);
        }

        setUrl(setup.backendUrl);
        setUpdateUrl(setup.updateUrl);

        if (enrolled) {
            setToken(setup.token);
            setPairPromptDone(true);
        }

        UtubotSetup.Defaults defaults = setup.defaults;

        if (defaults.assess != null) {
            setAssessEnabled(defaults.assess);
        }
        if (defaults.markOnly != null) {
            setMarkOnly(defaults.markOnly);
        }
        if (defaults.answerInMenu != null) {
            setAnswerInMenuEnabled(defaults.answerInMenu);
        }
        if (defaults.summaryPanel != null) {
            setSummaryPanelEnabled(defaults.summaryPanel);
        }
        if (defaults.autoCaptions != null) {
            setAutoCaptionsEnabled(defaults.autoCaptions);
        }

        mPrefs.edit().putString(KEY_PENDING_PROMPT_SETS, String.join(LIST_SEPARATOR, setup.promptSetUrls)).apply();

        return getToken().isEmpty();
    }

    /**
     * Prompt set addresses from the setup, imported once the pairing gave a token
     */
    public List<String> takePendingPromptSets() {
        String stored = mPrefs.getString(KEY_PENDING_PROMPT_SETS, "");
        mPrefs.edit().remove(KEY_PENDING_PROMPT_SETS).apply();

        return stored.isEmpty() ? new ArrayList<>() : new ArrayList<>(java.util.Arrays.asList(stored.split(LIST_SEPARATOR)));
    }

    /**
     * The setup import dialog was offered once on the first launch (used or skipped)
     */
    public boolean isSetupPromptDone() {
        return mPrefs.getBoolean(KEY_SETUP_PROMPT_DONE, false);
    }

    public void setSetupPromptDone(boolean done) {
        mPrefs.edit().putBoolean(KEY_SETUP_PROMPT_DONE, done).apply();
    }

    public String getToken() {
        return mPrefs.getString(KEY_TOKEN, BuildConfig.UTUBOT_TOKEN);
    }

    public void setToken(String token) {
        String previous = getToken();
        String value = token != null ? token.trim() : "";

        mPrefs.edit().putString(KEY_TOKEN, value).apply();

        if (!previous.equals(value)) {
            notifyConnectionChanged();
        }
    }

    /**
     * Built in, and pointed at a backend
     */
    public boolean isConfigured() {
        return isBuiltIn() && !getUrl().isEmpty();
    }

    public boolean isAssessEnabled() {
        // Without a token every call is refused: nothing to assess before the pairing
        return isConfigured() && !getToken().isEmpty() && mPrefs.getBoolean(KEY_ASSESS, true);
    }

    public void setAssessEnabled(boolean enabled) {
        mPrefs.edit().putBoolean(KEY_ASSESS, enabled).apply();
        changed(KEY_ASSESS);
    }

    public boolean isMarkOnly() {
        return mPrefs.getBoolean(KEY_MARK_ONLY, false);
    }

    public void setMarkOnly(boolean markOnly) {
        mPrefs.edit().putBoolean(KEY_MARK_ONLY, markOnly).apply();
        changed(KEY_MARK_ONLY);
    }

    /**
     * The remote keys that open the context menu of the focused card (see ContextKeys); all on by default. Stored as the key codes.
     */
    public Set<Integer> getContextMenuKeys() {
        Set<String> stored = mPrefs.getStringSet(KEY_CONTEXT_KEYS, null);
        Set<Integer> keys = new HashSet<>();

        if (stored == null) {
            keys.addAll(ContextKeys.DEFAULT_KEYS);
            return keys;
        }

        for (String code : stored) {
            try {
                int keyCode = Integer.parseInt(code);

                if (ContextKeys.isValidContextKey(keyCode)) {
                    keys.add(keyCode);
                }
            } catch (NumberFormatException e) {
                // Not a key code: ignored
            }
        }

        return keys;
    }

    public void setContextMenuKeys(Set<Integer> keys) {
        Set<String> stored = new HashSet<>();

        for (int keyCode : keys) {
            if (ContextKeys.isValidContextKey(keyCode) && !ContextKeys.ALWAYS_ON.contains(keyCode)) {
                stored.add(String.valueOf(keyCode));
            }
        }

        mPrefs.edit().putStringSet(KEY_CONTEXT_KEYS, stored).apply();
    }

    public boolean isAnswerInMenuEnabled() {
        return isConfigured() && mPrefs.getBoolean(KEY_ANSWER_IN_MENU, true);
    }

    public void setAnswerInMenuEnabled(boolean enabled) {
        mPrefs.edit().putBoolean(KEY_ANSWER_IN_MENU, enabled).apply();
        changed(KEY_ANSWER_IN_MENU);
    }

    public boolean isSummaryPanelEnabled() {
        return isConfigured() && mPrefs.getBoolean(KEY_PANEL, false);
    }

    public void setSummaryPanelEnabled(boolean enabled) {
        mPrefs.edit().putBoolean(KEY_PANEL, enabled).apply();

        for (Runnable listener : new ArrayList<>(mPanelListeners)) {
            listener.run();
        }

        changed(KEY_PANEL);
    }

    /**
     * Called when the panel mode is switched. Held strongly: remove it when the view goes away.
     */
    public void addPanelListener(Runnable listener) {
        mPanelListeners.add(listener);
    }

    public void removePanelListener(Runnable listener) {
        mPanelListeners.remove(listener);
    }

    public boolean isAutoCaptionsEnabled() {
        return mPrefs.getBoolean(KEY_AUTO_CAPTIONS, true);
    }

    public void setAutoCaptionsEnabled(boolean enabled) {
        mPrefs.edit().putBoolean(KEY_AUTO_CAPTIONS, enabled).apply();
        changed(KEY_AUTO_CAPTIONS);
    }

    /** A film's details open: ask the server for a Trailer cut of it in the background (on by default) */
    public boolean isAutoTrailerEnabled() {
        return mPrefs.getBoolean(KEY_AUTO_TRAILER, true);
    }

    public void setAutoTrailerEnabled(boolean enabled) {
        mPrefs.edit().putBoolean(KEY_AUTO_TRAILER, enabled).apply();
        changed(KEY_AUTO_TRAILER);
    }

    /** Subtitles written in capitals are shown and sent in sentence case (on by default; the other tracks are never changed) */
    public boolean isSubtitleCaseEnabled() {
        return mPrefs.getBoolean(KEY_SUBTITLE_CASE, true);
    }

    public void setSubtitleCaseEnabled(boolean enabled) {
        mPrefs.edit().putBoolean(KEY_SUBTITLE_CASE, enabled).apply();
        UtubotFilmSubtitleText.setEnabled(enabled);
        changed(KEY_SUBTITLE_CASE);
    }

    public boolean isApplyReadyCutsEnabled() {
        return mPrefs.getBoolean(KEY_AUTO_CUTS, false);
    }

    public void setApplyReadyCutsEnabled(boolean enabled) {
        mPrefs.edit().putBoolean(KEY_AUTO_CUTS, enabled).apply();
        changed(KEY_AUTO_CUTS);
    }

    /**
     * Which keys jump to the next and previous kept part while a cut is on: {@link #CUT_JUMP_LEFT_RIGHT} (the default),
     * {@link #CUT_JUMP_UP_DOWN} or {@link #CUT_JUMP_OFF}
     */
    public int getCutJumpBinding() {
        int stored = mPrefs.getInt(KEY_CUT_JUMP, CUT_JUMP_LEFT_RIGHT);

        return isCutJumpChoice(stored) ? stored : CUT_JUMP_LEFT_RIGHT;
    }

    public void setCutJumpBinding(int binding) {
        if (isCutJumpChoice(binding)) {
            mPrefs.edit().putInt(KEY_CUT_JUMP, binding).apply();
            changed(KEY_CUT_JUMP);
        }
    }

    private static boolean isCutJumpChoice(int binding) {
        for (int choice : CUT_JUMP_CHOICES) {
            if (choice == binding) {
                return true;
            }
        }

        return false;
    }

    /**
     * The seek bar's colours and the jump gesture are explained the first time a cut is applied
     */
    public boolean isCutLegendShown() {
        return mPrefs.getBoolean(KEY_CUT_LEGEND_SHOWN, false);
    }

    public void setCutLegendShown(boolean shown) {
        mPrefs.edit().putBoolean(KEY_CUT_LEGEND_SHOWN, shown).apply();
    }

    /**
     * Whether the cut indicator ("Cut: name" over the video) is shown while the controls are visible. On by default.
     */
    public boolean isCutIndicatorEnabled() {
        return mPrefs.getBoolean(KEY_CUT_INDICATOR, true);
    }

    public void setCutIndicatorEnabled(boolean enabled) {
        mPrefs.edit().putBoolean(KEY_CUT_INDICATOR, enabled).apply();
    }

    /**
     * The pairing dialog was shown (and closed or used) once: it doesn't open by itself again
     */
    public boolean isPairPromptDone() {
        return mPrefs.getBoolean(KEY_PAIR_PROMPT_DONE, false);
    }

    public void setPairPromptDone(boolean done) {
        mPrefs.edit().putBoolean(KEY_PAIR_PROMPT_DONE, done).apply();
    }

    public int getWaitMs() {
        return Math.min(mPrefs.getInt(KEY_WAIT_MS, DEFAULT_WAIT_MS), MAX_WAIT_MS);
    }

    public void setWaitMs(int waitMs) {
        mPrefs.edit().putInt(KEY_WAIT_MS, Math.max(0, Math.min(waitMs, MAX_WAIT_MS))).apply();
        changed(KEY_WAIT_MS);
    }

    /**
     * The pause before the passive panel summarizes the focused card: any value from 0 to {@link #MAX_PANEL_DELAY_MS} (the web page
     * can set one that is not in {@link #PANEL_DELAY_CHOICES_MS}; the Settings screen offers the choices)
     */
    public int getPanelDelayMs() {
        int stored = mPrefs.getInt(KEY_PANEL_DELAY_MS, DEFAULT_PANEL_DELAY_MS);

        return isPanelDelayInRange(stored) ? stored : DEFAULT_PANEL_DELAY_MS;
    }

    public void setPanelDelayMs(int delayMs) {
        if (isPanelDelayInRange(delayMs)) {
            mPrefs.edit().putInt(KEY_PANEL_DELAY_MS, delayMs).apply();
            changed(KEY_PANEL_DELAY_MS);
        }
    }

    public static boolean isPanelDelayChoice(int delayMs) {
        for (int choice : PANEL_DELAY_CHOICES_MS) {
            if (choice == delayMs) {
                return true;
            }
        }

        return false;
    }

    private static boolean isPanelDelayInRange(int delayMs) {
        return delayMs >= 0 && delayMs <= MAX_PANEL_DELAY_MS;
    }

    //region Settings sync (ai/WEB_SETTINGS_PLAN.md)

    public void setChangeListener(ChangeListener listener) {
        mChangeListener = listener;
    }

    private void changed(String prefKey) {
        ChangeListener listener = mChangeListener;

        if (listener != null && mIsRemote.get() == null) {
            listener.onChanged(prefKey);
        }
    }

    /**
     * Runs the changes the sync applies: they are not the user's, so they are not sent back
     */
    public void applyRemote(Runnable changes) {
        mIsRemote.set(Boolean.TRUE);

        try {
            changes.run();
        } finally {
            mIsRemote.remove();
        }
    }

    /**
     * The stored value of a synced setting as the sync sees it: the preference itself, not what a feature makes of it (the assess
     * switch also needs a token). A Boolean or an Integer; null for a key that does not follow the server.
     */
    public Object getSyncedValue(String prefKey) {
        switch (prefKey) {
            case KEY_ASSESS:
                return mPrefs.getBoolean(KEY_ASSESS, true);
            case KEY_MARK_ONLY:
                return isMarkOnly();
            case KEY_ANSWER_IN_MENU:
                return mPrefs.getBoolean(KEY_ANSWER_IN_MENU, true);
            case KEY_PANEL:
                return mPrefs.getBoolean(KEY_PANEL, false);
            case KEY_PANEL_DELAY_MS:
                return getPanelDelayMs();
            case KEY_AUTO_CAPTIONS:
                return isAutoCaptionsEnabled();
            case KEY_AUTO_CUTS:
                return isApplyReadyCutsEnabled();
            case KEY_AUTO_TRAILER:
                return isAutoTrailerEnabled();
            case KEY_SUBTITLE_CASE:
                return isSubtitleCaseEnabled();
            case KEY_WAIT_MS:
                return getWaitMs();
            case KEY_UPDATE_CHECKS:
                return isUpdateChecksEnabled();
            case KEY_AUTO_SCROLL_SPEED:
                return getAutoScrollSpeedPxPerSec();
            case KEY_CUT_JUMP:
                return cutJumpName(getCutJumpBinding());
            case KEY_UPDATE_INTERVAL_MINUTES:
                return getUpdateIntervalMinutes();
            case KEY_DEVELOPMENT_MODE:
                return isDevelopmentMode();
            case KEY_BROWSE_REFRESH_MINUTES:
                return getBrowseRefreshMinutes();
            case KEY_SCREEN_SHARE:
                return isScreenShareEnabled();
            default:
                return null;
        }
    }

    /**
     * True when the value was chosen on this TV or imported, false while the preference was never written (the built-in default)
     */
    public boolean isSyncedValueSet(String prefKey) {
        return mPrefs.contains(prefKey);
    }

    /**
     * Stores a synced value through its setter (so the panel switch tells its listeners). Call it inside {@link #applyRemote}.
     */
    public void setSyncedValue(String prefKey, Object value) {
        switch (prefKey) {
            case KEY_ASSESS:
                setAssessEnabled((Boolean) value);
                break;
            case KEY_MARK_ONLY:
                setMarkOnly((Boolean) value);
                break;
            case KEY_ANSWER_IN_MENU:
                setAnswerInMenuEnabled((Boolean) value);
                break;
            case KEY_PANEL:
                setSummaryPanelEnabled((Boolean) value);
                break;
            case KEY_PANEL_DELAY_MS:
                setPanelDelayMs((Integer) value);
                break;
            case KEY_AUTO_CAPTIONS:
                setAutoCaptionsEnabled((Boolean) value);
                break;
            case KEY_AUTO_CUTS:
                setApplyReadyCutsEnabled((Boolean) value);
                break;
            case KEY_AUTO_TRAILER:
                setAutoTrailerEnabled((Boolean) value);
                break;
            case KEY_SUBTITLE_CASE:
                setSubtitleCaseEnabled((Boolean) value);
                break;
            case KEY_WAIT_MS:
                setWaitMs((Integer) value);
                break;
            case KEY_UPDATE_CHECKS:
                setUpdateChecksEnabled((Boolean) value);
                break;
            case KEY_AUTO_SCROLL_SPEED:
                setAutoScrollSpeedPxPerSec((Integer) value);
                break;
            case KEY_CUT_JUMP:
                setCutJumpBinding(cutJumpBinding((String) value));
                break;
            case KEY_UPDATE_INTERVAL_MINUTES:
                setUpdateIntervalMinutes((Integer) value);
                break;
            case KEY_DEVELOPMENT_MODE:
                setDevelopmentMode((Boolean) value);
                break;
            case KEY_BROWSE_REFRESH_MINUTES:
                setBrowseRefreshMinutes((Integer) value);
                break;
            case KEY_SCREEN_SHARE:
                setScreenShareEnabled((Boolean) value);
                break;
            default:
                break;
        }
    }

    /** The schema's name of a cut jump binding */
    public static String cutJumpName(int binding) {
        switch (binding) {
            case CUT_JUMP_UP_DOWN:
                return "up_down";
            case CUT_JUMP_OFF:
                return "off";
            default:
                return "left_right";
        }
    }

    /** The binding of a schema name; -1 for a name this app does not know (the setter then ignores it) */
    public static int cutJumpBinding(String name) {
        switch (name) {
            case "left_right":
                return CUT_JUMP_LEFT_RIGHT;
            case "up_down":
                return CUT_JUMP_UP_DOWN;
            case "off":
                return CUT_JUMP_OFF;
            default:
                return -1;
        }
    }

    //endregion

    /**
     * Minutes between two automatic update checks while the app is open
     */
    public static final int[] UPDATE_INTERVAL_CHOICES_MINUTES = {5, 15, 60, 360};
    public static final int DEFAULT_UPDATE_INTERVAL_MINUTES = 5;

    public int getUpdateIntervalMinutes() {
        int stored = mPrefs.getInt(KEY_UPDATE_INTERVAL_MINUTES, DEFAULT_UPDATE_INTERVAL_MINUTES);

        for (int choice : UPDATE_INTERVAL_CHOICES_MINUTES) {
            if (choice == stored) {
                return stored;
            }
        }

        return DEFAULT_UPDATE_INTERVAL_MINUTES;
    }

    public void setUpdateIntervalMinutes(int minutes) {
        for (int choice : UPDATE_INTERVAL_CHOICES_MINUTES) {
            if (choice == minutes) {
                mPrefs.edit().putInt(KEY_UPDATE_INTERVAL_MINUTES, minutes).apply();
                changed(KEY_UPDATE_INTERVAL_MINUTES);
                return;
            }
        }
    }

    /**
     * Development mode: an update found while no video plays is offered at once, with Install focused. On for the built-in flavor.
     */
    public boolean isDevelopmentMode() {
        return mPrefs.getBoolean(KEY_DEVELOPMENT_MODE, isBuiltIn());
    }

    public void setDevelopmentMode(boolean enabled) {
        mPrefs.edit().putBoolean(KEY_DEVELOPMENT_MODE, enabled).apply();
        changed(KEY_DEVELOPMENT_MODE);
    }

    /**
     * Whether the app looks for updates by itself (the web setting "Check for app updates"). Off stops the automatic check; the
     * manual check stays.
     */
    public boolean isUpdateChecksEnabled() {
        return mPrefs.getBoolean(KEY_UPDATE_CHECKS, true);
    }

    public void setUpdateChecksEnabled(boolean enabled) {
        mPrefs.edit().putBoolean(KEY_UPDATE_CHECKS, enabled).apply();
        changed(KEY_UPDATE_CHECKS);
    }

    /**
     * The Films feature (issue 373): released, on for the u·tubot flavor, off for the credits-only ones. The "Films developer entry" switch
     * that used to gate it in Settings, Updates is gone; this is now just the flavor gate every films path checks.
     */
    public boolean isFilmsDeveloperEnabled() {
        return isBuiltIn();
    }

    /**
     * The corner clock with the end time and the remaining-time line over a film, off until the viewer turns it on (the player's
     * Clock button). A YouTube video keeps the player's own settings.
     */
    public boolean isFilmClockEnabled() {
        return mPrefs.getBoolean(KEY_FILMS_CLOCK, false);
    }

    public void setFilmClockEnabled(boolean enabled) {
        mPrefs.edit().putBoolean(KEY_FILMS_CLOCK, enabled).apply();
    }

    /** Whether disliked titles still show in the catalog and search rows of the Films section (kept on this TV, not synced) */
    public boolean isFilmsShowDisliked() {
        return mPrefs.getBoolean(KEY_FILMS_SHOW_DISLIKED, false);
    }

    public void setFilmsShowDisliked(boolean show) {
        mPrefs.edit().putBoolean(KEY_FILMS_SHOW_DISLIKED, show).apply();
    }

    /** The Stremio catalogue (titles, posters, details) the films screens browse; empty means the public Cinemeta address. */
    public String getFilmsCatalogUrl() {
        return mPrefs.getString(KEY_FILMS_CATALOG, "");
    }

    public void setFilmsCatalogUrl(String value) {
        mPrefs.edit().putString(KEY_FILMS_CATALOG, value == null ? "" : value.trim()).apply();
    }

    /** The Stremio stream addon address; it may hold a key, so it is never logged or shown. */
    public String getFilmsAddonUrl() {
        return mPrefs.getString(KEY_FILMS_ADDON, "");
    }

    public void setFilmsAddonUrl(String value) {
        mPrefs.edit().putString(KEY_FILMS_ADDON, value == null ? "" : value.trim()).apply();
    }

    /** The disk cache of films (see utubot.cache.FilmCache): on by default, kept on this TV, not synced */
    public boolean isFilmCacheEnabled() {
        return mPrefs.getBoolean(KEY_FILM_CACHE, true);
    }

    public void setFilmCacheEnabled(boolean enabled) {
        mPrefs.edit().putBoolean(KEY_FILM_CACHE, enabled).apply();
    }

    /** The size cap of the film cache on a removable volume, in GB, 0 for 80 % of the volume (the default; the internal storage has its own rule) */
    public int getFilmCacheGb() {
        return Math.max(0, mPrefs.getInt(KEY_FILM_CACHE_GB, com.liskovsoft.smartyoutubetv2.common.utubot.cache.FilmCacheLimits.DEFAULT_CAP_GB));
    }

    public void setFilmCacheGb(int gb) {
        mPrefs.edit().putInt(KEY_FILM_CACHE_GB, Math.max(0, gb)).apply();
    }

    /** The Film buffer setting: {@code auto} (the default), {@code high} or {@code highest}; kept on this TV, not synced */
    public String getFilmBuffer() {
        String value = mPrefs.getString(KEY_FILM_BUFFER, FilmBufferPlan.Level.AUTO.wire());

        return FilmBufferPlan.Level.fromWire(value).wire();
    }

    public void setFilmBuffer(String value) {
        mPrefs.edit().putString(KEY_FILM_BUFFER, FilmBufferPlan.Level.fromWire(value).wire()).apply();
    }

    /** Fewer cached streams than this make the films list also ask for the uncached ones (kept on this TV, not synced) */
    public int getFilmsFewStreams() {
        return Math.max(1, mPrefs.getInt(KEY_FILMS_FEW_STREAMS, UtubotRealDebridClient.FEW_STREAMS_DEFAULT));
    }

    public void setFilmsFewStreams(int value) {
        mPrefs.edit().putInt(KEY_FILMS_FEW_STREAMS, Math.max(1, value)).apply();
    }

    /**
     * What to do when the server reports that two sources changed the same progress: {@code ask} (the default), {@code furthest} or
     * {@code newest}. Mirrors the account setting {@code progress_conflict} (the server keeps it per user; the TV reads it here).
     */
    public String getFilmsProgressConflict() {
        String mode = mPrefs.getString(KEY_FILMS_PROGRESS_CONFLICT, UtubotProgressConflicts.MODE_ASK);

        return UtubotProgressConflicts.MODE_FURTHEST.equals(mode) || UtubotProgressConflicts.MODE_NEWEST.equals(mode) ? mode
                : UtubotProgressConflicts.MODE_ASK;
    }

    public void setFilmsProgressConflict(String mode) {
        mPrefs.edit().putString(KEY_FILMS_PROGRESS_CONFLICT, mode).apply();
    }

    /** The size in GB above which a film stream is not the default one (kept on this TV, not synced) */
    public long getFilmsPreferredSizeBytes() {
        long gb = mPrefs.getInt(KEY_FILMS_PREFERRED_GB, (int) (UtubotRealDebridClient.PREFERRED_SIZE_DEFAULT_BYTES >> 30));

        return Math.max(1, gb) << 30;
    }

    public void setFilmsPreferredSizeGb(int gb) {
        mPrefs.edit().putInt(KEY_FILMS_PREFERRED_GB, Math.max(1, gb)).apply();
    }

    /** The stream signature per series, as a JSON object of series id to signature (kept on this TV and on the server, see {@link UtubotStreamPrefs}) */
    public String getFilmsStreamPrefs() {
        return mPrefs.getString(KEY_FILMS_STREAM_PREFS, "{}");
    }

    public void setFilmsStreamPrefs(String json) {
        mPrefs.edit().putString(KEY_FILMS_STREAM_PREFS, json == null ? "{}" : json).apply();
    }

    /**
     * Emulator checks only: the address of a stand-in for YouTube's search (see UtubotYouTubeSearch), set by hand in the developer
     * entry's preferences. Empty (the default) and a build without the developer entry always search YouTube itself.
     */
    public String getSearchFixtureUrl() {
        return isFilmsDeveloperEnabled() ? mPrefs.getString(KEY_SEARCH_FIXTURE, "") : "";
    }

    /** The Real-Debrid token, entered on the TV and kept in these private preferences; never logged or shown. */
    public String getFilmsRealDebridToken() {
        return mPrefs.getString(KEY_FILMS_RD_TOKEN, "");
    }

    public void setFilmsRealDebridToken(String value) {
        mPrefs.edit().putString(KEY_FILMS_RD_TOKEN, value == null ? "" : value.trim()).apply();
    }

    /**
     * The Real-Debrid proxy address ({@code http://host:port} or {@code socks5://host:port}): the owner's home connection, so Real-Debrid
     * sees one IP address. Empty means no proxy. Kept like the Real-Debrid token: never logged or shown.
     */
    public String getFilmsRdProxyUrl() {
        return mPrefs.getString(KEY_FILMS_RD_PROXY_URL, "");
    }

    public void setFilmsRdProxyUrl(String value) {
        mPrefs.edit().putString(KEY_FILMS_RD_PROXY_URL, value == null ? "" : value.trim()).apply();
        refreshRdProxy();
    }

    public String getFilmsRdProxyUser() {
        return mPrefs.getString(KEY_FILMS_RD_PROXY_USER, "");
    }

    public void setFilmsRdProxyUser(String value) {
        mPrefs.edit().putString(KEY_FILMS_RD_PROXY_USER, value == null ? "" : value.trim()).apply();
        refreshRdProxy();
    }

    public String getFilmsRdProxyPassword() {
        return mPrefs.getString(KEY_FILMS_RD_PROXY_PASSWORD, "");
    }

    public void setFilmsRdProxyPassword(String value) {
        mPrefs.edit().putString(KEY_FILMS_RD_PROXY_PASSWORD, value == null ? "" : value).apply();
        refreshRdProxy();
    }

    public boolean isFilmsRdProxyRequired() {
        return mPrefs.getBoolean(KEY_FILMS_RD_PROXY_REQUIRED, false);
    }

    public void setFilmsRdProxyRequired(boolean required) {
        mPrefs.edit().putBoolean(KEY_FILMS_RD_PROXY_REQUIRED, required).commit();
        refreshRdProxy();
    }

    public boolean isRdProxyKnown() {
        return mPrefs.getBoolean(KEY_RD_PROXY_KNOWN, false);
    }

    public void setRdProxyKnown(boolean known) {
        mPrefs.edit().putBoolean(KEY_RD_PROXY_KNOWN, known).commit();
        refreshRdProxy();
    }

    /**
     * Hands the proxy settings to {@link UtubotRdProxy}, which every Real-Debrid request asks. Fail closed: with no address held, a TV
     * the server told to use the proxy, or a paired TV the server has not yet answered for, gets a proxy that points at nothing, so no
     * Real-Debrid request goes direct before the address has arrived.
     */
    public void refreshRdProxy() {
        UtubotRdProxy.Config held = UtubotRdProxy.Config.of(getFilmsRdProxyUrl(), getFilmsRdProxyUser(), getFilmsRdProxyPassword());
        boolean awaitingServer = !isRdProxyKnown() && isConfigured() && !getToken().isEmpty();
        // before the stand-in below: an address the TV holds (readable or not) is not a wait for the server
        sAwaitingServer = awaitingServer && !held.isSet();
        UtubotRdProxy.Config config = held;

        if (!config.isSet() && (isFilmsRdProxyRequired() || awaitingServer)) {
            config = UtubotRdProxy.Config.BLOCKED;
        }

        UtubotRdProxy.setCurrent(config);
    }

    /**
     * Whether this TV is paired and the server has not answered about the proxy yet, with no address held: a film then waits for that
     * answer, and the message says so instead of blaming a proxy. Kept beside {@link UtubotRdProxy}'s config, which every request reads.
     */
    public static boolean isAwaitingServer() {
        return sAwaitingServer;
    }

    /** The secrets the server may give this TV, by their name on the server (see {@link UtubotSettingsSync#SECRET_NAMES}) */
    public String getSecretValue(String name) {
        switch (name) {
            case "films_rd_token":
                return getFilmsRealDebridToken();
            case "films_addon_url":
                return getFilmsAddonUrl();
            case "films_rd_proxy_url":
                return getFilmsRdProxyUrl();
            case "films_rd_proxy_user":
                return getFilmsRdProxyUser();
            case "films_rd_proxy_password":
                return getFilmsRdProxyPassword();
            default:
                return "";
        }
    }

    /** An empty value clears it */
    public void setSecretValue(String name, String value) {
        switch (name) {
            case "films_rd_token":
                setFilmsRealDebridToken(value);
                break;
            case "films_addon_url":
                setFilmsAddonUrl(value);
                break;
            case "films_rd_proxy_url":
                setFilmsRdProxyUrl(value);
                break;
            case "films_rd_proxy_user":
                setFilmsRdProxyUser(value);
                break;
            case "films_rd_proxy_password":
                setFilmsRdProxyPassword(value);
                break;
            default:
                break;
        }
    }

    public String getFilmsImdbId() {
        return mPrefs.getString(KEY_FILMS_IMDB, "");
    }

    public void setFilmsImdbId(String value) {
        mPrefs.edit().putString(KEY_FILMS_IMDB, value == null ? "" : value.trim()).apply();
    }

    /** Share what this TV shows with the phone app and the web page (ai/CONTRACT.md, "Screen state"); on by default */
    public boolean isScreenShareEnabled() {
        return mPrefs.getBoolean(KEY_SCREEN_SHARE, true);
    }

    public void setScreenShareEnabled(boolean enabled) {
        mPrefs.edit().putBoolean(KEY_SCREEN_SHARE, enabled).apply();
        changed(KEY_SCREEN_SHARE);
        UtubotScreenShare.changed();
    }

    public int getBrowseRefreshMinutes() {
        return BrowseCachePolicy.clampMinutes(mPrefs.getInt(KEY_BROWSE_REFRESH_MINUTES, BrowseCachePolicy.DEFAULT_REFRESH_MINUTES));
    }

    public void setBrowseRefreshMinutes(int minutes) {
        if (BrowseCachePolicy.isChoice(minutes)) {
            mPrefs.edit().putInt(KEY_BROWSE_REFRESH_MINUTES, minutes).apply();
            changed(KEY_BROWSE_REFRESH_MINUTES);
        }
    }

    /**
     * The reading pace of the self-scrolling summary/answer text: one of {@link #AUTO_SCROLL_SPEEDS_PX_PER_SEC}
     */
    public int getAutoScrollSpeedPxPerSec() {
        int stored = mPrefs.getInt(KEY_AUTO_SCROLL_SPEED, DEFAULT_AUTO_SCROLL_SPEED_PX_PER_SEC);

        return isAutoScrollSpeedChoice(stored) ? stored : DEFAULT_AUTO_SCROLL_SPEED_PX_PER_SEC;
    }

    public void setAutoScrollSpeedPxPerSec(int pxPerSec) {
        if (isAutoScrollSpeedChoice(pxPerSec)) {
            mPrefs.edit().putInt(KEY_AUTO_SCROLL_SPEED, pxPerSec).apply();
            changed(KEY_AUTO_SCROLL_SPEED);
        }
    }

    private static boolean isAutoScrollSpeedChoice(int pxPerSec) {
        for (int choice : AUTO_SCROLL_SPEEDS_PX_PER_SEC) {
            if (choice == pxPerSec) {
                return true;
            }
        }

        return false;
    }

    /**
     * "10 min"
     */
    public static String formatBrowseRefresh(Context context, int minutes) {
        return context.getString(R.string.utubot_browse_refresh_value, String.valueOf(minutes));
    }
}
