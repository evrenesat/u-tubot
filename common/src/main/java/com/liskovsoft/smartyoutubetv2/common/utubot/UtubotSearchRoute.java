package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.liskovsoft.smartyoutubetv2.common.prefs.SearchData;

/**
 * Where a search from the top bar goes: the Films section searches films and series (the add-on catalogs), every other section searches YouTube.
 */
public final class UtubotSearchRoute {
    public enum Target { YOUTUBE, FILMS }

    private UtubotSearchRoute() {
    }

    public static Target forSection(int sectionId, boolean filmsEnabled) {
        return filmsEnabled && sectionId == UtubotFilmsSection.ID ? Target.FILMS : Target.YOUTUBE;
    }

    /** Our own engine reads the microphone itself: the platform speech service being absent is no reason to skip the recording */
    public static boolean canListen(int engine, boolean platformRecognitionAvailable) {
        return engine == SearchData.SPEECH_RECOGNIZER_UTUBOT || platformRecognitionAvailable;
    }
}
