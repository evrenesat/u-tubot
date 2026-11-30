package com.liskovsoft.smartyoutubetv2.common.utubot;

/**
 * When a voice recording should end by itself: some time of silence after speech, or no speech at
 * all for a while. Fed one chunk at a time with its loudness and length; pure and unit-tested.
 */
final class UtubotSilenceGate {
    /** Silence after speech that ends the recording. */
    static final int END_SILENCE_MS = 1_500;
    /** Without any speech the recording ends after this long. */
    static final int NO_SPEECH_MS = 7_000;

    /** Silence after speech that ends a long description (a film cut is described in several breaths). */
    static final int DESCRIBE_END_SILENCE_MS = 4_000;

    private final int mEndSilenceMs;
    private int mHeardMs;
    private int mSilentMs;
    private boolean mSpoke;

    UtubotSilenceGate() {
        this(END_SILENCE_MS);
    }

    UtubotSilenceGate(int endSilenceMs) {
        mEndSilenceMs = endSilenceMs;
    }

    /** @return true when the recording should stop now */
    boolean onChunk(float rms, int chunkMs) {
        mHeardMs += chunkMs;

        if (rms > UtubotSpeechProbe.USABLE_RMS_FLOOR) {
            mSpoke = true;
            mSilentMs = 0;
            return false;
        }

        mSilentMs += chunkMs;

        return mSpoke ? mSilentMs >= mEndSilenceMs : mHeardMs >= NO_SPEECH_MS;
    }
}
