package com.liskovsoft.smartyoutubetv2.common.exoplayer.other;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.app.models.playback.listener.PlayerEventListener;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.controller.ExoPlayerController;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.lang.reflect.Proxy;

import static org.junit.Assert.assertEquals;

/**
 * The wiring between a player and the plan: {@code ExoPlayerController.release} calls the public setter with 0, so a released film's
 * bitrate is not sized onto the next video another controller opens (a YouTube one keeps the player's own buffer and start rule).
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class FilmPlanWiringTest {
    @Test
    public void aReleasedPlayerClearsTheFilmPlan() {
        FilmBufferPlan.setFilmBitsPerS(30_000_000L);
        Context context = RuntimeEnvironment.getApplication();
        PlayerEventListener listener = (PlayerEventListener) Proxy.newProxyInstance(PlayerEventListener.class.getClassLoader(),
                new Class<?>[]{PlayerEventListener.class}, (proxy, method, args) -> method.getReturnType() == boolean.class ? false : null);
        ExoPlayerController controller = new ExoPlayerController(context, listener);

        controller.release();

        assertEquals(0, FilmBufferPlan.filmBitsPerS());
    }
}