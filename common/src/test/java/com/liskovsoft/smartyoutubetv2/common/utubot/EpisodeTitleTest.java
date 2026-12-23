package com.liskovsoft.smartyoutubetv2.common.utubot;

import static org.junit.Assert.assertEquals;

import org.junit.Test;

public class EpisodeTitleTest {
    private static final String SG1 = "Stargate SG-1";

    @Test
    public void formatsSeriesCodeAndName() {
        assertEquals("Stargate SG-1 · S01E22 · Within the Serpents Grasp", EpisodeTitle.format(SG1, 1, 22, "Within the Serpents Grasp"));
        assertEquals("Stargate SG-1 · S01E22", EpisodeTitle.format(SG1, 1, 22, ""));
        assertEquals("Stargate SG-1 · S01E22", EpisodeTitle.format(SG1, 1, 22, null));
    }

    @Test
    public void padsSingleDigitsAndKeepsDoubleDigits() {
        assertEquals("Show · S02E05 · Pilot", EpisodeTitle.format("Show", 2, 5, "Pilot"));
        assertEquals("Show · S12E10 · Finale", EpisodeTitle.format("Show", 12, 10, "Finale"));
    }

    @Test
    public void specialsKeepSeasonZero() {
        assertEquals("Show · S00E03 · Behind the Scenes", EpisodeTitle.format("Show", 0, 3, "Behind the Scenes"));
    }

    @Test
    public void anEmptySeriesLeavesOnlyTheRest() {
        assertEquals("S01E22 · Within the Serpents Grasp", EpisodeTitle.format("", 1, 22, "Within the Serpents Grasp"));
        assertEquals("S01E22", EpisodeTitle.format(null, 1, 22, null));
    }

    @Test
    public void noDoubleSpaces() {
        assertEquals("Stargate SG-1 · S01E22 · Within the Serpents Grasp",
                EpisodeTitle.format("  Stargate  SG-1 ", 1, 22, " Within   the\nSerpents Grasp "));
        assertEquals(false, EpisodeTitle.format("A  B", 1, 2, "C  D").contains("  "));
    }

    @Test
    public void nameFromTheFileNameAfterTheTag() {
        assertEquals("Within the Serpents Grasp",
                EpisodeTitle.fromFileName("Stargate.SG-1.S01E22.Within.the.Serpents.Grasp.1080p.BluRay.x264-GRP", 1, 22));
        assertEquals("Within the Serpents Grasp",
                EpisodeTitle.fromFileName("Stargate SG-1 S01E22 Within the Serpents Grasp [1080p].mkv", 1, 22));
    }

    @Test
    public void noNameWhenTheTagIsAnotherEpisodeOrNothingFollows() {
        assertEquals("", EpisodeTitle.fromFileName("Stargate.SG-1.S01E22.1080p.BluRay.x264-GRP", 1, 22));
        assertEquals("", EpisodeTitle.fromFileName("Stargate.SG-1.S01E21.Shadow.Play.1080p", 1, 22));
        assertEquals("", EpisodeTitle.fromFileName(null, 1, 22));
    }

    @Test
    public void catalogueNameWinsThenFileName() {
        assertEquals("Catalogue", EpisodeTitle.resolve("Catalogue", "Show.S01E02.File.Name.720p", 1, 2));
        assertEquals("File Name", EpisodeTitle.resolve("", "Show.S01E02.File.Name.720p", 1, 2));
        assertEquals("", EpisodeTitle.resolve(null, "Show.S01E02.720p", 1, 2));
    }

    @Test
    public void theThreeTitlesFromTheLogAreWhole() {
        assertEquals("Stargate SG-1 · S01E22 · Within the Serpents Grasp",
                EpisodeTitle.format(SG1, 1, 22, "Within the Serpents Grasp"));
        assertEquals("Stargate SG-1 · S01E20", EpisodeTitle.format(SG1, 1, 20, ""));
        assertEquals("Stargate SG-1 · S01E21", EpisodeTitle.format(SG1, 1, 21, null));
    }

    private static EpisodeTitle.Lookup server(String name) {
        return () -> name;
    }

    @Test
    public void theChainTakesTheFirstNameInMemoryThenKeptThenServerThenFileName() {
        assertEquals("In memory", EpisodeTitle.chain("In memory", "Kept", server("Server"), "Show.S01E02.File", 1, 2));
        assertEquals("Kept", EpisodeTitle.chain("", "Kept", server("Server"), "Show.S01E02.File", 1, 2));
        assertEquals("Server", EpisodeTitle.chain(null, null, server("Server"), "Show.S01E02.File", 1, 2));
        assertEquals("File", EpisodeTitle.chain("", "", server(""), "Show.S01E02.File.720p", 1, 2));
    }

    @Test
    public void theServerIsNotAskedWhenAnEarlierStepHasAName() {
        boolean[] asked = {false};

        assertEquals("Kept", EpisodeTitle.chain("", "Kept", () -> {
            asked[0] = true;
            return "Server";
        }, null, 1, 2));
        assertEquals(false, asked[0]);
    }

    @Test
    public void aServerFailureCountsAsNoNameAndTheFileNameStillWorks() {
        assertEquals("File", EpisodeTitle.chain("", "", () -> null, "Show.S01E02.File.720p", 1, 2));
        assertEquals("", EpisodeTitle.chain("", "", () -> null, "Show.S01E02.720p", 1, 2));
        assertEquals("", EpisodeTitle.chain(null, null, null, null, 1, 2));
    }

    @Test
    public void noDoubleSpacesFromAnySource() {
        assertEquals("Within the Serpents Grasp", EpisodeTitle.chain("  Within   the Serpents Grasp  ", "", null, null, 1, 22));
        assertEquals("Show · S01E22", EpisodeTitle.format("Show", 1, 22, EpisodeTitle.chain("", "", () -> "  ", null, 1, 22)));
    }
}
