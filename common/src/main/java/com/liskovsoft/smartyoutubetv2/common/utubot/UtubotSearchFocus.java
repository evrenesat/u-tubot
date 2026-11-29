package com.liskovsoft.smartyoutubetv2.common.utubot;

/**
 * Where the focus of the search screen goes around a recording. While the mic is open the focus stays on the mic button (OK on it ends
 * the recording) and the on-screen keyboard stays shut; the field and the keyboard come back when the owner moves there, or when the
 * recording ended with nothing heard.
 */
public final class UtubotSearchFocus {
    public enum Target { FIELD, MIC }

    private UtubotSearchFocus() {
    }

    /** The screen opened: a mic press that waits for the screen to be shown keeps the focus on the mic */
    public static Target whenScreenOpens(boolean voicePending) {
        return voicePending ? Target.MIC : Target.FIELD;
    }

    /** The recording starts now */
    public static Target whenRecordingStarts() {
        return Target.MIC;
    }

    /** The recording ended; text is what was heard, null when nothing came of it */
    public static Target whenRecordingEnds(String text) {
        return text == null ? Target.FIELD : Target.MIC;
    }

    /** The keyboard may be shown automatically only when the field has the focus */
    public static boolean keyboardAllowed(Target focus, boolean recording) {
        return focus == Target.FIELD && !recording;
    }
}
