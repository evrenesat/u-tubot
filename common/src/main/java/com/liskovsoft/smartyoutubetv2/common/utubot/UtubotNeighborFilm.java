package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

/**
 * The film the player opens for the previous or next episode of a series (skip back and skip next): the episode's own stream, with the
 * episode's name so the title reads "Series · S02E17 · Holiday" and not only the code and the release's file name.
 *
 * <p>The name is the first non-empty of the series' episode list (the meta the navigation has just fetched), the name this TV kept for the
 * episode before, the server's name for it (asked off the main thread, see {@link EpisodeTitle#chain}) and the release's file name.
 */
public final class UtubotNeighborFilm {
    private UtubotNeighborFilm() {
    }

    /**
     * The film for {@code episode} on {@code stream}, of the series {@code from} plays. {@code keptName} is the name kept on this TV and
     * {@code server} asks the server for the name when the list and the kept name give none; both may be null.
     */
    public static UtubotFilmPlay create(UtubotFilmPlay from, UtubotFilmsCatalog.Episode episode, @Nullable String keptName,
                                        @Nullable EpisodeTitle.Lookup server, UtubotRealDebridClient.Stream stream) {
        UtubotFilmPlay film = new UtubotFilmPlay(episode.videoId(from.titleId), from.type, from.titleId, from.name, from.poster, episode.season,
                episode.number, stream.url, stream.name, 0L, stream.sizeBytes);
        film.setCatalogue(from.year(), EpisodeTitle.chain(episode.shortTitle(), keptName, server, stream.name, episode.season, episode.number));

        return film;
    }
}
