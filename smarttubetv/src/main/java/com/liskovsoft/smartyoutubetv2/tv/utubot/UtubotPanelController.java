package com.liskovsoft.smartyoutubetv2.tv.utubot;

import android.app.Activity;
import android.os.Handler;
import android.os.Looper;
import android.view.KeyEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewParent;
import android.view.ViewTreeObserver;
import android.widget.FrameLayout;

import androidx.annotation.Nullable;
import androidx.annotation.VisibleForTesting;

import com.liskovsoft.sharedutils.helpers.MessageHelpers;
import com.liskovsoft.sharedutils.rx.RxHelper;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmCard;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.misc.MotherActivity;
import com.liskovsoft.smartyoutubetv2.common.utubot.PanelCoordinator;
import com.liskovsoft.smartyoutubetv2.common.utubot.FocusDebouncer;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotAnswerModel;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotCutFocus;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotInboxNavigation;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotInboxOpen;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotInboxSection;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotKeys;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotManager;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotMenu;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxItem;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxKind;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Prompt;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotOpenRequests;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotPanelModel;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotScheduler;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotScreenReporter;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotScreenShare;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotScreenState;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotUiHost;
import com.liskovsoft.smartyoutubetv2.tv.R;

import java.lang.ref.WeakReference;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * The u-tubot overlays of an activity (browse, search, channel). Hooked into LeanbackActivity: resume attaches it, pause hides
 * everything (e.g. when the player opens), destroy removes it.
 * <ul>
 * <li>The passive Summary panel: a preview of the card that keeps the focus for the pause of the settings. It never takes the focus
 * and never handles a key. It is up only while a card has the focus (see {@link PanelCoordinator}).</li>
 * <li>The Summary view (and the AI answer): a focused card over the screen. Opened with the Info key on a card or from the video
 * menu; Back closes it and the focus returns to the same card.</li>
 * </ul>
 */
public class UtubotPanelController implements UtubotUiHost.Host {
    private final Activity mActivity;
    private final Handler mHandler = new Handler(Looper.getMainLooper());
    private final UtubotSettings mSettings;
    private final UtubotManager mManager;
    private final UtubotScheduler mScheduler = UtubotScheduler.mainThread();
    private final PanelCoordinator mCoordinator;
    private final FocusDebouncer mPromptDebouncer;
    private UtubotPanelView mPanel;
    private UtubotPanelModel mPanelModel;
    private UtubotSummaryOverlay mOverlay;
    private UtubotPanelModel mViewModel;
    private UtubotAnswerModel mAnswerModel;
    private ViewTreeObserver.OnGlobalFocusChangeListener mFocusListener;
    private WeakReference<View> mReturnFocus = new WeakReference<>(null);
    private WeakReference<View> mWatchedCard = new WeakReference<>(null);
    private Video mFocusedVideo;
    /** The result the Summary view or the answer shows, while it is up (the Inbox moves from it, see stepInbox) */
    private Video mOverlayVideo;
    /** The Inbox's tiles in their order, copied when the result opens: the group's weak reference may be gone by the next key */
    private List<Video> mOverlayTiles;
    private int mSwallowedKey = KeyEvent.KEYCODE_UNKNOWN;
    private boolean mIsCreated;
    private final View.OnAttachStateChangeListener mCardWatcher = new View.OnAttachStateChangeListener() {
        @Override
        public void onViewAttachedToWindow(View view) {
        }

        @Override
        public void onViewDetachedFromWindow(View view) {
            Video video = findVideo(view);
            mCoordinator.onCardGone(video != null ? video.videoId : null);
        }
    };
    private final Runnable mOnModeChanged = () -> mHandler.post(this::applyMode);

    public UtubotPanelController(Activity activity) {
        mActivity = activity;
        mSettings = UtubotSettings.instance(activity);
        mManager = UtubotManager.instance(activity);
        mCoordinator = new PanelCoordinator(mScheduler, () -> mSettings.getPanelDelayMs(), new PanelCoordinator.Output() {
            @Override
            public void showWaiting(String key) {
                if (mPanel != null && mFocusedVideo != null) {
                    placePanel();
                    mPanel.setVisibility(View.VISIBLE);
                    mPanelModel.waitFor(mFocusedVideo);
                }
            }

            @Override
            public void showSettled(String key) {
                if (mPanelModel != null && mFocusedVideo != null) {
                    mPanelModel.show(mFocusedVideo);
                }
            }

            @Override
            public void hide() {
                hidePanel();
            }
        });
        mPromptDebouncer = new FocusDebouncer(mScheduler, () -> UtubotSettings.VIEW_PROMPT_DELAY_MS, new FocusDebouncer.Listener() {
            @Override
            public void onPending(String key) {
            }

            @Override
            public void onSettled(String key) {
                if (mViewModel != null) {
                    mViewModel.preview(key);
                }
            }
        });
    }

    public void onResume() {
        if (!UtubotSettings.isBuiltIn()) {
            return;
        }

        if (!mIsCreated) {
            mIsCreated = true;
            UtubotUiHost.onHostCreated();
        }

        ensureViews();
        mCoordinator.onResume();
        mFocusListener = (oldFocus, newFocus) -> onFocusChanged(newFocus);
        mActivity.getWindow().getDecorView().getViewTreeObserver().addOnGlobalFocusChangeListener(mFocusListener);
        mSettings.addPanelListener(mOnModeChanged);
        UtubotUiHost.setResumedHost(this);

        // The menu dialog above this screen closed with a request, or the focus is on a card already
        mHandler.post(this::resumeContent);
    }

    public void onPause() {
        UtubotUiHost.clearResumedHost(this);
        mHandler.removeCallbacksAndMessages(null);
        mSettings.removePanelListener(mOnModeChanged);

        if (mFocusListener != null) {
            mActivity.getWindow().getDecorView().getViewTreeObserver().removeOnGlobalFocusChangeListener(mFocusListener);
            mFocusListener = null;
        }

        mSwallowedKey = KeyEvent.KEYCODE_UNKNOWN;
        mCoordinator.onPause();
        unwatchCard();
        // No card is focused off the browse screen: a cut that becomes ready must not be started over content the owner moved to
        UtubotCutFocus.set(null);
        mPromptDebouncer.cancel();
        closeOverlay(false);
        hidePanel();
    }

    public void onDestroy() {
        onPause();

        if (mIsCreated) {
            mIsCreated = false;
            UtubotUiHost.onHostDestroyed();
        }

        removeFromParent(mPanel);
        removeFromParent(mOverlay);
        mPanel = null;
        mOverlay = null;
        mPanelModel = null;
        mViewModel = null;
        mAnswerModel = null;
    }

    @Override
    public void onOpenRequest() {
        mHandler.post(() -> openRequested());
    }

    /**
     * Whether the Summary view is open: the focus may rest on the card under it, which a remote key must not open
     */
    public boolean isSummaryViewOpen() {
        return mOverlay != null && mOverlay.isOpen();
    }

    /**
     * @return the key was used here
     */
    public boolean dispatchKeyEvent(KeyEvent event) {
        boolean isUsed = handleKey(event);

        // A key used here never reaches the activity, which is what ends the screensaver's dimming
        if (isUsed && event.getAction() == KeyEvent.ACTION_DOWN && mActivity instanceof MotherActivity) {
            ((MotherActivity) mActivity).getScreensaverManager().enable();
        }

        return isUsed;
    }

    private boolean handleKey(KeyEvent event) {
        if (mPanel == null) {
            return false;
        }

        int key = event.getKeyCode();

        // The rest of a press whose start was used here (its repeats and its release) isn't the app's either
        if (key == mSwallowedKey) {
            boolean isNewPress = event.getAction() == KeyEvent.ACTION_DOWN && event.getRepeatCount() == 0;

            // A press that starts again means the release of the last one got lost
            if (event.getAction() == KeyEvent.ACTION_UP || isNewPress) {
                mSwallowedKey = KeyEvent.KEYCODE_UNKNOWN;
            }

            if (!isNewPress) {
                return true;
            }
        }

        boolean isViewOpen = mOverlay != null && mOverlay.isOpen();

        // The focus never rests on the screen under the view: the first key takes it back instead of moving the grid or, for OK and
        // Enter, activating the card under the view
        if (isViewOpen && UtubotKeys.actsOnFocus(key) && !mOverlay.hasFocus()) {
            mOverlay.restoreFocus();

            if (UtubotKeys.isSelectKey(key)) {
                // The rest of the press (repeats, release) is not the view's either
                mSwallowedKey = key;
            }

            return true;
        }

        // The Inbox's next and previous from an opened result: used only when a neighbour exists (at the ends the key goes on)
        int step = UtubotInboxNavigation.stepOf(key);

        if (isViewOpen && step != UtubotInboxNavigation.NONE && inboxNeighbour(step) != null) {
            if (event.getAction() == KeyEvent.ACTION_DOWN && event.getRepeatCount() == 0) {
                stepInbox(step);
            }

            mSwallowedKey = key;
            return true;
        }

        Video focused = isViewOpen ? null : findVideoOfFocus();
        UtubotKeys.Result result = UtubotKeys.resolve(key, event.getAction(), event.getRepeatCount(), isViewOpen, mSettings.isSummaryPanelEnabled(),
                focused != null && focused.videoId != null, mCoordinator.isVisible());

        switch (result) {
            case TOUCH:
                mCoordinator.onKeyActivity();
                return false;
            case OPEN_SUMMARY:
                mSwallowedKey = key;
                openSummary(focused);
                return true;
            case CLOSE_VIEW:
                mSwallowedKey = key;
                closeOverlay(true);
                return true;
            case HIDE_PANEL:
                // The focus stays on the card; the next Back is the app's (the side menu, or leaving)
                mSwallowedKey = key;
                mCoordinator.dismiss();
                return true;
            case CONSUME:
                return true;
            default:
                return false;
        }
    }

    private void ensureViews() {
        if (mPanel != null) {
            return;
        }

        ViewGroup content = mActivity.findViewById(android.R.id.content);

        mPanel = new UtubotPanelView(mActivity);
        mPanelModel = new UtubotPanelModel(mManager, UtubotPanelModel.Mode.PANEL, state -> {
            if (mPanel != null) {
                mPanel.bind(state);
            }
        });
        content.addView(mPanel, UtubotPanelView.layoutParams(mActivity, contentWidth(content), 0));

        mOverlay = new UtubotSummaryOverlay(mActivity);
        mViewModel = new UtubotPanelModel(mManager, UtubotPanelModel.Mode.VIEW, state -> {
            if (mOverlay != null) {
                mOverlay.bind(state);
            }
        });
        mAnswerModel = new UtubotAnswerModel(mManager, insight -> UtubotMenu.formatInsight(mActivity, insight), state -> {
            if (mOverlay != null) {
                mOverlay.bind(state);
            }
        });
        mOverlay.setListener(new UtubotSummaryOverlay.Listener() {
            @Override
            public void onRetry() {
                if (mOverlay.isAnswer()) {
                    mAnswerModel.retry();
                } else {
                    mViewModel.retry();
                }
            }

            @Override
            public void onTranscribe() {
                if (!mOverlay.isAnswer()) {
                    mViewModel.transcribe();
                    return;
                }

                // The answer of a video without captions: the transcription is started from the Summary view of the same video
                Video video = mAnswerModel.getVideo();

                if (video != null) {
                    openSummary(video);
                    mViewModel.transcribe();
                }
            }

            @Override
            public void onHighlight(String key) {
                mPromptDebouncer.focus(key);
            }

            @Override
            public void onPick(String key) {
                mViewModel.pin(key);
                MessageHelpers.showMessage(mActivity, mActivity.getString(R.string.utubot_view_prompt_kept, labelOf(key)));
            }

            @Override
            public void onInboxPick(Video tile, InboxItem item) {
                openInboxResult(tile, item);
            }
        });
        content.addView(mOverlay, new ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
    }

    /**
     * The view that has the focus in the activity's window
     */
    @Nullable
    private View currentFocus() {
        return mActivity.getWindow().getDecorView().findFocus();
    }

    private int contentWidth(ViewGroup content) {
        return content.getWidth() > 0 ? content.getWidth() : mActivity.getResources().getDisplayMetrics().widthPixels;
    }

    /**
     * How far down the screen's own top bar reaches (the Modern skin's bar, the classic title), in the content's coordinates: the panel
     * stays below it. The bar isn't laid out when the panel is attached, so this is read each time the panel comes up.
     */
    private int topInset(ViewGroup content) {
        int bottom = 0;

        for (int id : new int[]{R.id.modern_browse_top_bar, androidx.leanback.R.id.browse_title_group}) {
            View bar = mActivity.findViewById(id);

            if (bar != null && bar.isShown() && bar.getHeight() > 0) {
                int[] barLocation = new int[2];
                int[] contentLocation = new int[2];
                bar.getLocationInWindow(barLocation);
                content.getLocationInWindow(contentLocation);
                bottom = Math.max(bottom, barLocation[1] + bar.getHeight() - contentLocation[1]);
            }
        }

        return bottom;
    }

    private void placePanel() {
        ViewGroup content = (ViewGroup) mPanel.getParent();

        if (content == null) {
            return;
        }

        FrameLayout.LayoutParams wanted = UtubotPanelView.layoutParams(mActivity, contentWidth(content), topInset(content));
        FrameLayout.LayoutParams current = (FrameLayout.LayoutParams) mPanel.getLayoutParams();

        if (current.width != wanted.width || current.topMargin != wanted.topMargin) {
            mPanel.setLayoutParams(wanted);
        }
    }

    private String labelOf(String key) {
        UtubotPanelModel.State state = mViewModel.getState();

        if (state != null) {
            for (Prompt prompt : state.prompts) {
                if (prompt.key.equals(key)) {
                    return prompt.label;
                }
            }
        }

        return key;
    }

    private void resumeContent() {
        reportScreen(currentFocus());

        if (!openRequested()) {
            applyMode();
        }
    }

    /**
     * @return a request of the menu was opened
     */
    private boolean openRequested() {
        UtubotOpenRequests.Request request = UtubotUiHost.take();

        if (request == null || mPanel == null) {
            return false;
        }

        if (request.kind == UtubotOpenRequests.Kind.SUMMARY) {
            openSummary(request.video, tilesOf(request.video), summaryPromptKey(request.item));
        } else if (request.kind == UtubotOpenRequests.Kind.INBOX) {
            openInbox(request.video);
        } else {
            openAnswer(request.video);
        }

        return true;
    }

    /**
     * The Inbox video's side panel: every result of that video, choosing one opens it
     */
    private void openInbox(Video tile) {
        beginOverlay();
        mOverlayVideo = tile;
        mOverlayTiles = null;
        mOverlay.openInbox(tile);
    }

    /**
     * Opens one result chosen from the Inbox video's side panel: the result is marked read and opened where it stands
     */
    private void openInboxResult(Video tile, InboxItem item) {
        if (tile == null || item == null) {
            return;
        }

        if (item.id > 0) {
            RxHelper.execute(mManager.readInbox(Collections.singletonList(item.id)));
        }

        if (InboxKind.SUMMARY.equals(item.kind)) {
            openSummary(tile, tilesOf(tile), summaryPromptKey(item));
        } else if (InboxKind.RESEARCH.equals(item.kind)) {
            openAnswer(tile);
        } else {
            closeOverlay(false);
            UtubotInboxOpen.open(mActivity, tile, item);
        }
    }

    private void openSummary(Video video) {
        openSummary(video, tilesOf(video));
    }

    private void openSummary(Video video, @Nullable List<Video> tiles) {
        openSummary(video, tiles, null);
    }

    private void openSummary(Video video, @Nullable List<Video> tiles, @Nullable String promptKey) {
        beginOverlay();
        mOverlayVideo = video;
        mOverlayTiles = tiles;
        mOverlay.open(false);
        mOverlay.showInboxHint(inboxHasNeighbour(video, tiles));
        mViewModel.show(video, promptKey);
    }

    private void openAnswer(Video video) {
        openAnswer(video, tilesOf(video));
    }

    private void openAnswer(Video video, @Nullable List<Video> tiles) {
        beginOverlay();
        mOverlayVideo = video;
        mOverlayTiles = tiles;
        mOverlay.open(true);
        mOverlay.showInboxHint(inboxHasNeighbour(video, tiles));
        mAnswerModel.show(video);
    }

    /**
     * The shown result is an Inbox result with more than one tile: the next/previous keys move between the results, so the hint
     * belongs to it
     */
    private static boolean inboxHasNeighbour(@Nullable Video video, @Nullable List<Video> tiles) {
        return UtubotInboxNavigation.isInboxTile(video) && tiles != null && tiles.size() > 1;
    }

    /**
     * The result one step away in the Inbox's copied order, null when there is none
     */
    @Nullable
    private Video inboxNeighbour(int step) {
        return UtubotInboxNavigation.neighbour(mOverlayTiles, mOverlayVideo, step);
    }

    /**
     * Opens the Inbox result one step away from the one the view shows (u-tubot #223): a summary or an answer replaces the view, a cut or
     * a caption result closes it and opens the video. The landed result is marked read; at the ends nothing happens.
     */
    private void stepInbox(int step) {
        Video landed = inboxNeighbour(step);

        if (landed == null) {
            return;
        }

        List<Long> ids = UtubotInboxNavigation.idsToMarkRead(landed);

        if (!ids.isEmpty()) {
            RxHelper.execute(mManager.readInbox(ids));
        }

        if (InboxKind.SUMMARY.equals(landed.inboxKind)) {
            openSummary(landed, mOverlayTiles, summaryPromptKey(UtubotInboxSection.primaryResult(landed)));
        } else if (InboxKind.RESEARCH.equals(landed.inboxKind)) {
            openAnswer(landed, mOverlayTiles);
        } else {
            closeOverlay(false);
            UtubotInboxOpen.open(mActivity, landed, UtubotInboxSection.primaryResult(landed));
        }
    }

    /**
     * A copy of the Inbox's tiles in their order: the group the shown result belongs to, read now
     */
    @Nullable
    private static List<Video> tilesOf(@Nullable Video video) {
        VideoGroup group = video != null ? video.getGroup() : null;

        return group != null && group.getVideos() != null ? new ArrayList<>(group.getVideos()) : null;
    }

    /**
     * The result the Summary view or the answer shows, null when none is up (for tests)
     */
    @Nullable
    @VisibleForTesting
    Video overlayVideo() {
        return mOverlayVideo;
    }

    /**
     * The prompt key the Summary view shows, null when none is up (for tests)
     */
    @Nullable
    @VisibleForTesting
    String overlayPromptKey() {
        return mViewModel != null ? mViewModel.getSelectedKey() : null;
    }

    /**
     * The prompt key a summary result names: its prompt key, else its result id, null for a result that names neither
     */
    @Nullable
    private static String summaryPromptKey(@Nullable InboxItem item) {
        if (item == null) {
            return null;
        }

        if (item.promptKey != null && !item.promptKey.trim().isEmpty()) {
            return item.promptKey.trim();
        }

        return item.resultId != null && !item.resultId.trim().isEmpty() ? item.resultId.trim() : null;
    }

    private void beginOverlay() {
        View focus = currentFocus();

        if (focus != null && !isInOverlay(focus)) {
            mReturnFocus = new WeakReference<>(focus);
        }

        mCoordinator.setModalOpen(true);
        mPromptDebouncer.cancel();
        mViewModel.dispose();
        mAnswerModel.dispose();
    }

    /**
     * @param restoreFocus the focus goes back to the card it came from
     */
    private void closeOverlay(boolean restoreFocus) {
        mOverlayVideo = null;
        mOverlayTiles = null;

        if (mOverlay == null || !mOverlay.isOpen()) {
            return;
        }

        mPromptDebouncer.cancel();
        mViewModel.dispose();
        mAnswerModel.dispose();
        // Before the view goes: the focus it leaves is already a card of the list for the panel
        mCoordinator.setModalOpen(false);
        mOverlay.close();

        View card = mReturnFocus.get();
        mReturnFocus = new WeakReference<>(null);

        if (restoreFocus && card != null && card.isAttachedToWindow()) {
            card.requestFocus();
        }

        if (restoreFocus) {
            // Asking for the focus a card has already gives no focus change: the panel looks at where the focus is now
            onFocusChanged(currentFocus());
        }
    }

    private void applyMode() {
        mCoordinator.setEnabled(mSettings.isSummaryPanelEnabled());

        if (mSettings.isSummaryPanelEnabled() && mOverlay != null && !mOverlay.isOpen()) {
            onFocusChanged(currentFocus());
        }
    }

    private void onFocusChanged(@Nullable View newFocus) {
        if (mOverlay != null && mOverlay.isOpen()) {
            // The grid took the focus back (e.g. a list reload): the view keeps it
            if (newFocus == null || !isInOverlay(newFocus)) {
                mHandler.post(() -> {
                    if (mOverlay != null && mOverlay.isOpen() && !mOverlay.hasFocus()) {
                        mOverlay.restoreFocus();
                    }
                });
            }
            return;
        }

        unwatchCard();
        reportScreen(newFocus);
        Video video = newFocus != null ? findVideo(newFocus) : null;

        if (video == null || video.videoId == null) {
            mFocusedVideo = null;
            UtubotCutFocus.set(null);
            mCoordinator.onNothingFocused();
            return;
        }

        mFocusedVideo = video;
        UtubotCutFocus.set(video.videoId);
        watchCard(newFocus);
        mCoordinator.onCardFocused(video.videoId);
    }

    /**
     * Tells the screen share the focused card, the cards on screen and the browse context: the section, the rows and their cards
     * (see UtubotScreenShare)
     */
    private void reportScreen(@Nullable View newFocus) {
        Video focused = newFocus != null ? findScreenVideo(newFocus) : null;
        List<Video> visible = visibleVideos();
        UtubotScreenShare.setFocus(focused, visible);
        UtubotScreenShare.setSection(sectionOf(visible));
        UtubotScreenShare.setRows(rowsOf(visible, focused));
    }

    /** The sidebar section of the cards on screen: the first card's group section (null when no card is on screen) */
    @Nullable
    private static UtubotScreenState.Section sectionOf(List<Video> visible) {
        for (Video video : visible) {
            VideoGroup group = video.getGroup();

            if (group != null && group.getSection() != null) {
                return new UtubotScreenState.Section(group.getSection().getId(), group.getSection().getTitle());
            }
        }

        return null;
    }

    /**
     * The rows on screen in their order: the cards grouped by their row (the group they came in), a row's title, its cards and the row
     * of the focus. A card with no group is a row of its own under no title.
     */
    static List<UtubotScreenState.Row> rowsOf(List<Video> visible, @Nullable Video focused) {
        Map<Object, List<Video>> byRow = new LinkedHashMap<>();
        Map<Object, String> titles = new HashMap<>();

        for (Video video : visible) {
            VideoGroup group = video.getGroup();
            Object key = group != null ? group : video;

            if (!byRow.containsKey(key)) {
                byRow.put(key, new ArrayList<>());
                titles.put(key, group != null ? group.getTitle() : null);
            }

            byRow.get(key).add(video);
        }

        List<UtubotScreenState.Row> rows = new ArrayList<>();

        for (Map.Entry<Object, List<Video>> entry : byRow.entrySet()) {
            List<UtubotScreenState.Card> cards = new ArrayList<>();
            boolean holdsFocus = false;

            for (Video video : entry.getValue()) {
                UtubotScreenState.Card card = UtubotScreenReporter.cardOf(video);

                if (card != null) {
                    cards.add(card);
                }

                holdsFocus |= focused != null && focused == video;
            }

            if (!cards.isEmpty()) {
                rows.add(new UtubotScreenState.Row(titles.get(entry.getKey()), cards, holdsFocus));
            }
        }

        return rows;
    }

    private List<Video> visibleVideos() {
        List<Video> videos = new ArrayList<>();
        View root = mActivity.getWindow().getDecorView();
        collectVisible(root, videos);
        return videos;
    }

    private static void collectVisible(View view, List<Video> videos) {
        if (videos.size() >= UtubotScreenState.SCAN_MAX || !view.isShown()) {
            return;
        }

        if (view.getTag(R.id.utubot_screen_video) instanceof Video) {
            videos.add((Video) view.getTag(R.id.utubot_screen_video));
        }

        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;

            for (int i = 0; i < group.getChildCount() && videos.size() < UtubotScreenState.SCAN_MAX; i++) {
                collectVisible(group.getChildAt(i), videos);
            }
        }
    }

    private void watchCard(View focus) {
        View card = findVideoView(focus);

        if (card != null) {
            card.addOnAttachStateChangeListener(mCardWatcher);
            mWatchedCard = new WeakReference<>(card);
        }
    }

    private void unwatchCard() {
        View card = mWatchedCard.get();

        if (card != null) {
            card.removeOnAttachStateChangeListener(mCardWatcher);
        }

        mWatchedCard = new WeakReference<>(null);
    }

    private void hidePanel() {
        if (mPanelModel != null) {
            mPanelModel.dispose();
        }

        if (mPanel != null) {
            mPanel.setVisibility(View.GONE);
        }
    }

    @Nullable
    private Video findVideoOfFocus() {
        View focus = currentFocus();

        return focus != null ? findVideo(focus) : null;
    }

    private boolean isInOverlay(View view) {
        for (ViewParent parent = view.getParent(); parent != null; parent = parent.getParent()) {
            if (parent == mOverlay) {
                return true;
            }
        }

        return view == mOverlay;
    }

    private static void removeFromParent(@Nullable View view) {
        if (view != null && view.getParent() instanceof ViewGroup) {
            ((ViewGroup) view.getParent()).removeView(view);
        }
    }

    /**
     * The view of the card the view belongs to (see VideoCardPresenter and ModernVideoCard)
     */
    @Nullable
    static View findVideoView(View view) {
        View current = view;

        while (current != null) {
            if (current.getTag(R.id.utubot_card_video) instanceof Video) {
                return current;
            }

            ViewParent parent = current.getParent();
            current = parent instanceof View ? (View) parent : null;
        }

        return null;
    }

    /**
     * The card of the view the screen share reports: a YouTube video or a film or series poster (see VideoCardPresenter)
     */
    @Nullable
    static Video findScreenVideo(View view) {
        View current = view;

        while (current != null) {
            if (current.getTag(R.id.utubot_screen_video) instanceof Video) {
                return (Video) current.getTag(R.id.utubot_screen_video);
            }

            ViewParent parent = current.getParent();
            current = parent instanceof View ? (View) parent : null;
        }

        return null;
    }

    /**
     * The video of the card the view belongs to
     */
    @Nullable
    static Video findVideo(View view) {
        View card = findVideoView(view);
        Video video = card != null ? (Video) card.getTag(R.id.utubot_card_video) : null;

        // A film poster has no Glance, no summary: those are for YouTube videos
        return UtubotFilmCard.hasYouTubeFeatures(video) ? video : null;
    }
}
