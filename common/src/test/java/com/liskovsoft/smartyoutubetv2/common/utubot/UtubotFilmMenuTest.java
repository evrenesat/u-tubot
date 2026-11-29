package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.app.Application;
import android.content.Context;


import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.util.ArrayList;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 33, application = Application.class)
public class UtubotFilmMenuTest {
    private final Context mContext = RuntimeEnvironment.getApplication();

    private List<String> labels(Video card) {
        List<String> labels = new ArrayList<>();

        for (UtubotFilmMenu.Entry entry : UtubotFilmMenu.entries(mContext, card, null)) {
            labels.add(entry.label);
        }

        return labels;
    }

    @Test
    public void aFilmPosterHasNoYouTubeFeatures() {
        assertFalse(UtubotFilmCard.hasYouTubeFeatures(UtubotFilmsBrowse.card("movie", "tt1", "Farscape", "", "Film", 0f)));
        assertFalse(UtubotFilmCard.hasYouTubeFeatures(UtubotFilmsBrowse.searchCard(mContext)));
        assertFalse(UtubotFilmCard.hasYouTubeFeatures(null));
        Video video = new Video();
        video.videoId = "abc";
        assertTrue(UtubotFilmCard.hasYouTubeFeatures(video));
    }

    @Test
    public void aFilmMenuHasDetailsRemoveMarkWatchedAndTheToggles() {
        assertEquals(java.util.Arrays.asList("Details", "Remove from Continue watching", "Mark watched", "Add to Want to watch", "Like", "Dislike"),
                labels(UtubotFilmsBrowse.card("movie", "tt1", "Farscape", "", "Film", 0f)));
    }

    @Test
    public void aSeriesCannotBeMarkedWatchedAsAWhole() {
        assertEquals(java.util.Arrays.asList("Details", "Remove from Continue watching", "Add to Want to watch", "Like", "Dislike"),
                labels(UtubotFilmsBrowse.card("series", "tt2", "Farscape", "", "Series", 0f)));
    }

    @Test
    public void theSearchTileHasNoMenu() {
        assertTrue(labels(UtubotFilmsBrowse.searchCard(mContext)).isEmpty());
    }

    @Test
    public void markWatchedLeavesContinueWatchingAndRemoveHidesTheTitle() {
        UtubotFilmsProgress progress = new UtubotFilmsProgress(mContext);
        progress.save("tt1", "movie", "tt1", "One", "", 0, 0, 600_000, 6_000_000, 1_000);
        progress.save("tt3", "movie", "tt3", "Three", "", 0, 0, 600_000, 6_000_000, 1_000);
        assertEquals(2, progress.continueRow(2_000).size());

        UtubotFilmMenu.entries(mContext, UtubotFilmsBrowse.card("movie", "tt1", "One", "", "", 0f), null).get(2).action.run();
        assertTrue(progress.isWatched("tt1"));
        assertEquals(1, progress.continueRow(2_000).size());

        UtubotFilmMenu.entries(mContext, UtubotFilmsBrowse.card("movie", "tt3", "Three", "", "", 0f), null).get(1).action.run();
        assertEquals(0, progress.continueRow(2_000).size());
    }
}
