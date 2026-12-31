package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsCatalog.Episode;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsProgress.Entry;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * The one rule for which episode a series details page opens on: the card's episode, then the newest started or finished row, then the
 * marks, then the first aired episode. A finished anchor gives the first aired, unfinished episode after it; when none follows, the
 * anchor itself stays. No clock, store or network is read here: the caller hands the episodes, the card's episode, its lookup and the
 * time.
 */
public final class UtubotSeriesPick {
    /** What the TV knows about one episode: its progress row and whether it carries a Watched mark */
    public interface Known {
        @Nullable
        Entry entry(Episode episode);

        boolean marked(Episode episode);
    }

    /** The episode chosen and the word that says which rule chose it */
    public static final class Pick {
        public final Episode episode;
        public final String reason;

        Pick(Episode episode, String reason) {
            this.episode = episode;
            this.reason = reason;
        }
    }

    private final List<Episode> mEpisodes;
    private final int mCardSeason;
    private final int mCardEpisode;
    private final Known mKnown;
    private final long mNowMs;

    public UtubotSeriesPick(List<Episode> episodes, int cardSeason, int cardEpisode, Known known, long nowMs) {
        List<Episode> ordered = new ArrayList<>(episodes == null ? Collections.emptyList() : episodes);
        Collections.sort(ordered, (a, b) -> Integer.compare(a.season, b.season) == 0
                ? Integer.compare(a.number, b.number)
                : Integer.compare(a.season, b.season));
        mEpisodes = ordered;
        mCardSeason = cardSeason;
        mCardEpisode = cardEpisode;
        mKnown = known;
        mNowMs = nowMs;
    }

    /** The episode to open on and its reason; null for an empty list */
    @Nullable
    public Pick pick() {
        if (mEpisodes.isEmpty()) {
            return null;
        }

        Episode card = cardEpisode();

        if (card != null) {
            if (!finished(card)) {
                return new Pick(card, "card");
            }

            Episode next = firstAiredUnfinishedAfter(card);

            return next != null ? new Pick(next, "card_finished_next") : new Pick(card, "finished_last");
        }

        Episode rowAnchor = newestRow();

        if (rowAnchor != null) {
            if (!finished(rowAnchor)) {
                return new Pick(rowAnchor, "resume");
            }

            Episode next = firstAiredUnfinishedAfter(rowAnchor);

            return next != null ? new Pick(next, "next") : new Pick(rowAnchor, "finished_last");
        }

        Episode lastMarked = lastMarked();

        if (lastMarked != null) {
            Episode next = firstAiredUnfinishedAfter(lastMarked);

            return next != null ? new Pick(next, "after_marks") : new Pick(lastMarked, "finished_last");
        }

        Episode firstAired = firstAired();

        if (firstAired != null) {
            return new Pick(firstAired, "first");
        }

        return new Pick(mEpisodes.get(0), "first");
    }

    /**
     * The episode of one season to open on: the newest started episode of that season, else the first unfinished one after the season's
     * last finished one, else its first episode; null when the list has no episode of that season.
     */
    @Nullable
    public Episode pickInSeason(int season) {
        List<Episode> inSeason = new ArrayList<>();

        for (Episode episode : mEpisodes) {
            if (episode.season == season) {
                inSeason.add(episode);
            }
        }

        if (inSeason.isEmpty()) {
            return null;
        }

        Episode started = null;
        Entry startedEntry = null;

        for (Episode episode : inSeason) {
            Entry entry = mKnown.entry(episode);

            if (entry == null || finished(episode) || entry.positionMs < UtubotFilmsProgress.MIN_RESUME_MS) {
                continue;
            }

            if (startedEntry == null || entry.updatedAt > startedEntry.updatedAt) {
                started = episode;
                startedEntry = entry;
            }
        }

        if (started != null) {
            return started;
        }

        Episode lastFinished = null;

        for (Episode episode : inSeason) {
            if (finished(episode)) {
                lastFinished = episode;
            }
        }

        if (lastFinished != null) {
            for (Episode episode : inSeason) {
                if (episode.number > lastFinished.number && !finished(episode)) {
                    return episode;
                }
            }
        }

        return inSeason.get(0);
    }

    @Nullable
    private Episode cardEpisode() {
        if (mCardSeason <= 0 || mCardEpisode <= 0) {
            return null;
        }

        for (Episode episode : mEpisodes) {
            if (episode.season == mCardSeason && episode.number == mCardEpisode) {
                return episode;
            }
        }

        return null;
    }

    /** The newest row of the list that is finished at 90 % or has 30 s or more */
    @Nullable
    private Episode newestRow() {
        Episode anchor = null;
        Entry anchorEntry = null;

        for (Episode episode : mEpisodes) {
            Entry entry = mKnown.entry(episode);

            if (entry == null || (!entry.isWatched() && entry.positionMs < UtubotFilmsProgress.MIN_RESUME_MS)) {
                continue;
            }

            if (anchorEntry == null || entry.updatedAt > anchorEntry.updatedAt) {
                anchor = episode;
                anchorEntry = entry;
            }
        }

        return anchor;
    }

    @Nullable
    private Episode lastMarked() {
        Episode last = null;

        for (Episode episode : mEpisodes) {
            if (mKnown.marked(episode)) {
                last = episode;
            }
        }

        return last;
    }

    @Nullable
    private Episode firstAired() {
        for (Episode episode : mEpisodes) {
            if (episode.isAired(mNowMs)) {
                return episode;
            }
        }

        return null;
    }

    @Nullable
    private Episode firstAiredUnfinishedAfter(Episode anchor) {
        for (Episode episode : mEpisodes) {
            boolean after = episode.season > anchor.season || (episode.season == anchor.season && episode.number > anchor.number);

            if (after && episode.isAired(mNowMs) && !finished(episode)) {
                return episode;
            }
        }

        return null;
    }

    /** A progress row at 90 % or a Watched mark */
    private boolean finished(Episode episode) {
        Entry entry = mKnown.entry(episode);

        return (entry != null && entry.isWatched()) || mKnown.marked(episode);
    }
}
