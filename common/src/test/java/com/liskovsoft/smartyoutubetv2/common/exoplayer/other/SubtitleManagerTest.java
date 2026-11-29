package com.liskovsoft.smartyoutubetv2.common.exoplayer.other;

import android.graphics.Bitmap;

import com.google.android.exoplayer2.text.Cue;
import com.google.android.exoplayer2.ui.SubtitleView;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.util.Arrays;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertSame;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class SubtitleManagerTest {
    /**
     * A film's PGS subtitle is a picture without text: it crashed the player (report 35 of #357) and sent the viewer back to the details
     */
    @Test
    public void aPictureCueIsPassedOnWithoutText() {
        SubtitleManager manager = new SubtitleManager(new SubtitleView(RuntimeEnvironment.getApplication()));
        Cue picture = new Cue(Bitmap.createBitmap(2, 2, Bitmap.Config.ARGB_8888), 0.5f, Cue.ANCHOR_TYPE_MIDDLE, 0.9f, Cue.ANCHOR_TYPE_END, 0.2f, 0.1f);
        Cue text = new Cue("Hello");

        List<Cue> result = manager.forceCenterAlignment(Arrays.asList(picture, text));

        assertEquals(2, result.size());
        assertSame(picture, result.get(0));
        assertEquals("Hello", result.get(1).text.toString());
    }
}
