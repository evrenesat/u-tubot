package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotFilmTitle.Line;

import org.junit.Test;

import static org.junit.Assert.assertEquals;

public class UtubotFilmTitleTest {
    private static final long GB = 1_024L * 1_024L * 1_024L;

    @Test
    public void aMovieShowsTheCatalogueTitleWithItsYear() {
        Line line = UtubotFilmTitle.build("The Long Voyage", "2021", false, 0, 0, "", "The Long Voyage.2021.1080p.BluRay.x264.DTS-HD.5.1-GRP", 11 * GB);

        assertEquals("The Long Voyage (2021)", line.main);
        assertEquals("1080p \u00b7 DTS-HD 5.1 \u00b7 11.0 GB", line.subtitle);
    }

    @Test
    public void ASeriesShowsTheCatalogueTitleWithTheEpisodeCodeAndTitle() {
        Line line = UtubotFilmTitle.build("Farscape", "", true, 1, 2, "Back and Back and Back to the Future",
                "Farscape.S01E02.Back.and.Back.to.the.Future.1080p.WEB.x264.DDP5.1-GRP", 4 * GB);

        assertEquals("Farscape \u2014 S01E02 \u2014 Back and Back and Back to the Future", line.main);
        assertEquals("1080p \u00b7 DD+ 5.1 \u00b7 4.0 GB", line.subtitle);
    }

    @Test
    public void theCatalogueTitleStandsWithoutAYearOrEpisodeTitle() {
        assertEquals("Heat", UtubotFilmTitle.build("Heat", "", false, 0, 0, "", "Heat.1995.2160p.BluRay.HEVC", 30 * GB).main);
        assertEquals("Farscape \u2014 S02E01", UtubotFilmTitle.build("Farscape", "", true, 2, 1, "", "Farscape.S02E01", 0).main);
    }

    @Test
    public void aFileWithoutACatalogueTitleIsParsed() {
        Line line = UtubotFilmTitle.build("", "", true, 0, 0, "", "Farscape.S01E02.Back.and.Back.to.the.Future.1080p.WEB", 0);

        assertEquals("Farscape \u2014 S01E02 \u2014 Back and Back to the Future", line.main);
        assertEquals("1080p", line.subtitle);
    }

    @Test
    public void aFileWithoutACatalogueTitleIsParsedWithTheOneByOneEpisodeCode() {
        Line line = UtubotFilmTitle.build("", "", true, 1, 2, "", "Farscape.1x02.1080p.WEB", 0);

        assertEquals("Farscape \u2014 S01E02", line.main);
        assertEquals("1080p", line.subtitle);
    }

    @Test
    public void aMovieFileWithoutACatalogueTitleGetsItsYear() {
        Line line = UtubotFilmTitle.build("", "", false, 0, 0, "", "The Long Voyage 2021 1080p WEB-DL", 0);

        assertEquals("The Long Voyage (2021)", line.main);
    }

    @Test
    public void theQualityRegexReadsTheCommonResolutions() {
        assertEquals("2160p", UtubotFilmTitle.build("", "", false, 0, 0, "", "Movie 2160p", 0).subtitle);
        assertEquals("720p", UtubotFilmTitle.build("", "", false, 0, 0, "", "Movie 720p", 0).subtitle);
        assertEquals("1080i", UtubotFilmTitle.build("", "", false, 0, 0, "", "Movie 1080i", 0).subtitle);
    }
}
