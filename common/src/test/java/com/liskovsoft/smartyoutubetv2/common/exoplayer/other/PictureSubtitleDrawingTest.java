package com.liskovsoft.smartyoutubetv2.common.exoplayer.other;

import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;

import com.google.android.exoplayer2.text.Cue;
import com.google.android.exoplayer2.ui.SubtitleView;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;

import java.util.Collections;

import static org.junit.Assert.assertEquals;

/**
 * The picture subtitle of a film file reaches the screen: the subtitle view draws the bitmap cue the player's PGS decoder makes, where
 * the cue places it (UTB-2266, the refusal the player's decoders do not support is dropped). Real graphics, so the pixels are read.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class PictureSubtitleDrawingTest {
    @Test
    public void theSubtitleViewDrawsThePictureCue() {
        SubtitleView view = new SubtitleView(RuntimeEnvironment.getApplication());
        Bitmap picture = Bitmap.createBitmap(10, 10, Bitmap.Config.ARGB_8888);
        picture.eraseColor(Color.RED);
        view.setCues(Collections.singletonList(
                new Cue(picture, 0.5f, Cue.ANCHOR_TYPE_MIDDLE, 0.9f, Cue.ANCHOR_TYPE_END, 0.2f, 0.1f)));
        view.measure(1920, 1080);
        view.layout(0, 0, 1920, 1080);

        Bitmap screen = Bitmap.createBitmap(1920, 1080, Bitmap.Config.ARGB_8888);
        screen.eraseColor(Color.BLACK);
        view.draw(new Canvas(screen));

        // The cue is 20% wide, centred, 10% high, its bottom at 90% of the height: its middle is red
        assertEquals(Color.RED, screen.getPixel(960, 918));
        // Outside the cue the screen stays black
        assertEquals(Color.BLACK, screen.getPixel(100, 100));
    }
}
