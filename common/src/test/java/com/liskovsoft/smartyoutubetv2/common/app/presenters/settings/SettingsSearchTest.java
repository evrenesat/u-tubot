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
    public void dialogTitleBeatsPathAndHelp() {
        SettingsIndex.Entry inDialog = entry("5 min", "", "System > General", "Browse refresh");
        SettingsIndex.Entry inPath = entry("Show time", "", "Refresh section", "Time");
        SettingsIndex.Entry inHelp = entry("Show time", "refresh", "System", "Time");

        List<SettingsIndex.Entry> ranked = SettingsSearch.rank("refresh", Arrays.asList(inHelp, inPath, inDialog));

        assertEquals(inDialog, ranked.get(0));
        assertEquals(inPath, ranked.get(1));
        assertEquals(inHelp, ranked.get(2));
    }

    @Test
    public void helpTextMatchFindsTheSetting() {
        SettingsIndex.Entry dimming = entry("Screen dimming", "Lowers the brightness after a pause", "System", "Screen dimming");
        SettingsIndex.Entry other = entry("Screen dimming", "", "System", "Screen dimming");

        List<SettingsIndex.Entry> ranked = SettingsSearch.rank("brightness", Arrays.asList(other, dimming));

        assertEquals(1, ranked.size());
        assertEquals(dimming, ranked.get(0));
    }

    private static SettingsIndex.Entry entry(String title, String help, String path, String dialogTitle) {
        return new SettingsIndex.Entry(title, help, path, dialogTitle, new ArrayList<>());
    }
}
