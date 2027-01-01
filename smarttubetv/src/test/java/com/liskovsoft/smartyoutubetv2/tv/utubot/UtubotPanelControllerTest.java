package com.liskovsoft.smartyoutubetv2.tv.utubot;

import android.app.Activity;
import android.app.Application;
import android.os.Looper;
import android.view.KeyEvent;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.ListView;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.BrowseSection;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsBrowse;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotInboxSection;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.PlaybackPresenter;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxItem;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxKind;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.InboxVideo;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotOpenRequests;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotScreenReporter;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotScreenShare;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotScreenState;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotUiHost;
import com.liskovsoft.smartyoutubetv2.tv.R;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.ConscryptMode;
import org.robolectric.shadows.ShadowLooper;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.TimeUnit;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertSame;
import static org.junit.Assert.assertTrue;

/**
 * The passive panel on a screen with cards: where it shows, when it hides, what Back does. The clock is the looper's.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 33, application = Application.class)
@ConscryptMode(ConscryptMode.Mode.OFF)
public class UtubotPanelControllerTest {
    private static final int DELAY_MS = UtubotSettings.DEFAULT_PANEL_DELAY_MS;
    private Activity mActivity;
    private UtubotPanelController mController;
    private FrameLayout mCards;
    private View mFirstCard;
    private View mSecondCard;
    private View mSidebar;

    /**
     * A screen like the browse ones: a sidebar and the cards, laid out before the window shows
     */
    public static final class ScreenActivity extends Activity {
        View sidebar;
        View firstCard;
        View secondCard;
        FrameLayout cards;

        @Override
        protected void onCreate(android.os.Bundle savedInstanceState) {
            super.onCreate(savedInstanceState);
            FrameLayout screen = new FrameLayout(this);
            sidebar = focusable(this, null);
            firstCard = focusable(this, video("aaaaaaaaaaa", "First"));
            secondCard = focusable(this, video("bbbbbbbbbbb", "Second"));
            cards = new FrameLayout(this);
            cards.addView(firstCard, new FrameLayout.LayoutParams(300, 200));
            cards.addView(secondCard, new FrameLayout.LayoutParams(300, 200));
            screen.addView(sidebar, new FrameLayout.LayoutParams(100, 200));
            screen.addView(cards, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
            setContentView(screen);
        }
    }

    @Before
    public void setUp() {
        ScreenActivity activity = Robolectric.buildActivity(ScreenActivity.class).setup().get();
        mActivity = activity;
        UtubotSettings settings = UtubotSettings.instance(mActivity);
        settings.setUrl("http://127.0.0.1:1");
        settings.setToken("token");
        settings.setSummaryPanelEnabled(true);
        settings.setPanelDelayMs(DELAY_MS);
        mSidebar = activity.sidebar;
        mFirstCard = activity.firstCard;
        mSecondCard = activity.secondCard;
        mCards = activity.cards;
    }

    private static View focusable(Activity activity, Video video) {
        View view = new View(activity);
        view.setFocusable(true);

        if (video != null) {
            view.setTag(R.id.utubot_card_video, video);
            view.setTag(R.id.utubot_screen_video, video);
        }

        return view;
    }

    private static Video video(String id, String title) {
        Video video = new Video();
        video.videoId = id;
        video.title = title;

        return video;
    }

    @Test
    public void aFilmPosterNeverGetsTheGlanceOrSummaryTrigger() {
        Video film = com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsBrowse.card("movie", "tt1", "Farscape", "", "Film", 0f);
        Video youtube = video("abc", "A video");

        assertEquals(null, UtubotPanelController.findVideo(focusable(mActivity, film)));
        assertSame(youtube, UtubotPanelController.findVideo(focusable(mActivity, youtube)));
    }

    @After
    public void tearDown() {
        if (mController != null) {
            mController.onDestroy();
        }
    }

    private void resume() {
        mController = new UtubotPanelController(mActivity);
        mController.onResume();
        idle(0);
    }

    private View focus() {
        return mActivity.getWindow().getDecorView().findFocus();
    }

    private static void idle(long ms) {
        ShadowLooper.idleMainLooper(ms, TimeUnit.MILLISECONDS);
    }

    private UtubotPanelView panel() {
        ViewGroup content = mActivity.findViewById(android.R.id.content);

        for (int i = 0; i < content.getChildCount(); i++) {
            if (content.getChildAt(i) instanceof UtubotPanelView) {
                return (UtubotPanelView) content.getChildAt(i);
            }
        }

        throw new AssertionError("no panel in the content");
    }

    private static KeyEvent down(int key) {
        return new KeyEvent(KeyEvent.ACTION_DOWN, key);
    }

    private static KeyEvent up(int key) {
        return new KeyEvent(KeyEvent.ACTION_UP, key);
    }

    @Test
    public void aCardThatKeepsTheFocusBringsThePanelWithItsTitleAtOnce() {
        resume();
        assertNotNull(panel());
        assertEquals(View.GONE, panel().getVisibility());

        mFirstCard.requestFocus();
        idle(0);

        assertEquals(View.VISIBLE, panel().getVisibility());
        assertSame(mFirstCard, focus());
    }

    @Test
    public void theScreenShareGetsTheFocusedCardAndEveryCardOnScreen() {
        resume();
        mFirstCard.requestFocus();
        idle(0);

        UtubotScreenReporter.Snapshot snapshot = UtubotScreenShare.snapshot();
        assertEquals("aaaaaaaaaaa", snapshot.focused.videoId);
        List<String> ids = new ArrayList<>();
        for (UtubotScreenState.Card card : snapshot.visible) {
            ids.add(card.videoId);
        }
        assertTrue(ids.contains("aaaaaaaaaaa"));
        assertTrue(ids.contains("bbbbbbbbbbb"));
    }

    @Test
    public void aFocusedFilmPosterIsReportedAsTheFocusedCardAndInItsRow() {
        Video film = UtubotFilmsBrowse.card("movie", "tt0111161", "Shawshank", "", "Film", 0f);
        film.videoId = null;
        VideoGroup films = new VideoGroup();
        films.setTitle("Popular - Movies");
        film.setGroup(films);
        View poster = focusable(mActivity, film);
        mCards.addView(poster, new FrameLayout.LayoutParams(300, 200));
        resume();
        poster.requestFocus();
        idle(0);

        UtubotScreenReporter.Snapshot snapshot = UtubotScreenShare.snapshot();

        assertEquals(UtubotScreenState.KIND_MOVIE, snapshot.focused.kind);
        assertEquals("tt0111161", snapshot.focused.videoId);
        UtubotScreenState.Row row = null;

        for (UtubotScreenState.Row candidate : snapshot.extras.rows) {
            if ("Popular - Movies".equals(candidate.title)) {
                row = candidate;
            }
        }

        assertNotNull(row);
        assertTrue(row.focused);
        assertEquals("tt0111161", row.cards.get(0).videoId);
    }

    @Test
    public void theRowsOnScreenKeepTheirCardsTitlesAndTheFocusedRow() {
        VideoGroup films = new VideoGroup();
        films.setTitle("Popular - Movies");
        VideoGroup clips = new VideoGroup();
        clips.setTitle("Popular - Series");
        Video poster = UtubotFilmsBrowse.card("movie", "tt0111161", "Shawshank", "", "Film", 0f);
        poster.setGroup(films);
        Video clip = video("aaaaaaaaaaa", "Clip");
        clip.setGroup(clips);
        Video other = video("bbbbbbbbbbb", "Other");
        other.setGroup(clips);
        List<Video> visible = new ArrayList<>();
        visible.add(poster);
        visible.add(clip);
        visible.add(other);

        List<UtubotScreenState.Row> rows = UtubotPanelController.rowsOf(visible, other);

        assertEquals(2, rows.size());
        assertEquals("Popular - Movies", rows.get(0).title);
        assertEquals(UtubotScreenState.KIND_MOVIE, rows.get(0).cards.get(0).kind);
        assertEquals("tt0111161", rows.get(0).cards.get(0).videoId);
        assertFalse(rows.get(0).focused);
        assertEquals("Popular - Series", rows.get(1).title);
        assertEquals(2, rows.get(1).cards.size());
        assertTrue(rows.get(1).focused);
    }

    @Test
    public void aCardWithNoRowIsARowOfItsOwn() {
        List<Video> visible = new ArrayList<>();
        visible.add(video("aaaaaaaaaaa", "Loose"));

        List<UtubotScreenState.Row> rows = UtubotPanelController.rowsOf(visible, null);

        assertEquals(1, rows.size());
        assertTrue(rows.get(0).title.isEmpty());
        assertFalse(rows.get(0).focused);
    }

    @Test
    public void theSummaryTagStillIgnoresFilmPosters() {
        Video film = UtubotFilmsBrowse.card("movie", "tt0111161", "Shawshank", "", "Film", 0f);
        View poster = focusable(mActivity, null);
        poster.setTag(R.id.utubot_screen_video, film);

        assertEquals(null, UtubotPanelController.findVideo(poster));
        assertSame(film, UtubotPanelController.findScreenVideo(poster));
    }

    @Test
    public void aScreenWithNoCardsReportsNoRowsAndNoSection() {
        resume();
        mFirstCard.requestFocus();
        idle(0);
        assertFalse("the cards on screen give a row", UtubotScreenShare.snapshot().extras.rows.isEmpty());

        // A card that leaves the screen takes the focus with it, and the report of the next focus sees the row gone
        mCards.removeView(mFirstCard);
        mSecondCard.requestFocus();
        idle(0);
        mCards.removeView(mSecondCard);
        idle(0);

        UtubotScreenReporter.Snapshot snapshot = UtubotScreenShare.snapshot();

        assertTrue(snapshot.extras.rows.isEmpty());
        assertEquals(null, snapshot.extras.section);
    }

    @Test
    public void theSectionIsTheOneOfTheFirstCardsRow() {
        resume();
        BrowseSection films = new BrowseSection(28, "Films", BrowseSection.TYPE_GRID, 0);
        Video card = video("ccccccccccc", "Poster");
        VideoGroup.from(Collections.singletonList(card), films);
        View poster = focusable(mActivity, card);
        mCards.addView(poster, new FrameLayout.LayoutParams(300, 200));
        poster.requestFocus();
        idle(0);

        UtubotScreenState.Section section = UtubotScreenShare.snapshot().extras.section;

        assertNotNull(section);
        assertEquals(28, section.id);
        assertEquals("Films", section.label);
    }

    @Test
    public void theFirstBackHidesThePanelAndKeepsTheFocusOnTheCard() {
        resume();
        mFirstCard.requestFocus();
        idle(DELAY_MS + 100);
        assertEquals(View.VISIBLE, panel().getVisibility());

        boolean used = mController.dispatchKeyEvent(down(KeyEvent.KEYCODE_BACK));

        assertTrue(used);
        assertEquals(View.GONE, panel().getVisibility());
        assertSame(mFirstCard, focus());
        assertTrue("the release of the used press is swallowed too", mController.dispatchKeyEvent(up(KeyEvent.KEYCODE_BACK)));
    }

    @Test
    public void theNextBackIsTheAppsOwn() {
        resume();
        mFirstCard.requestFocus();
        idle(DELAY_MS + 100);
        mController.dispatchKeyEvent(down(KeyEvent.KEYCODE_BACK));
        mController.dispatchKeyEvent(up(KeyEvent.KEYCODE_BACK));

        assertFalse(mController.dispatchKeyEvent(down(KeyEvent.KEYCODE_BACK)));
        assertFalse(mController.dispatchKeyEvent(up(KeyEvent.KEYCODE_BACK)));
        assertSame(mFirstCard, focus());
    }

    @Test
    public void backWithoutAPanelIsTheAppsOwn() {
        resume();
        mFirstCard.requestFocus();
        idle(0);
        mController.dispatchKeyEvent(down(KeyEvent.KEYCODE_BACK));
        mController.dispatchKeyEvent(up(KeyEvent.KEYCODE_BACK));

        // The panel mode stays on: the next card that keeps the focus brings the panel again
        mSecondCard.requestFocus();
        idle(0);
        assertEquals(View.VISIBLE, panel().getVisibility());
        assertTrue(UtubotSettings.instance(mActivity).isSummaryPanelEnabled());
    }

    @Test
    public void focusOnTheSidebarHidesThePanel() {
        resume();
        mFirstCard.requestFocus();
        idle(DELAY_MS + 100);

        mSidebar.requestFocus();
        idle(0);

        assertEquals(View.GONE, panel().getVisibility());
    }

    @Test
    public void aCardThatLeavesTheScreenHidesThePanel() {
        resume();
        mFirstCard.requestFocus();
        idle(DELAY_MS + 100);
        assertEquals(View.VISIBLE, panel().getVisibility());

        mCards.removeView(mFirstCard);
        idle(0);

        assertEquals(View.GONE, panel().getVisibility());
    }

    @Test
    public void thePanelGoesWhenTheScreenPauses() {
        resume();
        mFirstCard.requestFocus();
        idle(DELAY_MS + 100);

        mController.onPause();

        assertEquals(View.GONE, panel().getVisibility());
    }

    @Test
    public void turningThePanelModeOffHidesIt() {
        resume();
        mFirstCard.requestFocus();
        idle(DELAY_MS + 100);

        UtubotSettings.instance(mActivity).setSummaryPanelEnabled(false);
        idle(0);

        assertEquals(View.GONE, panel().getVisibility());
    }

    @Test
    public void theInfoKeyOpensTheSummaryViewAndBackClosesItWithTheFocusOnTheSameCard() {
        resume();
        mSecondCard.requestFocus();
        idle(DELAY_MS + 100);
        assertEquals(View.VISIBLE, panel().getVisibility());

        assertTrue(mController.dispatchKeyEvent(down(KeyEvent.KEYCODE_INFO)));
        mController.dispatchKeyEvent(up(KeyEvent.KEYCODE_INFO));
        idle(0);

        assertEquals("the panel stays out of the view's way", View.GONE, panel().getVisibility());

        assertTrue(mController.dispatchKeyEvent(down(KeyEvent.KEYCODE_BACK)));
        mController.dispatchKeyEvent(up(KeyEvent.KEYCODE_BACK));
        idle(0);

        assertSame(mSecondCard, focus());
    }

    @Test
    public void theTouchControlOnTheCardOpensTheSummaryViewLikeTheInfoKey() {
        resume();
        mFirstCard.requestFocus();
        idle(DELAY_MS + 100);

        // A touch device has no Info key: the u·tubot symbol on the card posts the same request as the menu's summary item
        if (UtubotUiHost.canOpen()) {
            UtubotUiHost.request(UtubotOpenRequests.Kind.SUMMARY, video("aaaaaaaaaaa", "First"));
        }
        idle(0);

        assertEquals("the control opens the view over the screen", View.VISIBLE, overlay().getVisibility());
        assertTrue("the view has the focus once it is open", overlay().hasFocus());

        // Back closes it and the focus returns to the card
        assertTrue(mController.dispatchKeyEvent(down(KeyEvent.KEYCODE_BACK)));
        idle(0);
        assertSame(mFirstCard, focus());
    }

    @Test
    public void thePanelComesBackForTheCardAfterTheSummaryViewClosed() {
        resume();
        mSecondCard.requestFocus();
        idle(DELAY_MS + 100);
        mController.dispatchKeyEvent(down(KeyEvent.KEYCODE_INFO));
        mController.dispatchKeyEvent(up(KeyEvent.KEYCODE_INFO));
        idle(0);

        mController.dispatchKeyEvent(down(KeyEvent.KEYCODE_BACK));
        mController.dispatchKeyEvent(up(KeyEvent.KEYCODE_BACK));
        idle(DELAY_MS + 100);

        assertEquals(View.VISIBLE, panel().getVisibility());
        assertSame(mSecondCard, focus());
    }

    /**
     * An Inbox list of summary tiles on one group, newest first, as the Inbox section builds it
     */
    private static List<Video> inboxTiles() {
        List<Video> tiles = new ArrayList<>();
        tiles.add(inboxTile(3, "ccccccccccc"));
        tiles.add(inboxTile(2, "bbbbbbbbbbb"));
        tiles.add(inboxTile(1, "aaaaaaaaaaa"));
        VideoGroup.from(tiles);

        return tiles;
    }

    private static Video inboxTile(long id, String videoId) {
        Video video = video(videoId, "Result " + id);
        video.inboxId = id;
        video.inboxKind = InboxKind.SUMMARY;

        return video;
    }

    /**
     * Opens the Inbox result as the Inbox section does: a request posted for the summary view
     */
    private void openInboxResult(Video tile) {
        UtubotUiHost.request(UtubotOpenRequests.Kind.SUMMARY, tile);
        idle(0);
        assertSame(tile, mController.overlayVideo());
    }

    @Test
    public void stepKeysMoveToTheNeighbourOnlyWhileAnInboxResultIsOpen() {
        resume();
        List<Video> tiles = inboxTiles();

        assertFalse("no view is up: the key is the app's", mController.dispatchKeyEvent(down(KeyEvent.KEYCODE_MEDIA_NEXT)));

        openInboxResult(tiles.get(0));

        assertTrue(mController.dispatchKeyEvent(down(KeyEvent.KEYCODE_MEDIA_NEXT)));
        mController.dispatchKeyEvent(up(KeyEvent.KEYCODE_MEDIA_NEXT));
        idle(0);
        assertSame(tiles.get(1), mController.overlayVideo());

        assertTrue(mController.dispatchKeyEvent(down(KeyEvent.KEYCODE_CHANNEL_UP)));
        mController.dispatchKeyEvent(up(KeyEvent.KEYCODE_CHANNEL_UP));
        idle(0);
        assertSame(tiles.get(0), mController.overlayVideo());
    }

    @Test
    public void theHintSaysToMoveBetweenResultsWhileAnInboxResultWithANeighbourIsOpen() {
        resume();
        List<Video> tiles = inboxTiles();

        openInboxResult(tiles.get(0));

        assertEquals(mActivity.getString(R.string.utubot_inbox_nav_hint), overlay().hintText());
    }

    @Test
    public void theHintStaysTheViewsOwnForAnInboxResultWithoutANeighbour() {
        resume();

        openInboxResult(inboxTile(1, "aaaaaaaaaaa"));

        assertEquals(mActivity.getString(R.string.utubot_view_hint), overlay().hintText());
    }

    @Test
    public void theMoveStopsAtTheEndsAndTheKeyGoesOn() {
        resume();
        List<Video> tiles = inboxTiles();
        openInboxResult(tiles.get(0));

        assertFalse("the newest result has no previous", mController.dispatchKeyEvent(down(KeyEvent.KEYCODE_MEDIA_PREVIOUS)));
        assertSame(tiles.get(0), mController.overlayVideo());

        openInboxResult(tiles.get(2));

        assertFalse("the oldest result has no next", mController.dispatchKeyEvent(down(KeyEvent.KEYCODE_MEDIA_NEXT)));
        assertSame(tiles.get(2), mController.overlayVideo());
    }

    @Test
    public void aNormalResultDoesNotRouteStepKeys() {
        resume();
        Video card = video("ddddddddddd", "Plain");
        openInboxResult(card);

        assertFalse(mController.dispatchKeyEvent(down(KeyEvent.KEYCODE_MEDIA_NEXT)));
    }

    @Test
    public void theTilesStayOrderedWhenTheGroupIsGoneAfterOpening() {
        resume();
        List<Video> tiles = inboxTiles();
        openInboxResult(tiles.get(0));

        // A refresh drops the group the tiles belonged to while the view is still open
        for (Video tile : tiles) {
            tile.setGroup(null);
        }

        assertTrue(mController.dispatchKeyEvent(down(KeyEvent.KEYCODE_MEDIA_NEXT)));
        idle(0);
        assertSame(tiles.get(1), mController.overlayVideo());
    }

    /**
     * Grouped tiles of summary, cut and research results on one group, newest first, as the grouped Inbox builds them
     */
    private static List<Video> groupedInboxTiles() {
        List<Video> tiles = new ArrayList<>();
        tiles.add(groupedTile("ccccccccccc", groupedItem(30, InboxKind.SUMMARY, "ccccccccccc"), groupedItem(31, InboxKind.SUMMARY, "ccccccccccc")));
        tiles.add(groupedTile("bbbbbbbbbbb", groupedItem(20, InboxKind.CUT, "bbbbbbbbbbb"), groupedItem(21, InboxKind.SUMMARY, "bbbbbbbbbbb")));
        tiles.add(groupedTile("aaaaaaaaaaa", groupedItem(10, InboxKind.RESEARCH, "aaaaaaaaaaa"), groupedItem(11, InboxKind.SUMMARY, "aaaaaaaaaaa")));
        VideoGroup.from(tiles);

        return tiles;
    }

    private static Video groupedTile(String videoId, InboxItem primary, InboxItem... rest) {
        List<InboxItem> results = new ArrayList<>();
        results.add(primary);
        results.addAll(Arrays.asList(rest));

        InboxVideo tile = new InboxVideo();
        tile.videoId = videoId;
        tile.results = results;

        Video video = video(videoId, "Result " + primary.id);
        video.inboxVideo = tile;
        video.inboxKind = primary.kind;
        video.inboxId = primary.id;

        return video;
    }

    private static InboxItem groupedItem(long id, String kind, String videoId) {
        InboxItem item = new InboxItem();
        item.id = id;
        item.kind = kind;
        item.videoId = videoId;
        item.resultId = kind.equals(InboxKind.RESEARCH) ? "en" : "kw-x";
        return item;
    }

    /**
     * One grouped tile with five results of one video, deliberate results first as the backend sends them
     */
    private static Video fiveResultTile() {
        InboxItem cut = groupedItem(10, InboxKind.CUT, "aaaaaaaaaaa");
        cut.label = "Only the demo";
        cut.lengthS = 302;
        InboxItem research = groupedItem(11, InboxKind.RESEARCH, "aaaaaaaaaaa");
        research.resultId = "en";
        InboxItem captions = groupedItem(12, InboxKind.CAPTIONS, "aaaaaaaaaaa");
        captions.resultId = "de";
        InboxItem summary = groupedItem(13, InboxKind.SUMMARY, "aaaaaaaaaaa");
        summary.label = "TL;DR";
        summary.promptKey = "builtin/tldr";
        InboxItem otherSummary = groupedItem(14, InboxKind.SUMMARY, "aaaaaaaaaaa");
        otherSummary.label = "Key takeaways";
        otherSummary.promptKey = "builtin/takeaways";
        List<InboxItem> results = Arrays.asList(cut, research, captions, summary, otherSummary);

        InboxVideo inboxVideo = new InboxVideo();
        inboxVideo.videoId = "aaaaaaaaaaa";
        inboxVideo.title = "A video";
        inboxVideo.results = results;

        Video video = video("aaaaaaaaaaa", "A video");
        video.inboxVideo = inboxVideo;
        video.inboxKind = cut.kind;
        video.inboxId = cut.id;
        VideoGroup.from(Collections.singletonList(video));

        return video;
    }

    private static ListView inboxList(UtubotSummaryOverlay overlay) {
        return (ListView) overlay.findViewById(R.id.utubot_overlay_list);
    }

    @Test
    public void openingAGroupedTileListsItsFiveResultsInTheSidePanel() {
        resume();
        Video tile = fiveResultTile();

        UtubotUiHost.request(UtubotOpenRequests.Kind.INBOX, tile);
        idle(0);

        assertTrue("the side panel stays open", overlay().isOpen());
        assertTrue("the panel lists results, not prompts", overlay().isInbox());
        assertSame(tile, mController.overlayVideo());
        ListView list = inboxList(overlay());
        assertEquals(5, list.getAdapter().getCount());
        List<String> labels = new ArrayList<>();
        for (int i = 0; i < list.getAdapter().getCount(); i++) {
            labels.add((String) list.getAdapter().getItem(i));
        }
        List<String> expected = new ArrayList<>();
        for (InboxItem item : tile.inboxVideo.results) {
            expected.add(UtubotInboxSection.resultLabel(mActivity, item));
        }
        assertEquals(expected, labels);
        assertEquals("Director's cut \u00b7 Only the demo \u00b7 5:02", labels.get(0));
        assertEquals("Summary \u00b7 TL;DR", labels.get(3));
    }

    @Test
    public void choosingASummaryResultFromTheSidePanelOpensThatResult() {
        resume();
        Video tile = fiveResultTile();

        UtubotUiHost.request(UtubotOpenRequests.Kind.INBOX, tile);
        idle(0);
        assertTrue("the third item is the summary with prompt builtin/tldr", inboxList(overlay()).performItemClick(null, 3, 3));
        idle(0);

        assertFalse("the result list is replaced by the summary view", overlay().isInbox());
        assertTrue(overlay().isOpen());
        assertSame(tile, mController.overlayVideo());
        assertEquals("builtin/tldr", mController.overlayPromptKey());
    }

    @Test
    public void choosingACutResultFromTheSidePanelClosesItAndOpensTheVideo() {
        resume();
        Video tile = fiveResultTile();

        UtubotUiHost.request(UtubotOpenRequests.Kind.INBOX, tile);
        idle(0);
        assertTrue(inboxList(overlay()).performItemClick(null, 0, 0));
        idle(0);

        assertFalse("the panel closes for a cut result", overlay().isOpen());
        assertSame("the chosen tile plays", tile, PlaybackPresenter.instance(mActivity).getVideo());
    }

    @Test
    public void stepKeysToAGroupedCutTileCloseTheViewAndOpenTheVideoNotItsPanel() {
        resume();
        List<Video> tiles = groupedInboxTiles();
        openInboxResult(tiles.get(0));

        assertTrue("the next key moves to the grouped cut tile", mController.dispatchKeyEvent(down(KeyEvent.KEYCODE_MEDIA_NEXT)));
        mController.dispatchKeyEvent(up(KeyEvent.KEYCODE_MEDIA_NEXT));
        idle(0);

        assertFalse("the view closes for a cut result", overlay().isOpen());
        assertNull("the side panel is not requested for a grouped tile landed on by a step key", UtubotUiHost.take());
        assertSame("the landed tile's cut plays", tiles.get(1), PlaybackPresenter.instance(mActivity).getVideo());
    }

    @Test
    public void stepKeysToAGroupedResearchTileShowItsAnswerWithoutItsPanel() {
        resume();
        List<Video> tiles = groupedInboxTiles();
        openInboxResult(tiles.get(1));

        assertTrue("the next key moves to the grouped research tile", mController.dispatchKeyEvent(down(KeyEvent.KEYCODE_MEDIA_NEXT)));
        mController.dispatchKeyEvent(up(KeyEvent.KEYCODE_MEDIA_NEXT));
        idle(0);

        assertTrue("the answer stays open", overlay().isOpen());
        assertSame(tiles.get(2), mController.overlayVideo());
        assertNull("the side panel is not requested for a grouped tile landed on by a step key", UtubotUiHost.take());
    }

    @Test
    public void aSummaryRequestForAGroupedTileShowsItsPrimaryPromptKey() {
        resume();
        InboxItem summary = groupedItem(20, InboxKind.SUMMARY, "bbbbbbbbbbb");
        summary.promptKey = "builtin/takeaways";
        Video tile = groupedTile("bbbbbbbbbbb", summary);
        VideoGroup.from(Collections.singletonList(tile));

        UtubotUiHost.request(UtubotOpenRequests.Kind.SUMMARY, tile, UtubotInboxSection.primaryResult(tile));
        idle(0);

        assertSame(tile, mController.overlayVideo());
        assertEquals("builtin/takeaways", mController.overlayPromptKey());
    }

    @Test
    public void stepKeysToAGroupedSummaryTileShowItsPrimaryPromptKey() {
        resume();
        List<Video> tiles = new ArrayList<>();
        tiles.add(groupedTile("ccccccccccc", groupedItem(30, InboxKind.CUT, "ccccccccccc")));
        InboxItem summary = groupedItem(20, InboxKind.SUMMARY, "bbbbbbbbbbb");
        summary.promptKey = "builtin/takeaways";
        tiles.add(groupedTile("bbbbbbbbbbb", summary));
        VideoGroup.from(tiles);

        openInboxResult(tiles.get(0));

        assertTrue("the next key moves to the grouped summary tile", mController.dispatchKeyEvent(down(KeyEvent.KEYCODE_MEDIA_NEXT)));
        mController.dispatchKeyEvent(up(KeyEvent.KEYCODE_MEDIA_NEXT));
        idle(0);

        assertSame(tiles.get(1), mController.overlayVideo());
        assertEquals("builtin/takeaways", mController.overlayPromptKey());
    }

    @Test
    public void theHintSaysToMoveBetweenVideosForGroupedInboxTiles() {
        resume();
        List<Video> tiles = groupedInboxTiles();
        openInboxResult(tiles.get(0));

        assertEquals("Next or previous: move between videos", overlay().hintText());
    }

    @Test
    public void stepKeysStopAtTheEndsForGroupedInboxTiles() {
        resume();
        List<Video> tiles = groupedInboxTiles();
        openInboxResult(tiles.get(0));

        assertFalse("the newest tile has no previous", mController.dispatchKeyEvent(down(KeyEvent.KEYCODE_MEDIA_PREVIOUS)));
        assertSame(tiles.get(0), mController.overlayVideo());

        openInboxResult(tiles.get(2));

        assertFalse("the oldest tile has no next", mController.dispatchKeyEvent(down(KeyEvent.KEYCODE_MEDIA_NEXT)));
        assertSame(tiles.get(2), mController.overlayVideo());
    }

    private UtubotSummaryOverlay overlay() {
        ViewGroup content = mActivity.findViewById(android.R.id.content);

        for (int i = 0; i < content.getChildCount(); i++) {
            if (content.getChildAt(i) instanceof UtubotSummaryOverlay) {
                return (UtubotSummaryOverlay) content.getChildAt(i);
            }
        }

        throw new AssertionError("no overlay in the content");
    }

    private void openTheSummaryViewOn(View card) {
        card.requestFocus();
        idle(DELAY_MS + 100);
        assertTrue(mController.dispatchKeyEvent(down(KeyEvent.KEYCODE_INFO)));
        mController.dispatchKeyEvent(up(KeyEvent.KEYCODE_INFO));
        idle(0);
        assertTrue(overlay().isOpen());
        assertTrue("the view has the focus once it is open", overlay().hasFocus());
    }

    /**
     * The grid took the focus back (a reload, the framework's own refocusing) and the post that brings it to the view is still queued
     */
    private void theGridTakesTheFocusBack(View card) {
        card.requestFocus();
        assertSame(card, focus());
        assertFalse(overlay().hasFocus());
    }

    @Test
    public void okWhileTheGridHasTheFocusBringsItBackToTheViewInsteadOfActivatingTheCard() {
        resume();
        int[] clicks = {0};
        mFirstCard.setOnClickListener(view -> clicks[0]++);
        openTheSummaryViewOn(mFirstCard);

        for (int key : new int[]{KeyEvent.KEYCODE_DPAD_CENTER, KeyEvent.KEYCODE_ENTER, KeyEvent.KEYCODE_NUMPAD_ENTER}) {
            theGridTakesTheFocusBack(mFirstCard);

            assertTrue("the press is used here, it never reaches the card", mController.dispatchKeyEvent(down(key)));
            assertTrue("the view has the focus again", overlay().hasFocus());
            assertTrue("the release of the used press is swallowed too", mController.dispatchKeyEvent(up(key)));
        }

        assertEquals(0, clicks[0]);
        assertTrue(overlay().isOpen());
    }

    @Test
    public void theDpadWhileTheGridHasTheFocusBringsItBackToTheView() {
        resume();
        openTheSummaryViewOn(mFirstCard);
        theGridTakesTheFocusBack(mFirstCard);

        assertTrue(mController.dispatchKeyEvent(down(KeyEvent.KEYCODE_DPAD_RIGHT)));
        assertTrue(overlay().hasFocus());
    }

    @Test
    public void okInTheViewIsTheViewsOwn() {
        resume();
        openTheSummaryViewOn(mFirstCard);

        assertFalse("with the focus in the view the key goes on to the view's own widgets", mController.dispatchKeyEvent(down(KeyEvent.KEYCODE_DPAD_CENTER)));
    }

    @Test
    public void okOnACardWithoutTheViewIsTheAppsOwn() {
        resume();
        mFirstCard.requestFocus();
        idle(DELAY_MS + 100);

        assertFalse(mController.dispatchKeyEvent(down(KeyEvent.KEYCODE_DPAD_CENTER)));
        assertFalse(mController.dispatchKeyEvent(up(KeyEvent.KEYCODE_DPAD_CENTER)));
    }

    @Test
    public void theInfoKeyOnTheSidebarDoesNothing() {
        resume();
        mSidebar.requestFocus();
        idle(0);

        assertFalse(mController.dispatchKeyEvent(down(KeyEvent.KEYCODE_INFO)));
    }

    @Test
    public void theLooperIsTheMainOne() {
        assertEquals(Looper.getMainLooper(), Looper.myLooper());
    }
}
