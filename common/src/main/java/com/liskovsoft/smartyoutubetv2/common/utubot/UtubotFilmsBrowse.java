package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.content.Intent;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.SearchPresenter;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsProgress.Row;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStremioClient.ImportedItem;

import java.util.ArrayList;
import java.util.List;
import java.util.function.Predicate;

/**
 * The rows of the Films section of the main browse screen, in the order Stremio shows them: Continue watching, then the library by
 * type, then the add-on catalog rows. Built from this TV's copies of the server's data (see {@link UtubotFilmsLibrarySync}); a poster opens
 * the film details screen.
 */
public final class UtubotFilmsBrowse {
    public static final String DETAILS_ACTIVITY = "com.liskovsoft.smartyoutubetv2.tv.utubot.films.FilmDetailsActivity";
    public static final String EXTRA_TYPE = "type";
    public static final String EXTRA_ID = "id";
    public static final String EXTRA_NAME = "name";
    public static final String EXTRA_POSTER = "poster";
    /** The type of the one card under the film search results that runs the same words on YouTube */
    public static final String TYPE_SEARCH_YOUTUBE = "search_youtube";
    public static final String ROW_CONTINUE = "Continue watching";
    public static final String ROW_MOVIES = "Library: Movies";
    public static final String ROW_SERIES = "Library: Series";
    public static final String ROW_SEARCH = "Search";
    public static final String ROW_WANT = "Want to watch";
    public static final String ROW_WATCHED = "Watched";
    public static final String ROW_LIKED = "Liked";

    /** One row: its title and its cards */
    public static final class RowData {
        public final String title;
        public final List<Video> cards;

        RowData(String title, List<Video> cards) {
            this.title = title;
            this.cards = cards;
        }
    }

    private UtubotFilmsBrowse() {
    }

    /** The rows that come from this TV's copy of the library; a row with no card is left out */
    public static List<RowData> libraryRows(UtubotFilmsProgress progress, UtubotFilmsWatchlist watchlist, long nowMs) {
        return libraryRows(progress, watchlist, null, nowMs);
    }

    /** The same, plus the rows of the library states (Want to watch, Watched, Liked) after Continue watching; {@code states} may be null */
    public static List<RowData> libraryRows(UtubotFilmsProgress progress, UtubotFilmsWatchlist watchlist, @Nullable UtubotFilmStates states, long nowMs) {
        List<RowData> rows = new ArrayList<>();
        List<Video> continueCards = new ArrayList<>();
        List<String> seen = new ArrayList<>();

        for (Row row : progress.continueRow(nowMs)) {
            continueCards.add(card(row.type, row.titleId, row.name, row.poster, row.subtitle(), row.share()));
            seen.add(row.titleId);
        }

        // Stremio's own Continue watching, as the server keeps it
        for (ImportedItem item : watchlist.resume()) {
            if (!seen.contains(item.titleId)) {
                continueCards.add(card(item.type, item.titleId, item.name, item.poster, item.episodeLabel(), item.share()));
                seen.add(item.titleId);
            }
        }

        add(rows, ROW_CONTINUE, continueCards);

        if (states != null) {
            add(rows, ROW_WANT, stateCards(states.titles(UtubotFilmStates.WANT_TO_WATCH)));
            add(rows, ROW_WATCHED, stateCards(states.titles(UtubotFilmStates.WATCHED)));
            add(rows, ROW_LIKED, stateCards(states.titles(UtubotFilmStates.LIKED)));
        }

        List<Video> movies = new ArrayList<>();
        List<Video> series = new ArrayList<>();

        for (ImportedItem item : watchlist.titles()) {
            boolean isSeries = UtubotStremioClient.TYPE_SERIES.equals(item.type);
            (isSeries ? series : movies).add(card(item.type, item.titleId, item.name, item.poster, isSeries ? "Series" : "Film", 0f));
        }

        add(rows, ROW_MOVIES, movies);
        add(rows, ROW_SERIES, series);

        return rows;
    }

    private static List<Video> stateCards(List<UtubotFilmStates.Title> titles) {
        List<Video> cards = new ArrayList<>();

        for (UtubotFilmStates.Title title : titles) {
            cards.add(card(title.type, title.id, title.name, title.poster, UtubotStremioClient.TYPE_SERIES.equals(title.type) ? "Series" : "Film", 0f));
        }

        return cards;
    }

    private static void add(List<RowData> rows, String title, List<Video> cards) {
        if (!cards.isEmpty()) {
            rows.add(new RowData(title, cards));
        }
    }

    /** A poster card: it opens the details screen of the title */
    public static Video card(String type, String id, String name, String poster, @Nullable String subtitle, float share) {
        Video video = new Video();
        video.filmCard = new UtubotFilmCard(type, id, name, poster);
        video.videoId = "film:" + id;
        video.title = name;
        video.secondTitle = subtitle != null ? subtitle : "";
        video.cardImageUrl = poster;
        video.bgImageUrl = poster;
        video.percentWatched = share > 0 ? share * 100f : -1;

        return video;
    }

    /** Opens the film details screen of a poster card */
    public static void open(Context context, Video card) {
        UtubotFilmCard film = card.filmCard;

        if (film == null) {
            return;
        }

        context.startActivity(new Intent().setClassName(context, DETAILS_ACTIVITY)
                .putExtra(EXTRA_TYPE, film.type)
                .putExtra(EXTRA_ID, film.id)
                .putExtra(EXTRA_NAME, film.name)
                .putExtra(EXTRA_POSTER, film.poster)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
    }

    /** The one tile that opens the search of the films screen */
    public static Video searchCard(Context context) {
        Video video = new Video();
        video.filmCard = new UtubotFilmCard("search", "", "", "");
        video.videoId = "film:search";
        video.title = "Search films and series";
        video.secondTitle = "";

        return video;
    }

    /** Opens the one search screen in films mode; with voice it starts one recording once that screen is resumed */
    public static void openSearch(Context context, boolean voice) {
        SearchPresenter.instance(context).startFromEntry(UtubotSearchRoute.Entry.FILMS_TILE, UtubotSearchRoute.Target.FILMS,
                UtubotFilmsSection.ID, voice);
    }

    /** The card under the film results: the same words, searched on YouTube */
    public static Video searchYouTubeCard(Context context) {
        Video video = new Video();
        video.filmCard = new UtubotFilmCard(TYPE_SEARCH_YOUTUBE, "", "", "");
        video.videoId = "film:" + TYPE_SEARCH_YOUTUBE;
        video.title = context.getString(R.string.utubot_films_search_youtube);
        video.secondTitle = "";

        return video;
    }

    /**
     * The result rows of the films search (`GET /v1/films/search`): one row per server row, the titles the owner hid left out, a row
     * with no card dropped. Titles say which words they are for.
     */
    public static List<RowData> searchRows(String text, List<UtubotStremioClient.SearchRow> found, Predicate<String> hidden) {
        List<RowData> rows = new ArrayList<>();

        for (UtubotStremioClient.SearchRow row : found) {
            List<Video> cards = new ArrayList<>();

            for (ImportedItem item : row.items) {
                if (!hidden.test(item.titleId)) {
                    boolean isSeries = UtubotStremioClient.TYPE_SERIES.equals(item.type);
                    cards.add(card(item.type, item.titleId, item.name, item.poster, isSeries ? "Series" : "Film", 0f));
                }
            }

            add(rows, row.title + " for \"" + text + "\"", cards);
        }

        return rows;
    }

    /** A click on a card: the details screen, or the films search for the search tile */
    public static void onClicked(Context context, Video card) {
        if (card.filmCard != null && "search".equals(card.filmCard.type)) {
            openSearch(context, false);
            return;
        }

        if (card.filmCard != null && TYPE_SEARCH_YOUTUBE.equals(card.filmCard.type)) {
            SearchPresenter.instance(context).searchYouTubeInstead();
            return;
        }

        open(context, card);
    }
}
