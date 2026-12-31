package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.os.Handler;
import android.os.Looper;

import androidx.annotation.Nullable;

import com.google.android.exoplayer2.C;
import com.google.android.exoplayer2.Format;
import com.liskovsoft.sharedutils.helpers.MessageHelpers;
import com.liskovsoft.sharedutils.mylogger.Log;
import com.liskovsoft.sharedutils.rx.RxHelper;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.BasePlayerController;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.UiOptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.FormatItem;
import com.liskovsoft.smartyoutubetv2.common.prefs.PlayerData;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmSubtitles.Choice;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmSubtitles.External;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSubtitlePicker.Embedded;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSubtitlePicker.Entry;

import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.atomic.AtomicBoolean;

import io.reactivex.Observable;
import io.reactivex.android.schedulers.AndroidSchedulers;
import io.reactivex.disposables.Disposable;
import io.reactivex.schedulers.Schedulers;

/**
 * The "Subtitles" button of the player for a film: one picker with the file's own tracks and the subtitles from the internet (listed
 * and fetched by the backend, which already holds the add-on client and its cache), and a delay for the ones from the internet. The
 * choice and its delay are kept per title and applied again when the title is played again; whether subtitles are on at all is the
 * account default alone, the last On or Off the viewer chose anywhere (UTB-1319).
 */
public class UtubotFilmSubtitlesController extends BasePlayerController {
    private static final String TAG = UtubotFilmSubtitlesController.class.getSimpleName();
    private static final String SKIP_AUTO_ENTRY = "auto entry";
    private static final String SKIP_NO_ID = "no id";
    private static final String SKIP_INTERNET = "internet subtitle";
    private static final String SKIP_HQ_CAPTIONS = "hq captions";
    private static final int TIMEOUT_MS = 20_000;
    private static final long[] LATE_TRACK_CHECKS_MS = {5_000, 20_000};
    private static final long[] DELAY_STEPS_MS = {-5_000, -2_000, -1_000, -500, -250, 0, 250, 500, 1_000, 2_000, 5_000};
    /** How often the sync job is asked for its state while it runs */
    static final long SYNC_POLL_MS = 2_000;
    /** After this long without a finished answer the sync is given up on (the film keeps playing) */
    static final long SYNC_GIVE_UP_MS = 240_000;
    private Disposable mAction;
    /** The sync job's own request: {@code mAction} is disposed by other actions, the sync must survive them */
    private Disposable mSync;
    private final Handler mHandler = new Handler(Looper.getMainLooper());
    private boolean mChosenForVideo;
    /** How many times the viewer picked a track for this video: a sync answer is dropped when it lands after a pick made during its job */
    private int mPicksForVideo;
    private boolean mSubtitleSettled;
    private boolean mAskedInternet;

    @Override
    public void onButtonClicked(int buttonId, int buttonState) {
        Video video = getVideo();

        if (buttonId == R.id.action_utubot_films_subtitles && video != null && video.isFilm() && getPlayer() != null) {
            showPicker(video);
        }
    }

    @Override
    public void onNewVideo(Video item) {
        RxHelper.disposeActions(mAction);
        RxHelper.disposeActions(mSync);
        mHandler.removeCallbacksAndMessages(null);
        mChosenForVideo = false;
        mPicksForVideo = 0;
        mSubtitleSettled = false;
        mAskedInternet = false;
    }

    @Override
    public void onEngineReleased() {
        RxHelper.disposeActions(mAction);
        RxHelper.disposeActions(mSync);
        mHandler.removeCallbacksAndMessages(null);
    }

    /**
     * The tracks are there: the remembered choice goes back on. A file announces its tracks as it reads them (MKV and MP4), so the
     * choice is looked for again at 5 s and 20 s while nothing is on and the viewer has not chosen for this film.
     */
    @Override
    public void onVideoLoaded(Video video) {
        if (video == null || !video.isFilm() || getPlayer() == null) {
            return;
        }

        pullPrefs();
        open(video, "open");

        for (long delay : LATE_TRACK_CHECKS_MS) {
            mHandler.postDelayed(() -> {
                if (video == getVideo() && getPlayer() != null && !mChosenForVideo && !mSubtitleSettled) {
                    open(video, "late");
                }
            }, delay);
        }
    }

    /** One attempt at the choice of this title (see {@link #remembered}) */
    private void open(Video video, String when) {
        logTracks(video, when);
        apply(video, remembered(video.film));
    }

    /**
     * What to turn on for this title. Whether subtitles are on is the account default alone — the last On or Off the viewer chose
     * anywhere, so Off on one film is Off on every film (UTB-1319). While it is on, the title's own entry picks the language and the
     * track: the track of the file it names, else the file's track in that language, else the internet's — and the default's language
     * when the title has no entry of its own. A title entry that says off is read for its language only.
     */
    private Choice remembered(UtubotFilmPlay film) {
        UtubotFilmSubtitlePrefs prefs = new UtubotFilmSubtitlePrefs(getContext());

        if (!prefs.defaultEntry().on) {
            return new Choice(Choice.OFF, "", "", 0);
        }

        Choice carried = UtubotFilmSubtitles.carriedChoice(getContext(), film, viewerLanguage());

        if (carried != null) {
            return carried; // its file is on the TV and its first source carried it: a selection, no ask and no re-open (UTB-1654)
        }

        UtubotFilmSubtitles.Store store = new UtubotFilmSubtitles.Store(getContext());
        Choice track = store.get(film.progressId);

        if (track == null && !film.titleId.equals(film.progressId)) {
            track = store.get(film.titleId);
        }

        if (track != null && !Choice.OFF.equals(track.kind)) {
            return track; // the language and the source this title remembers, its release first and then its series'
        }

        UtubotFilmSubtitlePrefs.Plan plan = prefs.openPlan(film.progressId, film.titleId, viewerLanguage());

        return new Choice(UtubotFilmTracks.SOURCE_ADDON.equals(plan.source) ? Choice.EXTERNAL : Choice.EMBEDDED, "", plan.language, 0);
    }

    /** The viewer's subtitle language of the settings: the language the subtitles come on in when nothing was remembered */
    private String viewerLanguage() {
        return PlayerData.instance(getContext()).getSubtitleLanguage();
    }

    /**
     * The choice on the player: the file's track by its id and then by its language, else the subtitles from the internet in that
     * language (the file often has none). The id of an internet subtitle the viewer chose is used as it is.
     */
    private void apply(Video video, Choice choice) {
        if (Choice.OFF.equals(choice.kind)) {
            mSubtitleSettled = true;
            getPlayer().setFormat(FormatItem.SUBTITLE_NONE);
            return;
        }

        if (Choice.EXTERNAL.equals(choice.kind) && !choice.id.isEmpty()) {
            applyExternal(video, choice);
            return;
        }

        FormatItem track = findEmbeddedTrack(choice);

        if (track != null) {
            mSubtitleSettled = true;
            getPlayer().setFormat(track);
            return;
        }

        fromInternet(video, choice);
    }

    /** The subtitles from the internet in the language of the choice; the file's own track of that language when the list has none */
    private void fromInternet(Video video, Choice choice) {
        UtubotSettings settings = UtubotSettings.instance(getContext());

        if (!settings.isConfigured() || mAskedInternet) {
            return;
        }

        mAskedInternet = true;
        RxHelper.disposeActions(mAction);
        mAction = UtubotRx.fromCallable(() -> UtubotFilmSubtitles.parse(new UtubotClient(settings.getUrl(), settings.getToken()).quiet()
                        .filmSubtitles(video.film, TIMEOUT_MS)))
                .subscribeOn(Schedulers.io())
                .observeOn(AndroidSchedulers.mainThread())
                .subscribe(list -> {
                    if (stale(video)) {
                        return;
                    }

                    External found = UtubotSubtitlePicker.rememberedExternal(list, new Choice(Choice.EXTERNAL, "", choice.lang, 0));

                    if (found != null) {
                        applyExternal(video, new Choice(Choice.EXTERNAL, found.id, found.lang, 0));
                    } else {
                        applyEmbedded(video, choice);
                    }
                }, error -> applyEmbedded(video, choice));
    }

    /**
     * The answer of the internet ask landed after the player was released, after the viewer moved to another video, or after the
     * viewer picked a track for this one: nothing of the answer may reach the player then (the pick wins, the review's minor 2).
     */
    private boolean stale(Video video) {
        return getPlayer() == null || video != getVideo() || mChosenForVideo;
    }

    private void applyEmbedded(Video video, Choice choice) {
        if (stale(video)) {
            return; // the ask can land after the viewer has left the film or picked a track of its own
        }

        FormatItem track = findEmbeddedTrack(choice);

        if (track != null) {
            mSubtitleSettled = true;
            getPlayer().setFormat(track);
        }
    }

    /** The file's track the choice names: the one with its id, else the first in its language */
    @Nullable
    private FormatItem findEmbeddedTrack(Choice choice) {
        List<Embedded> tracks = embeddedTracks();

        for (Embedded track : tracks) {
            if (!choice.id.isEmpty() && choice.id.equals(track.id)) {
                return formatOf(track);
            }
        }

        Embedded byLanguage = UtubotSubtitlePicker.rememberedEmbedded(tracks, new Choice(Choice.EMBEDDED, "", choice.lang, 0));

        return byLanguage == null ? null : formatOf(byLanguage);
    }

    @Nullable
    private static FormatItem formatOf(Embedded track) {
        return track.handle instanceof FormatItem ? (FormatItem) track.handle : null;
    }

    /** The u-tubot menu's Subtitles entry: the same picker as the player's button, opened from the menu of a film */
    public void openFromMenu(Video video) {
        if (video != null && video.isFilm() && getPlayer() != null) {
            showPicker(video);
        }
    }

    /**
     * "Request subtitles": asks the server to look again with every source (the add-on's list is not taken from its cache) and shows the
     * picker again with one line saying what was found, or none and why. The film keeps playing.
     */
    public void requestSubtitles(Video video) {
        UtubotFilmPlay film = video.film;
        UtubotSettings settings = UtubotSettings.instance(getContext());

        if (!settings.isConfigured()) {
            MessageHelpers.showLongMessage(getContext(), R.string.utubot_films_subtitles_unavailable);
            return;
        }

        film.setSubtitleLanguage(com.liskovsoft.smartyoutubetv2.common.prefs.PlayerData.instance(getContext()).getSubtitleLanguage());
        MessageHelpers.showMessage(getContext(), R.string.utubot_films_subtitles_requesting);
        RxHelper.disposeActions(mAction);
        mAction = UtubotRx.fromCallable(() -> UtubotFilmSubtitles.parse(new UtubotClient(settings.getUrl(), settings.getToken()).quiet()
                        .filmSubtitles(film, TIMEOUT_MS, true)))
                .subscribeOn(Schedulers.io())
                .observeOn(AndroidSchedulers.mainThread())
                .subscribe(list -> {
                    String result = list.isEmpty()
                            ? getContext().getString(R.string.utubot_films_subtitles_request_none)
                            : getContext().getString(R.string.utubot_films_subtitles_request_found, list.size());
                    MessageHelpers.showLongMessage(getContext(), result);
                    UtubotPlayerLog.event("subtitle.request", "found " + list.size());
                    Log.d(TAG, "Subtitle request: found %s from the add-on", list.size());

                    if (getPlayer() != null && video == getVideo()) {
                        openDialog(video, list, true);
                    }
                }, error -> {
                    Log.e(TAG, "Subtitle request failed: %s", error.getMessage());
                    MessageHelpers.showLongMessage(getContext(), getContext().getString(R.string.utubot_films_subtitles_request_failed));
                });
    }

    private void showPicker(Video video) {
        UtubotFilmPlay film = video.film;
        UtubotSettings settings = UtubotSettings.instance(getContext());
        film.setSubtitleLanguage(com.liskovsoft.smartyoutubetv2.common.prefs.PlayerData.instance(getContext()).getSubtitleLanguage());

        if (!settings.isConfigured()) {
            openDialog(video, new ArrayList<>(), false);
            return;
        }

        MessageHelpers.showMessage(getContext(), R.string.utubot_films_subtitles_loading);
        RxHelper.disposeActions(mAction);
        mAction = UtubotRx.fromCallable(() -> UtubotFilmSubtitles.parse(new UtubotClient(settings.getUrl(), settings.getToken()).quiet()
                        .filmSubtitles(film, TIMEOUT_MS)))
                .subscribeOn(Schedulers.io())
                .observeOn(AndroidSchedulers.mainThread())
                .subscribe(list -> openDialog(video, list, true), error -> {
                    Log.e(TAG, "Subtitle list failed: %s", error.getMessage());
                    openDialog(video, new ArrayList<>(), false);
                });
    }

    private void openDialog(Video video, List<External> external, boolean listed) {
        if (getPlayer() == null || video != getVideo()) {
            return;
        }

        UtubotFilmPlay film = video.film;
        Choice stored = new UtubotFilmSubtitles.Store(getContext()).get(film.progressId);
        List<Embedded> embedded = embeddedTracks();
        Choice current = stored != null ? stored : currentEmbedded();
        List<Entry> entries = UtubotSubtitlePicker.build(embedded, external, film.subtitleLanguage(), current,
                getContext().getString(R.string.utubot_films_subtitles_off), getContext().getString(R.string.utubot_films_subtitles_file) + " ",
                getContext().getString(R.string.utubot_films_subtitles_internet) + " ", getContext().getString(R.string.utubot_films_subtitles_best),
                getContext().getString(R.string.utubot_films_subtitles_image_note));
        List<OptionItem> options = new ArrayList<>();

        for (Entry entry : entries) {
            options.add(UiOptionItem.from(entry.label, option -> choose(video, entry, current), entry.selected));
        }

        AppDialogPresenter dialog = getAppDialogPresenter();
        dialog.appendRadioCategory(getContext().getString(R.string.utubot_films_subtitles), options);
        dialog.appendSingleButton(UiOptionItem.from(getContext().getString(R.string.utubot_films_subtitles_request), option -> requestSubtitles(video)));

        if (current != null && Choice.EXTERNAL.equals(current.kind) && !current.id.isEmpty()) {
            String label = current.hasSync()
                    ? getContext().getString(R.string.utubot_films_subtitles_sync_undo, syncLabel(current.syncMs))
                    : getContext().getString(R.string.utubot_films_subtitles_sync);
            dialog.appendSingleButton(UiOptionItem.from(label, option -> {
                if (current.hasSync()) {
                    undoSync(video, current);
                } else {
                    syncSubtitle(video, current);
                }
            }));
        }

        long delay = current != null && Choice.EXTERNAL.equals(current.kind) ? current.delayMs : 0;
        List<OptionItem> delays = new ArrayList<>();

        for (long step : DELAY_STEPS_MS) {
            delays.add(UiOptionItem.from(delayLabel(step), option -> setDelay(video, step), step == delay));
        }

        dialog.appendRadioCategory(getContext().getString(R.string.utubot_films_subtitles_delay), delays);
        appendStyleCategories(dialog, getContext());
        dialog.showDialog(getContext().getString(R.string.utubot_films_subtitles));

        if (!listed && UtubotSettings.instance(getContext()).isConfigured()) {
            MessageHelpers.showLongMessage(getContext(), R.string.utubot_films_subtitles_unavailable);
        }
    }

    /**
     * The subtitle style of YouTube playback (look, size, position), the same settings and the same stored choice: the player draws every
     * subtitle track (the file's own and the ones from the internet) with them, and they are kept for every film and video.
     */
    public static void appendStyleCategories(AppDialogPresenter dialog, android.content.Context context) {
        for (com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionCategory category : styleCategories(context)) {
            dialog.appendRadioCategory(category.title, category.options);
        }
    }

    public static List<com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionCategory> styleCategories(android.content.Context context) {
        List<com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionCategory> categories = new ArrayList<>();
        categories.add(com.liskovsoft.smartyoutubetv2.common.utils.AppDialogUtil.createSubtitleStylesCategory(context));
        categories.add(com.liskovsoft.smartyoutubetv2.common.utils.AppDialogUtil.createSubtitleSizeCategory(context));
        categories.add(com.liskovsoft.smartyoutubetv2.common.utils.AppDialogUtil.createSubtitlePositionCategory(context));

        return categories;
    }

    /** The debug log's count of the tracks per source, so a miss is visible (no address in it), and what the picker offers and leaves out */
    private void logTracks(Video video, String when) {
        List<UtubotFilmTracks.Track> tracks = readTextTracks();
        String summary = UtubotFilmTracks.summary(tracks);
        String offered = getPlayer() == null ? "no player" : describeEmbedded(embeddedTracks());
        Log.d(TAG, "Film subtitle tracks (%s): %s", when, summary);
        Log.d(TAG, "Film embedded subtitles (%s): %s", when, offered);

        if (UtubotPlayerLog.isEnabled()) {
            UtubotPlayerLog.event("subtitle.tracks", when + " " + summary);
            UtubotPlayerLog.event("subtitle.embedded", when + " " + offered);

            for (String line : skippedFormats()) {
                UtubotPlayerLog.event("subtitle.skipped", when + " " + line);
            }
        }
    }

    /** What the picker offers, as the log names it: the count and each track's id, language and whether it is an image or a text track */
    private static String describeEmbedded(List<Embedded> tracks) {
        List<String> parts = new ArrayList<>();

        for (Embedded track : tracks) {
            parts.add(track.id + " lang=" + track.language + (track.image ? " image" : " text"));
        }

        return tracks.size() + " " + (parts.isEmpty() ? "none" : String.join(", ", parts));
    }

    /** One line per subtitle format of the player that the picker leaves out, with the reason (the file's own tracks only) */
    List<String> skippedFormats() {
        List<String> lines = new ArrayList<>();
        List<FormatItem> formats = getPlayer() == null ? null : getPlayer().getSubtitleFormats();

        for (FormatItem format : formats == null ? Collections.<FormatItem>emptyList() : formats) {
            String id = format.getFormatId();
            String reason = skipReason(format.isDefault(), id);

            if (reason != null) {
                lines.add(reason + " id=" + id + " lang=" + format.getLanguage());
            }
        }

        return lines;
    }

    /** Why the picker leaves a format out: the auto entry, a format with no id, the internet subtitles and the HQ captions have their own lines */
    @Nullable
    static String skipReason(boolean isDefault, @Nullable String id) {
        if (isDefault) {
            return SKIP_AUTO_ENTRY;
        }

        if (id == null) {
            return SKIP_NO_ID;
        }

        if (id.startsWith(UtubotFilmSubtitles.TRACK_PREFIX)) {
            return SKIP_INTERNET;
        }

        if (UtubotCaptions.isCaptionTrackId(id)) {
            return SKIP_HQ_CAPTIONS;
        }

        return null; // the file's own track: the picker offers it
    }

    /** The stream's own subtitle tracks as the player announced them, image ones included (named unsupported, not hidden) */
    List<UtubotFilmTracks.Track> readTextTracks() {
        List<UtubotFilmTracks.Track> tracks = new ArrayList<>();
        List<FormatItem> formats = getPlayer() == null ? null : getPlayer().getSubtitleFormats();

        for (FormatItem format : formats == null ? Collections.<FormatItem>emptyList() : formats) {
            String id = format.getFormatId();

            if (skipReason(format.isDefault(), id) != null) {
                continue;
            }

            Format raw = format.getTrack() != null ? format.getTrack().format : null;
            boolean forced = raw != null && (raw.selectionFlags & C.SELECTION_FLAG_FORCED) != 0;
            boolean sdh = raw != null && (raw.roleFlags & C.ROLE_FLAG_CAPTION) != 0;
            String mime = raw != null ? raw.sampleMimeType : null;
            CharSequence title = format.getTitle();
            tracks.add(new UtubotFilmTracks.Track(id, format.getLanguage(), mime, forced, sdh, title == null ? "" : title.toString()));
        }

        return tracks;
    }

    private List<Embedded> embeddedTracks() {
        List<Embedded> tracks = new ArrayList<>();
        List<FormatItem> formats = getPlayer().getSubtitleFormats();

        for (FormatItem format : formats == null ? Collections.<FormatItem>emptyList() : formats) {
            String id = format.getFormatId();

            if (skipReason(format.isDefault(), id) != null) {
                continue;
            }

            CharSequence title = format.getTitle();
            Format raw = format.getTrack() != null ? format.getTrack().format : null;
            // The log's image word is the track's own MIME; the note and the refusal are the player's own answer on drawing it
            tracks.add(new Embedded(id, format.getLanguage(), title == null ? "" : title.toString(), format,
                    UtubotFilmTracks.isImageFormat(raw), UtubotFilmTracks.isUndrawable(raw)));
        }

        return tracks;
    }

    @Nullable
    private Choice currentEmbedded() {
        FormatItem selected = getPlayer().getSubtitleFormat();

        if (selected == null || selected.isDefault() || selected.getFormatId() == null) {
            return null;
        }

        String id = selected.getFormatId();

        if (id.startsWith(UtubotFilmSubtitles.TRACK_PREFIX)) {
            return new Choice(Choice.EXTERNAL, id.substring(UtubotFilmSubtitles.TRACK_PREFIX.length()), selected.getLanguage(), 0);
        }

        return new Choice(Choice.EMBEDDED, id, selected.getLanguage(), 0);
    }

    /** The viewer's pick in the picker: kept for this release, for its series and for the account, and put on the player */
    void choose(Video video, Entry entry, @Nullable Choice current) {
        if (entry.image) {
            UtubotPlayerLog.event("subtitle.image.refused", entry.lang);
            MessageHelpers.showLongMessage(getContext(), R.string.utubot_films_subtitles_image_unsupported);
            return;
        }

        UtubotFilmSubtitles.Store store = new UtubotFilmSubtitles.Store(getContext());
        UtubotFilmPlay film = video.film;
        mChosenForVideo = true;
        mPicksForVideo++;
        mSubtitleSettled = !Choice.OFF.equals(entry.kind);
        rememberChoice(video, entry);
        long delay = current != null && Choice.EXTERNAL.equals(current.kind) ? current.delayMs : 0;

        if (UtubotPlayerLog.isEnabled()) {
            UtubotPlayerLog.event("subtitle.select", entry.kind + " " + entry.lang);
        }

        if (Choice.EXTERNAL.equals(entry.kind)) {
            Choice choice = new Choice(Choice.EXTERNAL, entry.id, entry.lang, delay);
            remember(store, film, choice);
            applyExternal(video, choice);
        } else if (Choice.EMBEDDED.equals(entry.kind) && entry.handle instanceof FormatItem) {
            Choice choice = new Choice(Choice.EMBEDDED, entry.id, entry.lang, 0);
            remember(store, film, choice);
            // The track of the file is selected first, so the words change without the source being opened again; the subtitle from
            // the internet is then no longer the one selected and is only dropped from the pick of this title
            getPlayer().setFormat((FormatItem) entry.handle);
            getPlayer().setFilmSubtitle(null, "", "");
        } else {
            Choice choice = new Choice(Choice.OFF, "", "", 0);
            remember(store, film, choice);
            getPlayer().setFormat(FormatItem.SUBTITLE_NONE);
            getPlayer().setFilmSubtitle(null, "", "");
        }
    }

    /** The choice of this release with its id and delay; the series keeps the language only, so the next episode picks by language */
    private static void remember(UtubotFilmSubtitles.Store store, UtubotFilmPlay film, Choice choice) {
        store.set(film.progressId, choice);

        if (!film.titleId.equals(film.progressId)) {
            // The backend does not offer one episode's id or delay for the next, so the series names the language only (apply picks by it)
            store.set(film.titleId, new Choice(choice.kind, "", choice.lang, 0));
        }
    }

    /**
     * The remembered choice: this title's and its series' own entry, and the account default the On or Off of the pick is written to
     * (the last one anywhere wins everywhere), sent to the server (the TV's copy is kept on failure).
     */
    private void rememberChoice(Video video, Entry entry) {
        UtubotFilmSubtitlePrefs prefs = new UtubotFilmSubtitlePrefs(getContext());
        UtubotFilmPlay film = video.film;
        boolean on = !Choice.OFF.equals(entry.kind);
        UtubotFilmSubtitlePrefs.Last last = on ? new UtubotFilmSubtitlePrefs.Last(
                Choice.EXTERNAL.equals(entry.kind) ? UtubotFilmTracks.SOURCE_ADDON : UtubotFilmTracks.SOURCE_EMBEDDED, entry.lang, entry.label) : null;
        UtubotFilmSubtitlePrefs.Entry remembered = new UtubotFilmSubtitlePrefs.Entry(on, on ? entry.lang : languageKept(prefs, film), last);
        prefs.setTitle(film.progressId, remembered);

        if (!film.titleId.equals(film.progressId)) {
            prefs.setTitle(film.titleId, remembered);
        }

        prefs.setDefault(remembered);
        pushPrefs(prefs);
    }

    /**
     * The language an Off keeps: the one this title already remembers, its release first and then its series', else the account
     * default's. Turning subtitles off is a decision about on or off, not about the language, so turning them back on comes on in the
     * language this title had (UTB-1319).
     */
    private static String languageKept(UtubotFilmSubtitlePrefs prefs, UtubotFilmPlay film) {
        UtubotFilmSubtitlePrefs.Entry own = prefs.titleEntry(film.progressId);

        if (own == null && !film.titleId.equals(film.progressId)) {
            own = prefs.titleEntry(film.titleId);
        }

        return own != null ? own.lang : prefs.defaultEntry().lang;
    }

    /**
     * Takes the account's copy from the server when the film opens (another TV may have chosen), so the remembered track follows the
     * account. The local copy stays when the server cannot be reached.
     */
    private void pullPrefs() {
        UtubotSettings settings = UtubotSettings.instance(getContext());

        if (!settings.isConfigured()) {
            return;
        }

        UtubotFilmSubtitlePrefs prefs = new UtubotFilmSubtitlePrefs(getContext());
        UtubotRx.fromCallable(() -> new UtubotClient(settings.getUrl(), settings.getToken()).quiet().filmSubtitlePrefs(TIMEOUT_MS))
                .subscribeOn(Schedulers.io())
                .observeOn(AndroidSchedulers.mainThread())
                .subscribe(document -> prefs.replaceWith(document), error -> Log.e(TAG, "Subtitle prefs not read: %s", error.getMessage()));
    }

    /** Sends the local document to the server in the background; a failure keeps the local copy and is logged without the address */
    private void pushPrefs(UtubotFilmSubtitlePrefs prefs) {
        UtubotSettings settings = UtubotSettings.instance(getContext());

        if (!settings.isConfigured()) {
            return;
        }

        String document = prefs.toJson();
        UtubotRx.fromCallable(() -> {
                    new UtubotClient(settings.getUrl(), settings.getToken()).quiet().putFilmSubtitlePrefs(document, TIMEOUT_MS);
                    return true;
                })
                .subscribeOn(Schedulers.io())
                .subscribe(ok -> UtubotPlayerLog.event("subtitle.prefs.saved"), error -> Log.e(TAG, "Subtitle prefs not saved: %s", error.getMessage()));
    }

    private void setDelay(Video video, long delayMs) {
        UtubotFilmSubtitles.Store store = new UtubotFilmSubtitles.Store(getContext());
        Choice choice = store.get(video.film.progressId);

        if (choice == null || !Choice.EXTERNAL.equals(choice.kind)) {
            MessageHelpers.showLongMessage(getContext(), R.string.utubot_films_subtitles_delay_internet_only);
            return;
        }

        if (UtubotPlayerLog.isEnabled()) {
            UtubotPlayerLog.event("subtitle.delay", delayMs + " ms");
        }

        Choice moved = choice.withDelay(delayMs);
        store.set(video.film.progressId, moved);
        applyExternal(video, moved);
    }

    /**
     * "Sync this subtitle": the server listens to the film and works out the shift; the TV asks once (POST) and then every
     * {@link #SYNC_POLL_MS} (GET) until the job is done or failed, at most {@link #SYNC_GIVE_UP_MS}. The film keeps playing the whole
     * time — nothing of the player is touched while waiting. A finished answer that {@link UtubotFilmSubtitleSync#applies()} accepts is
     * stored on the choice and applied at once; any other answer shows the server's line and changes nothing.
     */
    private void syncSubtitle(Video video, Choice choice) {
        UtubotFilmPlay film = video.film;
        UtubotSettings settings = UtubotSettings.instance(getContext());

        if (!settings.isConfigured()) {
            MessageHelpers.showLongMessage(getContext(), R.string.utubot_films_subtitles_unavailable);
            return;
        }

        MessageHelpers.showMessage(getContext(), R.string.utubot_films_subtitles_sync_started);
        UtubotPlayerLog.event("subtitle.sync.start", choice.id);
        long durationMs = getPlayer() != null ? getPlayer().getDurationMs() : 0;
        String audioLang = audioLanguage();
        AtomicBoolean started = new AtomicBoolean();
        int picksAtStart = mPicksForVideo; // a pick made during the job wins over the answer (the review's r1, finding 1)
        RxHelper.disposeActions(mSync);
        mSync = UtubotRx.fromCallable(() -> {
                    UtubotClient client = new UtubotClient(settings.getUrl(), settings.getToken()).quiet();
                    client.filmSubtitleSyncStart(film, choice.id, durationMs, audioLang, TIMEOUT_MS);
                    started.set(true);
                    long deadline = System.currentTimeMillis() + syncGiveUpMs();

                    while (System.currentTimeMillis() < deadline) {
                        UtubotFilmSubtitleSync answer = UtubotFilmSubtitleSync.parse(client.filmSubtitleSync(film, choice.id, TIMEOUT_MS));

                        if (answer.isFinished()) {
                            return answer;
                        }

                        Thread.sleep(SYNC_POLL_MS);
                    }

                    return UtubotFilmSubtitleSync.gaveUp(); // the job never finished in time: the give-up line is shown
                })
                .subscribeOn(Schedulers.io())
                .observeOn(AndroidSchedulers.mainThread())
                .subscribe(answer -> onSynced(video, choice, answer, picksAtStart), error -> {
                    Log.e(TAG, "Subtitle sync failed: %s", error.getMessage());
                    UtubotPlayerLog.event("subtitle.sync.failed", started.get() ? "error after start" : "error");

                    if (error instanceof UtubotClient.HttpException && ((UtubotClient.HttpException) error).code == 404) {
                        MessageHelpers.showLongMessage(getContext(), R.string.utubot_films_subtitles_sync_unsupported);
                    } else if (started.get()) {
                        MessageHelpers.showLongMessage(getContext(), R.string.utubot_films_subtitles_sync_failed); // the job ran and the ask broke
                    } else {
                        MessageHelpers.showLongMessage(getContext(), R.string.utubot_films_subtitles_sync_start_failed);
                    }
                });
    }

    /** How long the client waits for a finished answer before it gives up on the job (the film keeps playing) */
    long syncGiveUpMs() {
        return SYNC_GIVE_UP_MS;
    }

    /** The answer of the sync job landed: a shift is applied with high confidence and asked for with medium, else the server's line is shown */
    private void onSynced(Video video, Choice choice, UtubotFilmSubtitleSync answer, int picksAtStart) {
        if (getPlayer() == null || video != getVideo()) {
            return; // the viewer left the film while the job ran: nothing to apply, nothing to show
        }

        if (picksAtStart != mPicksForVideo) {
            return; // the viewer picked during the job: the pick wins and the answer is dropped (the review's r1, finding 1)
        }

        if (UtubotFilmSubtitleSync.STATE_TIMEOUT.equals(answer.state)) {
            UtubotPlayerLog.event("subtitle.sync.failed", "timeout");
            MessageHelpers.showLongMessage(getContext(), R.string.utubot_films_subtitles_sync_gave_up);
            return;
        }

        if (!UtubotFilmSubtitleSync.STATE_DONE.equals(answer.state)) {
            UtubotPlayerLog.event("subtitle.sync.failed", answer.reason.isEmpty() ? "failed" : answer.reason);
            MessageHelpers.showLongMessage(getContext(), answer.message.isEmpty()
                    ? getContext().getString(R.string.utubot_films_subtitles_sync_failed) : answer.message);
            return;
        }

        UtubotPlayerLog.event("subtitle.sync.done", answer.verdict + " " + answer.offsetMs + " ms");

        if (answer.asks()) {
            askToSync(video, choice, answer, picksAtStart);
            return;
        }

        if (!answer.applies()) {
            MessageHelpers.showLongMessage(getContext(), answer.message.isEmpty()
                    ? getContext().getString(R.string.utubot_films_subtitles_sync_no_change) : answer.message);
            return;
        }

        if (!answer.message.isEmpty()) {
            MessageHelpers.showLongMessage(getContext(), answer.message);
        }

        applySync(video, choice, answer);
    }

    /** A shift the server is not sure of: the viewer decides, with the server's line above the two answers; nothing changes before that */
    private void askToSync(Video video, Choice choice, UtubotFilmSubtitleSync answer, int picksAtStart) {
        AppDialogPresenter dialog = getAppDialogPresenter(); // over the Subtitles dialog when that is still open: closing it first loses the focus
        UtubotPlayerLog.event("subtitle.sync.ask", answer.offsetMs + " ms");

        if (!answer.message.isEmpty()) {
            OptionItem line = UiOptionItem.from(answer.message);
            line.setEnabled(false);
            dialog.appendSingleButton(line);
        }

        OptionItem apply = UiOptionItem.from(getContext().getString(R.string.utubot_films_subtitles_sync_apply, syncLabel(answer.offsetMs)), option -> {
            dialog.closeDialog();

            if (getPlayer() != null && video == getVideo() && picksAtStart == mPicksForVideo) { // the film and the subtitle are still the asked ones
                applySync(video, choice, answer);
            }
        });
        dialog.appendSingleButton(apply);
        dialog.appendSingleButton(UiOptionItem.from(getContext().getString(R.string.utubot_films_subtitles_sync_keep), option -> dialog.closeDialog()));
        dialog.setFocusedItem(apply); // the line above cannot take the focus, and without this no row has it
        dialog.showDialog(getContext().getString(R.string.utubot_films_subtitles_sync_ask));
    }

    private void applySync(Video video, Choice choice, UtubotFilmSubtitleSync answer) {
        UtubotFilmSubtitles.Store store = new UtubotFilmSubtitles.Store(getContext());
        Choice synced = choice.withSync(answer.offsetMs, answer.scale).withDelay(0);
        remember(store, video.film, synced);
        MessageHelpers.showLongMessage(getContext(), R.string.utubot_films_subtitles_sync_applied);
        applyExternal(video, synced);
    }

    /** "Undo sync": the choice goes back to the plain subtitle (delay kept, sync dropped), stored and applied at once */
    private void undoSync(Video video, Choice choice) {
        UtubotFilmSubtitles.Store store = new UtubotFilmSubtitles.Store(getContext());
        UtubotPlayerLog.event("subtitle.sync.undo", choice.id);
        Choice plain = choice.withoutSync();
        remember(store, video.film, plain);
        MessageHelpers.showLongMessage(getContext(), R.string.utubot_films_subtitles_sync_undone);
        applyExternal(video, plain);
    }

    /** The language of the audio track the film plays in now, for the sync job; "" when the player has none */
    @Nullable
    private String audioLanguage() {
        FormatItem audio = getPlayer() != null ? getPlayer().getAudioFormat() : null;
        return audio != null ? audio.getLanguage() : null;
    }

    /** The sync offset as the undo button names it: "+2.4 s" (a scale-only sync has offset 0 and reads "+0.0 s") */
    private String syncLabel(long ms) {
        return (ms >= 0 ? "+" : "-") + String.format(java.util.Locale.US, "%.1f", Math.abs(ms) / 1000.0) + " s";
    }

    /**
     * Downloads the subtitle if it is not on the TV yet, deletes the retimed copies an earlier release left in the cache, and gives
     * the player the plain file with the timing (the sync and the delay are the renderer's map, not another file of the track)
     */
    private void applyExternal(Video video, Choice choice) {
        mSubtitleSettled = true; // applied once: the late checks do not repeat the same track
        UtubotFilmPlay film = video.film;
        UtubotSettings settings = UtubotSettings.instance(getContext());
        File plain = UtubotFilmSubtitles.file(getContext(), film.videoId(), choice.id);

        if (UtubotPlayerLog.isEnabled()) {
            UtubotPlayerLog.event("subtitle.external.load", choice.lang + " delay " + choice.delayMs + " ms"
                    + (choice.hasSync() ? " sync " + choice.syncMs + " ms" : ""));
        }

        // Kept for this release in the language asked, so the next play of it carries this file in its first source and the source is
        // not opened again while it plays (UTB-1654). The viewer's own pick is kept by rememberChoice.
        UtubotFilmSubtitles.Resolved.set(getContext(), film.progressId, choice.lang, choice);

        RxHelper.disposeActions(mAction);
        mAction = UtubotRx.fromCallable(() -> {
                    if (!plain.isFile()) {
                        write(plain, new UtubotClient(settings.getUrl(), settings.getToken()).quiet()
                                .filmSubtitleFile(film, choice.id, TIMEOUT_MS));
                    }

                    UtubotFilmSubtitles.deleteRetimedCopies(getContext(), film.videoId(), choice.id);

                    return plain;
                })
                .subscribeOn(Schedulers.io())
                .observeOn(AndroidSchedulers.mainThread())
                .subscribe(file -> {
                    if (getPlayer() != null && video == getVideo()) {
                        getPlayer().setFilmSubtitle(file, choice.id, choice.lang);
                        getPlayer().setFilmSubtitleTiming(choice.syncMs + choice.delayMs, choice.syncScale);
                    }
                }, error -> {
                    Log.e(TAG, "Subtitle download failed: %s", error.getMessage());
                    UtubotPlayerLog.event("subtitle.external.failed");
                    MessageHelpers.showLongMessage(getContext(), R.string.utubot_films_subtitles_unavailable);
                });
    }

    private static void write(File file, String text) throws IOException {
        File dir = file.getParentFile();

        if (dir != null && !dir.isDirectory() && !dir.mkdirs()) {
            throw new IOException("Cannot create the subtitle folder");
        }

        Files.write(file.toPath(), text.getBytes(StandardCharsets.UTF_8));
    }

    private String delayLabel(long ms) {
        if (ms == 0) {
            return getContext().getString(R.string.utubot_films_subtitles_no_delay);
        }

        return (ms > 0 ? "+" : "-") + String.format(java.util.Locale.US, "%.2f", Math.abs(ms) / 1000.0) + " s";
    }
}
