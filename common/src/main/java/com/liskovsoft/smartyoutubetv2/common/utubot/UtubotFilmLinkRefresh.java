package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.utubot.cache.FilmCacheSession;

import java.io.IOException;
import java.util.List;

/**
 * The production refresher of a film's cache link: asks the add-on for the same release again and returns its new signed address.
 * It runs on the downloader's thread; the address is never logged.
 */
public final class UtubotFilmLinkRefresh implements FilmCacheSession.LinkRefresher {
    private final UtubotFilmPlay mFilm;
    private final UtubotSettings mSettings;

    public UtubotFilmLinkRefresh(UtubotFilmPlay film, UtubotSettings settings) {
        mFilm = film;
        mSettings = settings;
    }

    @Nullable
    @Override
    public String freshUrl() throws IOException {
        List<UtubotRealDebridClient.Stream> streams = new UtubotRealDebridClient(mSettings.getFilmsAddonUrl(),
                mSettings.getFilmsRealDebridToken()).streamsWithUncachedFallback(mFilm.type, mFilm.progressId, mSettings.getFilmsFewStreams());
        UtubotRealDebridClient.Stream stream = UtubotFilmStreamPick.release(streams, mFilm.releaseKey());

        return stream != null ? stream.url : null;
    }
}
