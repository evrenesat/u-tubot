package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.app.Activity;
import android.content.Context;
import android.content.ContextWrapper;
import android.content.Intent;
import android.util.Log;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.SearchPresenter;
import com.liskovsoft.smartyoutubetv2.common.utils.Utils;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsProgress.Row;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotStremioClient.ImportedItem;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.Set;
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
    /** The episode a series card opens (0 when the card names none) */
    public static final String EXTRA_SEASON = "season";
    public static final String EXTRA_EPISODE = "episode";
    /** The screen that opened a film screen (its class name): Back goes back to it, as it was (UTB-1258) */
    public static final String EXTRA_PARENT = "parent";
    /** The types of the notes of the one search: a row still loading, a row that failed, the end of a row cut short in All, a source that answered with nothing */
    public static final String TYPE_SEARCH_LOADING = "search_loading";
    public static final String TYPE_SEARCH_ERROR = "search_error";
    public static final String TYPE_SEARCH_MORE = "search_more";
    public static final String TYPE_SEARCH_NOTHING = "search_nothing";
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
        return libraryRows(progress, watchlist, states, nowMs, Collections.emptyMap());
    }

    /** The same, with the scores of the titles ({@link UtubotFilmRatings}) on the badges of their posters */
    public static List<RowData> libraryRows(UtubotFilmsProgress progress, UtubotFilmsWatchlist watchlist, @Nullable UtubotFilmStates states, long nowMs,
                                            Map<String, UtubotFilmRatings.Score> scores) {
        return libraryRows(progress, watchlist, states, nowMs, scores, null);
    }

    /**
     * The same, with the server's Continue watching list ({@link UtubotFilmsContinue}, this TV's copy of
     * {@code GET /v1/films/continue}) as the Continue watching row while the copy is fresh
     * ({@link UtubotFilmsContinue#isFresh}): its cards in the server's order, and Stremio's own resume list left out because
     * the server already holds those rows. The server answer carries the authoritative watched set, so while the copy is fresh
     * this row uses that set for its queued local titles and does not merge this TV's watched-state store; the watched-state
     * store ({@code states}) is only read by the offline fallback. The episode data the answer carries fills this TV's episode
     * cache, so the offline fallback row and episode names use the server's copy and the per-TV catalogue fetch stays only the
     * fallback (the details screen still parses the catalogue). A null {@code server} (this TV never fetched an answer) or a
     * copy older than {@link UtubotFilmsContinue#FRESH_MS} leaves the row to the local rule (with this TV's watched states) and
     * Stremio's resume rows, the offline fallback. Every build logs one line in tag {@code UtubotFilms}:
     * {@code continue: source=server|local cards=N}.
     */
    public static List<RowData> libraryRows(UtubotFilmsProgress progress, UtubotFilmsWatchlist watchlist, @Nullable UtubotFilmStates states, long nowMs,
                                            Map<String, UtubotFilmRatings.Score> scores,
                                            @Nullable UtubotFilmsContinue server) {
        List<RowData> rows = new ArrayList<>();
        List<Video> continueCards = new ArrayList<>();
        UtubotProgressConflicts conflicts = progress.conflicts();
        boolean fromServer = server != null && server.isFresh(nowMs);

        if (fromServer) {
            for (Row row : server.rows(progress)) {
                continueCards.add(card(row.type, row.titleId, row.name, row.poster, subtitle(conflicts, row), row.share(),
                        scores.get(row.titleId), row.season, row.episode));
            }
        } else {
            List<String> seen = new ArrayList<>();
            Set<String> localWatchedIds = states == null ? Collections.emptySet() : states.watchedIds();

            for (Row row : progress.continueRow(nowMs, localWatchedIds)) {
                continueCards.add(card(row.type, row.titleId, row.name, row.poster, subtitle(conflicts, row), row.share(),
                        scores.get(row.titleId), row.season, row.episode));
                seen.add(row.titleId);
            }

            // Stremio's own Continue watching, as the server keeps it
            for (ImportedItem item : watchlist.resume()) {
                if (!seen.contains(item.titleId) && !progress.dismissedAfter(item.titleId, item.lastWatched)) {
                    continueCards.add(card(item.type, item.titleId, item.name, item.poster, item.episodeLabel(), item.share(),
                            scores.get(item.titleId)));
                    seen.add(item.titleId);
                }
            }
        }

        Log.i(UtubotFilmLog.TAG, "continue: source=" + (fromServer ? "server" : "local") + " cards=" + continueCards.size());

        add(rows, ROW_CONTINUE, continueCards);

        if (states != null) {
            add(rows, ROW_WANT, stateCards(states.titles(UtubotFilmStates.WANT_TO_WATCH), scores));
            add(rows, ROW_WATCHED, stateCards(states.titles(UtubotFilmStates.WATCHED), scores));
            add(rows, ROW_LIKED, stateCards(states.titles(UtubotFilmStates.LIKED), scores));
        }

        List<Video> movies = new ArrayList<>();
        List<Video> series = new ArrayList<>();

        for (ImportedItem item : watchlist.titles()) {
            boolean isSeries = UtubotStremioClient.TYPE_SERIES.equals(item.type);
            (isSeries ? series : movies).add(card(item.type, item.titleId, item.name, item.poster, isSeries ? "Series" : "Film", 0f,
                    scores.get(item.titleId)));
        }

        add(rows, ROW_MOVIES, movies);
        add(rows, ROW_SERIES, series);

        return rows;
    }

    /** The line under a poster, with the badge of a change the server parked for this id ({@link UtubotProgressConflicts}) */
    private static String subtitle(UtubotProgressConflicts conflicts, Row row) {
        String text = row.subtitle();

        return conflicts.get(row.entry.id) == null ? text : UtubotProgressConflicts.BADGE + " " + text;
    }

    private static List<Video> stateCards(List<UtubotFilmStates.Title> titles, Map<String, UtubotFilmRatings.Score> scores) {
        List<Video> cards = new ArrayList<>();

        for (UtubotFilmStates.Title title : titles) {
            cards.add(card(title.type, title.id, title.name, title.poster, UtubotStremioClient.TYPE_SERIES.equals(title.type) ? "Series" : "Film", 0f,
                    scores.get(title.id)));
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
        return card(type, id, name, poster, subtitle, share, null);
    }

    /**
     * The same poster with its scores on the badge of the picture (IMDb out of ten, then the Rotten Tomatoes
     * one; see {@link UtubotFilmRatings.Score#badge()}). A title whose score this TV does not know keeps its
     * badge empty, as a card of a video without a duration does.
     */
    public static Video card(String type, String id, String name, String poster, @Nullable String subtitle, float share,
                             @Nullable UtubotFilmRatings.Score score) {
        return card(type, id, name, poster, subtitle, share, score, "");
    }

    /**
     * The same poster with its release year ({@code ""} when the catalogue does not say it) next to its scores.
     */
    public static Video card(String type, String id, String name, String poster, @Nullable String subtitle, float share,
                             @Nullable UtubotFilmRatings.Score score, String year) {
        return card(type, id, name, poster, subtitle, share, score, year, 0, 0);
    }

    /**
     * The same poster of a series episode: the card carries the episode, so the details screen opens on it and not on
     * the first unaired one.
     */
    public static Video card(String type, String id, String name, String poster, @Nullable String subtitle, float share,
                             @Nullable UtubotFilmRatings.Score score, int season, int episode) {
        return card(type, id, name, poster, subtitle, share, score, "", season, episode);
    }

    /**
     * The one builder: the poster with its year, the episode it opens and the IMDb number of its score on the
     * card ({@link UtubotFilmCard#imdb}), which the screen report reads; a title with no score keeps 0.
     */
    public static Video card(String type, String id, String name, String poster, @Nullable String subtitle, float share,
                             @Nullable UtubotFilmRatings.Score score, String year, int season, int episode) {
        Video video = new Video();
        video.filmCard = new UtubotFilmCard(type, id, name, poster, season, episode, year);
        video.videoId = "film:" + id;
        video.title = name;
        video.secondTitle = subtitle != null ? subtitle : "";
        video.cardImageUrl = poster;
        video.bgImageUrl = poster;
        video.percentWatched = share > 0 ? share * 100f : -1;
        rebadge(video, score);

        if (score != null) {
            video.filmCard.imdb = score.imdb;
        }

        return video;
    }

    /**
     * The badge of a poster card from the score this TV knows, set on the card where it is: a card drawn before
     * the scores arrived carries them without the row being drawn again. A card with no score keeps no badge, as
     * a card of a video without a duration does.
     */
    public static void rebadge(Video card, @Nullable UtubotFilmRatings.Score score) {
        if (card == null || card.filmCard == null) {
            return;
        }

        String badge = score == null ? "" : score.badge();
        card.badge = badge.isEmpty() ? null : badge;
    }

    /** Opens the film details screen of a poster card (see {@link #start}) */
    public static void open(Context context, Video card) {
        UtubotFilmCard film = card.filmCard;

        if (film == null) {
            return;
        }

        start(context, new Intent().setClassName(context, DETAILS_ACTIVITY)
                .putExtra(EXTRA_TYPE, film.type)
                .putExtra(EXTRA_ID, film.id)
                .putExtra(EXTRA_NAME, film.name)
                .putExtra(EXTRA_POSTER, film.poster)
                .putExtra(EXTRA_SEASON, film.season)
                .putExtra(EXTRA_EPISODE, film.episode));
    }

    /**
     * Starts a film screen: in a task of its own, as every screen of the app is, and carrying the screen that opened it, so its Back
     * goes back there and not to the system (UTB-1258: a Back left to the system ended the app on the owner's TV). A context with no
     * activity in it (a service, the application) carries no screen and its Back is the system's own.
     */
    public static void start(Context context, Intent intent) {
        Activity activity = activityOf(context);

        if (activity != null && Utils.checkActivity(activity)) {
            intent.putExtra(EXTRA_PARENT, activity.getClass().getName());
        }

        try {
            context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        } catch (RuntimeException e) {
            UtubotFilmLog.failed("film details start", null, e);
            throw e;
        }
    }

    /**
     * Back from a film screen: the screen that opened it, brought to the front as it is (its row and position kept, nothing recreated)
     * and this one finished, the way the player has gone back to the details screen since #310. {@code false} when there is no screen
     * to go back to or it could not be started, and then Back is the system's own.
     */
    public static boolean goBack(Activity activity, @Nullable String parent) {
        if (parent == null || parent.isEmpty()) {
            return false;
        }

        try {
            activity.startActivity(new Intent().setClassName(activity.getPackageName(), parent)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT));
            activity.finish();

            return true;
        } catch (RuntimeException e) {
            UtubotFilmLog.failed("film details back", null, e);
            return false;
        }
    }

    /** The activity a context belongs to, through its wrappers, or null when there is none */
    @Nullable
    private static Activity activityOf(Context context) {
        Context current = context;

        while (current instanceof ContextWrapper && !(current instanceof Activity)) {
            current = ((ContextWrapper) current).getBaseContext();
        }

        return current instanceof Activity ? (Activity) current : null;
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

    /** The cards of the one search's Films and Series rows, and which of the two the add-ons rank higher */
    public static final class SearchCards {
        public final List<Video> films = new ArrayList<>();
        public final List<Video> series = new ArrayList<>();
        public boolean seriesFirst;
    }

    /**
     * The cards of `GET /v1/films/search` for the Films and Series rows of the one search: every add-on row's titles sorted by their
     * type, in the add-on's order and the first of a title only, the titles the owner hid left out. The row that holds the better
     * match comes first in the answer, so the first row decides which of the two stands above the other (Dexter: the series).
     */
    public static SearchCards searchCards(List<UtubotStremioClient.SearchRow> found, Predicate<String> hidden) {
        return searchCards(found, hidden, Collections.emptyMap());
    }

    /** The same, with the scores of the titles this TV knows on the badges of their posters */
    public static SearchCards searchCards(List<UtubotStremioClient.SearchRow> found, Predicate<String> hidden,
                                          Map<String, UtubotFilmRatings.Score> scores) {
        SearchCards result = new SearchCards();
        java.util.Set<String> seen = new java.util.HashSet<>();
        boolean decided = false;

        for (UtubotStremioClient.SearchRow row : found) {
            for (ImportedItem item : row.items) {
                if (hidden.test(item.titleId) || !seen.add(item.titleId)) {
                    continue;
                }

                boolean isSeries = UtubotStremioClient.TYPE_SERIES.equals(item.type);

                if (!decided) {
                    result.seriesFirst = isSeries;
                    decided = true;
                }

                (isSeries ? result.series : result.films).add(card(item.type, item.titleId, item.name, item.poster,
                        isSeries ? "Series" : "Film", 0f, scores.get(item.titleId)));
            }
        }

        return result;
    }

    /** A card of the one search that is no title: a row that is loading, failed (OK tries again) or goes on in a chip (OK opens it) */
    public static Video searchNoteCard(String type, String id, String title, String subtitle) {
        Video video = new Video();
        video.filmCard = new UtubotFilmCard(type, id, title, "");
        video.videoId = "film:" + type + ":" + id;
        video.title = title;
        video.secondTitle = subtitle;

        return video;
    }

    /** Whether a card is a note of the one search (see {@link #searchNoteCard}) and not a title */
    public static boolean isSearchNote(Video card) {
        return card != null && card.filmCard != null && (TYPE_SEARCH_LOADING.equals(card.filmCard.type)
                || TYPE_SEARCH_ERROR.equals(card.filmCard.type) || TYPE_SEARCH_MORE.equals(card.filmCard.type)
                || TYPE_SEARCH_NOTHING.equals(card.filmCard.type));
    }

    /** A click on a card: the details screen, or the films search for the search tile */
    public static void onClicked(Context context, Video card) {
        if (card.filmCard != null && "search".equals(card.filmCard.type)) {
            openSearch(context, false);
            return;
        }

        if (isSearchNote(card)) {
            SearchPresenter.instance(context).onSearchNoteClicked(card);
            return;
        }

        open(context, card);
    }
}
