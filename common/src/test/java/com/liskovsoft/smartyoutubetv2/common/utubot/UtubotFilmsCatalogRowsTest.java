package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsCatalogRows.Loaded;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStremioClient.CatalogPage;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStremioClient.CatalogRow;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStremioClient.ImportedItem;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.io.IOException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

/** The add-on catalog rows of the Films section: Stremio's order, paging by how many posters the TV has, a failed row left out. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotFilmsCatalogRowsTest {
    private static ImportedItem poster(String id, String type) {
        return new ImportedItem(id, type, id, "Title " + id, "http://p/" + id + ".jpg", 0, 0, 0, false, 0);
    }

    private static final class FakeSource implements UtubotFilmsCatalogRows.Source {
        final List<CatalogRow> rows = new ArrayList<>();
        final List<String> asked = new ArrayList<>();
        final Map<String, CatalogPage> pages = new HashMap<>();
        String failing = "";

        @Override
        public List<CatalogRow> rows() {
            return rows;
        }

        @Override
        public CatalogPage page(String key, int skip) throws IOException {
            asked.add(key + "@" + skip);

            if (key.equals(failing)) {
                throw new IOException("down");
            }

            CatalogPage given = pages.get(key);

            if (given != null) {
                return given;
            }

            List<ImportedItem> items = new ArrayList<>();

            if (skip < 4) {
                for (int i = 0; i < 2; i++) {
                    items.add(poster("tt" + (skip + i), key.contains("series") ? "series" : "movie"));
                }
            }

            return new CatalogPage(items, !items.isEmpty());
        }
    }

    private static FakeSource source() {
        FakeSource source = new FakeSource();
        source.rows.add(new CatalogRow("0:movie:top", "Popular - Movies", "Cinemeta", true));
        source.rows.add(new CatalogRow("0:series:top", "Popular - Series", "Cinemeta", true));
        source.rows.add(new CatalogRow("2:movie:docs", "Documentaries - Movies", "Docs", false));

        return source;
    }

    @Test
    public void rowsLoadInStremiosOrderEachWithItsFirstPage() throws IOException {
        FakeSource source = source();
        List<String> arrived = new ArrayList<>();

        List<Loaded> loaded = UtubotFilmsCatalogRows.loadAll(source, row -> arrived.add(row.row.title));

        assertEquals(Arrays.asList("Popular - Movies", "Popular - Series", "Documentaries - Movies"), arrived);
        assertEquals(3, loaded.size());
        assertEquals(Arrays.asList("0:movie:top@0", "0:series:top@0", "2:movie:docs@0"), source.asked);
        assertEquals(2, loaded.get(0).cards.size());
    }

    @Test
    public void aCardOpensTheFilmDetailsOfThePoster() throws IOException {
        Loaded first = UtubotFilmsCatalogRows.loadAll(source(), row -> { }).get(1);

        Video card = first.cards.get(0);

        assertNotNull(card.filmCard);
        assertEquals("series", card.filmCard.type);
        assertEquals("tt0", card.filmCard.id);
        assertEquals("http://p/tt0.jpg", card.cardImageUrl);
    }

    @Test
    public void thePostersCarryTheScoresThisTvKnows() throws IOException {
        Map<String, UtubotFilmRatings.Score> scores = new LinkedHashMap<>();
        scores.put("tt0", new UtubotFilmRatings.Score(8.9, 91, 87, 0));

        List<Loaded> loaded = UtubotFilmsCatalogRows.loadAll(source(), row -> { }, scores);

        assertEquals("IMDb 8.9 · RT 91%", loaded.get(0).cards.get(0).badge);
        assertNull("a title whose score is not known keeps its badge empty", loaded.get(0).cards.get(1).badge);
    }

    @Test
    public void aRowDrawnBeforeTheScoresArrivedCarriesThemOnTheNextDraw() throws IOException {
        Loaded first = UtubotFilmsCatalogRows.loadAll(source(), row -> { }).get(0);
        assertNull(first.cards.get(0).badge);

        Map<String, UtubotFilmRatings.Score> scores = new LinkedHashMap<>();
        scores.put("tt0", new UtubotFilmRatings.Score(8.9, 91, 87, 0));

        UtubotFilmsCatalogRows.restamp(first, scores);

        assertEquals("IMDb 8.9 · RT 91%", first.cards.get(0).badge);
        assertNull("a title whose score is not known keeps its badge empty", first.cards.get(1).badge);
    }

    @Test
    public void aCatalogItemsYearReachesTheCard() throws IOException {
        FakeSource source = new FakeSource();
        source.rows.add(new CatalogRow("0:movie:top", "Popular - Movies", "Cinemeta", true));
        source.pages.put("0:movie:top", new CatalogPage(Arrays.asList(
                new ImportedItem("tt0111161", "movie", "tt0111161", "The Shawshank Redemption", "http://p/a.jpg", "1994"),
                new ImportedItem("tt0000001", "movie", "tt0000001", "Unrated", "http://p/b.jpg", "")), false));

        List<Video> cards = UtubotFilmsCatalogRows.loadAll(source, row -> { }).get(0).cards;

        assertEquals("1994", cards.get(0).filmCard.year);
        assertEquals("a poster the add-on gives no year for keeps an empty one", "", cards.get(1).filmCard.year);
    }

    @Test
    public void aScoreRestampedOnARowReachesTheFilmCard() throws IOException {
        Loaded first = UtubotFilmsCatalogRows.loadAll(source(), row -> { }).get(0);
        assertEquals(0, first.cards.get(0).filmCard.imdb, 0.0001);

        Map<String, UtubotFilmRatings.Score> scores = new LinkedHashMap<>();
        scores.put("tt0", new UtubotFilmRatings.Score(8.9, 91, 87, 0));

        UtubotFilmsCatalogRows.restamp(first, scores);

        assertEquals(8.9, first.cards.get(0).filmCard.imdb, 0.0001);
    }

    @Test
    public void aRestampWithNoScoreClearsTheScore() throws IOException {
        Map<String, UtubotFilmRatings.Score> scores = new LinkedHashMap<>();
        scores.put("tt0", new UtubotFilmRatings.Score(8.9, 91, 87, 0));
        Loaded first = UtubotFilmsCatalogRows.loadAll(source(), row -> { }, scores).get(0);
        assertEquals(8.9, first.cards.get(0).filmCard.imdb, 0.0001);

        UtubotFilmsCatalogRows.restamp(first, java.util.Collections.emptyMap());

        assertEquals(0, first.cards.get(0).filmCard.imdb, 0.0001);
    }

    @Test
    public void aRowThatFailsIsLeftOutAndTheOthersStay() throws IOException {
        FakeSource source = source();
        source.failing = "0:series:top";

        List<Loaded> loaded = UtubotFilmsCatalogRows.loadAll(source, row -> { });

        assertEquals(2, loaded.size());
        assertEquals("Documentaries - Movies", loaded.get(1).row.title);
    }

    @Test
    public void scrollingAsksForTheNextPageByHowManyPostersItHas() throws IOException {
        FakeSource source = source();
        Loaded first = UtubotFilmsCatalogRows.loadAll(source, row -> { }).get(0);

        Loaded second = UtubotFilmsCatalogRows.nextPage(source, first.row);
        Loaded third = UtubotFilmsCatalogRows.nextPage(source, first.row);

        assertEquals("0:movie:top@2", source.asked.get(3));
        assertEquals("0:movie:top@4", source.asked.get(4));
        assertEquals(2, second.cards.size());
        assertNull("the add-on has no more after the third page", third);
        assertFalse(first.row.hasMore());
        assertEquals(4, first.row.loaded());
    }

    @Test
    public void aRowWithoutPagesNeverAsksAgain() throws IOException {
        FakeSource source = source();
        Loaded docs = UtubotFilmsCatalogRows.loadAll(source, row -> { }).get(2);
        int asked = source.asked.size();

        assertNull(UtubotFilmsCatalogRows.nextPage(source, docs.row));
        assertEquals(asked, source.asked.size());
        assertFalse(docs.row.pageable);
    }

    @Test
    public void theGroupIdOfARowIsStableSoAPageFindsItsRow() {
        assertEquals(UtubotFilmsCatalogRows.groupId("0:movie:top"), UtubotFilmsCatalogRows.groupId("0:movie:top"));
        assertTrue(UtubotFilmsCatalogRows.groupId("0:movie:top") != UtubotFilmsCatalogRows.groupId("0:series:top"));
    }
}
