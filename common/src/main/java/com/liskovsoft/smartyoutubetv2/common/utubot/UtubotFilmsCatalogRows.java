package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStremioClient.CatalogPage;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStremioClient.CatalogRow;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStremioClient.ImportedItem;

import java.io.IOException;
import java.util.ArrayList;
import java.util.List;

/**
 * The add-on catalog rows of the Films section (Cinemeta's Popular, New, Featured by type, and any other add-on's catalogs), in the order
 * Stremio shows them. The server reads the account's add-on collection and the add-ons' catalogs (`/v1/films/catalogs`,
 * `/v1/films/catalog`); this loads the first page of each row in that order, and the next page of a row when the viewer scrolls to its end.
 */
public final class UtubotFilmsCatalogRows {
    /** Where the rows come from; the backend client in the app, a fake in tests */
    public interface Source {
        List<CatalogRow> rows() throws IOException;

        CatalogPage page(String key, int skip) throws IOException;
    }

    /** One loaded row: the posters it has so far, and what the next page needs */
    public static final class Row {
        public final String key;
        public final String title;
        public final boolean pageable;
        /** The stable id of the row's group in the browse screen */
        public final int groupId;
        private int mLoaded;
        private boolean mHasMore;
        private boolean mLoading;

        Row(CatalogRow row, int groupId, boolean hasMore) {
            this.key = row.key;
            this.title = row.title;
            this.pageable = row.pageable;
            this.groupId = groupId;
            mHasMore = hasMore && row.pageable;
        }

        public synchronized boolean hasMore() {
            return mHasMore && !mLoading;
        }

        public int loaded() {
            return mLoaded;
        }
    }

    /** A row with the cards of the page just loaded */
    public static final class Loaded {
        public final Row row;
        public final List<Video> cards;

        public Loaded(Row row, List<Video> cards) {
            this.row = row;
            this.cards = cards;
        }
    }

    private UtubotFilmsCatalogRows() {
    }

    /** The id of a row's group: the same for the same key, so a page appended later finds its row */
    public static int groupId(String key) {
        return ("films-catalog:" + key).hashCode();
    }

    /**
     * Loads the first page of every row, in the order the server lists them. A row that fails to load is left out; the list failing
     * is the error. Blocking: call it off the main thread, and pass each result on as it comes ({@code onRow}).
     */
    public static List<Loaded> loadAll(Source source, java.util.function.Consumer<Loaded> onRow) throws IOException {
        return loadAll(source, onRow, java.util.Collections.emptyMap());
    }

    /**
     * The same, with the scores of the titles ({@link UtubotFilmRatings}) on the badges of their posters.
     */
    public static List<Loaded> loadAll(Source source, java.util.function.Consumer<Loaded> onRow,
                                       java.util.Map<String, UtubotFilmRatings.Score> scores) throws IOException {
        List<Loaded> loaded = new ArrayList<>();

        for (CatalogRow info : source.rows()) {
            try {
                CatalogPage page = source.page(info.key, 0);
                Row row = new Row(info, groupId(info.key), page.hasMore);
                List<Video> cards = cards(page.items, scores);

                if (cards.isEmpty()) {
                    continue;
                }

                row.mLoaded = page.items.size();
                Loaded result = new Loaded(row, cards);
                loaded.add(result);
                onRow.accept(result);
            } catch (IOException e) {
                // One add-on that does not answer must not hide the others
            }
        }

        return loaded;
    }

    /** The next page of a row, or null when the row has no more or one is already loading. Blocking. */
    public static Loaded nextPage(Source source, Row row) throws IOException {
        return nextPage(source, row, java.util.Collections.emptyMap());
    }

    /** The same, with the scores of the titles on the badges of their posters. */
    public static Loaded nextPage(Source source, Row row, java.util.Map<String, UtubotFilmRatings.Score> scores)
            throws IOException {
        synchronized (row) {
            if (!row.mHasMore || row.mLoading) {
                return null;
            }

            row.mLoading = true;
        }

        try {
            CatalogPage page = source.page(row.key, row.mLoaded);
            List<Video> cards = cards(page.items, scores);

            synchronized (row) {
                row.mLoaded += page.items.size();
                row.mHasMore = page.hasMore && !page.items.isEmpty();
            }

            return cards.isEmpty() ? null : new Loaded(row, cards);
        } finally {
            synchronized (row) {
                row.mLoading = false;
            }
        }
    }

    private static List<Video> cards(List<ImportedItem> items, java.util.Map<String, UtubotFilmRatings.Score> scores) {
        List<Video> cards = new ArrayList<>();

        for (ImportedItem item : items) {
            cards.add(UtubotFilmsBrowse.card(item.type, item.titleId, item.name, item.poster,
                    UtubotStremioClient.TYPE_SERIES.equals(item.type) ? "Series" : "Film", 0f, scores.get(item.titleId),
                    item.year));
        }

        return cards;
    }

    /**
     * Puts the scores this TV knows now on a loaded row's badges and on the IMDb number of its film cards: a screen that
     * drew the row before the scores arrived redraws it with these, so the posters carry their score without the
     * section being reopened. A title whose score is not known keeps no score.
     */
    public static void restamp(Loaded loaded, java.util.Map<String, UtubotFilmRatings.Score> scores) {
        for (Video card : loaded.cards) {
            if (card == null || card.filmCard == null) {
                continue;
            }

            UtubotFilmRatings.Score score = scores.get(card.filmCard.id);
            String badge = score == null ? "" : score.badge();
            card.badge = badge.isEmpty() ? null : badge;
            card.filmCard.imdb = score == null ? 0 : score.imdb;
        }
    }
}
