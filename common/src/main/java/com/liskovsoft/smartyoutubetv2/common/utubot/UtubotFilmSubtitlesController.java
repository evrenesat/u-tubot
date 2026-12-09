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

import io.reactivex.Observable;
import io.reactivex.android.schedulers.AndroidSchedulers;
import io.reactivex.disposables.Disposable;
import io.reactivex.schedulers.Schedulers;

/**
 * The "Subtitles" button of the player for a film: one picker with the file's own tracks and the subtitles from the internet (listed
 * and fetched by the backend, which already holds the add-on client and its cache), and a delay for the ones from the internet. The
 * choice and its delay are kept per title and applied again when the title is played again.
 */
public class UtubotFilmSubtitlesController extends BasePlayerController {
    private static final String TAG = UtubotFilmSubtitlesController.class.getSimpleName();
    private static final int TIMEOUT_MS = 20_000;
    private static final long[] LATE_TRACK_CHECKS_MS = {5_000, 20_000};
    private static final long[] DELAY_STEPS_MS = {-5_000, -2_000, -1_000, -500, -250, 0, 250, 500, 1_000, 2_000, 5_000};
    private Disposable mAction;
    private final Handler mHandler = new Handler(Looper.getMainLooper());
    private boolean mChosenForVideo;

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
        mHandler.removeCallbacksAndMessages(null);
        mChosenForVideo = false;
    }

    @Override
    public void onEngineReleased() {
        RxHelper.disposeActions(mAction);
        mHandler.removeCallbacksAndMessages(null);
    }

    /** The tracks are there: the title's own choice goes back on */
    @Override
    public void onVideoLoaded(Video video) {
        if (video == null || !video.isFilm() || getPlayer() == null) {
            return;
        }

        pullPrefs();

        UtubotFilmSubtitles.Store store = new UtubotFilmSubtitles.Store(getContext());
        Choice choice = store.get(video.film.progressId);

        if (choice == null) {
            applyDefault(video);
            scheduleLateTracks(video);
            return;
        }

        if (Choice.EXTERNAL.equals(choice.kind)) {
            applyExternal(video, choice, null);
        } else if (Choice.OFF.equals(choice.kind)) {
            getPlayer().setFormat(FormatItem.SUBTITLE_NONE);
        } else {
            FormatItem track = findEmbedded(choice.id);

            if (track != null) {
                getPlayer().setFormat(track);
            }
        }
    }

    /**
     * The film's own tracks can be announced late (MKV and MP4 read the tracks as they go), so the remembered track is looked for again
     * at 5 s and 20 s, and only while nothing is chosen by the viewer for this film yet.
     */
    private void scheduleLateTracks(Video video) {
        for (long delay : LATE_TRACK_CHECKS_MS) {
            mHandler.postDelayed(() -> {
                if (video == getVideo() && getPlayer() != null && !mChosenForVideo) {
                    logTracks(video, "late");
                    UtubotFilmSubtitles.Store store = new UtubotFilmSubtitles.Store(getContext());
                    applyDefault(video);
                }
            }, delay);
        }
    }

    /**
     * The remembered default: subtitles come on in the remembered language, from the file's own track or from the internet, unless the
     * viewer turned them off for this account. Nothing is turned on for a title the viewer chose for (see {@link #onVideoLoaded}).
     */
    private void applyDefault(Video video) {
        UtubotFilmSubtitlePrefs.Plan plan = UtubotFilmSubtitlePrefs.plan(new UtubotFilmSubtitlePrefs(getContext()).effective(video.film.progressId));

        if (!plan.on) {
            getPlayer().setFormat(FormatItem.SUBTITLE_NONE);
            return;
        }

        boolean internet = UtubotFilmTracks.SOURCE_ADDON.equals(plan.source);
        Choice remembered = new Choice(internet ? Choice.EXTERNAL : Choice.EMBEDDED, "", plan.language, 0);
        logTracks(video, "open");
        applyRemembered(video, remembered);
    }

    /** No choice for this title yet: the last choice for any film (off, or a language and kind) goes on, and the title's own choice still wins later */
    private void applyRemembered(Video video, @Nullable Choice last) {
        if (last == null) {
            return;
        }

        if (Choice.OFF.equals(last.kind)) {
            getPlayer().setFormat(FormatItem.SUBTITLE_NONE);
            return;
        }

        UtubotSettings settings = UtubotSettings.instance(getContext());

        if (Choice.EXTERNAL.equals(last.kind) && settings.isConfigured()) {
            RxHelper.disposeActions(mAction);
            mAction = UtubotRx.fromCallable(() -> UtubotFilmSubtitles.parse(new UtubotClient(settings.getUrl(), settings.getToken()).quiet()
                            .filmSubtitles(video.film, TIMEOUT_MS)))
                    .subscribeOn(Schedulers.io())
                    .observeOn(AndroidSchedulers.mainThread())
                    .subscribe(list -> {
                        External found = UtubotSubtitlePicker.rememberedExternal(list, last);

                        if (getPlayer() == null || video != getVideo()) {
                            return;
                        }

                        if (found != null) {
                            applyExternal(video, new Choice(Choice.EXTERNAL, found.id, found.lang, 0), null);
                        } else {
                            applyRememberedEmbedded(last);
                        }
                    }, error -> applyRememberedEmbedded(last));
            return;
        }

        applyRememberedEmbedded(last);
    }

    private void applyRememberedEmbedded(Choice last) {
        if (getPlayer() == null) {
            return;
        }

        Embedded track = UtubotSubtitlePicker.rememberedEmbedded(embeddedTracks(), last);

        if (track != null && track.handle instanceof FormatItem) {
            getPlayer().setFormat((FormatItem) track.handle);
        }
    }

    @Nullable
    private FormatItem findEmbedded(String id) {
        List<FormatItem> formats = getPlayer().getSubtitleFormats();

        for (FormatItem format : formats == null ? Collections.<FormatItem>emptyList() : formats) {
            if (id.equals(format.getFormatId())) {
                return format;
            }
        }

        return null;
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

    /** The debug log's count of the tracks per source, so a miss is visible (no address in it), and why a track is left out of the picker */
    private void logTracks(Video video, String when) {
        List<UtubotFilmTracks.Track> tracks = readTextTracks();
        String summary = UtubotFilmTracks.summary(tracks);
        String offered = getPlayer() == null ? "no player" : describeEmbedded(embeddedTracks());
        Log.d(TAG, "Film subtitle tracks (%s): %s", when, summary);
        Log.d(TAG, "Film embedded subtitles (%s): %s", when, offered);

        if (UtubotPlayerLog.isEnabled()) {
            UtubotPlayerLog.event("subtitle.tracks", when + " " + summary);
            UtubotPlayerLog.event("subtitle.embedded", when + " " + offered);
            List<String> skipped = skippedFormats();

            for (String line : skipped) {
                UtubotPlayerLog.event("subtitle.skipped", when + " " + line);
            }
        }
    }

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

    /** Why the picker leaves a format out: the auto entry, the HQ captions and the internet tracks have their own lines */
    @Nullable
    static String skipReason(boolean isDefault, @Nullable String id) {
        if (isDefault) {
            return "auto entry";
        }

        if (id == null) {
            return "no id";
        }

        if (id.startsWith(UtubotFilmSubtitles.TRACK_PREFIX)) {
            return "internet subtitle";
        }

        if (UtubotCaptions.isCaptionTrackId(id)) {
            return "hq captions";
        }

        return null;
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
            boolean image = raw != null && UtubotFilmTracks.isImage(raw.sampleMimeType);
            tracks.add(new Embedded(id, format.getLanguage(), title == null ? "" : title.toString(), format, image));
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

    private void choose(Video video, Entry entry, @Nullable Choice current) {
        if (entry.image) {
            UtubotPlayerLog.event("subtitle.image.refused", entry.lang);
            MessageHelpers.showLongMessage(getContext(), R.string.utubot_films_subtitles_image_unsupported);
            return;
        }

        UtubotFilmSubtitles.Store store = new UtubotFilmSubtitles.Store(getContext());
        mChosenForVideo = true;
        rememberChoice(video, entry);
        long delay = current != null && Choice.EXTERNAL.equals(current.kind) ? current.delayMs : 0;

        if (UtubotPlayerLog.isEnabled()) {
            UtubotPlayerLog.event("subtitle.select", entry.kind + " " + entry.lang);
        }

        if (Choice.EXTERNAL.equals(entry.kind)) {
            Choice choice = new Choice(Choice.EXTERNAL, entry.id, entry.lang, delay);
            store.set(video.film.progressId, choice);
            store.setLast(choice);
            applyExternal(video, choice, entry);
        } else if (Choice.EMBEDDED.equals(entry.kind) && entry.handle instanceof FormatItem) {
            store.set(video.film.progressId, new Choice(Choice.EMBEDDED, entry.id, entry.lang, 0));
            store.setLast(new Choice(Choice.EMBEDDED, entry.id, entry.lang, 0));
            getPlayer().setFilmSubtitle(null, "", "", "");
            getPlayer().setFormat((FormatItem) entry.handle);
        } else {
            store.set(video.film.progressId, new Choice(Choice.OFF, "", "", 0));
            store.setLast(new Choice(Choice.OFF, "", "", 0));
            getPlayer().setFormat(FormatItem.SUBTITLE_NONE);
        }
    }

    /** The remembered choice: the title's own entry and the account default, sent to the server (the TV's copy is kept on failure) */
    private void rememberChoice(Video video, Entry entry) {
        UtubotFilmSubtitlePrefs prefs = new UtubotFilmSubtitlePrefs(getContext());
        boolean on = !Choice.OFF.equals(entry.kind);
        UtubotFilmSubtitlePrefs.Last last = on ? new UtubotFilmSubtitlePrefs.Last(
                Choice.EXTERNAL.equals(entry.kind) ? UtubotFilmTracks.SOURCE_ADDON : UtubotFilmTracks.SOURCE_EMBEDDED, entry.lang, entry.label) : null;
        UtubotFilmSubtitlePrefs.Entry remembered = new UtubotFilmSubtitlePrefs.Entry(on, on ? entry.lang : "", last);
        prefs.setTitle(video.film.progressId, remembered);
        prefs.setDefault(remembered);
        pushPrefs(prefs);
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
        applyExternal(video, moved, null);
    }

    /**
     * Downloads the subtitle if it is not on the TV yet, shifts it by the delay and gives the player the file
     */
    private void applyExternal(Video video, Choice choice, @Nullable Entry entry) {
        UtubotFilmPlay film = video.film;
        UtubotSettings settings = UtubotSettings.instance(getContext());
        File raw = UtubotFilmSubtitles.file(getContext(), film.videoId(), choice.id, 0);
        File shifted = UtubotFilmSubtitles.file(getContext(), film.videoId(), choice.id, choice.delayMs);
        String label = entry != null ? entry.label : UtubotSubtitlePicker.languageName(choice.lang);

        if (UtubotPlayerLog.isEnabled()) {
            UtubotPlayerLog.event("subtitle.external.load", choice.lang + " delay " + choice.delayMs + " ms");
        }

        RxHelper.disposeActions(mAction);
        mAction = UtubotRx.fromCallable(() -> {
                    if (!shifted.isFile()) {
                        String text = raw.isFile() ? new String(Files.readAllBytes(raw.toPath()), StandardCharsets.UTF_8)
                                : new UtubotClient(settings.getUrl(), settings.getToken()).quiet().filmSubtitleFile(film, choice.id, TIMEOUT_MS);
                        write(raw, text);
                        write(shifted, UtubotFilmSubtitles.shiftVtt(text, choice.delayMs));
                    }

                    return shifted;
                })
                .subscribeOn(Schedulers.io())
                .observeOn(AndroidSchedulers.mainThread())
                .subscribe(file -> {
                    if (getPlayer() != null && video == getVideo()) {
                        getPlayer().setFilmSubtitle(file, choice.id, choice.lang, label);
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
