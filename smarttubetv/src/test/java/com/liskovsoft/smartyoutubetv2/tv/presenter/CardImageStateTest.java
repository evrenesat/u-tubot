package com.liskovsoft.smartyoutubetv2.tv.presenter;

import android.app.Application;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsBrowse;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.ConscryptMode;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotEquals;
import static org.junit.Assert.assertTrue;

/**
 * A card view recycled for another title must not keep the previous title's poster or be taken for the same card; the key is the
 * film's unique id, not the view (position).
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28, application = Application.class)
@ConscryptMode(ConscryptMode.Mode.OFF)
public class CardImageStateTest {
    private static final Object VIEW = new Object();

    private static Video film(String id, String name, String poster) {
        return UtubotFilmsBrowse.card("movie", id, name, poster, "Film", 0f);
    }

    @Test
    public void aRecycledViewIsNotTakenForThePreviousFilm() {
        CardImageState state = new CardImageState();
        Video one = film("tt1", "One", "http://p/one.jpg");
        Video two = film("tt2", "Two", "http://p/two.jpg");
        String oneKey = CardImageState.keyOf(one);
        String twoKey = CardImageState.keyOf(two);

        state.bind(VIEW, oneKey);
        state.markShown(VIEW, oneKey, "http://p/one.jpg", "http://p/one.jpg");

        assertFalse("the view is now bound to Two", state.wasBoundTo(VIEW, twoKey));
        assertFalse("One's poster is not Two's poster", state.isShown(VIEW, twoKey, "http://p/two.jpg"));
        assertFalse("One's poster is not shown for Two either", state.isShown(VIEW, twoKey, "http://p/one.jpg"));

        state.bind(VIEW, twoKey);
        state.forgetShown(VIEW);
        assertFalse(state.isShown(VIEW, twoKey, "http://p/one.jpg"));
        state.markShown(VIEW, twoKey, "http://p/two.jpg", "http://p/two.jpg");

        assertTrue(state.isShown(VIEW, twoKey, "http://p/two.jpg"));
        assertFalse("One's poster is forgotten after Two is bound", state.isShown(VIEW, oneKey, "http://p/one.jpg"));
    }

    @Test
    public void aCardBoundAgainInPlaceKeepsItsShownImage() {
        CardImageState state = new CardImageState();
        Video one = film("tt1", "One", "http://p/one.jpg");
        String key = CardImageState.keyOf(one);

        state.bind(VIEW, key);
        state.markShown(VIEW, key, "http://p/one.jpg", "http://p/one.jpg");

        assertTrue(state.wasBoundTo(VIEW, key));
        assertTrue(state.isShown(VIEW, key, "http://p/one.jpg"));
        assertFalse("a new image of the same card is not the one shown yet", state.isShown(VIEW, key, "http://p/dearrow.jpg"));
    }

    @Test
    public void unbindingForgetsBothTheCardAndItsImage() {
        CardImageState state = new CardImageState();
        Video one = film("tt1", "One", "http://p/one.jpg");
        String key = CardImageState.keyOf(one);

        state.bind(VIEW, key);
        state.markShown(VIEW, key, "http://p/one.jpg", "http://p/one.jpg");
        state.remove(VIEW);

        assertFalse(state.hasBound(VIEW));
        assertFalse(state.wasBoundTo(VIEW, key));
        assertFalse(state.isShown(VIEW, key, "http://p/one.jpg"));
    }

    @Test
    public void theCardKeyOfAFilmIsItsUniqueFilmId() {
        Video one = film("tt1", "Dune", "http://p/shared.jpg");
        Video two = film("tt2", "Dune", "http://p/shared.jpg");
        Video oneAgain = film("tt1", "Dune: Part Two", "http://p/other.jpg");

        String oneKey = CardImageState.keyOf(one);

        assertNotEquals("same title and poster, another film id", oneKey, CardImageState.keyOf(two));
        assertTrue(oneKey.contains("tt1"));
        assertTrue(CardImageState.keyOf(two).contains("tt2"));
        assertTrue("the key is the film id, not its title or poster", oneKey.equals(CardImageState.keyOf(oneAgain)));
    }

    @Test
    public void twoFilmCardsWithoutAnIdAreNotTheSameCard() {
        Video one = UtubotFilmsBrowse.card("movie", "", "One", "http://p/one.jpg", "Film", 0f);
        Video none = UtubotFilmsBrowse.card("movie", null, "Two", "http://p/two.jpg", "Film", 0f);
        Video three = UtubotFilmsBrowse.card("movie", "", "Three", "http://p/three.jpg", "Film", 0f);

        assertNotEquals("a card that carries no id is not the card after it", CardImageState.keyOf(one), CardImageState.keyOf(none));
        assertNotEquals(CardImageState.keyOf(one), CardImageState.keyOf(three));

        CardImageState state = new CardImageState();
        state.bind(VIEW, CardImageState.keyOf(one));

        assertFalse("a view bound from one to the other is bound to another card, and drops its poster",
                state.wasBoundTo(VIEW, CardImageState.keyOf(three)));
    }

    @Test
    public void aFallbackImageOfTheSameCardIsStillItsPoster() {
        CardImageState state = new CardImageState();
        Video one = film("tt1", "One", "http://p/one.jpg");
        String key = CardImageState.keyOf(one);

        state.bind(VIEW, key);
        state.markShown(VIEW, key, "http://p/one.jpg", "http://p/fallback-one.jpg");

        assertTrue(state.isShown(VIEW, key, "http://p/fallback-one.jpg"));
        assertFalse("another film's fallback is not this card's poster", state.isShown(VIEW, key, "http://p/fallback-two.jpg"));
    }

    @Test
    public void aMovieAndASeriesWithTheSameIdAreDifferentCards() {
        Video movie = UtubotFilmsBrowse.card("movie", "tt1", "One", "http://p/one.jpg", "Film", 0f);
        Video series = UtubotFilmsBrowse.card("series", "tt1", "One", "http://p/one.jpg", "Series", 0f);

        assertNotEquals(CardImageState.keyOf(movie), CardImageState.keyOf(series));
    }

    @Test
    public void aVideoCardIsKeyedByItsVideoId() {
        Video video = new Video();
        video.videoId = "dQw4w9WgXcQ";

        assertTrue(CardImageState.keyOf(video).contains("dQw4w9WgXcQ"));
    }
}
