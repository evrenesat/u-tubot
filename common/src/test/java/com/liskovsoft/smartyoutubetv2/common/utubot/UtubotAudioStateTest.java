package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;
import android.media.AudioManager;

import org.junit.After;
import org.junit.Rule;
import org.junit.Test;
import org.junit.rules.TemporaryFolder;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertTrue;

/**
 * The diagnostic audio read of {@link UtubotAudioState} (UTB-1324): the line's keys in order, one event when the player log is
 * on, nothing when it is off, and a read that throws reported as {@code n/a} for its key alone.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotAudioStateTest {
    @Rule
    public TemporaryFolder mFolder = new TemporaryFolder();

    @After
    public void tearDown() {
        UtubotPlayerLog.useForTesting(null);
        UtubotPlayerLog.setEnabled(true);
    }

    private static Context context() {
        return RuntimeEnvironment.getApplication();
    }

    private static AudioManager audioManager() {
        return (AudioManager) context().getSystemService(Context.AUDIO_SERVICE);
    }

    @Test
    public void describePrintsTheKeysInOrderWithTheMoment() {
        AudioManager audioManager = audioManager();
        audioManager.setMode(AudioManager.MODE_NORMAL);
        audioManager.setStreamVolume(AudioManager.STREAM_MUSIC, 5, 0);

        String detail = UtubotAudioState.describe(audioManager, UtubotAudioState.MOMENT_MIC_START);
        int max = audioManager.getStreamMaxVolume(AudioManager.STREAM_MUSIC);

        assertEquals("moment=mic.start mode=normal micMute=false musicMute=false musicVol=5/" + max + " musicActive=false", detail);
    }

    @Test
    public void logAddsOneAudioStateEventToThePlayerLog() {
        UtubotPlayerLog.useForTesting(UtubotPlayerLog.createForTesting(mFolder.getRoot(), 8, 4096, 3));

        UtubotAudioState.log(context(), UtubotAudioState.MOMENT_PLAYER_OPEN);

        List<String> tail = UtubotPlayerLog.tail(10);
        assertEquals(1, tail.size());
        assertTrue(tail.get(0), tail.get(0).contains("audio.state"));
        assertTrue(tail.get(0), tail.get(0).contains("moment=player.open"));
    }

    @Test
    public void noAudioStateEventIsAddedWhenThePlayerLogIsOff() {
        UtubotPlayerLog.useForTesting(UtubotPlayerLog.createForTesting(mFolder.getRoot(), 8, 4096, 3));
        UtubotPlayerLog.setEnabled(false);

        UtubotAudioState.log(context(), UtubotAudioState.MOMENT_PLAYER_OPEN);

        assertTrue(UtubotPlayerLog.tail(10).isEmpty());
    }

    @Test
    public void aThrowingReadIsNAForItsKeyAloneAndDoesNotThrow() {
        AudioManager audioManager = audioManager();
        audioManager.setMode(AudioManager.MODE_NORMAL);
        UtubotAudioState.Reads throwing = new UtubotAudioState.FromManager(audioManager) {
            @Override
            public String musicVolume() {
                throw new IllegalStateException("boom");
            }
        };

        String detail = UtubotAudioState.describe(throwing, UtubotAudioState.MOMENT_MIC_START);

        assertTrue(detail, detail.contains("musicVol=n/a"));
        assertTrue(detail, detail.contains("mode=normal"));
        assertTrue(detail, detail.contains("musicActive=false"));
    }
}
