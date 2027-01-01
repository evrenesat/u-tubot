package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.os.Handler;
import android.os.Looper;

import androidx.annotation.Nullable;

import com.liskovsoft.sharedutils.helpers.Helpers;
import com.liskovsoft.sharedutils.helpers.MessageHelpers;
import com.liskovsoft.sharedutils.rx.RxHelper;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.prefs.PlayerData;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionCategory;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.UiOptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.PlaybackPresenter;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Cut;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmCaptions;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutModel;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutMode;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutPart;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutPreset;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutRequest;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Insight;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Verdict;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.TimeUnit;

import io.reactivex.android.schedulers.AndroidSchedulers;
import io.reactivex.disposables.Disposable;

/**
 * The u-tubot items of the video context menu: the AI answer, the Summary panel switch, Prepare HQ captions and Director's cut
 */
public final class UtubotMenu {
    private static Disposable sAction;
    /** The mode picked in this picker session; null follows the cut list's default */
    @Nullable private static String sCutMode;
    /** The model picked in this picker session; null follows the server's default (the viewer's default cut model) */
    @Nullable private static String sCutModel;
    /** The video the cut picker is currently showing, so a ready cut refreshes the open menu instead of starting the video over */
    @Nullable private static String sOpenVideoId;
    private static boolean sNoteShown;
    private static boolean sViewStarted;
    @Nullable private static Runnable sPendingUpdate;
    /** What a building cut says of its progress ("Downloading the film: 34 %"), by request id; filled by {@link #pollProgress} */
    private static final java.util.Map<String, String> sProgress = new java.util.HashMap<>();
    private static final long PROGRESS_POLL_MS = 3000;
    private static final int PERCENT = 100;
    private static final Handler sProgressHandler = new Handler(Looper.getMainLooper());
    @Nullable private static Disposable sProgressAction;

    private UtubotMenu() {
    }

    /**
     * Appends the items at the top of the menu being built. Nothing without the u-tubot layer or its backend address.
     */
    public static void append(Context context, AppDialogPresenter dialog, @Nullable Video video) {
        UtubotSettings settings = UtubotSettings.instance(context);

        if (video == null || video.videoId == null || !settings.isConfigured()) {
            return;
        }

        if (settings.isAnswerInMenuEnabled()) {
            appendAnswer(context, dialog, video);
        }

        if (UtubotUiHost.canOpen()) {
            dialog.appendSingleButton(UiOptionItem.from(context.getString(R.string.utubot_summary_item),
                    option -> openInView(context, UtubotOpenRequests.Kind.SUMMARY, video)));
        }

        boolean isPanelOn = settings.isSummaryPanelEnabled();
        dialog.appendSingleButton(UiOptionItem.from(context.getString(isPanelOn ? R.string.utubot_panel_on : R.string.utubot_panel_off),
                option -> settings.setSummaryPanelEnabled(!isPanelOn)));
        dialog.appendSingleButton(UiOptionItem.from(context.getString(R.string.utubot_prepare_captions), option -> prepareCaptions(context, video, false)));
        dialog.appendSingleButton(UiOptionItem.from(context.getString(R.string.utubot_force_captions), option -> prepareCaptions(context, video, true)));
        for (OptionItem item : cutItems(context, video)) {
            dialog.appendSingleButton(item);
        }

        if (video.isFilm()) {
            dialog.appendSingleButton(UiOptionItem.from(context.getString(R.string.utubot_films_subtitles_menu), option -> openSubtitles(context, video)));
        }
    }

    static List<OptionItem> cutItems(Context context, Video video) {
        List<OptionItem> items = new ArrayList<>();
        items.add(UiOptionItem.from(context.getString(R.string.utubot_cut_menu), option -> showCuts(context, video)));
        items.add(UiOptionItem.from(context.getString(R.string.utubot_cut_voice_direct), option -> describeByVoice(context, video, null)));
        return items;
    }

    /** The film's Subtitles entry: the player's picker (its list, Request subtitles, Off and the remembered default) */
    private static void openSubtitles(Context context, Video video) {
        UtubotFilmSubtitlesController controller = PlaybackPresenter.instance(context).getController(UtubotFilmSubtitlesController.class);

        if (controller != null) {
            controller.openFromMenu(video);
        }
    }

    private static void appendAnswer(Context context, AppDialogPresenter dialog, Video video) {
        Verdict verdict = UtubotManager.instance(context).getVerdict(video.videoId);
        String answer = UtubotPolicy.answerLabel(verdict);
        String title = answer != null ? context.getString(R.string.utubot_ai_answer_value, answer) : context.getString(R.string.utubot_ai_answer);
        dialog.appendSingleButton(UiOptionItem.from(title, option -> showAnswer(context, video)));
    }

    /**
     * Closes the menu: the screen under it opens the Summary view or the answer when it resumes
     */
    private static void openInView(Context context, UtubotOpenRequests.Kind kind, Video video) {
        AppDialogPresenter.instance(context).closeDialog();
        UtubotUiHost.request(kind, video);
    }

    private static void showAnswer(Context context, Video video) {
        if (UtubotUiHost.canOpen()) {
            openInView(context, UtubotOpenRequests.Kind.ANSWER, video);
            return;
        }

        MessageHelpers.showMessage(context, context.getString(R.string.utubot_answer_loading));
        RxHelper.disposeActions(sAction);
        sAction = UtubotManager.instance(context).insightObserve(video)
                .observeOn(AndroidSchedulers.mainThread())
                .subscribe(insight -> showInsightDialog(context, video, insight),
                        error -> MessageHelpers.showLongMessage(context, context.getString(R.string.utubot_answer_failed, error.getMessage())));
    }

    private static void showInsightDialog(Context context, Video video, Insight insight) {
        if (insight.isFailed() || insight.isPending()) {
            MessageHelpers.showLongMessage(context, context.getString(R.string.utubot_answer_failed,
                    insight.error != null ? insight.error : context.getString(R.string.utubot_answer_none)));
            return;
        }

        AppDialogPresenter dialog = AppDialogPresenter.instance(context);
        dialog.appendLongTextCategory(video.getTitle(), UiOptionItem.from(formatInsight(context, insight)));
        dialog.showDialog(video.getTitle());
    }

    /**
     * The answer first, then the summary, the key points, the share of the video that matters and the source
     */
    public static String formatInsight(Context context, Insight insight) {
        StringBuilder text = new StringBuilder();

        if (insight.titleQuestion != null) {
            text.append(insight.titleQuestion).append("\n");
        }

        appendParagraph(text, insight.answer);
        appendParagraph(text, insight.summary);

        if (!insight.keyPoints.isEmpty()) {
            text.append("\n").append(context.getString(R.string.utubot_answer_key_points)).append("\n");

            for (String point : insight.keyPoints) {
                text.append("- ").append(point).append("\n");
            }
        }

        if (insight.inflation != null && insight.inflation.durationSec > 0) {
            text.append("\n").append(context.getString(R.string.utubot_answer_inflation,
                    formatClock(insight.inflation.essentialSec), formatClock(insight.inflation.durationSec))).append("\n");
        }

        if (insight.source != null) {
            text.append("\n").append(context.getString(R.string.utubot_answer_source, insight.source));
        }

        return text.toString().trim();
    }

    private static void appendParagraph(StringBuilder text, @Nullable String paragraph) {
        if (paragraph != null && !paragraph.isEmpty()) {
            text.append("\n").append(paragraph).append("\n");
        }
    }

    static String formatClock(long seconds) {
        long hours = TimeUnit.SECONDS.toHours(seconds);
        long minutes = TimeUnit.SECONDS.toMinutes(seconds) % TimeUnit.HOURS.toMinutes(1);
        long rest = seconds % TimeUnit.MINUTES.toSeconds(1);

        return hours > 0 ? String.format(Locale.ROOT, "%d:%02d:%02d", hours, minutes, rest) : String.format(Locale.ROOT, "%d:%02d", minutes, rest);
    }

    private static void prepareCaptions(Context context, Video video, boolean force) {
        RxHelper.disposeActions(sAction);
        sAction = UtubotManager.instance(context).prepareCaptionsObserve(video.videoId, force)
                .observeOn(AndroidSchedulers.mainThread())
                .subscribe(status -> {
                            MessageHelpers.showMessage(context, context.getString(R.string.utubot_captions_status, status));
                            UtubotManager.instance(context).captionsRequested(video.videoId, status);
                        },
                        error -> MessageHelpers.showLongMessage(context, context.getString(R.string.utubot_captions_failed, error.getMessage())));
    }

    //region Director's cut

    /**
     * Opens the cut picker for a video: its presets and their state, the actions, the phone sheet. The video menu and the player
     * button both come here.
     */
    public static void showCuts(Context context, Video video) {
        if (video.isFilm()) {
            // The backend looks the subtitles up in the viewer's language (else English); the film's other facts are on the film itself
            video.film.setSubtitleLanguage(PlayerData.instance(context).getSubtitleLanguage());
        }

        if (video.isFilm()) {
            new UtubotFilmReleases(context).remember(video.film, System.currentTimeMillis());
        }

        sCutMode = null;
        sCutModel = null;
        UtubotManager.instance(context).setCutsModel(null);
        sCutsVideo = video;
        rebuildCuts(context, video, true);
    }

    /**
     * The video the picker was last opened for: a refresh by id (a cut became ready while it was open) rebuilds the picker of this very
     * video, so a film keeps its release facts and its stream instead of becoming a bare id
     */
    private static Video sCutsVideo;

    /**
     * Re-fetches the cuts and rebuilds the picker. Resetting the session's mode is the caller's call: {@link #showCuts} starts fresh,
     * {@link #refresh} keeps it, so a building row can re-render as ready without losing the mode the owner picked.
     */
    static void rebuildCuts(Context context, Video video) {
        rebuildCuts(context, video, false);
    }

    /**
     * {@code openNow}: the picker is drawn at once from the saved list (or the built-in presets) and the server's state fills in when it
     * arrives; a server error becomes one note row, never a failure of the dialog.
     */
    private static void rebuildCuts(Context context, Video video, boolean openNow) {
        RxHelper.disposeActions(sAction);
        CutList shown = UtubotCutLocalList.initial(video.isFilm(), UtubotManager.instance(context).getCuts(video.videoId));

        if (openNow && !UtubotSettings.instance(context).isConfigured()) {
            MessageHelpers.showLongMessage(context, context.getString(R.string.utubot_cut_not_configured));
            return;
        }

        if (openNow) {
            showCutsDialog(context, video, shown, false, false, context.getString(R.string.utubot_cut_checking));
        }

        sAction = UtubotManager.instance(context).cutsObserve(video.videoId, UtubotMeta.from(video))
                .observeOn(AndroidSchedulers.mainThread())
                .subscribe(update -> {
                    if (update.render) {
                        // A film cut refused for its subtitles marks the film, so its own track is uploaded once read
                        for (CutPreset preset : update.cuts.presets) {
                            filmCutNeedsCaptions(context, video, preset.id, preset.error);
                        }
                        whenDialogStarted(() -> showCutsDialog(context, video, update.cuts, false, update.stale));
                    }
                }, error -> {
                    if (isCutsMenuOpen(video.videoId) || openNow) {
                        whenDialogStarted(() -> showCutsDialog(context, video, shown, false, false,
                                context.getString(R.string.utubot_cut_status_unavailable, describeError(context, error))));
                    } else {
                        MessageHelpers.showLongMessage(context, context.getString(R.string.utubot_cut_status_unavailable,
                                describeError(context, error)));
                    }
                }, () -> {
                    if (openNow && sNoteShown) {
                        // the server had nothing newer: drop the "checking" note
                        whenDialogStarted(() -> {
                            if (isCutsMenuOpen(video.videoId)) {
                                showCutsDialog(context, video, shown, false, false, null);
                            }
                        });
                    }
                });
    }

    /**
     * A dialog that is closed and shown again before its first view is up comes out empty (the dialog presenter keeps one view), so a
     * server answer that lands at once waits for the view of the picker drawn from the local rows.
     */
    private static void whenDialogStarted(Runnable action) {
        if (sViewStarted) {
            action.run();
        } else {
            sPendingUpdate = action;
        }
    }

    /**
     * Rebuilds the picker of a video whose cut became ready while it was open (issue 197), keeping the session's mode. The app-wide
     * notice calls it when a building cut is ready and its menu is still up, so the row stops saying "Building…" and shows the ready state.
     */
    public static void refresh(Context context, String videoId) {
        Video shown = sCutsVideo != null && videoId != null && videoId.equals(sCutsVideo.videoId) ? sCutsVideo : Video.from(videoId);

        rebuildCuts(context, shown);
    }

    /**
     * The cut picker is open for this video, so a ready cut refreshes it instead of starting the video over
     */
    public static boolean isCutsMenuOpen(@Nullable String videoId) {
        return videoId != null && videoId.equals(sOpenVideoId);
    }

    private static void showCutsDialog(Context context, Video video, CutList cuts, boolean force) {
        showCutsDialog(context, video, cuts, force, false);
    }

    private static void showCutsDialog(Context context, Video video, CutList cuts, boolean force, boolean stale) {
        showCutsDialog(context, video, cuts, force, stale, null);
    }

    private static void showCutsDialog(Context context, Video video, CutList cuts, boolean force, boolean stale, @Nullable String note) {
        sNoteShown = note != null;
        sViewStarted = false;

        if (!cuts.configured) {
            MessageHelpers.showLongMessage(context, context.getString(R.string.utubot_cut_not_configured));
            return;
        }

        AppDialogPresenter dialog = AppDialogPresenter.instance(context);
        dialog.closeDialog();
        sOpenVideoId = video.videoId; // set after the close: the row below re-renders as soon as this cut becomes ready
        UtubotCutController controller = PlaybackPresenter.instance(context).getController(UtubotCutController.class);

        // A refresh just failed: the cache is shown under a notice, so the viewer knows it is not the latest
        if (stale) {
            List<OptionItem> hint = new ArrayList<>();
            hint.add(UiOptionItem.from(context.getString(R.string.utubot_cut_stale_hint)));
            dialog.appendCategory(OptionCategory.stringList(context.getString(R.string.utubot_cut_stale), hint));
        }

        // One note row (server state loading, or unavailable); the presets under it stay usable
        if (note != null) {
            dialog.appendSingleButton(UiOptionItem.from(note));
        }

        String mode = selectedMode(cuts);
        CutMode modeInfo = cuts.mode(mode);

        // While a cut is on, the first row takes it off in one press (the position stays)
        if (controller != null && controller.getAppliedCut(video.videoId) != null) {
            dialog.appendSingleButton(UiOptionItem.from(context.getString(R.string.utubot_cut_watch_full), option -> {
                dialog.closeDialog();
                controller.watchFullVersion();
            }));
        }

        dialog.appendSingleButton(UiOptionItem.from(modeTitle(context, cuts, mode),
                option -> pickTheOtherMode(context, video, cuts, force)));

        // The models a cut may build with, local first then the choosable cloud ones; tap cycles the session's choice
        if (!cuts.models.isEmpty()) {
            dialog.appendSingleButton(UiOptionItem.from(modelTitle(context, cuts, selectedModel(cuts)),
                    option -> pickModel(context, video, cuts)));
        }

        for (CutPreset preset : cuts.presets) {
            CutPreset shown = preset.forMode(mode);

            boolean playing = shown.isReady() && controller != null && controller.isApplied(shown.cut);
            OptionItem row = UiOptionItem.from(playing ? playingTitle(context, presetTitle(context, shown)) : presetTitle(context, shown),
                    stateText(context, shown, controller, video), option -> onPresetPicked(context, video, shown, controller, mode, cuts, force));
            dialog.appendSingleButton(row);

            if (playing) {
                dialog.setFocusedItem(row); // the cut that is on is where the picker opens
            }

            // A film's preset with no cut here, while another release of the title has one: carried over at once (no model)
            if (video.isFilm() && shown.canAdjust()) {
                dialog.appendSingleButton(UiOptionItem.from(adjustTitle(context, shown), option -> requestAdjusted(context, video, shown)));
            }

            // A film's cut is built for one stream: it can be built again for this one, also when it was made for another length
            if (video.isFilm() && (shown.isReady() || UtubotModels.CutState.FAILED.equals(shown.state))) {
                dialog.appendSingleButton(UiOptionItem.from(context.getString(R.string.utubot_cut_rebuild),
                        option -> requestRebuild(context, video, shown.id)));
            }

            // A ready cut shows its kept parts under the preset, so the owner can judge it on the
            // TV before applying it (checkpoint 4; the phone sheet already does this). Each part
            // jumps the playing video to its start when pressed, keeping the cut active.
            if (shown.isReady() && !shown.cut.parts.isEmpty()) {
                dialog.appendCategory(partsCategory(context, shown.cut, controller));
            }

            // A failed Watched preset offers the same preset in Quick with one press.
            if (CutMode.WATCHED.equals(mode) && UtubotModels.CutState.FAILED.equals(shown.state)) {
                dialog.appendSingleButton(UiOptionItem.from(context.getString(R.string.utubot_cut_use_quick),
                        option -> startPresetRequest(context, video, shown.id, CutMode.QUICK, cuts, force)));
            }
        }

        appendChannelDefault(context, dialog, video, cuts);
        if (!video.isFilm()) { // transcribing needs the audio of a YouTube video; a film's transcript is its subtitles
            dialog.appendSingleButton(UiOptionItem.from(context.getString(
                    force ? R.string.utubot_cut_force_on : R.string.utubot_cut_force_off),
                    option -> showCutsDialog(context, video, cuts, !force)));
        }
        dialog.appendSingleButton(UiOptionItem.from(context.getString(Helpers.isTouchSupported(context)
                ? R.string.utubot_cut_describe_on_device : R.string.utubot_cut_describe_on_phone),
                option -> describeOnPhone(context, video, mode)));
        dialog.appendSingleButton(UiOptionItem.from(context.getString(R.string.utubot_cut_describe_by_voice),
                option -> describeByVoice(context, video, mode)));
        dialog.appendSingleButton(UiOptionItem.from(context.getString(R.string.utubot_own_cuts),
                option -> UtubotOwnCutsMenu.show(context, video, controller, mode)));
        dialog.setOnStart(() -> new Handler(Looper.getMainLooper()).post(() -> {
            sViewStarted = true;
            Runnable pending = sPendingUpdate;
            sPendingUpdate = null;

            if (pending != null) {
                pending.run();
            }
        }));
        dialog.setOnFinish(() -> {
            sOpenVideoId = null;
            sProgressHandler.removeCallbacksAndMessages(null);
            sNoteShown = false;
            sViewStarted = false;
            sPendingUpdate = null;
        });
        dialog.showDialog(context.getString(R.string.utubot_cut));
        schedulePoll(context, video, cuts, force, mode);
    }

    /**
     * While a cut of the picker is building, asks the server how far it is every few seconds and draws the row again when the
     * number changed: "Downloading the film: 34 %" while the server fetches the release, "Analysing the picture: 60 %" while it looks.
     */
    private static void schedulePoll(Context context, Video video, CutList cuts, boolean force, String mode) {
        sProgressHandler.removeCallbacksAndMessages(null);
        RxHelper.disposeActions(sProgressAction);

        for (CutPreset preset : cuts.presets) {
            CutPreset shown = preset.forMode(mode);

            if (UtubotModels.CutState.BUILDING.equals(shown.state) && shown.requestId != null) {
                sProgressHandler.postDelayed(() -> pollProgress(context, video, cuts, force, shown.requestId), PROGRESS_POLL_MS);
                return;
            }
        }
    }

    private static void pollProgress(Context context, Video video, CutList cuts, boolean force, String requestId) {
        if (!isCutsMenuOpen(video.videoId)) {
            return;
        }

        sProgressAction = UtubotManager.instance(context).cutObserve(requestId, 0)
                .observeOn(AndroidSchedulers.mainThread())
                .subscribe(request -> {
                    if (!isCutsMenuOpen(video.videoId)) {
                        return;
                    }

                    String text = progressText(context, request);
                    String before = sProgress.get(requestId);

                    if (request.isBuilding() && !Helpers.equals(text, before)) {
                        // a stage with no number (grids, model) goes back to "Building..."
                        if (text != null) {
                            sProgress.put(requestId, text);
                        } else {
                            sProgress.remove(requestId);
                        }

                        showCutsDialog(context, video, cuts, force);
                    } else if (request.isBuilding()) {
                        schedulePoll(context, video, cuts, force, selectedMode(cuts));
                    } else {
                        sProgress.remove(requestId);
                        rebuildCuts(context, video);
                    }
                }, error -> schedulePoll(context, video, cuts, force, selectedMode(cuts)));
    }

    /** The progress line of a building request, or null when the server has no number for its stage */
    @Nullable
    static String progressText(Context context, CutRequest request) {
        if (request.stageProgress < 0 || request.stage == null) {
            return null;
        }

        int percent = (int) Math.round(Math.min(1.0, request.stageProgress) * PERCENT);

        switch (request.stage) {
            case "video":
                return context.getString(R.string.utubot_cut_state_downloading, percent);
            case "describing":
                return context.getString(R.string.utubot_cut_state_analysing, percent);
            default:
                return null;
        }
    }

    /**
     * "Always use quick cuts for this channel" for the mode on screen (so a talking-head channel is set once, and the mode
     * stays switchable per video), and "Follow your default" while that mode is already the channel's own. The channel's
     * mode wins over the user's choice and the server default (request > channel > user > server).
     */
    private static void appendChannelDefault(Context context, AppDialogPresenter dialog, Video video, CutList cuts) {
        String channelId = cuts.channelId != null ? cuts.channelId : video.channelId;

        if (channelId == null) {
            return;
        }

        String channelName = cuts.channelName != null ? cuts.channelName : video.getAuthor();
        String mode = selectedMode(cuts);
        boolean follows = mode.equals(cuts.channelMode);
        String label = follows
                ? context.getString(R.string.utubot_cut_channel_follow)
                : context.getString(R.string.utubot_cut_channel_always, modeLabel(context, mode));

        dialog.appendSingleButton(UiOptionItem.from(label, option -> saveChannelDefault(context, channelId, channelName,
                follows ? null : mode)));
    }

    private static void saveChannelDefault(Context context, String channelId, @Nullable String channelName, @Nullable String mode) {
        RxHelper.disposeActions(sAction);
        sAction = UtubotManager.instance(context).channelCutModeObserve(channelId, mode, channelName)
                .observeOn(AndroidSchedulers.mainThread())
                .subscribe(saved -> MessageHelpers.showMessage(context, context.getString(R.string.utubot_cut_channel_saved)),
                        error -> MessageHelpers.showLongMessage(context, context.getString(R.string.utubot_cut_failed,
                                describeError(context, error))));
    }

    private static String modeLabel(Context context, String mode) {
        return context.getString(UtubotModels.CutMode.WATCHED.equals(mode)
                ? R.string.utubot_cut_mode_watched : R.string.utubot_cut_mode_quick);
    }

    @Nullable
    private static String selectedModeOrNull() {
        return sCutMode;
    }

    private static String selectedMode(CutList cuts) {
        if (sCutMode != null) {
            return sCutMode;
        }
        return cuts.defaultMode != null ? cuts.defaultMode : CutMode.QUICK;
    }

    /**
     * "Mode: Quick (default)" / "Mode: Watched · about N min": the first row of the picker
     */
    static String modeTitle(Context context, CutList cuts, String mode) {
        CutMode info = cuts.mode(mode);
        if (info == null) {
            return context.getString(R.string.utubot_cut_mode, mode);
        }
        StringBuilder text = new StringBuilder(info.label != null ? info.label : info.id);
        if (info.defaultMode || mode.equals(cuts.defaultMode)) {
            text.append(" ").append(context.getString(R.string.utubot_cut_mode_default));
        }
        if (!info.available && info.reason != null) {
            text.append(" (").append(info.reason).append(")");
        }
        return context.getString(R.string.utubot_cut_mode, text.toString());
    }

    /**
     * The other mode; an unavailable one says its reason instead of switching
     */
    private static void pickTheOtherMode(Context context, Video video, CutList cuts, boolean force) {
        String other = CutMode.WATCHED.equals(selectedMode(cuts)) ? CutMode.QUICK : CutMode.WATCHED;
        CutMode info = cuts.mode(other);
        if (info == null) {
            // the list is still the built-in one: the server has not said which modes it offers yet
            MessageHelpers.showMessage(context, context.getString(R.string.utubot_cut_checking));
            return;
        }
        if (!info.available) {
            MessageHelpers.showLongMessage(context, info.reason != null ? info.reason : context.getString(R.string.utubot_answer_none));
            return;
        }
        sCutMode = other;
        AppDialogPresenter.instance(context).closeDialog();
        showCutsDialog(context, video, cuts, force);
    }

    /**
     * The model this session builds with: the one picked above, else the server's default (the viewer's default cut model,
     * the entry marked default; the first when the list has no default). Null model follows the server.
     */
    @Nullable
    static String selectedModel(CutList cuts) {
        if (sCutModel != null) {
            return sCutModel;
        }
        for (CutModel model : cuts.models) {
            if (model.isDefault && model.id != null) {
                return model.id;
            }
        }
        return cuts.models.isEmpty() ? null : cuts.models.get(0).id;
    }

    /**
     * "Model: <label>", with a plain "cloud, uses credits" note on the ones that run on the owner's own engine:
     */
    static String modelTitle(Context context, CutList cuts, @Nullable String modelId) {
        CutModel model = null;
        for (CutModel candidate : cuts.models) {
            if (candidate.id != null && candidate.id.equals(modelId)) {
                model = candidate;
                break;
            }
        }

        String name = model != null && model.label != null ? model.label : (modelId != null ? modelId : context.getString(R.string.utubot_cut_model_default));
        String text = model != null && !model.local
                ? name + " " + context.getString(R.string.utubot_cut_model_cloud)
                : name;
        return context.getString(R.string.utubot_cut_model, text);
    }

    /**
     * Cycles the session's model to the next one and reopens the picker on it; the choice holds for this picker session
     */
    private static void pickModel(Context context, Video video, CutList cuts) {
        if (cuts.models.isEmpty()) {
            return;
        }

        int index = 0;
        for (int i = 0; i < cuts.models.size(); i++) {
            if (java.util.Objects.equals(selectedModel(cuts), cuts.models.get(i).id)) {
                index = i;
                break;
            }
        }

        CutModel next = cuts.models.get((index + 1) % cuts.models.size());
        sCutModel = next.id;
        UtubotManager.instance(context).setCutsModel(next.id);
        AppDialogPresenter.instance(context).closeDialog();
        showCutsDialog(context, video, cuts, false);
        rebuildCuts(context, video);
    }

    /**
     * The row of the cut that is on: a check mark and a bold title
     */
    static CharSequence playingTitle(Context context, String title) {
        android.text.SpannableString marked = new android.text.SpannableString(context.getString(R.string.utubot_cut_playing_mark, title));
        marked.setSpan(new android.text.style.StyleSpan(android.graphics.Typeface.BOLD), 0, marked.length(),
                android.text.Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);

        return marked;
    }

    private static String presetTitle(Context context, CutPreset preset) {
        String label = preset.suggested
                ? preset.label + context.getString(R.string.utubot_cut_suggested)
                : preset.label;
        if (!preset.isReady()) {
            return label;
        }
        String title = UtubotCutController.presetTitle(label, preset.cut.keptMs);
        String built = CutMode.WATCHED.equals(preset.cut.mode)
                ? title + context.getString(R.string.utubot_cut_watched_suffix)
                : title;
        return preset.cut.model != null
                ? built + context.getString(R.string.utubot_cut_with_model, preset.cut.model)
                : built;
    }

    /** "Queued, N ahead" while the server holds the cut for a model slot, else "Building…" */
    static String buildingText(Context context, int ahead) {
        return ahead > 0
                ? context.getString(R.string.utubot_cut_state_queued, ahead)
                : context.getString(R.string.utubot_cut_state_building);
    }

    /**
     * The state of the preset's cut for this video, under its label
     */
    private static String stateText(Context context, CutPreset preset, @Nullable UtubotCutController controller, Video video) {
        boolean film = video.isFilm();
        UtubotCutOutbox.Item kept = UtubotCutOutbox.instance(context).find(video.videoId, preset.id, selectedModeOrNull(), sCutModel);

        if (kept != null && !preset.isReady()) {
            return kept.isFailed() ? context.getString(R.string.utubot_cut_not_sent, kept.error())
                    : context.getString(R.string.utubot_cut_requested_sending);
        }

        if (preset.isReady()) {
            String length = context.getString(R.string.utubot_cut_state_ready_length,
                    UtubotCutController.formatLength(preset.cut.keptMs),
                    UtubotCutController.formatLength(preset.cut.durationMs));

            if (isOtherLength(preset.cut, video)) {
                return context.getString(R.string.utubot_cut_state_other_length, length);
            }

            return controller != null && controller.isApplied(preset.cut)
                    ? context.getString(R.string.utubot_cut_state_playing_now, length)
                    : length;
        }

        switch (preset.state) {
            case UtubotModels.CutState.WAITING:
                return context.getString(R.string.utubot_cut_state_waiting);
            case UtubotModels.CutState.BUILDING:
                String progress = preset.requestId != null ? sProgress.get(preset.requestId) : null;

                return progress != null ? progress : buildingText(context, preset.ahead);
            case UtubotModels.CutState.NEEDS_TRANSCRIPT:
                // The server says what happens next (it waits for this TV's captions after YouTube refused it)
                return preset.error != null && !preset.error.isEmpty()
                        ? preset.error
                        : context.getString(R.string.utubot_cut_state_needs_transcript);
            case UtubotModels.CutState.FAILED:
                // A film's cut fails on its subtitles and the stream's timing: asking again changes nothing, another stream may
                if (film) {
                    return preset.error != null
                            ? context.getString(R.string.utubot_cut_state_failed_film, preset.error)
                            : context.getString(R.string.utubot_cut_state_failed_film_plain);
                }

                return preset.error != null
                        ? context.getString(R.string.utubot_cut_state_failed, preset.error)
                        : context.getString(R.string.utubot_cut_state_failed_plain);
            default:
                 return context.getString(R.string.utubot_cut_state_none);
         }
     }

     /**
      * A film's cut was refused because the add-on subtitles do not fit the stream: the film's own track,
      * read as it plays, is uploaded so the cut builds from it (issue 298). Marked here, on every refusal,
      * so the flag survives the time between the failure and the play that reads the track.
      */
     private static void filmCutNeedsCaptions(Context context, Video video, @Nullable String presetId, @Nullable String error) {
         if (video.isFilm() && presetId != null && UtubotFilmCaptions.subtitlesDoNotFit(error)) {
             UtubotFilmCaptions.onFilmCutNeedsCaptions(video.film, presetId);
         }
     }

    /**
     * A film's cut was built for another length than this stream's (when the stream's length is known): it would not be applied
     */
    static boolean isOtherLength(@Nullable Cut cut, @Nullable Video video) {
        if (cut == null || video == null || !video.isFilm()) {
            return false;
        }

        long length = video.film.releaseDurationMs();

        return length > 0 && !UtubotCutSkipper.matchesDuration(cut, length, UtubotCutSkipper.toleranceFor(video));
    }

    /**
     * "Use the cut from <other release> (adjusted)": the release is named by its file name, shortened
     */
    static String adjustTitle(Context context, CutPreset preset) {
        String release = preset.adjustFromRelease == null ? "" : preset.adjustFromRelease;

        if (release.length() > ADJUST_NAME_MAX_CHARS) {
            release = release.substring(0, ADJUST_NAME_MAX_CHARS - 1) + "\u2026";
        }

        return context.getString(R.string.utubot_cut_use_adjusted, release);
    }

    private static final int ADJUST_NAME_MAX_CHARS = 40;

    /**
     * Carries the cut of another release over to this stream; a fit that is not good enough is built with the model by the server
     */
    static void requestAdjusted(Context context, Video video, CutPreset preset) {
        new UtubotFilmReleases(context).remember(video.film, System.currentTimeMillis());
        video.film.setSubtitleLanguage(PlayerData.instance(context).getSubtitleLanguage());
        RxHelper.disposeActions(sAction);
        sAction = UtubotManager.instance(context).requestCutObserve(video.videoId, preset.id, null, false, UtubotMeta.from(video),
                        CutMode.QUICK, false, false, preset.adjustFromVideoId, null, UtubotCutSession.idFor(video.videoId))
                .observeOn(AndroidSchedulers.mainThread())
                .subscribe(request -> {
                    AppDialogPresenter.instance(context).closeDialog();
                    MessageHelpers.showMessage(context, context.getString(R.string.utubot_cut_state_adjusting));
                    UtubotManager.instance(context).cutRequested(video.videoId, request.id, request.state);

                    if (UtubotCutWatcher.isPending(request.state)) {
                        UtubotCutNotices.instance(context).ordered(request.id, video.videoId, video.getTitle());
                    }
                }, error -> {
                    filmCutNeedsCaptions(context, video, preset.id, describeError(context, error));
                    MessageHelpers.showLongMessage(context,
                            context.getString(R.string.utubot_cut_failed, describeError(context, error)));
                });
    }

    /**
     * Builds the preset again for this stream (the cut of this release is replaced; the cuts of the title's other releases stay)
     */
    public static void requestRebuild(Context context, Video video, String presetId) {
        if (video.isFilm()) {
            new UtubotFilmReleases(context).remember(video.film, System.currentTimeMillis());
            video.film.setSubtitleLanguage(PlayerData.instance(context).getSubtitleLanguage());
        }

        RxHelper.disposeActions(sAction);
        sAction = UtubotManager.instance(context).requestCutObserve(video.videoId, presetId, null, false, UtubotMeta.from(video),
                        CutMode.QUICK, false, true, null, sCutModel, UtubotCutSession.idFor(video.videoId))
                .observeOn(AndroidSchedulers.mainThread())
                .subscribe(request -> {
                    AppDialogPresenter.instance(context).closeDialog();
                    MessageHelpers.showMessage(context, context.getString(R.string.utubot_cut_state_building));
                    UtubotManager.instance(context).cutRequested(video.videoId, request.id, request.state);

                    if (UtubotCutWatcher.isPending(request.state)) {
                        UtubotCutNotices.instance(context).ordered(request.id, video.videoId, video.getTitle());
                    }
                }, error -> {
                    filmCutNeedsCaptions(context, video, presetId, describeError(context, error));
                    MessageHelpers.showLongMessage(context,
                            context.getString(R.string.utubot_cut_failed, describeError(context, error)));
                });
    }

    /**
     * The kept parts of a ready cut, as a list: each part's times and label, with the
     * one-line summary above them. A part is pressed to jump the playing video to its start and
     * keep the cut active (the picker closes first).
     */
    static OptionCategory partsCategory(Context context, Cut cut, @Nullable UtubotCutController controller) {
        List<OptionItem> parts = new ArrayList<>();

        if (cut.summary != null && !cut.summary.trim().isEmpty()) {
            parts.add(UiOptionItem.from(cut.summary.trim()));
        }

        for (CutPart part : cut.parts) {
            final CutPart partForCallback = part;
            parts.add(UiOptionItem.from(UtubotCutController.formatPart(part), option -> {
                AppDialogPresenter.instance(context).closeDialog();
                if (controller != null) {
                    controller.jumpToPart(cut, partForCallback);
                }
            }));
        }

        return OptionCategory.stringList(context.getString(R.string.utubot_cut_parts, cut.label), parts);
    }

    /**
     * A model picked on purpose that is not the one the ready cut was built with: the cut is built again with the pick
     */
    static boolean asksOtherModel(@Nullable String pickedModel, @Nullable String cutModel) {
        return pickedModel != null && cutModel != null && !pickedModel.equals(cutModel);
    }

    private static void onPresetPicked(Context context, Video video, CutPreset preset, @Nullable UtubotCutController controller,
                                       String mode, CutList cuts, boolean force) {
        boolean otherModel = preset.cut != null && asksOtherModel(sCutModel, preset.cut.model);

        if (!force && !otherModel && UtubotModels.CutState.READY.equals(preset.state) && preset.cut != null) {
            applyReadyCut(context, video, preset.cut, controller);
            return;
        }

        UtubotCutOutbox.Item kept = UtubotCutOutbox.instance(context).find(video.videoId, preset.id, selectedModeOrNull(), sCutModel);

        if (kept != null && !kept.isFailed()) {
            return; // saved and on its way: the state is the information
        }

        if (!force && !otherModel && !preset.canRequest()) {
            return; // waiting or building without force: the state is the information; nothing to do
        }

        startPresetRequest(context, video, preset.id, mode, cuts, force);
    }

    /**
     * Applies a ready cut: toggled in place on the video that plays, else the video opens with it applied
     */
    static void applyReadyCut(Context context, Video video, Cut cut, @Nullable UtubotCutController controller) {
        AppDialogPresenter.instance(context).closeDialog(); // the state text is stale the moment the cut is toggled or the video opens

        if (controller != null && controller.toggle(cut)) {
            return; // the video that plays: applied or turned off in place
        }

        // Opened from a list: a film opens in the film player on its release's stream (see UtubotFilmCutOpen), any other video
        // through the normal playback path; the cut is applied as the video opens
        if (video.isFilm() || UtubotFilmCutOpen.isKnownRelease(context, video.videoId)) {
            UtubotFilmCutOpen.open(context, cut, video, video.getTitle());
            return;
        }

        if (UtubotFilmCutOpen.route(context, video.videoId, video.getTitle(), video.releaseFacts)) {
            return; // a film id this TV has no facts for: the server is asked, never the YouTube player
        }

        if (controller != null) {
            controller.applyOnOpen(cut);
        }

        PlaybackPresenter.instance(context).openVideo(video);
    }

    /**
     * Asks for one preset in a mode (Quick or Watched); Watched says its estimate before the video keeps playing.
     */
    private static void startPresetRequest(Context context, Video video, String presetId, String mode, CutList cuts,
                                           boolean force) {
        // Saved on the device at once and sent in the background (retried, kept over a restart): the menu never waits for the server
        UtubotCutOutbox.instance(context).enqueue(new UtubotCutOutbox.Item(video.videoId, presetId, null, mode, sCutModel, force, video.getTitle(),
                UtubotMeta.from(video), System.currentTimeMillis()), System.currentTimeMillis());
        MessageHelpers.showMessage(context, context.getString(R.string.utubot_cut_requested_sending));

        if (isCutsMenuOpen(video.videoId)) {
            showCutsDialog(context, video, cuts, force);
        }
    }

    /**
     * "Describe on phone…": a waiting request for the phone, its address as a QR code. The video keeps playing.
     */
    private static void describeOnPhone(Context context, Video video, String mode) {
        RxHelper.disposeActions(sAction);
        sAction = UtubotManager.instance(context).requestCutObserve(video.videoId, null, null, true, UtubotMeta.from(video), mode, false, false, null,
                sCutModel, UtubotCutSession.idFor(video.videoId))
                .observeOn(AndroidSchedulers.mainThread())
                .subscribe(request -> {
                    showPhoneSheet(context, request);
                    UtubotManager.instance(context).cutRequested(video.videoId, request.id, request.state);

                    if (UtubotCutWatcher.isPending(request.state)) {
                        UtubotCutNotices.instance(context).ordered(request.id, video.videoId, video.getTitle());
                    }
                }, error -> MessageHelpers.showLongMessage(context,
                        context.getString(R.string.utubot_cut_describe_failed, describeError(context, error))));
    }

    /**
     * "Describe by voice…": a mic over the video; the transcript the backend returns becomes the cut prompt. The video keeps playing.
     */
    static void describeByVoice(Context context, Video video, String mode) {
        RxHelper.disposeActions(sAction);
        sAction = null;
        AppDialogPresenter.instance(context).closeDialog();

        UtubotClient client = UtubotManager.instance(context).newClient();
        UtubotCutSpeechView.show(context, client, description -> requestVoiceCut(context, video, mode, description),
                null, UtubotSpeechInput.DESCRIBE_MAX_SECONDS);
    }

    private static void requestVoiceCut(Context context, Video video, String mode, String prompt) {
        RxHelper.disposeActions(sAction);
        sAction = UtubotManager.instance(context).requestCutObserve(video.videoId, null, prompt, false, UtubotMeta.from(video), mode, false, false, null,
                sCutModel, UtubotCutSession.idFor(video.videoId))
                .observeOn(AndroidSchedulers.mainThread())
                .subscribe(request -> {
                    UtubotManager.instance(context).cutRequested(video.videoId, request.id, request.state);
                    MessageHelpers.showMessage(context, context.getString(R.string.utubot_cut_state_building));
                }, error -> MessageHelpers.showLongMessage(context,
                        context.getString(R.string.utubot_cut_failed, describeError(context, error))));
    }

    /**
     * The waiting request as a QR code and its short address, over the playing video
     */
    private static void showPhoneSheet(Context context, CutRequest request) {
        AppDialogPresenter.instance(context).closeDialog();
        UtubotCutQrView.show(context, request);
    }

    static String describeError(Context context, Throwable error) {
        return error.getMessage() != null ? error.getMessage() : context.getString(R.string.utubot_answer_none);
    }

    //endregion
}
