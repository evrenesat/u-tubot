package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotRealDebridClient.Stream;

import org.junit.Test;

import java.util.concurrent.atomic.AtomicInteger;

import static org.junit.Assert.assertEquals;

public class UtubotNeighborFilmTest {
    private static final String SERIES = "tt0118480";
    private static final UtubotFilmPlay CURRENT = new UtubotFilmPlay(SERIES + ":2:16", UtubotRealDebridClient.TYPE_SERIES, SERIES,
            "Stargate SG-1", null, 2, 16, "https://h/current?key=secret", "Stargate.SG-1.S02E16.Heroes.1080p.BluRay", 0L, 0L);
    private static final UtubotFilmsCatalog.Episode NEXT = new UtubotFilmsCatalog.Episode(2, 17, "Episode 17: Holiday");
    private static final Stream STREAM = new Stream("Stargate.SG-1.S02E17.1080p.BluRay", "https://h/next?key=secret", 1080, 9_000);

    @Test
    public void nextEpisodeCarriesTheNameFromTheList() {
        UtubotFilmPlay film = UtubotNeighborFilm.create(CURRENT, NEXT, "", null, STREAM);

        assertEquals("Stargate SG-1 · S02E17 · Holiday", film.displayTitle());
        assertEquals("tt0118480:2:17", film.progressId);
        assertEquals(2, film.season);
        assertEquals(17, film.episode);
        assertEquals("https://h/next?key=secret", film.streamUrl);
    }

    @Test
    public void keptNameIsUsedWhenTheListHasNone() {
        UtubotFilmPlay film = UtubotNeighborFilm.create(CURRENT, new UtubotFilmsCatalog.Episode(2, 17, ""), "Holiday", null, STREAM);

        assertEquals("Stargate SG-1 · S02E17 · Holiday", film.displayTitle());
    }

    @Test
    public void serverNameIsAskedOnlyWhenTheListAndTheKeptNameGiveNone() {
        AtomicInteger asked = new AtomicInteger();

        UtubotFilmPlay fromList = UtubotNeighborFilm.create(CURRENT, NEXT, "", () -> {
            asked.incrementAndGet();
            return "Server";
        }, STREAM);

        assertEquals("Stargate SG-1 · S02E17 · Holiday", fromList.displayTitle());
        assertEquals(0, asked.get());

        UtubotFilmPlay fromServer = UtubotNeighborFilm.create(CURRENT, new UtubotFilmsCatalog.Episode(2, 17, ""), null, () -> {
            asked.incrementAndGet();
            return "Holiday";
        }, STREAM);

        assertEquals("Stargate SG-1 · S02E17 · Holiday", fromServer.displayTitle());
        assertEquals(1, asked.get());
    }

    @Test
    public void lateNameUpdatesTheTitleOfTheSameFilm() {
        UtubotFilmPlay film = UtubotNeighborFilm.create(CURRENT, new UtubotFilmsCatalog.Episode(2, 17, ""), null, () -> null, STREAM);

        assertEquals("Stargate SG-1 · S02E17", film.displayTitle());

        film.setCatalogue("", "Holiday");

        assertEquals("Stargate SG-1 · S02E17 · Holiday", film.displayTitle());
    }

    @Test
    public void fileNameIsTheFallbackWhenNoNameIsKnown() {
        Stream named = new Stream("Stargate.SG-1.S02E17.Holiday.1080p.BluRay", "https://h/next", 1080, 9_000);

        UtubotFilmPlay film = UtubotNeighborFilm.create(CURRENT, new UtubotFilmsCatalog.Episode(2, 17, ""), null, () -> null, named);

        assertEquals("Stargate SG-1 · S02E17 · Holiday", film.displayTitle());
    }
}
