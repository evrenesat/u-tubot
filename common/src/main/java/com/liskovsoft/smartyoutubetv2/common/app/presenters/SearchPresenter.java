package com.liskovsoft.smartyoutubetv2.common.app.presenters;

import android.annotation.SuppressLint;
import android.content.Context;
import com.liskovsoft.mediaserviceinterfaces.ContentService;
import com.liskovsoft.mediaserviceinterfaces.data.MediaGroup;
import com.liskovsoft.mediaserviceinterfaces.data.SearchOptions;
import com.liskovsoft.sharedutils.mylogger.Log;
import com.liskovsoft.sharedutils.rx.RxHelper;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.UiOptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.models.search.MediaServiceSearchTagProvider;
import com.liskovsoft.smartyoutubetv2.common.app.models.search.vineyard.Tag;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.base.BasePresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.dialogs.VideoActionPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.dialogs.menu.VideoMenuPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.dialogs.menu.VideoMenuPresenter.VideoMenuCallback;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.interfaces.VideoGroupPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.views.SearchView;
import com.liskovsoft.smartyoutubetv2.common.misc.BrowseProcessorManager;
import com.liskovsoft.smartyoutubetv2.common.misc.HiddenVideoResolver;
import com.liskovsoft.smartyoutubetv2.common.misc.MediaServiceManager;
import com.liskovsoft.smartyoutubetv2.common.prefs.AccountsData;
import com.liskovsoft.smartyoutubetv2.common.utils.AppDialogUtil;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmMenu;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmStates;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsBrowse;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotPlayerLog;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSearchRoute;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStremioClient;
import com.liskovsoft.sharedutils.helpers.MessageHelpers;
import io.reactivex.Observable;
import io.reactivex.Scheduler;
import io.reactivex.android.schedulers.AndroidSchedulers;
import io.reactivex.disposables.Disposable;
import io.reactivex.schedulers.Schedulers;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

public class SearchPresenter extends BasePresenter<SearchView> implements VideoGroupPresenter {
    private static final String TAG = SearchPresenter.class.getSimpleName();
    @SuppressLint("StaticFieldLeak")
    private static SearchPresenter sInstance;
    private final BrowseProcessorManager mBrowseProcessor;
    private Disposable mScrollAction;
    // Loads a row's next page before it's needed. Apart, so it never holds up the one the user waits for.
    private Disposable mPreloadAction;
    private Disposable mLoadAction;
    private String mSearchText;
    private boolean mIsVoice;
    private boolean mStartPlay;
    /** The same screen, searching the owner's films and series instead of YouTube */
    private boolean mFilmsMode;
    /** The screen is on top and has the window focus (see {@link #onViewShown}) */
    private boolean mViewShown;
    /** A mic press waits for the screen to be shown: the recording never starts in the screen the press came from */
    private boolean mVoicePending;
    private Disposable mFilmsAction;
    private Scheduler mFilmsIo = Schedulers.io();
    private Scheduler mFilmsMain = AndroidSchedulers.mainThread();
    private UtubotStremioClient mFilmsClient;
    private int mUploadDateOptions;
    private int mDurationOptions;
    private int mTypeOptions;
    private int mFeatureOptions;
    private int mSortingOptions;
    private Video mCurrentVideo;

    private SearchPresenter(Context context) {
        super(context);
        mBrowseProcessor = new BrowseProcessorManager(getContext(), this::syncItem);
    }

    public static SearchPresenter instance(Context context) {
        if (sInstance == null) {
            sInstance = new SearchPresenter(context);
        }

        sInstance.setContext(context);

        return sInstance;
    }

    @Override
    public void onViewInitialized() {
        super.onViewInitialized();

        if (!AccountsData.instance(getContext()).isPasswordAccepted()) {
            getView().finishReally();
            return;
        }

        getView().setTagsProvider(new MediaServiceSearchTagProvider(getSearchData().isSearchHistoryDisabled(), () -> mFilmsMode));

        startSearchInt();
    }

    @Override
    public void onViewDestroyed() {
        super.onViewDestroyed();
        disposeActions();
    }

    @Override
    public void onFinish() {
        super.onFinish();

        mSearchText = null;
        mUploadDateOptions = 0;
        mDurationOptions = 0;
        mTypeOptions = 0;
        mFeatureOptions = 0;
        mSortingOptions = 0;
        mIsVoice = false;
        mFilmsMode = false;
        mVoicePending = false;
    }

    @Override
    public void onVideoItemSelected(Video item) {
        mCurrentVideo = item;
    }

    @Override
    public void onVideoItemClicked(Video item) {
        if (getView() == null) {
            return;
        }

        if (item.filmCard != null) {
            UtubotFilmsBrowse.onClicked(getContext(), item);
            return;
        }

        VideoActionPresenter.instance(getContext()).apply(item);
    }

    @Override
    public void onVideoItemLongClicked(Video item) {
        if (getView() == null) {
            return;
        }

        if (item.filmCard != null) {
            UtubotFilmMenu.show(getContext(), item, null);
            return;
        }

        VideoMenuPresenter.instance(getContext()).showMenu(item, (videoItem, action) -> {
            if (action == VideoMenuCallback.ACTION_HIDE) {
                removeItem(videoItem);
            }
        });
    }

    public void onTagLongClicked(Tag item) {
        if (getView() == null) {
            return;
        }

        AppDialogPresenter settingsPresenter = AppDialogPresenter.instance(getContext());

        appendRemoveSearchTagButton(settingsPresenter, item);
        appendClearSearchHistoryButton(settingsPresenter);

        settingsPresenter.showDialog(getContext().getString(R.string.settings_search));
    }

    private void appendRemoveSearchTagButton(AppDialogPresenter settingsPresenter, Tag item) {
        settingsPresenter.appendSingleButton(UiOptionItem.from(getContext().getString(R.string.remove_from_search_history), option -> {
            MediaServiceManager.instance().removeSearchTag(item.tag);
            getView().removeSearchTag(item);
            settingsPresenter.closeDialog();
        }));
    }

    private void appendClearSearchHistoryButton(AppDialogPresenter settingsPresenter) {
        settingsPresenter.appendSingleButton(UiOptionItem.from(getContext().getString(R.string.clear_search_history), option -> {
            AppDialogUtil.showConfirmationDialog(
                    getContext(),
                    getContext().getString(R.string.clear_search_history),
                    () -> {
                        MediaServiceManager.instance().clearSearchHistory();
                        getView().clearSearchTags();
                        settingsPresenter.closeDialog();
                    });
        }));
    }

    @Override
    public boolean hasPendingActions() {
        return RxHelper.isAnyActionRunning(mLoadAction, mScrollAction, mFilmsAction);
    }

    public void onSearch(String searchText) {
        // Restore the search in case the view unloaded from the memory
        mSearchText = searchText;

        if (getView() == null) {
            Log.e(TAG, "Search view has been unloaded from the memory. Low RAM?");
            startSearch(searchText);
            return;
        }

        loadSearchResult(searchText);
    }

    private void loadSearchResult(String searchText) {
        if (mFilmsMode) {
            loadFilmsResult(searchText);
            return;
        }

        Log.d(TAG, "Start search for '%s'", searchText);

        disposeActions();
        getView().showProgressBar(true);

        ContentService contentService = getContentService();

        getView().clearSearch();

        mLoadAction = HiddenVideoResolver.resolveGroups(getContext(), contentService.getSearchObserve(searchText,
                mUploadDateOptions | mDurationOptions | mTypeOptions | mFeatureOptions | mSortingOptions), null)
                .subscribe(
                        mediaGroups -> {
                            Log.d(TAG, "Receiving results for '%s'", searchText);
                            for (MediaGroup mediaGroup : mediaGroups) {
                                VideoGroup group = VideoGroup.from(mediaGroup);
                                startPlayFirstVideo(group);
                                getView().updateSearch(group);
                                mBrowseProcessor.process(group);
                            }
                        },
                        error -> {
                            Log.e(TAG, "loadSearchData error: %s", error.getMessage());
                            if (getView() != null) {
                                getView().showProgressBar(false);
                            }
                        },
                        () -> {
                            if (getView() != null) {
                                getView().showProgressBar(false);
                            }
                        }
                );
    }

    /** The Movies and Series rows of `GET /v1/films/search`, then the card that runs the same words on YouTube */
    private void loadFilmsResult(String searchText) {
        disposeActions();
        getView().showProgressBar(true);
        getView().clearSearch();

        Context context = getContext();
        UtubotSettings settings = UtubotSettings.instance(context);
        UtubotStremioClient client = mFilmsClient != null ? mFilmsClient : new UtubotStremioClient(settings.getUrl(), settings.getToken());

        mFilmsAction = Observable.fromCallable(() -> {
                    List<UtubotStremioClient.SearchRow> found = client.search(searchText);
                    java.util.Set<String> hidden = UtubotFilmStates.hiddenIds(context);

                    return UtubotFilmsBrowse.searchRows(searchText, found != null ? found : new ArrayList<UtubotStremioClient.SearchRow>(),
                            hidden::contains);
                })
                .subscribeOn(mFilmsIo)
                .observeOn(mFilmsMain)
                .subscribe(
                        found -> {
                            if (getView() == null || !mFilmsMode) {
                                return;
                            }

                            showFilmsRows(found);
                            getView().showProgressBar(false);
                        },
                        error -> {
                            Log.e(TAG, "films search error: %s", error.getMessage());
                            if (getView() != null) {
                                getView().showProgressBar(false);
                                MessageHelpers.showMessage(getContext(), R.string.utubot_films_search_failed);
                                getView().updateSearch(youTubeGroup());
                            }
                        }
                );
    }

    private void showFilmsRows(List<UtubotFilmsBrowse.RowData> rows) {
        for (UtubotFilmsBrowse.RowData data : rows) {
            VideoGroup group = VideoGroup.from(new ArrayList<>(data.cards));
            group.setId(data.title.hashCode());
            group.setTitle(data.title);
            getView().updateSearch(group);
        }

        getView().updateSearch(youTubeGroup());
    }

    private VideoGroup youTubeGroup() {
        VideoGroup group = VideoGroup.from(new ArrayList<>(Collections.singletonList(UtubotFilmsBrowse.searchYouTubeCard(getContext()))));
        group.setId(UtubotFilmsBrowse.TYPE_SEARCH_YOUTUBE.hashCode());
        group.setTitle("");

        return group;
    }

    /** The card under the film results: the same words, now on YouTube, in the same screen */
    public void searchYouTubeInstead() {
        mFilmsMode = false;

        if (getView() != null && mSearchText != null) {
            loadSearchResult(mSearchText);
        }
    }

    private void continueGroup(VideoGroup group) {
        continueGroup(group, true);
    }

    private void continueGroup(VideoGroup group, boolean showLoading) {
        if (RxHelper.isAnyActionRunning(showLoading ? mScrollAction : mPreloadAction)) {
            return;
        }

        if (getView() == null) {
            return;
        }

        Log.d(TAG, "continueGroup: start continue group: " + group.getTitle());

        if (showLoading) {
            getView().showProgressBar(true);
        }

        MediaGroup mediaGroup = group.getMediaGroup();

        ContentService contentService = getContentService();

        Disposable action = HiddenVideoResolver.resolveGroup(getContext(), contentService.continueGroupObserve(mediaGroup), group.getSection())
                .subscribe(
                        continueMediaGroup -> {
                            VideoGroup newGroup = VideoGroup.from(group, continueMediaGroup);
                            getView().updateSearch(newGroup);
                            mBrowseProcessor.process(newGroup);
                        },
                        error -> {
                            Log.e(TAG, "continueGroup error: %s", error.getMessage());
                            if (showLoading && getView() != null) {
                                getView().showProgressBar(false);
                            }
                        },
                        () -> {
                            if (showLoading && getView() != null) {
                                getView().showProgressBar(false);
                            }
                        }
                );

        if (showLoading) {
            mScrollAction = action;
        } else {
            mPreloadAction = action;
        }
    }

    @Override
    public void onScrollEnd(Video item) {
        if (item == null) {
            Log.e(TAG, "Can't scroll. Video is null.");
            return;
        }

        if (item.getGroup() == null || item.getGroup().getMediaGroup() == null) {
            Log.d(TAG, "Nothing to continue: the group is null or not from YouTube (a film row).");
            return;
        }

        VideoGroup group = item.getGroup();

        Log.d(TAG, "onScrollEnd: Group title: " + group.getTitle());

        continueGroup(group);
    }

    @Override
    public void onScrollNearEnd(Video item) {
        if (item == null || item.getGroup() == null || item.getGroup().getMediaGroup() == null) {
            Log.d(TAG, "Nothing to preload: no group, or not from YouTube (a film row).");
            return;
        }

        continueGroup(item.getGroup(), false);
    }

    public void startVoice() {
        startSearch(null, true, false, false);
    }

    public void startSearch(String searchText) {
        startSearch(searchText, false, false, false);
    }

    public void startPlay(String searchText) {
        startSearch(searchText, false, true, false);
    }

    /**
     * The one start of a search that knows its entry: the mode is chosen by the caller (see UtubotSearchRoute.forEntry) and one line says
     * both, so a report shows which entry opened which mode.
     */
    public void startFromEntry(UtubotSearchRoute.Entry entry, UtubotSearchRoute.Target target, int sectionId, boolean voice) {
        String line = UtubotSearchRoute.describe(entry, target, sectionId, voice);
        Log.d(TAG, "search.start %s", line);
        UtubotPlayerLog.event("search.start", line);

        startSearch(null, voice, false, target == UtubotSearchRoute.Target.FILMS);
    }

    /** The one search screen in films mode (Movies and Series rows); voice: one recording once the screen is shown */
    public void startFilmsSearch(boolean voice) {
        startSearch(null, voice, false, true);
    }

    /**
     * The search screen is resumed and has the window focus. A pending mic press starts its one recording now, not earlier: in the screen
     * the press came from, or while this one was still being built, the recording was thrown away by the switch of screens.
     */
    public void onViewShown() {
        mViewShown = true;

        if (mVoicePending && getView() != null) {
            mVoicePending = false;
            getView().startVoiceRecognition();
        }
    }

    public boolean isFilmsMode() {
        return mFilmsMode;
    }

    public boolean isVoicePending() {
        return mVoicePending;
    }

    public void onViewHidden() {
        mViewShown = false;
    }

    /** For tests: the client and the schedulers of the films search */
    public void setFilmsSearchForTest(UtubotStremioClient client, Scheduler io, Scheduler main) {
        mFilmsClient = client;
        mFilmsIo = io;
        mFilmsMain = main;
    }

    public Video getCurrentVideo() {
        return mCurrentVideo;
    }

    private void startSearch(String searchText, boolean isVoice, boolean startPlay, boolean filmsMode) {
        mSearchText = searchText;
        mIsVoice = isVoice;
        mStartPlay = startPlay;
        mFilmsMode = filmsMode;
        mVoicePending = false;

        getViewManager().startView(SearchView.class);
        startSearchInt();
    }

    private void startSearchInt() {
        if (getView() == null) {
            return;
        }

        if (mIsVoice && mSearchText == null) {
            if (mViewShown) {
                getView().startVoiceRecognition();
            } else {
                mVoicePending = true;
            }
        } else {
            getView().startSearch(mSearchText);
        }
    }

    public void onSearchSettingsClicked() {
        if (getView() == null) {
            return;
        }

        showSettingsDialog();
    }

    public void disposeActions() {
        RxHelper.disposeActions(mLoadAction, mScrollAction, mPreloadAction, mFilmsAction);
        if (getView() != null) {
            getView().showProgressBar(false);
        }
        if (getSearchData().isSearchHistoryDisabled()) {
            MediaServiceManager.instance().clearSearchHistory();
        }
        mBrowseProcessor.dispose();
    }

    private void showSettingsDialog() {
        AppDialogPresenter settingsPresenter = AppDialogPresenter.instance(getContext());

        appendFilterByDateCategory(settingsPresenter);
        appendFilterByDurationCategory(settingsPresenter);
        appendFilterByTypeCategory(settingsPresenter);
        appendFilterByFeatureCategory(settingsPresenter);
        appendSortByCategory(settingsPresenter);

        settingsPresenter.showDialog(getContext().getString(R.string.settings_search));
    }

    private void appendFilterByDateCategory(AppDialogPresenter settingsPresenter) {
        List<OptionItem> options = new ArrayList<>();

        for (int[] pair : new int[][] {
                {R.string.upload_date_any, 0},
                {R.string.upload_date_last_hour, SearchOptions.UPLOAD_DATE_LAST_HOUR},
                {R.string.upload_date_today, SearchOptions.UPLOAD_DATE_TODAY},
                {R.string.upload_date_this_week, SearchOptions.UPLOAD_DATE_THIS_WEEK},
                {R.string.upload_date_this_month, SearchOptions.UPLOAD_DATE_THIS_MONTH},
                {R.string.upload_date_this_year, SearchOptions.UPLOAD_DATE_THIS_YEAR}}) {
            options.add(UiOptionItem.from(getContext().getString(pair[0]),
                    optionItem -> {
                        mUploadDateOptions = pair[1];
                        loadSearchResult();
                    },
                    mUploadDateOptions == pair[1]));
        }

        settingsPresenter.appendRadioCategory(getContext().getString(R.string.upload_date), options);
    }

    private void appendFilterByDurationCategory(AppDialogPresenter settingsPresenter) {
        List<OptionItem> options = new ArrayList<>();

        for (int[] pair : new int[][] {
                {R.string.video_duration_any, 0},
                {R.string.video_duration_under_4, SearchOptions.DURATION_UNDER_4},
                {R.string.video_duration_between_4_20, SearchOptions.DURATION_BETWEEN_4_20},
                {R.string.video_duration_over_20, SearchOptions.DURATION_OVER_20}}) {
            options.add(UiOptionItem.from(getContext().getString(pair[0]),
                    optionItem -> {
                        mDurationOptions = pair[1];
                        loadSearchResult();
                    },
                    mDurationOptions == pair[1]));
        }

        settingsPresenter.appendRadioCategory(getContext().getString(R.string.video_duration), options);
    }

    private void appendFilterByTypeCategory(AppDialogPresenter settingsPresenter) {
        List<OptionItem> options = new ArrayList<>();

        for (int[] pair : new int[][] {
                {R.string.content_type_any, 0},
                {R.string.content_type_video, SearchOptions.TYPE_VIDEO},
                {R.string.content_type_channel, SearchOptions.TYPE_CHANNEL},
                {R.string.content_type_playlist, SearchOptions.TYPE_PLAYLIST},
                {R.string.content_type_movie, SearchOptions.TYPE_MOVIE}}) {
            options.add(UiOptionItem.from(getContext().getString(pair[0]),
                    optionItem -> {
                        mTypeOptions = pair[1];
                        loadSearchResult();
                    },
                    mTypeOptions == pair[1]));
        }

        settingsPresenter.appendRadioCategory(getContext().getString(R.string.content_type), options);
    }

    private void appendFilterByFeatureCategory(AppDialogPresenter settingsPresenter) {
        List<OptionItem> options = new ArrayList<>();

        for (int[] pair : new int[][] {
                {R.string.video_feature_live, SearchOptions.FEATURE_LIVE},
                {R.string.video_feature_4k, SearchOptions.FEATURE_4K},
                {R.string.video_feature_hdr, SearchOptions.FEATURE_HDR}}) {
            options.add(UiOptionItem.from(getContext().getString(pair[0]),
                    optionItem -> {
                        mFeatureOptions = optionItem.isSelected() ? mFeatureOptions | pair[1] : mFeatureOptions & ~pair[1];
                        loadSearchResult();
                    },
                    (mFeatureOptions & pair[1]) == pair[1]));
        }

        settingsPresenter.appendCheckedCategory(getContext().getString(R.string.video_features), options);
    }

    private void appendSortByCategory(AppDialogPresenter settingsPresenter) {
        List<OptionItem> options = new ArrayList<>();

        for (int[] pair : new int[][] {
                {R.string.sort_by_relevance, 0},
                {R.string.sort_by_date, SearchOptions.SORT_BY_UPLOAD_DATE},
                {R.string.sort_by_views, SearchOptions.SORT_BY_VIEW_COUNT},
                {R.string.sort_by_rating, SearchOptions.SORT_BY_RATING}}) {
            options.add(UiOptionItem.from(getContext().getString(pair[0]),
                    optionItem -> {
                        mSortingOptions = pair[1];
                        loadSearchResult();
                    },
                    mSortingOptions == pair[1]));
        }

        settingsPresenter.appendRadioCategory(getContext().getString(R.string.search_sorting), options);
    }

    public void forceFinish() {
        if (getView() != null) {
            getView().finishReally();
        }
    }

    private void startPlayFirstVideo(VideoGroup group) {
        if (!mStartPlay || group == null || group.isEmpty()) {
            return;
        }

        mStartPlay = false;

        for (Video video : group.getVideos()) {
            if (video.videoId != null) {
                PlaybackPresenter.instance(getContext()).openVideo(video);
                break;
            }
        }
    }

    private void loadSearchResult() {
        if (getView() == null) {
            return;
        }

        String searchText = getView().getSearchText();

        if (searchText != null && !searchText.isEmpty()) {
            loadSearchResult(searchText);
        }
    }
}
