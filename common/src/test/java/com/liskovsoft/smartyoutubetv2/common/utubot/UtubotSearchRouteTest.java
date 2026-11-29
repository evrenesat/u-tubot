package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.app.models.search.MediaServiceSearchTagProvider;
import com.liskovsoft.smartyoutubetv2.common.app.models.search.vineyard.Tag;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.VideoGroup;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.SearchPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.views.SearchView;
import com.liskovsoft.smartyoutubetv2.common.prefs.SearchData;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.Robolectric;
import org.robolectric.annotation.Config;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotSearchRouteTest {
    @Test
    public void filmsSearchesFilmsAndEverySectionElseSearchesYouTube() {
        assertEquals(UtubotSearchRoute.Target.FILMS, UtubotSearchRoute.forSection(UtubotFilmsSection.ID, true));
        assertEquals(UtubotSearchRoute.Target.YOUTUBE, UtubotSearchRoute.forSection(UtubotFilmsSection.ID, false));

        for (int section = 0; section < UtubotFilmsSection.ID; section++) {
            assertEquals(UtubotSearchRoute.Target.YOUTUBE, UtubotSearchRoute.forSection(section, true));
        }

        assertEquals(UtubotSearchRoute.Target.YOUTUBE, UtubotSearchRoute.forSection(-1, true));
    }

    @Test
    public void everyEntryFollowsTheSectionOnTheBrowseScreenAndIsYouTubeElsewhere() {
        for (UtubotSearchRoute.Entry entry : UtubotSearchRoute.Entry.values()) {
            assertEquals(entry.name(), UtubotSearchRoute.Target.FILMS, UtubotSearchRoute.forEntry(entry, true, UtubotFilmsSection.ID, true));
            assertEquals(entry.name(), UtubotSearchRoute.Target.YOUTUBE, UtubotSearchRoute.forEntry(entry, true, 0, true));
            assertEquals(entry.name(), UtubotSearchRoute.Target.YOUTUBE, UtubotSearchRoute.forEntry(entry, false, UtubotFilmsSection.ID, true));
            assertEquals(entry.name(), UtubotSearchRoute.Target.YOUTUBE, UtubotSearchRoute.forEntry(entry, true, UtubotFilmsSection.ID, false));
        }
    }

    @Test
    public void theLogLineNamesTheEntryTheModeAndTheSection() {
        assertEquals("entry=SEARCH_KEY mode=FILMS section=" + UtubotFilmsSection.ID + " voice=false",
                UtubotSearchRoute.describe(UtubotSearchRoute.Entry.SEARCH_KEY, UtubotSearchRoute.Target.FILMS, UtubotFilmsSection.ID, false));
    }

    @Test
    public void filmsModeNeverAsksYouTubeForSuggestions() {
        int[] answers = {0};
        new com.liskovsoft.smartyoutubetv2.common.app.models.search.MediaServiceSearchTagProvider(false, () -> true)
                .search("harbour", results -> answers[0]++);

        assertEquals(1, answers[0]);
    }

    @Test
    public void theFocusStaysOnTheMicWhileRecordingAndTheKeyboardStaysShut() {
        assertEquals(UtubotSearchFocus.Target.MIC, UtubotSearchFocus.whenScreenOpens(true));
        assertEquals(UtubotSearchFocus.Target.FIELD, UtubotSearchFocus.whenScreenOpens(false));
        assertEquals(UtubotSearchFocus.Target.MIC, UtubotSearchFocus.whenRecordingStarts());
        assertFalse(UtubotSearchFocus.keyboardAllowed(UtubotSearchFocus.Target.MIC, true));
        assertFalse(UtubotSearchFocus.keyboardAllowed(UtubotSearchFocus.Target.FIELD, true));
        assertEquals(UtubotSearchFocus.Target.FIELD, UtubotSearchFocus.whenRecordingEnds(null));
        assertTrue(UtubotSearchFocus.keyboardAllowed(UtubotSearchFocus.whenRecordingEnds(null), false));
    }

    @Test
    public void ourOwnEngineListensWithoutThePlatformSpeechService() {
        assertTrue(UtubotSearchRoute.canListen(SearchData.SPEECH_RECOGNIZER_UTUBOT, false));
        assertFalse(UtubotSearchRoute.canListen(SearchData.SPEECH_RECOGNIZER_SYSTEM, false));
        assertTrue(UtubotSearchRoute.canListen(SearchData.SPEECH_RECOGNIZER_SYSTEM, true));
    }

    @Test
    public void aMicPressStartsOneRecordingOnTheSearchScreenAndATypedSearchStartsNone() {
        CountingView view = Robolectric.buildActivity(CountingView.class).setup().get();
        SearchPresenter presenter = SearchPresenter.instance(view);
        presenter.setView(view);
        presenter.onViewHidden();

        presenter.startVoice();
        assertEquals("the recording waits for the screen to be shown", 0, view.voiceStarts);
        presenter.onViewShown();

        assertEquals(1, view.voiceStarts);
        assertEquals(0, view.searches);

        presenter.onFinish();
        presenter.startSearch(null);

        assertEquals(1, view.voiceStarts);
        assertEquals(1, view.searches);
    }

    public static class CountingView extends android.app.Activity implements SearchView {
        int voiceStarts;
        int searches;

        @Override public void updateSearch(VideoGroup group) { }
        @Override public void clearSearch() { }
        @Override public void clearSearchTags() { }
        @Override public void removeSearchTag(Tag tag) { }
        @Override public void setTagsProvider(MediaServiceSearchTagProvider provider) { }
        @Override public void showProgressBar(boolean show) { }
        @Override public void startSearch(String searchText) { searches++; }
        @Override public String getSearchText() { return null; }
        @Override public void startVoiceRecognition() { voiceStarts++; }
        @Override public void finishReally() { }
    }
}
