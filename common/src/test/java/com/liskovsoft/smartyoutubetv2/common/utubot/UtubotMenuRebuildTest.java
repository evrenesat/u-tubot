package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.Cut;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * A film cut made for another length than this stream's is marked, and still offers Rebuild.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotMenuRebuildTest {
    private static Video film(long releaseMs) {
        UtubotFilmPlay film = new UtubotFilmPlay("tt1", "movie", "tt1", "Heat", null, 0, 0, "https://h/f", "Heat 1080p", 0, 5_000);
        film.setReleaseDurationMs(releaseMs);

        return Video.fromFilm(film);
    }

    private static Cut cut(long durationMs) {
        Cut cut = new Cut();
        cut.durationMs = durationMs;

        return cut;
    }

    @Test
    public void aCutOfAnotherLengthIsMarked() {
        assertTrue(UtubotMenu.isOtherLength(cut(6_000_000), film(5_700_000)));
    }

    @Test
    public void aCutWithinTheFilmToleranceIsNot() {
        assertFalse(UtubotMenu.isOtherLength(cut(5_710_000), film(5_700_000)));
    }

    @Test
    public void anUnknownStreamLengthMarksNothing() {
        assertFalse(UtubotMenu.isOtherLength(cut(6_000_000), film(0)));
        assertFalse(UtubotMenu.isOtherLength(cut(6_000_000), Video.from("abcdefghijk")));
    }
}
