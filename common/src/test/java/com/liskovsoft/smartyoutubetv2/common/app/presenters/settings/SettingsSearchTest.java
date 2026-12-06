package com.liskovsoft.smartyoutubetv2.common.app.presenters.settings;

import org.junit.Test;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;

public class SettingsSearchTest {
    @Test
    public void titleBeatsPathAndHelp() {
        SettingsIndex.Entry inTitle = entry("Refresh period", "", "System > General", "Browse refresh");
        SettingsIndex.Entry inPath = entry("Show time", "", "Refresh section", "Time");
        SettingsIndex.Entry inHelp = entry("Show time", "how often the refresh runs", "System", "Time");

        List<SettingsIndex.Entry> ranked = SettingsSearch.rank("refresh", Arrays.asList(inHelp, inPath, inTitle));

        assertEquals(inTitle, ranked.get(0));
        assertEquals(inPath, ranked.get(1));
        assertEquals(inHelp, ranked.get(2));
    }

    @Test
    public void helpTextMatchFindsTheHomeRefreshPeriod() {
        SettingsIndex.Entry refresh = entry("Browse refresh", "Refresh the home rows every few minutes", "System > General", "Browse refresh");
        SettingsIndex.Entry other = entry("Screen dimming", "Dim the screen", "System > General", "Screen dimming");

        List<SettingsIndex.Entry> ranked = SettingsSearch.rank("refresh", Arrays.asList(other, refresh));

        assertEquals(1, ranked.size());
        assertEquals(refresh, ranked.get(0));
    }

    @Test
    public void accentInsensitive() {
        SettingsIndex.Entry entry = entry("Vidéo", "", "Player", "Video");

        assertEquals(entry, SettingsSearch.rank("video", Arrays.asList(entry)).get(0));
        assertEquals(entry, SettingsSearch.rank("VIDÉO", Arrays.asList(entry)).get(0));
    }

    @Test
    public void everyWordMustMatch() {
        SettingsIndex.Entry home = entry("Home refresh", "", "System", "Home");
        SettingsIndex.Entry other = entry("Home", "", "System", "Home");

        List<SettingsIndex.Entry> ranked = SettingsSearch.rank("home refresh", Arrays.asList(other, home));

        assertEquals(1, ranked.size());
        assertEquals(home, ranked.get(0));
    }

    @Test
    public void subsequenceMatchesTitleOnly() {
        SettingsIndex.Entry title = entry("Refresh", "", "System", "Refresh");
        SettingsIndex.Entry none = entry("Dimming", "", "System", "Dimming");

        List<SettingsIndex.Entry> ranked = SettingsSearch.rank("rfrsh", Arrays.asList(none, title));

        assertEquals(1, ranked.size());
        assertEquals(title, ranked.get(0));
    }

    @Test
    public void blankQueryGivesNothing() {
        SettingsIndex.Entry entry = entry("Refresh", "", "System", "Refresh");

        assertTrue(SettingsSearch.rank("   ", Arrays.asList(entry)).isEmpty());
        assertTrue(SettingsSearch.rank(null, Arrays.asList(entry)).isEmpty());
    }

    @Test
    public void resultsAreCapped() {
        List<SettingsIndex.Entry> entries = new ArrayList<>();
        for (int i = 0; i < SettingsSearch.MAX_RESULTS + 10; i++) {
            entries.add(entry("Refresh " + i, "", "System", "Refresh"));
        }

        assertEquals(SettingsSearch.MAX_RESULTS, SettingsSearch.rank("refresh", entries).size());
    }

    private static SettingsIndex.Entry entry(String title, String help, String path, String dialogTitle) {
        return new SettingsIndex.Entry(title, help, path, dialogTitle, title, new ArrayList<>());
    }
}
