package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/**
 * A film played from a direct stream: the ids the cuts use, the progress it keeps and where it starts.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotFilmPlayTest {
    private static final long MINUTE = 60_000;
    private UtubotFilmsProgress mProgress;

    @Before
    public void setUp() {
        Context context = RuntimeEnvironment.application;
        context.getSharedPreferences("utubot_films_progress", Context.MODE_PRIVATE).edit().clear().commit();
        mProgress = new UtubotFilmsProgress(context);
    }

    private static UtubotFilmPlay film(long startMs) {
        return new UtubotFilmPlay("tt1234567", "movie", "tt1234567", "Heat", "poster", 0, 0, "https://host/key/file.mkv", "Heat 2160p DV", startMs, 5_000);
    }

    private static UtubotFilmPlay episode() {
        return new UtubotFilmPlay("tt7654321:1:2", "series", "tt7654321", "Show", null, 1, 2, "https://host/e.mkv", "Show S01E02", 0, 0);
    }

    @Test
    public void aFilmSaysWhatSourceItIsForTheCuts() {
        UtubotFilmPlay film = film(0);

        assertEquals("film", film.sourceKind());
        assertEquals("imdb:tt1234567", film.sourceKey());
        assertEquals("Heat 2160p DV|5000", film.releaseKey());
        assertEquals(0, film.releaseDurationMs());

        film.setReleaseDurationMs(7_000_000);
        film.setReleaseDurationMs(0); // an unknown length does not wipe the known one
        assertEquals(7_000_000, film.releaseDurationMs());
    }

    @Test
    public void theBackendIdIsDerivedFromTheSourceAndTheRelease() {
        UtubotFilmPlay film = new UtubotFilmPlay("tt0111161", "movie", "tt0111161", "The Movie", null, 0, 0, "https://h/f.mkv", "Movie.mkv", 0, 1234);

        assertEquals("f7bb94acc21", film.videoId()); // the same vector as test_films.py in the backend
        assertEquals(11, film.videoId().length());
        assertEquals("f6dd47663e4", episode().videoId());
        assertFalse(film.videoId().equals(film.withStream("https://h/g.mkv", "Other.mkv", 1, 0).videoId())); // another release, another cut
        assertEquals(film.videoId(), film.withStream("https://h/other-address.mkv", "Movie.mkv", 1234, 5).videoId()); // the same release
    }

    @Test
    public void theMetaOfAFilmNamesItsReleaseAndHasNoChannel() {
        UtubotFilmPlay film = film(0);
        film.setReleaseDurationMs(5_400_000);
        film.setStreamFps(25f);
        film.setSubtitleLanguage("de");

        UtubotModels.VideoMeta meta = UtubotMeta.from(Video.fromFilm(film));

        assertEquals(film.videoId(), meta.videoId);
        assertEquals("Heat", meta.title);
        assertEquals(5400, meta.durationSec);
        assertEquals("imdb:tt1234567", meta.film.sourceKey);
        assertEquals("Heat 2160p DV|5000", meta.film.releaseKey);
        assertEquals(5_400_000, meta.film.releaseDurationMs);
        assertEquals(25f, meta.film.streamFps, 0f);
        assertEquals("de", meta.film.subtitleLanguage);
        assertEquals("poster", meta.film.poster);
        assertTrue(meta.channel == null && meta.channelId == null);
        assertTrue(UtubotMeta.from(Video.from("dQw4w9WgXcQ")).film == null);
    }

    @Test
    public void aZeroFrameRateOrLengthKeepsTheKnownOne() {
        UtubotFilmPlay film = film(0);
        film.setStreamFps(23.976f);
        film.setStreamFps(0f);

        assertEquals(23.976f, film.streamFps(), 0f);
    }

    @Test
    public void anEpisodeKeyHasSeasonAndEpisode() {
        UtubotFilmPlay episode = episode();

        assertEquals("imdb:tt7654321:S1E2", episode.sourceKey());
        assertEquals("Show S01E02", episode.releaseKey()); // no size known: the name alone
        assertEquals("Show · S01E02", episode.title());
    }

    @Test
    public void theVideoOfAFilmIsNeverAYouTubeId() {
        Video video = Video.fromFilm(film(0));

        assertTrue(video.isFilm());
        assertEquals("fa8e9102fa1", video.videoId); // f + SHA-256 of "imdb:tt1234567|Heat 2160p DV|5000", as film_video_id in the backend
        assertEquals("Heat", video.getTitle());
        assertEquals("2160p \u00b7 Dolby Vision \u00b7 1 MB", video.secondTitle); // chips, never the file name
        assertTrue(Video.from(video).isFilm());
        assertFalse(Video.from("dQw4w9WgXcQ").isFilm());
    }

    @Test
    public void progressGoesToTheFilmsStoreAndMarksWatchedNearTheEnd() {
        UtubotFilmPlay film = film(0);

        assertFalse("the length is not known yet", film.saveProgress(mProgress, 5 * MINUTE, 0, 1));
        assertTrue(film.saveProgress(mProgress, 40 * MINUTE, 100 * MINUTE, 1));
        assertEquals(40 * MINUTE, mProgress.get("tt1234567").resumeMs());
        assertFalse(mProgress.isWatched("tt1234567"));

        film.saveProgress(mProgress, 100 * MINUTE, 100 * MINUTE, 2);
        assertTrue(mProgress.isWatched("tt1234567"));
    }

    /** The add-on's clip of a refused request is not the film: its length is not the film's and its position is never kept */
    @Test
    public void aClipOfARefusedAccountKeepsNoWatchProgress() {
        UtubotFilmPlay clip = new UtubotFilmPlay("tt1234567", "movie", "tt1234567", "Heat", "", 0, 0,
                "https://torrentio.strem.fun/videos/blocked_access_v2.mp4", "Heat 1080p", 0, 150_000);

        assertFalse(clip.saveProgress(mProgress, 40 * MINUTE, 100 * MINUTE, 1));
        assertNull(mProgress.get("tt1234567"));
        assertTrue(film(0).saveProgress(mProgress, 40 * MINUTE, 100 * MINUTE, 1)); // the file itself still does
    }

    @Test
    public void itStartsFromTheOpenedStartThenFromTheStoredResume() {
        mProgress.save("tt1234567", "movie", "tt1234567", "Heat", "", 0, 0, 40 * MINUTE, 100 * MINUTE, 1);

        assertEquals(40 * MINUTE, film(0).resumeFrom(mProgress));
        assertEquals(12 * MINUTE, film(12 * MINUTE).resumeFrom(mProgress));
        assertEquals(0, episode().resumeFrom(mProgress));
    }

    @Test
    public void aFreshStartWithoutAnEntryIsZero() {
        assertEquals(0, film(0).resumeFrom(mProgress));
    }

    @Test
    public void aFreshStartWithAStoredPositionResumesThere() {
        mProgress.save("tt1234567", "movie", "tt1234567", "Heat", "", 0, 0, 40 * MINUTE, 100 * MINUTE, 1);

        assertEquals(40 * MINUTE, film(0).resumeFrom(mProgress));
    }

    @Test
    public void aReloadResumesFromTheLastSavedPosition() {
        UtubotFilmPlay film = film(12 * MINUTE);
        film.saveProgress(mProgress, 40 * MINUTE, 100 * MINUTE, 1);

        assertEquals(40 * MINUTE, film.resumeFrom(mProgress));
    }

    @Test
    public void aReloadResumesFromTheLastSavedPositionPastNinetyPercent() {
        UtubotFilmPlay film = film(12 * MINUTE);
        film.saveProgress(mProgress, 95 * MINUTE, 100 * MINUTE, 1);

        assertEquals(95 * MINUTE, film.resumeFrom(mProgress));
    }

    @Test
    public void aParkedConflictResumesFromTheFurthestOfTheTvAndBothSides() {
        mProgress.save("tt1234567", "movie", "tt1234567", "Heat", "", 0, 0, 5 * MINUTE, 100 * MINUTE, 1);
        mProgress.conflicts().add(new UtubotProgressConflicts.Conflict("tt1234567",
                new UtubotFilmsProgress.Entry("tt1234567", "movie", "tt1234567", "Heat", "", 0, 0, 5 * MINUTE, 100 * MINUTE, 2000, "Den", false, 0),
                new UtubotFilmsProgress.Entry("tt1234567", "movie", "tt1234567", "Heat", "", 0, 0, 30 * MINUTE, 100 * MINUTE, 1500, "Hall", false, 1),
                2000));

        assertEquals(30 * MINUTE, film(0).resumeFrom(mProgress));
    }

    @Test
    public void aParkedConflictWithNoTvEntryResumesFromTheFurthestSide() {
        mProgress.conflicts().add(new UtubotProgressConflicts.Conflict("tt1234567",
                new UtubotFilmsProgress.Entry("tt1234567", "movie", "tt1234567", "Heat", "", 0, 0, 12 * MINUTE, 100 * MINUTE, 2000, "Den", false, 0),
                new UtubotFilmsProgress.Entry("tt1234567", "movie", "tt1234567", "Heat", "", 0, 0, 30 * MINUTE, 100 * MINUTE, 1500, "Hall", false, 1),
                2000));

        assertEquals(30 * MINUTE, film(0).resumeFrom(mProgress));
    }

    @Test
    public void aStoredFinishedEntryResumesFromZero() {
        mProgress.save("tt1234567", "movie", "tt1234567", "Heat", "", 0, 0, 95 * MINUTE, 100 * MINUTE, 1);

        assertEquals(0, film(0).resumeFrom(mProgress));
    }

    @Test
    public void aStoredEntryUnderThirtySecondsResumesFromZero() {
        mProgress.save("tt1234567", "movie", "tt1234567", "Heat", "", 0, 0, 10_000, 100 * MINUTE, 1);

        assertEquals(0, film(0).resumeFrom(mProgress));
    }

    @Test
    public void aConflictedTitleResumesFromTheFurthestOfLocalAndBothSides() {
        mProgress.merge(new UtubotFilmsProgress.Entry("tt1234567", "movie", "tt1234567", "Heat", "", 0, 0, 12 * MINUTE, 100 * MINUTE, 1000, "Hall", false, 1));
        mProgress.conflicts().add(new UtubotProgressConflicts.Conflict("tt1234567",
                new UtubotFilmsProgress.Entry("tt1234567", "movie", "tt1234567", "Heat", "", 0, 0, 12 * MINUTE, 100 * MINUTE, 2000, "Den", false, 0),
                new UtubotFilmsProgress.Entry("tt1234567", "movie", "tt1234567", "Heat", "", 0, 0, 41 * MINUTE, 100 * MINUTE, 1500, "Hall", false, 1),
                2000));
        mProgress.save("tt1234567", "movie", "tt1234567", "Heat", "", 0, 0, 41 * MINUTE + 30_000, 100 * MINUTE, 3000);

        assertEquals("the local 41:30 beats the parked 41:00", 41 * MINUTE + 30_000, film(0).resumeFrom(mProgress));

        mProgress.save("tt1234567", "movie", "tt1234567", "Heat", "", 0, 0, 70 * MINUTE, 100 * MINUTE, 4000);
        assertEquals(70 * MINUTE, film(0).resumeFrom(mProgress));
    }

    @Test
    public void anotherStreamKeepsTheTitleAndStartsWhereTheViewerWas() {
        UtubotFilmPlay other = film(0).withStream("https://host/other.mkv", "Heat 1080p", 9_000, 33 * MINUTE);

        assertEquals("tt1234567", other.progressId);
        assertEquals("imdb:tt1234567", other.sourceKey());
        assertEquals("Heat 1080p|9000", other.releaseKey());
        assertEquals(33 * MINUTE, other.resumeFrom(mProgress));
    }

    /**
     * A reload of the same stream (the proxy route changed under an open film): it starts from where the viewer is, and what the player
     * learned of the release stays with it.
     */
    @Test
    public void atPositionKeepsTheReleaseAndStartsWhereTheViewerIs() {
        UtubotFilmPlay film = film(0);
        film.setReleaseDurationMs(5_400_000);
        film.setStreamFps(25f);
        film.setSubtitleLanguage("de");
        film.setCatalogue("1995", "A title of its own");

        UtubotFilmPlay reloaded = film.atPosition(42 * MINUTE);

        assertEquals(42 * MINUTE, reloaded.startMs);
        assertEquals("the same release: its cuts stay", film.videoId(), reloaded.videoId());
        assertEquals("https://host/key/file.mkv", reloaded.streamUrl);
        assertEquals(5_400_000, reloaded.releaseDurationMs());
        assertEquals(25f, reloaded.streamFps(), 0f);
        assertEquals("de", reloaded.subtitleLanguage());
        assertEquals(film.displayTitle(), reloaded.displayTitle());
        assertEquals(42 * MINUTE, reloaded.resumeFrom(mProgress));
    }
}
