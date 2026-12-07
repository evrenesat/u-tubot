package com.liskovsoft.smartyoutubetv2.tv.ui.modern.playback;

import android.app.Application;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Rect;

import com.google.android.exoplayer2.C;
import com.google.android.exoplayer2.Format;
import com.google.android.exoplayer2.video.ColorInfo;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.ConscryptMode;
import org.robolectric.annotation.GraphicsMode;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 33, application = Application.class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@ConscryptMode(ConscryptMode.Mode.OFF)
public class ModernPlayerScrimTest {
    private static final int WIDTH = 1920;
    private static final int HEIGHT = 1080;
    private static final int TOP_PX = 243;
    private static final int SCHEME_DARK = 0x131313;
    private static final int BASE_DIM = 0x4D000000;
    private static final int FRAME_GREY = 0xFF808080;
    /** Largest allowed step between adjacent rows (out of 255): the gradient must show no band edge */
    private static final int MAX_STEP = 2;
    /** Allowed rise going down a column (dither noise) */
    private static final int MONOTONIC_TOLERANCE = 1;

    @Test
    public void alpha_isEaseFromZeroToFull() {
        assertEquals(0, ModernPlayerScrim.alphaAt(0f, ModernPlayerScrim.SDR_MID_ALPHA));
        assertEquals(ModernPlayerScrim.SDR_MID_ALPHA, ModernPlayerScrim.alphaAt(ModernPlayerScrim.GRADIENT_MID_FRACTION, ModernPlayerScrim.SDR_MID_ALPHA));
        assertEquals(255, ModernPlayerScrim.alphaAt(1f, ModernPlayerScrim.SDR_MID_ALPHA));
    }

    @Test
    public void sdr_renderedRowsAreMonotonicWithoutSteps() {
        int[] column = renderColumn(new ModernPlayerScrim(BASE_DIM, SCHEME_DARK, TOP_PX, false));
        assertNoSteps(column);
        assertMonotonicDown(column);
    }

    @Test
    public void sdr_gradientEndsInSchemeDark() {
        int[] column = renderColumn(new ModernPlayerScrim(BASE_DIM, SCHEME_DARK, TOP_PX, false));
        int bottom = column[HEIGHT - 1];
        assertTrue(Math.abs(red(bottom) - red(SCHEME_DARK)) <= 2);
    }

    @Test
    public void hdr_renderedRowsAreMonotonicWithoutSteps() {
        int[] column = renderColumn(new ModernPlayerScrim(BASE_DIM, SCHEME_DARK, TOP_PX, true));
        assertNoSteps(column);
        assertMonotonicDown(column);
    }

    @Test
    public void hdr_isDarkerThanSdrAtTheBottom() {
        int sdr = renderColumn(new ModernPlayerScrim(BASE_DIM, SCHEME_DARK, TOP_PX, false))[HEIGHT - 1];
        int hdr = renderColumn(new ModernPlayerScrim(BASE_DIM, SCHEME_DARK, TOP_PX, true))[HEIGHT - 1];
        assertTrue("hdr " + red(hdr) + " sdr " + red(sdr), red(hdr) < red(sdr));
    }

    @Test
    public void hdr_isDarkerThanSdrOverTheMidGreyFrame() {
        int[] sdr = renderColumn(new ModernPlayerScrim(BASE_DIM, SCHEME_DARK, TOP_PX, false));
        int[] hdr = renderColumn(new ModernPlayerScrim(BASE_DIM, SCHEME_DARK, TOP_PX, true));
        int from = HEIGHT * 3 / 4;
        for (int y = from; y < HEIGHT; y++) {
            assertTrue("row " + y, red(hdr[y]) <= red(sdr[y]));
        }
    }

    @Test
    public void isHdr_byTransferFunctionOrMimeOrCodec() {
        assertFalse(ModernPlayerScrim.isHdr(null));
        assertFalse(ModernPlayerScrim.isHdr(format(null, "video/avc", null, 1920, 1080, null)));
        assertTrue(ModernPlayerScrim.isHdr(withColor(C.COLOR_TRANSFER_ST2084)));
        assertTrue(ModernPlayerScrim.isHdr(withColor(C.COLOR_TRANSFER_HLG)));
        assertFalse(ModernPlayerScrim.isHdr(withColor(C.COLOR_TRANSFER_SDR)));
        assertTrue(ModernPlayerScrim.isHdr(format(null, "video/dolby-vision", null, 3840, 2160, null)));
        assertTrue(ModernPlayerScrim.isHdr(format("331", "video/webm", "vp9.2", 3840, 2160, null)));
    }

    private static Format withColor(int transfer) {
        ColorInfo color = new ColorInfo(C.COLOR_SPACE_BT2020, C.COLOR_RANGE_LIMITED, transfer, null);
        return format(null, "video/avc", null, 3840, 2160, color);
    }

    private static Format format(String id, String mimeType, String codecs, int width, int height, ColorInfo color) {
        return Format.createVideoSampleFormat(id, mimeType, codecs, Format.NO_VALUE, Format.NO_VALUE, width, height,
                Format.NO_VALUE, null, 0, 1f, null, Format.NO_VALUE, color, null);
    }

    /**
     * Renders the scrim over a mid-grey frame at 1920x1080 and returns the red channel of the middle column, row by row
     */
    private static int[] renderColumn(ModernPlayerScrim scrim) {
        Bitmap bitmap = Bitmap.createBitmap(WIDTH, HEIGHT, Bitmap.Config.ARGB_8888);
        bitmap.eraseColor(FRAME_GREY);
        Canvas canvas = new Canvas(bitmap);
        scrim.setBounds(new Rect(0, 0, WIDTH, HEIGHT));
        scrim.draw(canvas);

        int[] column = new int[HEIGHT];
        for (int y = 0; y < HEIGHT; y++) {
            column[y] = bitmap.getPixel(WIDTH / 2, y);
        }
        return column;
    }

    private static void assertNoSteps(int[] column) {
        for (int y = 1; y < column.length; y++) {
            int step = Math.abs(red(column[y]) - red(column[y - 1]));
            assertTrue("step " + step + " at row " + y, step <= MAX_STEP);
        }
    }

    private static void assertMonotonicDown(int[] column) {
        for (int y = 1; y < column.length; y++) {
            assertTrue("rises at row " + y, red(column[y]) <= red(column[y - 1]) + MONOTONIC_TOLERANCE);
        }
    }

    private static int red(int color) {
        return Color.red(color);
    }

    @Test
    public void fadeOut_redrawsAndLeavesNothingOnScreen() {
        ModernPlayerScrim scrim = new ModernPlayerScrim(BASE_DIM, SCHEME_DARK, TOP_PX, false);
        final int[] redraws = {0};
        scrim.setCallback(new android.graphics.drawable.Drawable.Callback() {
            @Override public void invalidateDrawable(android.graphics.drawable.Drawable who) { redraws[0]++; }
            @Override public void scheduleDrawable(android.graphics.drawable.Drawable who, Runnable what, long when) { }
            @Override public void unscheduleDrawable(android.graphics.drawable.Drawable who, Runnable what) { }
        });

        scrim.setAlpha(0);

        assertTrue("the view must redraw when Leanback fades the controls out", redraws[0] > 0);
        assertEquals(0, scrim.getAlpha());
        for (int pixel : renderColumn(scrim)) {
            assertEquals("a faded-out scrim leaves the picture untouched", FRAME_GREY, pixel);
        }
    }

    @Test
    public void fullAlpha_keepsTheBaseDimTranslucent() {
        ModernPlayerScrim scrim = new ModernPlayerScrim(BASE_DIM, SCHEME_DARK, TOP_PX, false);
        int before = renderColumn(scrim)[0];

        scrim.setAlpha(0);
        scrim.setAlpha(255);

        assertEquals("fading out and in again draws the same base dim, not an opaque one", before, renderColumn(scrim)[0]);
    }
}
