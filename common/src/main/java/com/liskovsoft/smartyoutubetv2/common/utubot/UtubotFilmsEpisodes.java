package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmsCatalog.Episode;

import java.io.InterruptedIOException;
import java.util.List;

/**
 * Fetches the episode list of the series in Continue watching whose list is missing or stale, so the row can name the next episode on a TV
 * that never opened the series' details screen. Each title is asked for at most once per {@link UtubotFilmsProgress#EPISODE_REQUEST_GAP_MS}.
 */
public final class UtubotFilmsEpisodes {

    /** The catalogue's episodes of one series; an empty list when it has none */
    public interface Fetch {
        List<Episode> episodes(String titleId) throws Exception;
    }

    private UtubotFilmsEpisodes() {
    }

    /**
     * Requests the due series one by one and keeps each list that came back. A failure is logged and the title is retried after the rate
     * limit. A request interrupted by the caller (the screen went away) gives its right back and ends the run. Returns how many lists were
     * stored.
     */
    public static int refresh(UtubotFilmsProgress progress, Fetch fetch, long now) {
        int stored = 0;

        for (String titleId : progress.seriesNeedingEpisodes(now)) {
            if (!progress.claimEpisodeRequest(titleId, now)) {
                continue;
            }

            try {
                List<Episode> episodes = fetch.episodes(titleId);

                if (episodes != null && !episodes.isEmpty()) {
                    progress.rememberEpisodes(titleId, episodes, now);
                    stored++;
                }
            } catch (Exception e) {
                if (e instanceof InterruptedIOException || Thread.currentThread().isInterrupted()) {
                    progress.releaseEpisodeRequest(titleId);

                    break;
                }

                UtubotFilmLog.failed("continue episodes", null, e);
            }
        }

        return stored;
    }
}
