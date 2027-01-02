package com.liskovsoft.smartyoutubetv2.tv.utubot.films;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.graphics.drawable.GradientDrawable;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.TextUtils;
import android.util.Log;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.HorizontalScrollView;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import com.bumptech.glide.Glide;
import android.widget.Toast;
import com.liskovsoft.sharedutils.helpers.Helpers;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.utils.Utils;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmDevice;
import com.liskovsoft.smartyoutubetv2.common.utubot.EpisodeTitle;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotClient;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmLog;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotRdRefusal;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsBrowse;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsCatalog;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsCatalog.Episode;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsCatalog.Item;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsDeveloperPresenter;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsProgress;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsProgress.Entry;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.PlaybackPresenter;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotAutoCuts;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmPlay;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmProgressSync;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmRatings;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStremioClient;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmStreamPick;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStreamChoice;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStreamKeeper;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStreamLength;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStreamPrefs;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmStates;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmStatesSync;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSeriesPick;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotMenu;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotRealDebridClient;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotRealDebridClient.Stream;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotScreenShare;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotScreenState;

import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * One film or series: backdrop, poster, year, runtime, rating, plot, a big Play (or Resume) button and the stream picker (quality, size,
 * HDR and Dolby Vision, audio and source as chips, best stream first). A series adds the season and episode pickers. Back goes to the list.
 */
public class FilmDetailsActivity extends Activity {
    static final String EXTRA_TYPE = "type";
    static final String EXTRA_ID = "id";
    static final String EXTRA_NAME = "name";
    static final String EXTRA_POSTER = "poster";
    private static final String TAG = "UtubotFilmDetails";
    private static final int EPISODE_TITLE_TIMEOUT_MS = 8_000;
    private static final int EPISODE_DETAILS_TIMEOUT_MS = 10_000;
    private static final int EPISODE_GUEST_LIMIT = 6;
    private static final int BACKDROP_ALPHA = 90;
    private static final int PLOT_LINES = 4;
    private static final int EPISODE_W = 160;
    private static final int EPISODE_DETAIL_W = 640;
    private static final int EPISODE_STILL_W = 240;
    private static final int EPISODE_STILL_H = 135;
    private static final int EPISODE_SYNOPSIS_LINES = 8;
    private static final int SERIES_CAST_LINES = 8;
    private static final int EDGE_SLIDE_DP = 32;
    private static final int EDGE_SLIDE_DISTANCE_DP = 72;

    private final Handler mHandler = new Handler(Looper.getMainLooper());
    private boolean mEdgeTracking;
    private float mEdgeStartX;
    private float mEdgeStartY;
    private final ExecutorService mIo = Executors.newFixedThreadPool(2);
    private UtubotFilmsProgress mProgress;
    private UtubotFilmDevice mDevice;
    private UtubotSettings mSettings;
    private String mType;
    private String mId;
    private String mName;
    private String mPoster;
    private Item mItem;
    /** The scores of this title as the server states them (see {@link UtubotFilmRatings}), null until they land */
    private java.util.Map<String, UtubotFilmRatings.Score> mScores;
    private TextView mFacts;
    private LinearLayout mScoresRow;
    private int mSeason = 1;
    /** The episode the card that opened this screen named (0 when it named none): a series row opens the episode it shows */
    private int mWantedSeason;
    private int mWantedEpisode;
    private boolean mFocusEpisode; // the first view of a series: focus the current or next episode, not the first
    private boolean mKeyPressed;
    private View mSelectedEpisodeCard;
    /** The newest progress updatedAt read at the last pick of this series */
    private long mPickAt;
    private Episode mEpisode;
    /** The server's details of the selected episode (synopsis, score, guest stars), null until they land */
    private UtubotClient.EpisodeDetails mEpisodeDetails;
    /** The episode video id mEpisodeDetails belongs to; "" when none */
    private String mDetailsVideoId = "";
    /** True once the details request of the current episode finished (success or failure) */
    private boolean mEpisodeDetailsDone;
    private TextView mEpisodeScore;
    private TextView mEpisodePlot;
    /** True when the header showed the catalogue's plain no-description line, so a server synopsis may fill it */
    private boolean mEpisodeDescriptionEmpty;
    private TextView mEpisodeGuests;
    private List<Stream> mStreams = new ArrayList<>();
    /** The stream the viewer picked (in the list or in the Cuts question); Play and Cuts both use it, else the best one */
    private Stream mChosen;
    private LinearLayout mContent;
    private LinearLayout mEpisodeSlot;
    private LinearLayout mSeasonSlot;
    private LinearLayout mEpisodeHeader;
    private LinearLayout mSeriesBlock;
    private LinearLayout mStreamList;
    private TextView mStreamStatus;
    private LinearLayout mUsualRow;
    private TextView mPlay;
    private static final java.util.Map<String, String> STATE_LABELS = new java.util.HashMap<>();
    private static final java.util.Map<String, Integer> STATE_ICONS = new java.util.HashMap<>();

    static {
        STATE_LABELS.put(UtubotFilmStates.WANT_TO_WATCH, "Want");
        STATE_ICONS.put(UtubotFilmStates.WANT_TO_WATCH, R.drawable.utubot_film_state_want);
        STATE_ICONS.put(UtubotFilmStates.WATCHED, R.drawable.utubot_film_state_watched);
        STATE_ICONS.put(UtubotFilmStates.LIKED, R.drawable.utubot_film_state_like);
        STATE_ICONS.put(UtubotFilmStates.DISLIKED, R.drawable.utubot_film_state_dislike);
        STATE_LABELS.put(UtubotFilmStates.WATCHED, "Watched");
        STATE_LABELS.put(UtubotFilmStates.LIKED, "Like");
        STATE_LABELS.put(UtubotFilmStates.DISLIKED, "Dislike");
    }

    private TextView mCuts;
    private LinearLayout mStatesRow;
    private ImageView mBackdrop;
    private boolean mDestroyed;
    private boolean mFallbackAsked;

    @Override
    public boolean dispatchKeyEvent(KeyEvent event) {
        if (event.getAction() == KeyEvent.ACTION_DOWN) {
            mKeyPressed = true;
        }

        return super.dispatchKeyEvent(event);
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        mSettings = UtubotSettings.instance(this);

        if (!mSettings.isFilmsDeveloperEnabled()) {
            com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmLog.skipped("film details", "the Films switch is off");
            finish();
            return;
        }

        mType = getIntent().getStringExtra(EXTRA_TYPE);
        mId = getIntent().getStringExtra(EXTRA_ID);
        mName = getIntent().getStringExtra(EXTRA_NAME);
        mPoster = getIntent().getStringExtra(EXTRA_POSTER);
        mWantedSeason = getIntent().getIntExtra(UtubotFilmsBrowse.EXTRA_SEASON, 0);
        mWantedEpisode = getIntent().getIntExtra(UtubotFilmsBrowse.EXTRA_EPISODE, 0);
        mProgress = new UtubotFilmsProgress(this);
        mDevice = new UtubotFilmDevice(this);

        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(FilmsUi.BACKGROUND);
        mBackdrop = new ImageView(this);
        mBackdrop.setScaleType(ImageView.ScaleType.CENTER_CROP);
        mBackdrop.setImageAlpha(BACKDROP_ALPHA);
        root.addView(mBackdrop, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        View scrim = new View(this);
        scrim.setBackground(new GradientDrawable(GradientDrawable.Orientation.LEFT_RIGHT, new int[]{FilmsUi.BACKGROUND, 0xCC181818, 0x66181818}));
        root.addView(scrim, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        ScrollView scroll = new ScrollView(this);
        mContent = new LinearLayout(this);
        mContent.setOrientation(LinearLayout.VERTICAL);
        mContent.setPadding(FilmsUi.dp(this, FilmsUi.MARGIN), FilmsUi.dp(this, 32), FilmsUi.dp(this, FilmsUi.MARGIN), FilmsUi.dp(this, 32));
        scroll.setClipChildren(false);
        mContent.setClipChildren(false);
        mContent.setClipToPadding(false);
        scroll.addView(mContent, new ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        root.addView(scroll, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        setContentView(root);

        buildHeader(null);
        loadMeta();
        loadScores();
    }

    /**
     * The scores of this title (IMDb, Rotten Tomatoes) from the server, kept on this TV; the facts line and the
     * score chips are drawn again when they land. A server that cannot be reached or holds no key leaves the
     * catalogue's own IMDb score in the facts line and no chips.
     */
    private void loadScores() {
        mIo.execute(() -> {
            try {
                UtubotStremioClient client = new UtubotStremioClient(mSettings.getUrl(), mSettings.getToken());
                mScores = UtubotFilmRatings.refresh(this, client, java.util.Collections.singletonList(mId));
            } catch (Exception e) {
                com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmLog.failed("film scores", null, e);
            }

            mHandler.post(this::drawScores);
        });
    }

    /** The facts line and the Rotten Tomatoes chips of the scores this title has */
    private void drawScores() {
        if (mDestroyed || mItem == null || mFacts == null) {
            return;
        }

        UtubotFilmRatings.Score score = mScores == null ? null : mScores.get(mId);
        mFacts.setText(mItem.facts(score));
        mScoresRow.removeAllViews();

        if (score == null) {
            mScoresRow.setVisibility(View.GONE);
            return;
        }

        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setClipChildren(false);

        for (String text : new String[]{score.criticsText(), score.audienceText()}) {
            if (!text.isEmpty()) {
                row.addView(FilmsUi.chip(this, text, false));
            }
        }

        mScoresRow.setVisibility(row.getChildCount() > 0 ? View.VISIBLE : View.GONE);
        mScoresRow.addView(row);
    }

    private void loadMeta() {
        mIo.execute(() -> {
            try {
                Item item = new UtubotFilmsCatalog(mSettings.getFilmsCatalogUrl()).meta(mType, mId);
                mHandler.post(() -> onMeta(item));
            } catch (Exception e) {
                com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmLog.failed("film details", null, e);
                Log.w(TAG, "Details failed: " + e.getMessage());
                mHandler.post(this::showMetaError);
            }
        });
    }

    private void showMetaError() {
        if (mDestroyed) {
            return;
        }

        setStreamStatus("");
        mStreamList.removeAllViews();
        View error = FilmsUi.errorBlock(this, "Cannot load the details. Check the connection and try again.", v -> {
            mStreamList.removeAllViews();
            setStreamStatus("Loading...");
            loadMeta();
        });
        mStreamList.addView(error);
        FilmsUi.retryButton(error).requestFocus();
    }

    @Override
    protected void onResume() {
        super.onResume();

        if (mItem != null && !resumePick()) {
            refreshMarks();
        }

        reportDetail();
    }

    /**
     * A series follows what was played while the player was open: when a progress row of the title is newer than at the last pick,
     * the same rule picks again with no card episode. True when the answer differs from the episode on screen (the page is drawn again).
     */
    private boolean resumePick() {
        if (!mItem.isSeries()) {
            return false;
        }

        long newest = newestProgressAt(mItem);

        if (newest <= mPickAt) {
            return false;
        }

        UtubotSeriesPick.Pick pick = new UtubotSeriesPick(mItem.episodes, 0, 0, known(mItem), System.currentTimeMillis()).pick();
        Episode chosen = pick != null ? pick.episode : null;
        mPickAt = newest;

        if (sameEpisode(chosen, mEpisode)) {
            return false;
        }

        mEpisode = chosen;
        mEpisodeDetails = null;
        mDetailsVideoId = "";

        if (chosen != null) {
            mSeason = chosen.season;
        }

        reportDetail();
        buildEpisodePickers();
        loadStreams();
        loadEpisodeDetails();
        return true;
    }

    /** The newest {@code updatedAt} of this title's progress rows, 0 when it has none */
    private long newestProgressAt(Item item) {
        long newest = 0;
        Entry own = mProgress.get(item.id);

        if (own != null && own.updatedAt > newest) {
            newest = own.updatedAt;
        }

        for (Episode episode : item.episodes) {
            Entry entry = mProgress.get(episode.videoId(item.id));

            if (entry != null && entry.updatedAt > newest) {
                newest = entry.updatedAt;
            }
        }

        return newest;
    }

    private static boolean sameEpisode(Episode a, Episode b) {
        if (a == null || b == null) {
            return a == b;
        }

        return a.season == b.season && a.number == b.number;
    }

    @Override
    protected void onPause() {
        UtubotScreenShare.setDetail(null);
        super.onPause();
    }

    /** The title, year, season and episode of the title on screen, for the screen share (see UtubotScreenShare) */
    private void reportDetail() {
        String title = mItem != null ? mItem.name : mName;
        String year = mItem != null ? mItem.year : "";
        boolean series = mItem != null && mItem.isSeries();
        int season = series && mEpisode != null ? mEpisode.season : 0;
        int episode = series && mEpisode != null ? mEpisode.number : 0;
        UtubotScreenShare.setDetail(new UtubotScreenState.Detail(title, year, season, episode));
    }

    /**
     * Back goes to the screen that opened this one, as it was (UTB-1258): left to the system it ended the app on the owner's TV, the
     * way the player's did before #310. With no screen to go back to it is the system's own.
     */
    @Override
    public void onBackPressed() {
        if (!UtubotFilmsBrowse.goBack(this, getIntent().getStringExtra(UtubotFilmsBrowse.EXTRA_PARENT))) {
            super.onBackPressed();
        }
    }

    @Override
    public boolean dispatchTouchEvent(MotionEvent event) {
        int action = event.getActionMasked();

        if (action == MotionEvent.ACTION_DOWN) {
            int edge = FilmsUi.dp(this, EDGE_SLIDE_DP);
            mEdgeTracking = Helpers.isTouchSupported(this) && !Utils.isSystemGestureArrowEnabled(this)
                    && event.getX() <= edge;
            mEdgeStartX = event.getX();
            mEdgeStartY = event.getY();
        } else if (action == MotionEvent.ACTION_UP) {
            float dx = event.getX() - mEdgeStartX;
            float dy = Math.abs(event.getY() - mEdgeStartY);
            boolean back = mEdgeTracking && dx >= FilmsUi.dp(this, EDGE_SLIDE_DISTANCE_DP) && dx > dy;

            mEdgeTracking = false;

            if (back) {
                onBackPressed();
                return true;
            }
        } else if (action == MotionEvent.ACTION_CANCEL) {
            mEdgeTracking = false;
        }

        return super.dispatchTouchEvent(event);
    }

    private void onMeta(Item item) {
        if (mDestroyed) {
            return;
        }

        mItem = item;

        if (item.isSeries()) {
            mProgress.rememberEpisodes(item.id, item.episodes);
            UtubotSeriesPick.Pick pick = new UtubotSeriesPick(item.episodes, mWantedSeason, mWantedEpisode, known(item),
                    System.currentTimeMillis()).pick();
            mEpisode = pick != null ? pick.episode : null;

            if (pick != null) {
                Log.i(TAG, "pick: " + item.id + " " + String.format(java.util.Locale.US, "S%02dE%02d", pick.episode.season, pick.episode.number)
                        + " reason=" + pick.reason);
            }

            mFocusEpisode = true;
            mSeason = mEpisode != null ? mEpisode.season : 1;
            mPickAt = newestProgressAt(item);
            mEpisodeDetails = null;
            mDetailsVideoId = "";
        }

        mContent.removeAllViews();
        buildHeader(item);
        drawScores();

        if (!item.background.isEmpty()) {
            Glide.with(getApplicationContext()).load(item.background).into(mBackdrop);
        }

        if (item.isSeries()) {
            buildEpisodePickers();
        }

        reportDetail();
        loadStreams();
        loadEpisodeDetails();
    }

    private void buildHeader(Item item) {
        boolean series = item != null ? item.isSeries() : UtubotRealDebridClient.TYPE_SERIES.equals(mType);
        LinearLayout top = new LinearLayout(this);
        top.setOrientation(LinearLayout.HORIZONTAL);
        top.setClipChildren(false);

        ImageView poster = new ImageView(this);
        poster.setScaleType(ImageView.ScaleType.CENTER_CROP);
        poster.setBackground(FilmsUi.rounded(this, FilmsUi.CARD, android.graphics.Color.TRANSPARENT, 0));
        String posterUrl = item != null && !item.poster.isEmpty() ? item.poster : mPoster;

        if (posterUrl != null && !posterUrl.isEmpty()) {
            Glide.with(getApplicationContext()).load(posterUrl).into(poster);
        }

        top.addView(poster, new LinearLayout.LayoutParams(FilmsUi.dp(this, 180), FilmsUi.dp(this, 270)));

        LinearLayout info = new LinearLayout(this);
        info.setOrientation(LinearLayout.VERTICAL);
        info.setPadding(FilmsUi.dp(this, 28), 0, 0, 0);
        info.setClipChildren(false);
        info.setClipToPadding(false);

        if (series) {
            mEpisodeHeader = new LinearLayout(this);
            mEpisodeHeader.setOrientation(LinearLayout.VERTICAL);
            mEpisodeHeader.setClipChildren(false);
            info.addView(mEpisodeHeader);
            buildEpisodeHeader();
        } else {
            info.addView(FilmsUi.text(this, item != null ? item.name : mName == null ? "" : mName, 30, FilmsUi.TEXT, true));

            if (item != null) {
                mFacts = FilmsUi.text(this, item.facts(), FilmsUi.BODY_SP, FilmsUi.TEXT_DIM, false);
                mFacts.setPadding(0, FilmsUi.dp(this, 4), 0, FilmsUi.dp(this, 10));
                info.addView(mFacts);
                mScoresRow = new LinearLayout(this);
                mScoresRow.setOrientation(LinearLayout.HORIZONTAL);
                mScoresRow.setClipChildren(false);
                mScoresRow.setVisibility(View.GONE);
                info.addView(mScoresRow, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT,
                        ViewGroup.LayoutParams.WRAP_CONTENT));

                TextView plot = FilmsUi.text(this, item.plot, FilmsUi.BODY_SP, FilmsUi.TEXT, false);
                plot.setMaxLines(PLOT_LINES);
                plot.setEllipsize(TextUtils.TruncateAt.END);
                plot.setLineSpacing(0, 1.1f);
                info.addView(plot, new LinearLayout.LayoutParams(FilmsUi.dp(this, 640), ViewGroup.LayoutParams.WRAP_CONTENT));
            }
        }

        mPlay = FilmsUi.button(this, "Loading...", 22, v -> playBest());
        mPlay.setPadding(FilmsUi.dp(this, 28), FilmsUi.dp(this, 10), FilmsUi.dp(this, 28), FilmsUi.dp(this, 10));
        mPlay.setEnabled(false);
        LinearLayout.LayoutParams playParams = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        playParams.topMargin = FilmsUi.dp(this, 16);
        LinearLayout actions = new LinearLayout(this);
        actions.setOrientation(LinearLayout.HORIZONTAL);
        actions.addView(mPlay);
        mCuts = FilmsUi.button(this, "✂  Cuts", 22, v -> openCuts());
        mCuts.setPadding(FilmsUi.dp(this, 28), FilmsUi.dp(this, 10), FilmsUi.dp(this, 28), FilmsUi.dp(this, 10));
        mCuts.setEnabled(false);
        LinearLayout.LayoutParams cutsParams = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        cutsParams.leftMargin = FilmsUi.dp(this, 16);
        actions.addView(mCuts, cutsParams);

        if (series) {
            TextView seriesInfo = FilmsUi.button(this, "Series info", 22, v -> focusSeriesBlock());
            seriesInfo.setPadding(FilmsUi.dp(this, 28), FilmsUi.dp(this, 10), FilmsUi.dp(this, 28), FilmsUi.dp(this, 10));
            LinearLayout.LayoutParams infoParams = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            infoParams.leftMargin = FilmsUi.dp(this, 16);
            actions.addView(seriesInfo, infoParams);
        }

        info.addView(actions, playParams);
        mStatesRow = new LinearLayout(this);
        mStatesRow.setOrientation(LinearLayout.HORIZONTAL);
        mStatesRow.setClipChildren(false);
        LinearLayout.LayoutParams statesParams = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        statesParams.topMargin = FilmsUi.dp(this, 10);
        info.addView(mStatesRow, statesParams);
        drawStates();
        top.addView(info, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));
        mContent.addView(top);

        mSeasonSlot = new LinearLayout(this);
        mSeasonSlot.setOrientation(LinearLayout.VERTICAL);
        mContent.addView(mSeasonSlot);
        mEpisodeSlot = new LinearLayout(this);
        mEpisodeSlot.setOrientation(LinearLayout.VERTICAL);
        mContent.addView(mEpisodeSlot);

        // A film has no pickers, so its streams sit beside the poster, under the Play button; a series lists them below the episodes
        LinearLayout streamHost = series ? mContent : info;
        TextView header = FilmsUi.text(this, "Streams", FilmsUi.ROW_HEADER_SP, FilmsUi.TEXT, false);
        header.setPadding(0, FilmsUi.dp(this, 14), 0, FilmsUi.dp(this, 6));
        streamHost.addView(header);
        mStreamStatus = FilmsUi.text(this, item == null ? "Loading..." : "", FilmsUi.BODY_SP, FilmsUi.WARN, false);
        mStreamStatus.setVisibility(item == null ? View.VISIBLE : View.GONE);
        streamHost.addView(mStreamStatus);
        mUsualRow = new LinearLayout(this);
        mUsualRow.setOrientation(LinearLayout.HORIZONTAL);
        mUsualRow.setGravity(Gravity.CENTER_VERTICAL);
        mUsualRow.setVisibility(View.GONE);
        streamHost.addView(mUsualRow);
        mStreamList = new LinearLayout(this);
        mStreamList.setOrientation(LinearLayout.VERTICAL);
        streamHost.addView(mStreamList, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        if (series) {
            mSeriesBlock = new LinearLayout(this);
            mSeriesBlock.setOrientation(LinearLayout.VERTICAL);
            mSeriesBlock.setClipChildren(false);
            mContent.addView(mSeriesBlock);
            buildSeriesBlock(item);
        }
    }

    /** The selected episode in the header beside the poster: the series name, the season and episode title, date and runtime, description and still */
    private void buildEpisodeHeader() {
        mEpisodeHeader.removeAllViews();
        String seriesName = mItem != null ? mItem.name : mName == null ? "" : mName;

        if (!seriesName.isEmpty()) {
            TextView name = FilmsUi.text(this, seriesName, FilmsUi.CHIP_SP, FilmsUi.TEXT_DIM, false);
            name.setMaxLines(1);
            name.setEllipsize(TextUtils.TruncateAt.END);
            mEpisodeHeader.addView(name);
        }

        Episode episode = mEpisode;

        if (episode == null) {
            return;
        }

        String shortTitle = episode.shortTitle();
        String title = "S" + episode.season + " E" + episode.number + (shortTitle.isEmpty() ? "" : " · " + shortTitle);
        TextView titleView = FilmsUi.text(this, title, 30, FilmsUi.TEXT, true);
        titleView.setMaxLines(2);
        titleView.setEllipsize(TextUtils.TruncateAt.END);
        titleView.setPadding(0, FilmsUi.dp(this, 2), 0, 0);
        mEpisodeHeader.addView(titleView);

        mEpisodeScore = FilmsUi.text(this, "", FilmsUi.BODY_SP, FilmsUi.TEXT_DIM, false);
        mEpisodeScore.setPadding(0, FilmsUi.dp(this, 2), 0, 0);
        mEpisodeScore.setVisibility(View.GONE);
        mEpisodeHeader.addView(mEpisodeScore);

        StringBuilder facts = new StringBuilder();
        appendFact(facts, episode.airDate());
        appendFact(facts, episode.runtime());
        String line = facts.toString();

        if (!line.isEmpty()) {
            TextView date = FilmsUi.text(this, line, FilmsUi.BODY_SP, FilmsUi.TEXT_DIM, false);
            date.setPadding(0, FilmsUi.dp(this, 4), 0, FilmsUi.dp(this, 8));
            mEpisodeHeader.addView(date);
        }

        String synopsis = episode.synopsis == null ? "" : episode.synopsis.trim();
        mEpisodeDescriptionEmpty = synopsis.isEmpty();
        TextView plot;

        if (synopsis.isEmpty()) {
            plot = FilmsUi.text(this, "No description for this episode in the catalogue.", FilmsUi.BODY_SP, FilmsUi.TEXT_DIM, false);
        } else {
            plot = FilmsUi.text(this, synopsis, FilmsUi.BODY_SP, FilmsUi.TEXT, false);
            plot.setMaxLines(EPISODE_SYNOPSIS_LINES);
            plot.setEllipsize(TextUtils.TruncateAt.END);
            plot.setLineSpacing(0, 1.1f);
        }

        plot.setPadding(0, FilmsUi.dp(this, 4), 0, 0);
        mEpisodePlot = plot;
        mEpisodeHeader.addView(plot, new LinearLayout.LayoutParams(FilmsUi.dp(this, 640), ViewGroup.LayoutParams.WRAP_CONTENT));

        mEpisodeGuests = FilmsUi.text(this, "", FilmsUi.BODY_SP, FilmsUi.TEXT_DIM, false);
        mEpisodeGuests.setPadding(0, FilmsUi.dp(this, 6), 0, 0);
        mEpisodeGuests.setVisibility(View.GONE);
        mEpisodeHeader.addView(mEpisodeGuests, new LinearLayout.LayoutParams(FilmsUi.dp(this, 640), ViewGroup.LayoutParams.WRAP_CONTENT));

        String still = Episode.httpsOnly(episode.still);

        if (!still.isEmpty()) {
            ImageView image = new ImageView(this);
            image.setScaleType(ImageView.ScaleType.CENTER_CROP);
            image.setBackground(FilmsUi.rounded(this, FilmsUi.CARD, android.graphics.Color.TRANSPARENT, 0));
            Glide.with(getApplicationContext()).load(still).into(image);
            LinearLayout.LayoutParams stillParams = new LinearLayout.LayoutParams(FilmsUi.dp(this, EPISODE_STILL_W), FilmsUi.dp(this, EPISODE_STILL_H));
            stillParams.topMargin = FilmsUi.dp(this, 8);
            mEpisodeHeader.addView(image, stillParams);
        }

        drawEpisodeDetails();
    }

    /**
     * The server's details of the selected episode: the score with its source under the title line, the description
     * when the catalogue had none, and the guest stars under the description. Only the text of the three views changes
     * in place: the focus and the Play and Cuts buttons stay as they are. A missing value shows nothing.
     */
    private void drawEpisodeDetails() {
        if (mDestroyed || mEpisode == null || mItem == null || mEpisodeScore == null || mEpisodePlot == null || mEpisodeGuests == null) {
            return;
        }

        if (mEpisodeDetails == null || !mEpisode.videoId(mItem.id).equals(mDetailsVideoId)) {
            return;
        }

        String score = mEpisodeDetails.scoreText();
        mEpisodeScore.setText(score);
        mEpisodeScore.setVisibility(score.isEmpty() ? View.GONE : View.VISIBLE);

        String synopsis = mEpisodeDetails.synopsis.trim();

        if (mEpisodeDescriptionEmpty && !synopsis.isEmpty()) {
            mEpisodePlot.setText(synopsis);
            mEpisodePlot.setTextColor(FilmsUi.TEXT);
            mEpisodePlot.setMaxLines(EPISODE_SYNOPSIS_LINES);
            mEpisodePlot.setEllipsize(TextUtils.TruncateAt.END);
            mEpisodePlot.setLineSpacing(0, 1.1f);
        }

        String guests = mEpisodeDetails.guestStarsText(EPISODE_GUEST_LIMIT);
        mEpisodeGuests.setText(guests);
        mEpisodeGuests.setVisibility(guests.isEmpty() ? View.GONE : View.VISIBLE);
    }

    /** Asks the server for the selected episode's synopsis, score and guest stars off the main thread; a failed answer shows nothing */
    private void loadEpisodeDetails() {
        if (mItem == null || !mItem.isSeries() || mEpisode == null || !mItem.id.startsWith("tt")) {
            return;
        }

        final String titleId = mItem.id;
        final int season = mEpisode.season;
        final int number = mEpisode.number;
        final String videoId = mEpisode.videoId(titleId);
        mEpisodeDetailsDone = false;

        mIo.execute(() -> {
            UtubotClient.EpisodeDetails arrived = null;

            try {
                UtubotClient client = new UtubotClient(mSettings.getUrl(), mSettings.getToken());
                arrived = client.filmEpisodeDetails(titleId, season, number, EPISODE_DETAILS_TIMEOUT_MS);
            } catch (Exception e) {
                UtubotFilmLog.failed("film episode details", null, e);
                Log.w(TAG, "Episode details failed: " + e.getMessage());
            }

            UtubotClient.EpisodeDetails details = arrived;
            mHandler.post(() -> {
                if (mDestroyed || mItem == null || mEpisode == null || !videoId.equals(mEpisode.videoId(mItem.id))) {
                    return;
                }

                mEpisodeDetails = details;
                mDetailsVideoId = videoId;
                mEpisodeDetailsDone = true;
                drawEpisodeDetails();
            });
        });
    }

    /** The series block under the streams: facts, scores, plot and the catalogue's cast, genres and director when known */
    private void buildSeriesBlock(Item item) {
        mSeriesBlock.removeAllViews();
        mSeriesBlock.setPadding(FilmsUi.dp(this, 12), FilmsUi.dp(this, 12), FilmsUi.dp(this, 12), FilmsUi.dp(this, 12));
        FilmsUi.focusRing(mSeriesBlock, mSeriesBlock, FilmsUi.BACKGROUND, null);
        TextView header = FilmsUi.text(this, "Series", FilmsUi.ROW_HEADER_SP, FilmsUi.TEXT, false);
        header.setPadding(0, FilmsUi.dp(this, 2), 0, FilmsUi.dp(this, 6));
        mSeriesBlock.addView(header);

        if (item == null) {
            return;
        }

        mFacts = FilmsUi.text(this, item.facts(), FilmsUi.BODY_SP, FilmsUi.TEXT_DIM, false);
        mFacts.setPadding(0, FilmsUi.dp(this, 4), 0, FilmsUi.dp(this, 10));
        mSeriesBlock.addView(mFacts);
        mScoresRow = new LinearLayout(this);
        mScoresRow.setOrientation(LinearLayout.HORIZONTAL);
        mScoresRow.setClipChildren(false);
        mScoresRow.setVisibility(View.GONE);
        mSeriesBlock.addView(mScoresRow, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT,
                ViewGroup.LayoutParams.WRAP_CONTENT));

        TextView plot = FilmsUi.text(this, item.plot, FilmsUi.BODY_SP, FilmsUi.TEXT, false);
        plot.setMaxLines(PLOT_LINES);
        plot.setEllipsize(TextUtils.TruncateAt.END);
        plot.setLineSpacing(0, 1.1f);
        mSeriesBlock.addView(plot, new LinearLayout.LayoutParams(FilmsUi.dp(this, 640), ViewGroup.LayoutParams.WRAP_CONTENT));

        addSeriesLine("Cast: ", namesLine(item.cast, SERIES_CAST_LINES));
        addSeriesLine("Genres: ", namesLine(item.genres, Integer.MAX_VALUE));
        addSeriesLine("Director: ", namesLine(item.director, Integer.MAX_VALUE));
    }

    private void addSeriesLine(String prefix, String names) {
        if (names.isEmpty()) {
            return;
        }

        TextView line = FilmsUi.text(this, prefix + names, FilmsUi.BODY_SP, FilmsUi.TEXT_DIM, false);
        line.setPadding(0, FilmsUi.dp(this, 6), 0, 0);
        mSeriesBlock.addView(line, new LinearLayout.LayoutParams(FilmsUi.dp(this, 640), ViewGroup.LayoutParams.WRAP_CONTENT));
    }

    private static String namesLine(List<String> names, int limit) {
        if (names == null || names.isEmpty()) {
            return "";
        }

        int count = Math.min(names.size(), limit);
        StringBuilder line = new StringBuilder();

        for (int i = 0; i < count; i++) {
            String name = names.get(i);

            if (name == null || name.isEmpty()) {
                continue;
            }

            if (line.length() > 0) {
                line.append(", ");
            }

            line.append(name);
        }

        return line.toString();
    }

    private void focusSeriesBlock() {
        if (mSeriesBlock != null) {
            mSeriesBlock.requestFocus();
        }
    }

    private void setStreamStatus(String text) {
        mStreamStatus.setText(text);
        mStreamStatus.setVisibility(text.isEmpty() ? View.GONE : View.VISIBLE);
    }

    private void buildEpisodePickers() {
        mSeasonSlot.removeAllViews();
        mEpisodeSlot.removeAllViews();
        mSelectedEpisodeCard = null;
        List<Integer> seasons = UtubotFilmsCatalog.seasons(mItem.episodes);

        if (seasons.isEmpty()) {
            return;
        }

        LinearLayout seasonRow = new LinearLayout(this);
        seasonRow.setClipChildren(false);
        seasonRow.setPadding(FilmsUi.dp(this, 4), FilmsUi.dp(this, 14), 0, 0);

        View selectedSeasonButton = null;

        for (int season : seasons) {
            TextView button = FilmsUi.button(this, "Season " + season, FilmsUi.BODY_SP, v -> selectSeason(season));
            button.setBackground(FilmsUi.rounded(this, season == mSeason ? FilmsUi.ACCENT : FilmsUi.CARD, android.graphics.Color.TRANSPARENT, 3));
            LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            params.setMargins(FilmsUi.dp(this, 4), FilmsUi.dp(this, 4), FilmsUi.dp(this, 8), FilmsUi.dp(this, 4));
            seasonRow.addView(button, params);
            FilmsUi.focusRing(button, button, season == mSeason ? FilmsUi.ACCENT : FilmsUi.CARD, null);

            if (season == mSeason) {
                selectedSeasonButton = button;
            }
        }

        HorizontalScrollView seasonScroll = new HorizontalScrollView(this);
        seasonScroll.setHorizontalScrollBarEnabled(false);
        seasonScroll.addView(seasonRow);
        mSeasonSlot.addView(seasonScroll);
        showSelectedSeason(seasonScroll, selectedSeasonButton);

        TextView episodeHeader = FilmsUi.text(this, "Episodes", FilmsUi.ROW_HEADER_SP, FilmsUi.TEXT, false);
        episodeHeader.setPadding(0, FilmsUi.dp(this, 10), 0, FilmsUi.dp(this, 4));
        mEpisodeSlot.addView(episodeHeader);
        LinearLayout row = new LinearLayout(this);
        row.setClipChildren(false);
        row.setPadding(FilmsUi.dp(this, 8), 0, 0, 0);

        for (Episode episode : UtubotFilmsCatalog.episodesOf(mItem.episodes, mSeason)) {
            Entry entry = mProgress.get(episode.videoId(mItem.id));
            boolean watched = isWatched(episode);
            View card = episodeCard(episode, entry == null ? 0f : entry.share(), watched);
            row.addView(card);

            if (mEpisode != null && mEpisode.season == episode.season && mEpisode.number == episode.number) {
                mSelectedEpisodeCard = card;
            }
        }

        HorizontalScrollView episodeScroll = new HorizontalScrollView(this);
        episodeScroll.setHorizontalScrollBarEnabled(false);
        episodeScroll.setClipToPadding(false);
        episodeScroll.addView(row);
        mEpisodeSlot.addView(episodeScroll);
        showSelectedEpisode(episodeScroll);
        buildEpisodeHeader();
        drawStates();
    }

    private static void appendFact(StringBuilder text, String part) {
        if (part != null && !part.isEmpty()) {
            text.append(text.length() > 0 ? "  |  " : "").append(part);
        }
    }

    /** The selected episode is the first card in view; on the first view of the screen it also has the focus */
    private void showSelectedEpisode(HorizontalScrollView scroll) {
        View card = mSelectedEpisodeCard;
        boolean focus = mFocusEpisode;

        if (card == null) {
            return;
        }

        scroll.post(() -> {
            scroll.scrollTo(Math.max(0, card.getLeft() - FilmsUi.dp(this, 8)), 0);

            if (focus) {
                card.requestFocus();
            }
        });
    }

    /** The open season button is scrolled into view, as the episode row is for the selected episode */
    private void showSelectedSeason(HorizontalScrollView scroll, View button) {
        if (button == null) {
            return;
        }

        scroll.post(() -> scroll.scrollTo(Math.max(0, button.getLeft() - FilmsUi.dp(this, 8)), 0));
    }

    private boolean isWatched(Episode episode) {
        Entry entry = mProgress.get(episode.videoId(mItem.id));

        return (entry != null && entry.isWatched())
                || new UtubotFilmStates(this).isOn(mItem.id, episode.videoId(mItem.id), UtubotFilmStates.WATCHED);
    }

    private UtubotSeriesPick.Known known(Item item) {
        UtubotFilmStates states = new UtubotFilmStates(this);

        return new UtubotSeriesPick.Known() {
            @Override
            public Entry entry(Episode episode) {
                return mProgress.get(episode.videoId(item.id));
            }

            @Override
            public boolean marked(Episode episode) {
                return states.isOn(item.id, episode.videoId(item.id), UtubotFilmStates.WATCHED);
            }
        };
    }

    private View episodeCard(Episode episode, float share, boolean watched) {
        FrameLayout card = new FrameLayout(this);
        boolean selected = mEpisode != null && mEpisode.season == episode.season && mEpisode.number == episode.number;
        int textColor = selected ? FilmsUi.TEXT : FilmsUi.TEXT_DIM;
        LinearLayout texts = new LinearLayout(this);
        texts.setOrientation(LinearLayout.VERTICAL);
        texts.setGravity(android.view.Gravity.CENTER_VERTICAL);
        int pad = FilmsUi.dp(this, 12);
        texts.setPadding(pad, pad, pad, pad);
        texts.addView(FilmsUi.text(this, "E" + episode.number + (watched ? "  \u2713" : ""), FilmsUi.BODY_SP, FilmsUi.TEXT, true));
        String shortTitle = episode.shortTitle();
        String date = episode.airDate();
        String runtime = episode.runtime();
        StringBuilder facts = new StringBuilder();
        appendFact(facts, date);
        appendFact(facts, runtime);

        if (!shortTitle.isEmpty()) {
            TextView title = FilmsUi.text(this, shortTitle, FilmsUi.CHIP_SP, selected ? FilmsUi.TEXT : textColor, false);
            title.setMaxLines(2);
            title.setEllipsize(TextUtils.TruncateAt.END);
            texts.addView(title);
        }

        String line = facts.toString();

        if (!line.isEmpty()) {
            TextView info = FilmsUi.text(this, line, FilmsUi.CHIP_SP - 2, FilmsUi.TEXT_DIM, false);
            info.setMaxLines(1);
            info.setEllipsize(TextUtils.TruncateAt.END);
            info.setPadding(0, FilmsUi.dp(this, 2), 0, 0);
            texts.addView(info);
        }

        card.addView(texts, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        if (share > 0 && !watched) {
            View bar = new View(this);
            bar.setBackgroundColor(FilmsUi.TEXT);
            card.addView(bar, new FrameLayout.LayoutParams(Math.round(FilmsUi.dp(this, EPISODE_W) * share), FilmsUi.dp(this, 4),
                    android.view.Gravity.BOTTOM | android.view.Gravity.START));
        }

        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(FilmsUi.dp(this, EPISODE_W), FilmsUi.dp(this, 112));
        params.setMargins(FilmsUi.dp(this, 4), FilmsUi.dp(this, 8), FilmsUi.dp(this, 8), FilmsUi.dp(this, 8));
        card.setLayoutParams(params);
        FilmsUi.clipRounded(card);
        FilmsUi.focusRing(card, card, selected ? FilmsUi.ACCENT : FilmsUi.CARD, null);
        card.setOnClickListener(v -> {
            if (selected) {
                playBest();
            } else {
                selectEpisode(episode);
            }
        });

        return card;
    }

    private void selectSeason(int season) {
        if (season == mSeason) {
            focusEpisodeRow();
            return;
        }

        mFocusEpisode = false;
        mSeason = season;
        mEpisode = new UtubotSeriesPick(mItem.episodes, 0, 0, known(mItem), System.currentTimeMillis()).pickInSeason(season);
        mEpisodeDetails = null;
        mDetailsVideoId = "";
        mPickAt = newestProgressAt(mItem);
        reportDetail();
        buildEpisodePickers();
        loadStreams();
        loadEpisodeDetails();
    }

    /** A press on the open season changes nothing: it only moves the focus to the episode row */
    private void focusEpisodeRow() {
        if (mSelectedEpisodeCard != null) {
            mSelectedEpisodeCard.requestFocus();
        }
    }

    private void selectEpisode(Episode episode) {
        mFocusEpisode = false;
        mEpisode = episode;
        mEpisodeDetails = null;
        mDetailsVideoId = "";
        reportDetail();
        buildEpisodePickers();
        loadStreams();
        loadEpisodeDetails();
    }

    private void refreshMarks() {
        if (mItem.isSeries()) {
            buildEpisodePickers();
        }

        updatePlayLabel();
    }

    private String videoId() {
        return mItem.isSeries() ? (mEpisode == null ? mItem.id : mEpisode.videoId(mItem.id)) : mItem.id;
    }

    private void loadStreams() {
        mStreams = new ArrayList<>();
        mChosen = null;
        mStreamList.removeAllViews();
        mPlay.setEnabled(false);
        mCuts.setEnabled(false);
        mPlay.setText("Loading...");
        String videoId = videoId();

        if (mSettings.getFilmsAddonUrl().isEmpty()) {
            setStreamStatus(getString(R.string.utubot_films_no_addon));
            mPlay.setText("No stream addon");
            return;
        }

        setStreamStatus("");

        for (int i = 0; i < FilmsUi.PLACEHOLDER_ROWS; i++) {
            View bar = FilmsUi.placeholderBar(this, 560, 34, i == 0 ? 3 : 6);
            mStreamList.addView(bar);
        }

        mIo.execute(() -> {
            try {
                UtubotRealDebridClient client = new UtubotRealDebridClient(mSettings.getFilmsAddonUrl(), mSettings.getFilmsRealDebridToken());
                List<Stream> streams = UtubotRealDebridClient.sortedFor(client.streamsWithUncachedFallback(mItem.isSeries() ? UtubotRealDebridClient.TYPE_SERIES
                        : UtubotRealDebridClient.TYPE_MOVIE, videoId, mSettings.getFilmsFewStreams()), mDevice, runningSeconds());
                mHandler.post(() -> {
                    if (!mDestroyed && videoId.equals(videoId())) {
                        onStreams(streams);
                    }
                });
            } catch (Exception e) {
                com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmLog.failed("film streams", null, e);
                Log.w(TAG, "Streams failed: " + e.getMessage());
                mHandler.post(() -> {
                    if (mDestroyed || !videoId.equals(videoId())) {
                        return;
                    }

                    mStreamList.removeAllViews();
                    setStreamStatus("");
                    mPlay.setText("No streams");
                    View error = FilmsUi.errorBlock(this, com.liskovsoft.smartyoutubetv2.common.utubot.UtubotRdProxy.isUnreachable(e)
                            ? getString(com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmLog.blockedMessage())
                            : "Cannot load streams. Check the connection and try again.", v -> loadStreams());
                    mStreamList.addView(error);
                    FilmsUi.retryButton(error).requestFocus();
                });
            }
        });
    }

    private void onStreams(List<Stream> streams) {
        mStreams = streams;
        mStreamList.removeAllViews();
        setStreamStatus(streams.isEmpty() ? "The addon returned no playable streams." : "");
        showUsualStream();
        boolean anyCached = firstCached() != null;
        mPlay.setEnabled(anyCached);
        mCuts.setEnabled(anyCached);
        updatePlayLabel();

        for (int i = 0; i < streams.size(); i++) {
            Stream stream = streams.get(i);
            mStreamList.addView(FilmsUi.streamRow(this, stream, i == 0 && !stream.isUncached(), mDevice, v -> {
                mChosen = stream.isUncached() ? mChosen : stream;
                rememberManual(stream);
                play(stream);
            }));
        }

        if (anyCached && (!mFocusEpisode || !mKeyPressed)) {
            mPlay.requestFocus();
        }

        if (anyCached) {
            askTrailer();
        }
    }

    /**
     * A film's details opened: the server builds its Trailer in the background (the switch in Settings, a film and not a series, once
     * per release; the server decides). The release is the one Play would use; its length is the one the Cuts menu would state.
     */
    private void askTrailer() {
        if (mItem == null) {
            return;
        }

        Context context = getApplicationContext();
        String addonUrl = mSettings.getFilmsAddonUrl();
        String token = mSettings.getFilmsRealDebridToken();
        List<Stream> streams = new ArrayList<>(mStreams);
        Stream chosen = mChosen;
        boolean series = mItem.isSeries();
        String titleId = mItem.id;
        String runtime = mItem.runtime;

        UtubotAutoCuts.askInBackground(titleId, () -> {
            if (!UtubotAutoCuts.shouldAsk(UtubotAutoCuts.enabled(context), series, titleId)) {
                return 0;
            }

            UtubotRealDebridClient client = new UtubotRealDebridClient(addonUrl, token);
            UtubotRealDebridClient.Pick pick = UtubotFilmStreamPick.resolve(streams, chosen, client::resolvesTo, null);

            if (!pick.playable()) {
                UtubotAutoCuts.forget(titleId);
                return 0;
            }

            UtubotFilmPlay film = newFilm(pick.stream);
            film.setReleaseDurationMs(UtubotStreamLength.resolve(new UtubotStreamLength.Known(context).get(film.videoId()), pick.stream.url,
                    UtubotFilmsCatalog.runtimeMs(runtime), UtubotStreamLength.platformProbe()));

            return UtubotAutoCuts.askTrailer(context, Video.fromFilm(film));
        }, new UtubotAutoCuts.Result() {
            @Override
            public void onDone(int queued) {
                Log.i(TAG, "Trailer asked for " + titleId + ": " + queued + " queued");
            }

            @Override
            public void onFailed(Throwable error) {
                Log.w(TAG, "Trailer request failed: " + error);
            }
        });
    }

    /** The best stream that is cached; an uncached one is never chosen by itself */
    private Stream firstCached() {
        for (Stream stream : mStreams) {
            if (!stream.isUncached()) {
                return stream;
            }
        }

        return null;
    }

    /** The toggles of the library states: Want to watch, Watched (the shown episode for a series), Like, Dislike. A press shows at once; the server follows. */
    private void drawStates() {
        if (mStatesRow == null || mId == null) {
            return;
        }

        mStatesRow.removeAllViews();
        UtubotFilmStates states = new UtubotFilmStates(this);
        boolean series = mItem != null ? mItem.isSeries() : UtubotRealDebridClient.TYPE_SERIES.equals(mType);
        String type = series ? UtubotRealDebridClient.TYPE_SERIES : UtubotRealDebridClient.TYPE_MOVIE;
        String name = mItem != null ? mItem.name : mName == null ? "" : mName;
        String poster = mItem != null && !mItem.poster.isEmpty() ? mItem.poster : mPoster;
        List<String> list = new ArrayList<>();
        list.add(UtubotFilmStates.WANT_TO_WATCH);

        if (!series || mEpisode != null) {
            list.add(UtubotFilmStates.WATCHED);
        }

        list.add(UtubotFilmStates.LIKED);
        list.add(UtubotFilmStates.DISLIKED);

        for (String state : list) {
            boolean episodeWatched = series && UtubotFilmStates.WATCHED.equals(state);
            String videoId = episodeWatched ? mEpisode.videoId(mId) : "";
            boolean on = states.isOn(mId, videoId, state);
            String label = STATE_LABELS.get(state);

            if (episodeWatched) {
                label += " S" + mEpisode.season + " E" + mEpisode.number;
            }

            View button = FilmsUi.stateChip(this, STATE_ICONS.get(state), label, on, v -> {
                states.set(mId, videoId, state, !on, type, name, poster, System.currentTimeMillis());
                UtubotFilmStatesSync.flushAsync(this);
                drawStates();
            });
            LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            params.rightMargin = FilmsUi.dp(this, 10);
            mStatesRow.addView(button, params);
        }
    }

    private void updatePlayLabel() {
        drawStates();

        if (firstCached() == null || mItem == null) {
            return;
        }

        Entry entry = mProgress.get(videoId());
        boolean resume = entry != null && entry.resumeMs() > 0;
        String episode = mItem.isSeries() && mEpisode != null ? "S" + mEpisode.season + " E" + mEpisode.number + "  " : "";
        String from = UtubotFilmsProgress.resumedFrom(entry, UtubotFilmProgressSync.deviceName(this));
        String label = !from.isEmpty() ? episode + from : resume ? "Resume " + episode + FilmsUi.clock(entry.resumeMs()) : "Play " + episode;
        mPlay.setText("▶  " + label.trim());
    }

    /** A stream the viewer picked from the list replaces the series' stored signature (a manual choice wins); films keep nothing */
    private void rememberManual(Stream stream) {
        if (mItem == null || !mItem.isSeries() || stream.isUncached()) {
            return;
        }

        UtubotStreamPrefs.put(mSettings, mItem.id,
                UtubotStreamChoice.Signature.of(stream, UtubotStreamKeeper.addonId(mSettings.getFilmsAddonUrl()), true));
        showUsualStream();
    }

    /** The series' kept signature, or null for a film, a series without one, or none stored */
    private UtubotStreamChoice.Signature usualSignature() {
        return mItem != null && mItem.isSeries() ? UtubotStreamPrefs.get(mSettings, mItem.id) : null;
    }

    /** "Using your usual stream for this series", with Choose another and Forget; hidden when no signature matches the list */
    private void showUsualStream() {
        mUsualRow.removeAllViews();
        Stream match = UtubotStreamPrefs.remembered(mStreams, usualSignature(), UtubotStreamChoice.limitsFor(mDevice));

        if (match == null || mChosen != null) {
            mUsualRow.setVisibility(View.GONE);
            return;
        }

        mUsualRow.addView(FilmsUi.text(this, "Using your usual stream for this series", FilmsUi.BODY_SP, FilmsUi.TEXT, false));
        mUsualRow.addView(FilmsUi.button(this, "Choose another", FilmsUi.BODY_SP, v -> {
            mChosen = null;
            showUsualStream();
            mStreamList.requestFocus();
        }));
        mUsualRow.addView(FilmsUi.button(this, "Forget", FilmsUi.BODY_SP, v -> {
            UtubotStreamPrefs.put(mSettings, mItem.id, null);
            showUsualStream();
        }));
        mUsualRow.setVisibility(View.VISIBLE);
    }

    private void playBest() {
        Stream best = mChosen != null ? mChosen : UtubotStreamPrefs.preferred(mStreams, usualSignature(), UtubotStreamChoice.limitsFor(mDevice));

        if (best != null) {
            play(best);
        }
    }

    /** Real-Debrid answers a not cached file with a "downloading" video: such a stream is passed over for the next one */
    private void play(Stream chosen) {
        if (chosen.isUncached()) {
            confirmDownload(chosen);
            return;
        }

        List<Stream> streams = new ArrayList<>(mStreams);
        UtubotRealDebridClient client = new UtubotRealDebridClient(mSettings.getFilmsAddonUrl(), mSettings.getFilmsRealDebridToken());

        mIo.execute(() -> {
            UtubotRealDebridClient.Pick pick = UtubotFilmStreamPick.resolve(streams, chosen, client::resolvesTo,
                    () -> mHandler.post(() -> Toast.makeText(this, R.string.utubot_films_not_cached, Toast.LENGTH_SHORT).show()));

            mHandler.post(() -> {
                if (mDestroyed) {
                    return;
                }

                if (pick.refused != null) {
                    showRefusal(pick.refused);
                } else if (!pick.playable()) {
                    Toast.makeText(this, R.string.utubot_films_none_cached, Toast.LENGTH_LONG).show();
                    addUncachedFallback();
                } else {
                    open(pick.stream);
                }
            });
        });
    }

    /**
     * Real-Debrid refused the account (blocked, or its usage limit): no other stream is tried, because each one is refused the same way,
     * and the page says plainly what to check. The clip is never played, cached or kept as a position.
     */
    private void showRefusal(UtubotRdRefusal.Reason refusal) {
        int message = UtubotRdRefusal.messageRes(refusal);

        setStreamStatus(getString(message == 0 ? R.string.utubot_films_stream_error : message));
        UtubotFilmLog.showRefusal(this, refusal);
    }

    /** None of the cached streams played: the uncached entries of the title are listed too, at the end and marked */
    private void addUncachedFallback() {
        if (mFallbackAsked) {
            return;
        }

        mFallbackAsked = true;
        UtubotRealDebridClient client = new UtubotRealDebridClient(mSettings.getFilmsAddonUrl(), mSettings.getFilmsRealDebridToken());
        String type = mItem.isSeries() ? UtubotRealDebridClient.TYPE_SERIES : UtubotRealDebridClient.TYPE_MOVIE;
        String videoId = videoId();

        mIo.execute(() -> {
            List<Stream> merged = UtubotRealDebridClient.sortedFor(UtubotRealDebridClient.merge(mStreams, client.uncachedStreamsOrEmpty(type, videoId)), mDevice, runningSeconds());

            mHandler.post(() -> {
                if (!mDestroyed && videoId.equals(videoId())) {
                    onStreams(merged);
                }
            });
        });
    }

    /** Says plainly what choosing an entry that is not on Real-Debrid does, then asks for the download */
    private void confirmDownload(Stream stream) {
        new android.app.AlertDialog.Builder(this)
                .setTitle(R.string.utubot_films_uncached_title)
                .setMessage(R.string.utubot_films_uncached_message)
                .setPositiveButton(R.string.utubot_films_uncached_start, (dialog, which) -> mIo.execute(() -> {
                    boolean started = new UtubotRealDebridClient(mSettings.getFilmsAddonUrl(), mSettings.getFilmsRealDebridToken()).startDownload(stream);
                    boolean proxyDown = !started && com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmLog.proxyDown();

                    mHandler.post(() -> {
                        if (!mDestroyed) {
                            Toast.makeText(this, started ? R.string.utubot_films_uncached_started
                                    : proxyDown ? com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmLog.blockedMessage()
                                            : R.string.utubot_films_failed, Toast.LENGTH_LONG).show();
                        }
                    });
                }))
                .setNegativeButton(R.string.utubot_films_uncached_cancel, null)
                .show();
    }

    private void open(Stream stream) {
        UtubotFilmPlay film = newFilm(stream);
        Log.i(TAG, "Chosen stream: " + stream.format.describe() + " verdict=" + stream.format.verdict(mDevice) + " resolution=" + stream.resolution);
        com.liskovsoft.smartyoutubetv2.common.app.views.ViewManager.instance(this).setFilmParent(getClass()); // Back from the player lands here

        if (!film.episodeTitle().isEmpty()) {
            if (!mDestroyed) {
                PlaybackPresenter.instance(this).openVideo(Video.fromFilm(film));
            }

            return;
        }

        mIo.execute(() -> {
            String name = episodeNameFromServer(film);

            mHandler.post(() -> {
                if (!mDestroyed) {
                    film.setCatalogue(film.year(), EpisodeTitle.chain(film.episodeTitle(), "", () -> name, film.streamName, film.season, film.episode));
                    PlaybackPresenter.instance(this).openVideo(Video.fromFilm(film));
                }
            });
        });
    }

    /** The episode's name the server knows (asked once and kept on the TV); null when the server cannot answer */
    private String episodeNameFromServer(UtubotFilmPlay film) {
        if (!film.isSeries() || film.season <= 0 || !film.titleId.startsWith("tt")) {
            return null;
        }

        try {
            UtubotClient client = new UtubotClient(mSettings.getUrl(), mSettings.getToken());
            String name = client.filmEpisodeTitle(film.titleId, film.season, film.episode, EPISODE_TITLE_TIMEOUT_MS);

            if (!name.isEmpty()) {
                mProgress.rememberEpisodeName(film.titleId, film.season, film.episode, name);
            }

            return name;
        } catch (IOException e) {
            Log.w(TAG, "Episode title lookup failed: " + e.getMessage());
            return null;
        }
    }

    private long runningSeconds() {
        return UtubotStreamChoice.runningSecondsFor(UtubotFilmsCatalog.runtimeMs(mItem.runtime), mItem.isSeries());
    }

    private UtubotFilmPlay newFilm(Stream stream) {
        String videoId = videoId();
        Entry entry = mProgress.get(videoId);
        UtubotFilmPlay film = new UtubotFilmPlay(videoId, mItem.isSeries() ? UtubotRealDebridClient.TYPE_SERIES : UtubotRealDebridClient.TYPE_MOVIE,
                mItem.id, mItem.name, mItem.poster, mItem.isSeries() && mEpisode != null ? mEpisode.season : 0,
                mItem.isSeries() && mEpisode != null ? mEpisode.number : 0, stream.url, stream.name, entry == null ? 0L : entry.resumeMs(),
                stream.sizeBytes);
        String episodeName = mItem.isSeries() && mEpisode != null ? EpisodeTitle.chain(mEpisode.shortTitle(),
                mProgress.episodeName(mItem.id, mEpisode.season, mEpisode.number), null, stream.name, mEpisode.season, mEpisode.number) : "";
        film.setCatalogue(mItem.year, episodeName);

        return film;
    }

    /**
     * The cut picker for the stream Play will use: the viewer's choice, else the best stream, resolved by the same rule as Play
     * ({@link UtubotFilmStreamPick}). With no choice yet the viewer is asked which stream, the one Play would use first. A ready cut starts
     * the film with it. The length the cut is built for is the one this release showed before, else its file's own header, else the
     * catalogue's runtime.
     */
    private void openCuts() {
        if (firstCached() == null || mItem == null) {
            return;
        }

        if (mChosen != null) {
            cutsFor(mChosen);
            return;
        }

        UtubotRealDebridClient client = new UtubotRealDebridClient(mSettings.getFilmsAddonUrl(), mSettings.getFilmsRealDebridToken());
        List<Stream> streams = new ArrayList<>(mStreams);

        mIo.execute(() -> {
            UtubotRealDebridClient.Pick playsNow = UtubotFilmStreamPick.resolve(streams, null, client::resolvesTo, null);

            mHandler.post(() -> {
                if (!mDestroyed) {
                    if (playsNow.refused != null) {
                        showRefusal(playsNow.refused);
                    } else {
                        askStreamForCuts(playsNow.stream);
                    }
                }
            });
        });
    }

    /** One press: OK on a row picks that stream and goes on; Back cancels. Five rows first, the rest behind "More streams…" */
    private void askStreamForCuts(Stream playsNow) {
        List<UtubotFilmStreamPick.Group> all = UtubotFilmStreamPick.groups(mStreams, playsNow);

        if (all.isEmpty()) {
            return;
        }

        showStreamQuestion(all, playsNow, all.size() > UtubotFilmStreamPick.SHORT_LIST);
    }

    private void showStreamQuestion(List<UtubotFilmStreamPick.Group> all, Stream playsNow, boolean collapsed) {
        List<UtubotFilmStreamPick.Group> rows = collapsed ? UtubotFilmStreamPick.shortList(all) : all;
        int extra = collapsed ? 1 : 0;
        String[] labels = new String[rows.size() + extra];

        for (int i = 0; i < rows.size(); i++) {
            labels[i] = rows.get(i).label(rows.get(i).stream == playsNow);
        }

        if (collapsed) {
            labels[rows.size()] = "More streams… (" + (all.size() - rows.size()) + ")";
        }

        android.app.AlertDialog dialog = new android.app.AlertDialog.Builder(this)
                .setTitle("Cuts for which stream?")
                .setItems(labels, (d, which) -> {
                    if (which >= rows.size()) {
                        showStreamQuestion(all, playsNow, false);
                    } else {
                        mChosen = rows.get(which).stream;
                        cutsFor(mChosen);
                    }
                })
                .create();

        dialog.setOnShowListener(d -> {
            dialog.getListView().requestFocus();
            dialog.getListView().setSelection(0);
        });
        dialog.show();
    }

    private void cutsFor(Stream chosen) {
        UtubotRealDebridClient client = new UtubotRealDebridClient(mSettings.getFilmsAddonUrl(), mSettings.getFilmsRealDebridToken());
        List<Stream> streams = new ArrayList<>(mStreams);

        mIo.execute(() -> {
            UtubotRealDebridClient.Pick pick = UtubotFilmStreamPick.resolve(streams, chosen, client::resolvesTo, null);

            if (pick.refused != null) {
                mHandler.post(() -> showRefusal(pick.refused));
                return;
            }

            if (!pick.playable()) {
                mHandler.post(() -> Toast.makeText(this, R.string.utubot_films_none_cached, Toast.LENGTH_LONG).show());
                return;
            }

            UtubotFilmPlay film = newFilm(pick.stream);
            long length = UtubotStreamLength.resolve(new UtubotStreamLength.Known(this).get(film.videoId()), pick.stream.url,
                    UtubotFilmsCatalog.runtimeMs(mItem.runtime), UtubotStreamLength.platformProbe());
            film.setReleaseDurationMs(length);

            mHandler.post(() -> {
                if (mDestroyed) {
                    return;
                }

                mChosen = pick.stream; // Play now plays this very stream
                UtubotMenu.showCuts(this, Video.fromFilm(film));
            });
        });
    }

    @Override
    protected void onDestroy() {
        mDestroyed = true;
        mIo.shutdownNow();
        super.onDestroy();
    }
}
