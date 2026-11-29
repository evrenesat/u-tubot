package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.prefs.SearchData;

/**
 * Where a search from the top bar goes: the Films section searches films and series (the add-on catalogs), every other section searches YouTube.
 */
public final class UtubotSearchRoute {
    public enum Target { YOUTUBE, FILMS }

    /** Every way into the search screen. Each one asks the same question (see {@link #forEntry}), so none can skip it. */
    public enum Entry {
        TOP_BAR_SEARCH, TOP_BAR_MIC, FILMS_TILE, SEARCH_KEY, VOICE_KEY, LETTER_KEY, GLOBAL_KEY, LAUNCHER, PLAYER, INTENT
    }

    private UtubotSearchRoute() {
    }

    public static Target forSection(int sectionId, boolean filmsEnabled) {
        return filmsEnabled && sectionId == UtubotFilmsSection.ID ? Target.FILMS : Target.YOUTUBE;
    }

    /**
     * The mode of a search that starts from a screen. Only the browse screen has a Films section, so a search from the player, the
     * launcher or an intent is a YouTube search. On the browse screen the current section decides, wherever the focus is (rail, top bar,
     * a Films row or a tile), and the entry does not matter.
     */
    public static Target forEntry(Entry entry, boolean onBrowseScreen, int sectionId, boolean filmsEnabled) {
        return onBrowseScreen ? forSection(sectionId, filmsEnabled) : Target.YOUTUBE;
    }

    /** One line for the player log: which entry, which mode, which section */
    public static String describe(Entry entry, Target target, int sectionId, boolean voice) {
        return "entry=" + entry + " mode=" + target + " section=" + sectionId + " voice=" + voice;
    }

    /** Our own engine reads the microphone itself: the platform speech service being absent is no reason to skip the recording */
    public static boolean canListen(int engine, boolean platformRecognitionAvailable) {
        return engine == SearchData.SPEECH_RECOGNIZER_UTUBOT || platformRecognitionAvailable;
    }
}
