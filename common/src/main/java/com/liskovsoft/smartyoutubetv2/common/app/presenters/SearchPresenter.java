package com.liskovsoft.smartyoutubetv2.common.app.presenters;

import android.annotation.SuppressLint;
import android.content.Context;
import androidx.annotation.Nullable;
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
import com.liskovsoft.smartyoutubetv2.common.misc.MediaServiceManager;
import com.liskovsoft.smartyoutubetv2.common.prefs.AccountsData;
import com.liskovsoft.smartyoutubetv2.common.utils.AppDialogUtil;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmMenu;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmRatings;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmStates;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsBrowse;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotScreenShare;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotGlobalSearch;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotYouTubeSearch;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotPlayerLog;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSearchRoute;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStremioClient;
import io.reactivex.Observable;
import io.reactivex.Scheduler;
import io.reactivex.android.schedulers.AndroidSchedulers;
import io.reactivex.disposables.Disposable;
import io.reactivex.schedulers.Schedulers;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.EnumMap;
import java.util.EnumSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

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
    /** The scores of the titles the films search found, as the server states them (see {@link UtubotFilmRatings}) */
    private Disposable mFilmsScores;
    private List<UtubotStremioClient.SearchRow> mFilmsFound = new ArrayList<>();
    private UtubotGlobalSearch.Chip mChip = UtubotGlobalSearch.Chip.ALL;
    private UtubotGlobalSearch.Board mBoard;
    private String mLastText;
    private final Map<UtubotGlobalSearch.Kind, List<Video>> mRows = new EnumMap<>(UtubotGlobalSearch.Kind.class);
    private final Map<UtubotGlobalSearch.Kind, String> mErrors = new EnumMap<>(UtubotGlobalSearch.Kind.class);
    /** The pages after the ones shown, as the sources gave them, for the chip that pages */
    private final List<Object> mYouTubeNext = new ArrayList<>();
    /** What the YouTube source answered with this query: its pages, and the cards of those pages (0: see {@link #noteNothing}) */
    private int mYouTubePages;
    private int mYouTubeCards;
    /** The YouTube source answered this query with no card at all: the note follows the chip until the next search or retry (UTB-1250) */
    private boolean mYouTubeNothing;
    private final Set<UtubotGlobalSearch.Source> mRunning = EnumSet.noneOf(UtubotGlobalSearch.Source.class);
    private UtubotYouTubeSearch.Source mYouTubeSource;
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
        mChip = UtubotGlobalSearch.Chip.ALL;
        UtubotScreenShare.setFilter(null);
        mBoard = null;
        mYouTubePages = 0;
        mYouTubeCards = 0;
        mYouTubeNothing = false;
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
            if (!UtubotFilmsBrowse.isSearchNote(item)) {
                UtubotFilmMenu.show(getContext(), item, null);
            }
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

    /**
     * The one search (#392): every source starts at once, every row fills when its own source answers, and a source that fails shows its
     * error in its own rows only. {@link UtubotGlobalSearch} decides what the rows are and where they stand.
     */
    private void loadSearchResult(String searchText) {
        Log.d(TAG, "Start search for '%s'", searchText);

        disposeActions();
        getView().clearSearch();

        mLastText = searchText;
        mRows.clear();
        mErrors.clear();
        mYouTubeNext.clear();
        mYouTubePages = 0;
        mYouTubeCards = 0;
        mYouTubeNothing = false;
        mBoard = new UtubotGlobalSearch.Board(mFilmsMode ? UtubotSearchRoute.Target.FILMS : UtubotSearchRoute.Target.YOUTUBE, mChip,
                activeSources());

        getView().showChips(Arrays.asList(UtubotGlobalSearch.Chip.values()), mChip);

        for (UtubotGlobalSearch.Kind kind : mBoard.order()) {
            render(kind);
        }

        if (mBoard.state(UtubotGlobalSearch.Kind.FILMS) == UtubotGlobalSearch.State.LOADING) {
            startFilms(searchText);
        }

        startYouTube(searchText);
    }

    private Set<UtubotGlobalSearch.Source> activeSources() {
        Set<UtubotGlobalSearch.Source> sources = EnumSet.of(UtubotGlobalSearch.Source.YOUTUBE);
        UtubotSettings settings = UtubotSettings.instance(getContext());

        // A search that started in Films has Films on; any other one has the films rows when the owner turned Films on
        if (mFilmsMode || mFilmsClient != null || settings.isFilmsDeveloperEnabled() && settings.isConfigured()) {
            sources.add(UtubotGlobalSearch.Source.STREMIO);
        } else {
            com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmLog.skipped("films search", "developer=" + settings.isFilmsDeveloperEnabled()
                    + " configured=" + settings.isConfigured() + " filmsMode=" + mFilmsMode);
        }

        return sources;
    }

    private void sourceStarted(UtubotGlobalSearch.Source source) {
        mRunning.add(source);
        getView().showProgressBar(true);
    }

    private void sourceDone(UtubotGlobalSearch.Source source) {
        mRunning.remove(source);

        if (mRunning.isEmpty() && getView() != null) {
            getView().showProgressBar(false);
        }
    }

    // Films and Series: one call of the backend, two rows

    private void startFilms(String searchText) {
        Context context = getContext();
        UtubotSettings settings = UtubotSettings.instance(context);
        UtubotStremioClient client = mFilmsClient != null ? mFilmsClient : new UtubotStremioClient(settings.getUrl(), settings.getToken());

        sourceStarted(UtubotGlobalSearch.Source.STREMIO);

        mFilmsFound = new ArrayList<>();
        mFilmsAction = Observable.fromCallable(() -> {
                    List<UtubotStremioClient.SearchRow> found = client.search(searchText);
                    java.util.Set<String> hidden = UtubotFilmStates.hiddenIds(context);
                    mFilmsFound = found != null ? found : new ArrayList<UtubotStremioClient.SearchRow>();

                    return UtubotFilmsBrowse.searchCards(mFilmsFound, hidden::contains, UtubotFilmRatings.load(context));
                })
                .subscribeOn(mFilmsIo)
                .observeOn(mFilmsMain)
                .subscribe(
                        cards -> {
                            if (getView() == null || mBoard == null) {
                                return;
                            }

                            mRows.put(UtubotGlobalSearch.Kind.FILMS, cards.films);
                            mRows.put(UtubotGlobalSearch.Kind.SERIES, cards.series);
                            mBoard.set(UtubotGlobalSearch.Kind.FILMS, cards.films.isEmpty() ? UtubotGlobalSearch.State.EMPTY : UtubotGlobalSearch.State.READY);
                            mBoard.set(UtubotGlobalSearch.Kind.SERIES, cards.series.isEmpty() ? UtubotGlobalSearch.State.EMPTY : UtubotGlobalSearch.State.READY);
                            mBoard.setSeriesFirst(cards.seriesFirst);
                            renderSource(UtubotGlobalSearch.Source.STREMIO);
                            sourceDone(UtubotGlobalSearch.Source.STREMIO);
                            loadFilmsScores(context, client);
                        },
                        error -> {
                            com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmLog.failed("films search", null, error);
                            Log.e(TAG, "films search error: %s", error.getMessage());
                            fail(UtubotGlobalSearch.Source.STREMIO, error);
                        }
                );
    }

    /**
     * Asks the server for the scores (IMDb, Rotten Tomatoes) of the titles the search found and draws the two rows again when one
     * arrived. The rows are already drawn from what this TV knows; a server that cannot be reached leaves them as they are.
     */
    private void loadFilmsScores(Context context, UtubotStremioClient client) {
        List<String> ids = new ArrayList<>(UtubotFilmRatings.idsOf(mRows.get(UtubotGlobalSearch.Kind.FILMS)));
        ids.addAll(UtubotFilmRatings.idsOf(mRows.get(UtubotGlobalSearch.Kind.SERIES)));
        Map<String, UtubotFilmRatings.Score> before = UtubotFilmRatings.load(context);

        mFilmsScores = Observable.fromCallable(() -> UtubotFilmRatings.refresh(context, client, ids))
                .subscribeOn(mFilmsIo)
                .observeOn(mFilmsMain)
                .subscribe(scores -> {
                    if (getView() == null || mBoard == null || UtubotFilmRatings.same(before, scores)) {
                        return;
                    }

                    UtubotFilmsBrowse.SearchCards drawn = UtubotFilmsBrowse.searchCards(mFilmsFound,
                            UtubotFilmStates.hiddenIds(context)::contains, scores);
                    mRows.put(UtubotGlobalSearch.Kind.FILMS, drawn.films);
                    mRows.put(UtubotGlobalSearch.Kind.SERIES, drawn.series);
                    mBoard.setSeriesFirst(drawn.seriesFirst);
                    renderSource(UtubotGlobalSearch.Source.STREMIO);
                }, error -> Log.e(TAG, "films scores error: %s", error.getMessage()));
    }

    // YouTube: videos, short videos, shorts, playlists, channels, sorted out of what the media service answers

    private void startYouTube(String searchText) {
        UtubotYouTubeSearch.Source source = youTubeSource();
        int options = mUploadDateOptions | mDurationOptions | mTypeOptions | mFeatureOptions | mSortingOptions;

        sourceStarted(UtubotGlobalSearch.Source.YOUTUBE);

        mLoadAction = source.search(searchText, options)
                .observeOn(mFilmsMain)
                .subscribe(
                        page -> {
                            if (getView() != null && mBoard != null) {
                                Log.d(TAG, "Receiving results for '%s'", searchText);
                                startPlayFirstVideo(page.group);
                                addYouTubePage(page, false);
                            }
                        },
                        error -> {
                            Log.e(TAG, "loadSearchData error: %s", error.getMessage());
                            fail(UtubotGlobalSearch.Source.YOUTUBE, error);
                        },
                        () -> {
                            if (getView() == null || mBoard == null) {
                                return;
                            }

                            // What no page held is not there
                            if (mYouTubeCards == 0) {
                                noteNothing();
                            } else {
                                settleLoading(UtubotGlobalSearch.Source.YOUTUBE, UtubotGlobalSearch.State.EMPTY, null);
                            }

                            sourceDone(UtubotGlobalSearch.Source.YOUTUBE);
                        }
                );
    }

    private UtubotYouTubeSearch.Source youTubeSource() {
        return mYouTubeSource != null ? mYouTubeSource : UtubotYouTubeSearch.forContext(getContext());
    }

    /** Sorts a page into the rows; {@code more}: a later page of a row that is on screen (appended), not the first answer */
    private void addYouTubePage(UtubotYouTubeSearch.Page page, boolean more) {
        Map<UtubotGlobalSearch.Kind, List<Video>> sorted = new EnumMap<>(UtubotGlobalSearch.Kind.class);
        List<Video> videos = page.group.getVideos();

        mYouTubePages++;

        for (Video video : videos != null ? videos : Collections.<Video>emptyList()) {
            boolean isPlaylist = video.videoId == null && video.playlistId != null;
            UtubotGlobalSearch.Kind kind = UtubotGlobalSearch.classify(video.isChannel(), isPlaylist, video.isShorts, video.getDurationMs());

            if (!sorted.containsKey(kind)) {
                sorted.put(kind, new ArrayList<>());
            }

            sorted.get(kind).add(video);
        }

        for (List<Video> row : sorted.values()) {
            mYouTubeCards += row.size();
        }

        if (page.next != null) {
            mYouTubeNext.add(page.next);
        }

        for (UtubotGlobalSearch.Kind kind : mBoard.order()) {
            List<Video> added = sorted.get(kind);

            if (added == null) {
                continue;
            }

            List<Video> row = mRows.get(kind);

            if (row == null) {
                row = new ArrayList<>();
                mRows.put(kind, row);
            }

            row.addAll(added);

            if (more && mBoard.chip() != UtubotGlobalSearch.Chip.ALL && mBoard.state(kind) == UtubotGlobalSearch.State.READY && mBoard.isShown(kind)) {
                appendTo(kind, added);
            } else {
                mBoard.set(kind, UtubotGlobalSearch.State.READY);
                render(kind);
            }
        }

        mBrowseProcessor.process(page.group);
    }

    /** More cards at the end of a row that is on screen: it keeps its place and the focus */
    private void appendTo(UtubotGlobalSearch.Kind kind, List<Video> added) {
        VideoGroup group = VideoGroup.from(new ArrayList<>(added), null, mBoard.positionOf(kind));
        group.setId(kind.rowId());
        group.setTitle(kind.title);
        group.setAction(VideoGroup.ACTION_APPEND);

        for (Video video : added) {
            video.setGroup(group);
        }

        getView().updateSearch(group);
    }

    /** The rows of a source that had nothing yet end as {@code state} (with {@code message} when it is an error) */
    private void settleLoading(UtubotGlobalSearch.Source source, UtubotGlobalSearch.State state, @Nullable String message) {
        for (UtubotGlobalSearch.Kind kind : mBoard.order()) {
            if (kind.source == source && mBoard.state(kind) == UtubotGlobalSearch.State.LOADING) {
                mBoard.set(kind, state);

                if (message != null) {
                    mErrors.put(kind, message);
                }

                render(kind);
            }
        }
    }

    /** A source failed: its own rows show it, the rows of the other sources are not touched */
    private void fail(UtubotGlobalSearch.Source source, Throwable error) {
        if (getView() == null || mBoard == null) {
            return;
        }

        String message = error.getMessage() != null ? error.getMessage() : error.getClass().getSimpleName();

        settleLoading(source, UtubotGlobalSearch.State.ERROR, message);
        sourceDone(source);
    }

    /**
     * The YouTube side answered and held no card (UTB-1250): one row says so, instead of every row going and the screen left blank. An
     * account whose search is refused - a supervised or restricted one - answers this way, and the app cannot tell that from a query with
     * no matches, so the row says what happened and one line of the player log records whether an account was signed in. The note stays
     * for the whole query: a chip chosen after the answer gets it on its own first YouTube row ({@link #placeNothing}).
     */
    private void noteNothing() {
        mYouTubeNothing = true;

        if (UtubotPlayerLog.isEnabled()) {
            UtubotPlayerLog.event("search.empty", "pages=" + mYouTubePages + " cards=0 account="
                    + (MediaServiceManager.instance().getSelectedAccount() != null ? "signed in" : "signed out"));
        }

        if (mBoard.noteRow(UtubotGlobalSearch.Source.YOUTUBE) == null) {
            settleLoading(UtubotGlobalSearch.Source.YOUTUBE, UtubotGlobalSearch.State.EMPTY, null);

            return;
        }

        placeNothing();
        renderSource(UtubotGlobalSearch.Source.YOUTUBE);
    }

    /**
     * The note of a query the YouTube side answered with nothing sits on the first row the chip keeps of it, and the kept rows beside it
     * hold nothing: a chip chosen after the answer shows the note too, and the screen never goes blank (UTB-1250).
     */
    private void placeNothing() {
        UtubotGlobalSearch.Kind note = mBoard.noteKind(UtubotGlobalSearch.Source.YOUTUBE);

        for (UtubotGlobalSearch.Kind kind : mBoard.order()) {
            if (kind.source == UtubotGlobalSearch.Source.YOUTUBE && mBoard.chip().includes(kind)) {
                mBoard.set(kind, kind == note ? UtubotGlobalSearch.State.NOTHING : UtubotGlobalSearch.State.EMPTY);
            }
        }
    }

    private void renderSource(UtubotGlobalSearch.Source source) {
        for (UtubotGlobalSearch.Kind kind : mBoard.order()) {
            if (kind.source == source) {
                render(kind);
            }
        }
    }

    // Rows

    /** Puts the row on screen as it is now (a loading note, the error, its cards), or takes it away when it has no place */
    private void render(UtubotGlobalSearch.Kind kind) {
        List<Video> cards = new ArrayList<>();

        if (mBoard.isShown(kind)) {
            Context context = getContext();

            switch (mBoard.state(kind)) {
                case LOADING:
                    cards.add(UtubotFilmsBrowse.searchNoteCard(UtubotFilmsBrowse.TYPE_SEARCH_LOADING, kind.name(),
                            context.getString(R.string.utubot_search_loading), ""));
                    break;
                case ERROR:
                    cards.add(UtubotFilmsBrowse.searchNoteCard(UtubotFilmsBrowse.TYPE_SEARCH_ERROR, kind.source.name(),
                            context.getString(R.string.utubot_search_failed), UtubotGlobalSearch.reasonOf(mErrors.get(kind))));
                    break;
                case NOTHING:
                    cards.add(UtubotFilmsBrowse.searchNoteCard(UtubotFilmsBrowse.TYPE_SEARCH_NOTHING, kind.source.name(),
                            context.getString(R.string.utubot_search_no_results), context.getString(noResultsSubtitle())));
                    break;
                case READY:
                    List<Video> row = mRows.get(kind) != null ? mRows.get(kind) : Collections.<Video>emptyList();
                    int limit = UtubotGlobalSearch.limit(mBoard.chip());

                    cards.addAll(row.subList(0, Math.min(limit, row.size())));

                    if (row.size() > limit) {
                        UtubotGlobalSearch.Chip more = UtubotGlobalSearch.Chip.moreOf(kind);
                        cards.add(UtubotFilmsBrowse.searchNoteCard(UtubotFilmsBrowse.TYPE_SEARCH_MORE, more.name(),
                                context.getString(R.string.utubot_search_more), context.getString(R.string.utubot_search_more_of, more.label)));
                    }
                    break;
                default:
                    break;
            }
        }

        Log.d(TAG, "search.row kind=%s state=%s cards=%s position=%s chip=%s", kind, mBoard.state(kind), cards.size(), mBoard.positionOf(kind),
                mBoard.chip());

        VideoGroup group = VideoGroup.from(cards, null, mBoard.positionOf(kind));
        group.setId(kind.rowId());
        group.setTitle(kind.title);
        group.setAction(VideoGroup.ACTION_REPLACE);

        for (Video card : cards) {
            card.setGroup(group);
        }

        getView().updateSearch(group);
    }

    /** The note of a query answered with nothing names the account when one is signed in, as the {@code search.empty} log line does (UTB-1250) */
    private int noResultsSubtitle() {
        return MediaServiceManager.instance().getSelectedAccount() != null
                ? R.string.utubot_search_no_results_signed_in
                : R.string.utubot_search_no_results_signed_out;
    }

    /** One press on a chip: the rows narrow to its kind, from what the sources already answered (nothing is fetched again) */
    public void onChipSelected(UtubotGlobalSearch.Chip chip) {
        if (mBoard == null || getView() == null || chip == mChip) {
            return;
        }

        mChip = chip;
        mBoard.setChip(chip);
        UtubotScreenShare.setFilter(chip.label);

        // The YouTube side answered this query with nothing: the note goes to the row this chip keeps (UTB-1250)
        if (mYouTubeNothing) {
            placeNothing();
        }

        // The rows the chip drops go first, so the others find their place
        for (UtubotGlobalSearch.Kind kind : UtubotGlobalSearch.Kind.values()) {
            if (!mBoard.isShown(kind)) {
                render(kind);
            }
        }

        for (UtubotGlobalSearch.Kind kind : mBoard.order()) {
            if (mBoard.isShown(kind)) {
                render(kind);
            }
        }

        getView().showChips(Arrays.asList(UtubotGlobalSearch.Chip.values()), mChip);
    }

    public UtubotGlobalSearch.Chip getChip() {
        return mChip;
    }

    /** A note card of a row was pressed: a failed source tries again, "More" opens its chip, a loading note does nothing */
    public void onSearchNoteClicked(Video card) {
        if (mBoard == null || getView() == null || card.filmCard == null) {
            return;
        }

        if (UtubotFilmsBrowse.TYPE_SEARCH_MORE.equals(card.filmCard.type)) {
            onChipSelected(UtubotGlobalSearch.Chip.valueOf(card.filmCard.id));
        } else if (UtubotFilmsBrowse.TYPE_SEARCH_ERROR.equals(card.filmCard.type)) {
            retry(UtubotGlobalSearch.Source.valueOf(card.filmCard.id));
        }
    }

    private void retry(UtubotGlobalSearch.Source source) {
        for (UtubotGlobalSearch.Kind kind : mBoard.order()) {
            if (kind.source == source) {
                mRows.remove(kind);
                mErrors.remove(kind);
                mBoard.set(kind, UtubotGlobalSearch.State.LOADING);
                render(kind);
            }
        }

        if (source == UtubotGlobalSearch.Source.STREMIO) {
            startFilms(mLastText);
        } else {
            mYouTubeNext.clear();
            mYouTubePages = 0;
            mYouTubeCards = 0;
            mYouTubeNothing = false;
            startYouTube(mLastText);
        }
    }

    // Paging: a chip shows its rows in full, the next page of YouTube's answer fills them

    private void continueYouTube(boolean showLoading) {
        if (RxHelper.isAnyActionRunning(showLoading ? mScrollAction : mPreloadAction) || getView() == null || mYouTubeNext.isEmpty()) {
            return;
        }

        Log.d(TAG, "continueYouTube: start the next page");

        if (showLoading) {
            getView().showProgressBar(true);
        }

        Disposable action = youTubeSource().next(mYouTubeNext.remove(0))
                .observeOn(mFilmsMain)
                .subscribe(
                        page -> {
                            if (getView() != null && mBoard != null) {
                                addYouTubePage(page, true);
                            }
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

    private boolean pagesYouTube(Video item) {
        if (item == null || item.getGroup() == null || UtubotFilmsBrowse.isSearchNote(item) || mBoard == null) {
            return false;
        }

        int index = item.getGroup().getId() - UtubotGlobalSearch.ROW_ID_BASE;
        UtubotGlobalSearch.Kind[] kinds = UtubotGlobalSearch.Kind.values();

        // All shows a few cards per row and "More"; only a chip pages
        return index >= 0 && index < kinds.length && kinds[index].source == UtubotGlobalSearch.Source.YOUTUBE
                && mBoard.chip() != UtubotGlobalSearch.Chip.ALL;
    }

    @Override
    public void onScrollEnd(Video item) {
        if (item == null) {
            Log.e(TAG, "Can't scroll. Video is null.");
            return;
        }

        if (pagesYouTube(item)) {
            continueYouTube(true);
        }
    }

    @Override
    public void onScrollNearEnd(Video item) {
        if (pagesYouTube(item)) {
            continueYouTube(false);
        }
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

    /** For tests: the YouTube side of the one search */
    public void setYouTubeSearchForTest(UtubotYouTubeSearch.Source source) {
        mYouTubeSource = source;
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
        mChip = UtubotGlobalSearch.Chip.ALL;
        UtubotScreenShare.setFilter(mChip.label);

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
        RxHelper.disposeActions(mLoadAction, mScrollAction, mPreloadAction, mFilmsAction, mFilmsScores);
        mRunning.clear();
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
