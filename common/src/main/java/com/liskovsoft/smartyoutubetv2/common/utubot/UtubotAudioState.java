package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.media.AudioManager;
import android.os.Build;

import androidx.annotation.Nullable;

import java.util.function.Supplier;

/**
 * The diagnostic read of the TV's audio system around a u·tubot playback and microphone use (UTB-1324): when the sound is gone
 * until a reboot, the player's log has to show what the audio system looked like at every moment, so a muted stream or a stuck
 * audio mode can be told apart from a failure inside another app. The class only reads — it never asks for audio focus, never
 * mutes and never changes a volume — and every value is read defensively, so a failing read is reported as {@code n/a} and never
 * throws into playback.
 */
public final class UtubotAudioState {
    /** The four moments a line is written at (UTB-1324-1). */
    public static final String MOMENT_PLAYER_OPEN = "player.open";
    public static final String MOMENT_PLAYER_RELEASE = "player.release";
    public static final String MOMENT_MIC_START = "mic.start";
    public static final String MOMENT_MIC_END = "mic.end";

    private static final String EVENT = "audio.state";
    private static final String NA = "n/a";
    /** {@link AudioManager#isStreamMute(int)} was added in API 23; below it the key is {@code n/a}. */
    private static final int IS_STREAM_MUTE_MIN_SDK = 23;

    private UtubotAudioState() {
    }

    /**
     * Writes one {@code audio.state} line for {@code moment} to the player log, when the log is on. Never throws.
     */
    public static void log(Context context, String moment) {
        if (!UtubotPlayerLog.isEnabled()) {
            return;
        }

        AudioManager audioManager = null;

        try {
            audioManager = (AudioManager) context.getSystemService(Context.AUDIO_SERVICE);
        } catch (RuntimeException ignored) {
            // No audio service to read: every value is n/a.
        }

        UtubotPlayerLog.event(EVENT, describe(audioManager, moment));
    }

    /**
     * The detail line, in order: {@code moment=<moment> mode=<mode> micMute=<micMute> musicMute=<musicMute>
     * musicVol=<volume>/<max> musicActive=<musicActive>}. A null manager, a value below API 23 or a read that throws is {@code n/a}.
     */
    static String describe(@Nullable AudioManager audioManager, String moment) {
        return describe(new FromManager(audioManager), moment);
    }

    /**
     * The same line, reading each value through {@code reads} so a read that throws is {@code n/a} for that value alone and never
     * escapes. Package-visible for the test that supplies a reader which throws.
     */
    static String describe(Reads reads, String moment) {
        return "moment=" + moment
                + " mode=" + safe(reads::mode)
                + " micMute=" + safe(reads::micMute)
                + " musicMute=" + safe(reads::musicMute)
                + " musicVol=" + safe(() -> reads.musicVolume() + "/" + reads.musicMaxVolume())
                + " musicActive=" + safe(reads::musicActive);
    }

    private static String safe(Supplier<String> read) {
        try {
            String value = read.get();
            return value == null ? NA : value;
        } catch (RuntimeException e) {
            return NA;
        }
    }

    private static String modeName(int mode) {
        switch (mode) {
            case AudioManager.MODE_NORMAL:
                return "normal";
            case AudioManager.MODE_RINGTONE:
                return "ringtone";
            case AudioManager.MODE_IN_CALL:
                return "in-call";
            case AudioManager.MODE_IN_COMMUNICATION:
                return "in-communication";
            default:
                return "unknown";
        }
    }

    /** The audio values; {@link FromManager} reads a real {@link AudioManager}, a test can pass a reader that throws. */
    interface Reads {
        String mode();

        String micMute();

        String musicMute();

        String musicVolume();

        String musicMaxVolume();

        String musicActive();
    }

    /** Reads the values from an {@link AudioManager}; a null manager or a pre-API-23 {@code isStreamMute} is {@link #NA}. */
    static class FromManager implements Reads {
        @Nullable
        private final AudioManager mManager;

        FromManager(@Nullable AudioManager manager) {
            mManager = manager;
        }

        @Override
        public String mode() {
            return mManager == null ? NA : modeName(mManager.getMode());
        }

        @Override
        public String micMute() {
            return mManager == null ? NA : String.valueOf(mManager.isMicrophoneMute());
        }

        @Override
        public String musicMute() {
            if (mManager == null) {
                return NA;
            }

            return Build.VERSION.SDK_INT >= IS_STREAM_MUTE_MIN_SDK
                    ? String.valueOf(mManager.isStreamMute(AudioManager.STREAM_MUSIC))
                    : NA;
        }

        @Override
        public String musicVolume() {
            return mManager == null ? NA : String.valueOf(mManager.getStreamVolume(AudioManager.STREAM_MUSIC));
        }

        @Override
        public String musicMaxVolume() {
            return mManager == null ? NA : String.valueOf(mManager.getStreamMaxVolume(AudioManager.STREAM_MUSIC));
        }

        @Override
        public String musicActive() {
            return mManager == null ? NA : String.valueOf(mManager.isMusicActive());
        }
    }
}
