package com.liskovsoft.smartyoutubetv2.tv.ui.modern.playback;

import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.ColorFilter;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.graphics.Shader;
import android.graphics.drawable.Drawable;

import com.google.android.exoplayer2.C;
import com.google.android.exoplayer2.Format;
import com.google.android.exoplayer2.util.MimeTypes;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.selector.TrackSelectorUtil;

/**
 * The scrim behind the player controls: a base dim over the whole picture and a bottom gradient that starts at a top
 * offset. The gradient eases (smoothstep) from transparent to opaque over many dithered stops, so it shows no bands.
 * While HDR or Dolby Vision plays, the gradient is darker and more opaque, ending in black, so the TV's HDR blending
 * keeps it dark instead of grey.
 */
public class ModernPlayerScrim extends Drawable {
    /** Where the gradient reaches its middle alpha, as a fraction of its height */
    static final float GRADIENT_MID_FRACTION = 0.33f;
    /** Alpha of the gradient at its middle (SDR: as the scheme's center color, #70) */
    static final int SDR_MID_ALPHA = 0x70;
    /** HDR and Dolby Vision: more opaque at the middle (#B3) */
    static final int HDR_MID_ALPHA = 0xB3;
    /** HDR and Dolby Vision: the gradient ends in black instead of the scheme's dark color */
    static final int HDR_END_RGB = 0x000000;
    static final int GRADIENT_STOPS = 17;

    private static final int FULL_ALPHA = 255;

    private final Paint mBasePaint = new Paint();
    private final Paint mGradientPaint = new Paint();
    private final int mEndRgb;
    private final int mMidAlpha;
    private final int mTopPx;
    private final int mBaseAlpha;
    private int mAlpha = FULL_ALPHA;

    /**
     * @param baseColor the dim over the whole picture (ARGB)
     * @param rgb the dark color the gradient ends in, without alpha (the scheme's)
     * @param topPx where the gradient starts, from the top of the bounds
     * @param hdr HDR or Dolby Vision plays: a darker, more opaque gradient
     */
    public ModernPlayerScrim(int baseColor, int rgb, int topPx, boolean hdr) {
        mBasePaint.setColor(baseColor);
        mBaseAlpha = Color.alpha(baseColor);
        mEndRgb = hdr ? HDR_END_RGB : rgb & 0xFFFFFF;
        mMidAlpha = hdr ? HDR_MID_ALPHA : SDR_MID_ALPHA;
        mTopPx = topPx;
        mGradientPaint.setDither(true);
    }

    /**
     * True for HDR10, HLG and Dolby Vision: by the transfer function of the picture, the MIME type or the codecs
     */
    public static boolean isHdr(Format format) {
        if (format == null) {
            return false;
        }

        if (format.colorInfo != null) {
            int transfer = format.colorInfo.colorTransfer;

            if (transfer == C.COLOR_TRANSFER_ST2084 || transfer == C.COLOR_TRANSFER_HLG) {
                return true;
            }
        }

        return MimeTypes.VIDEO_DOLBY_VISION.equals(format.sampleMimeType) || TrackSelectorUtil.isHdrFormat(format);
    }

    /**
     * Alpha of the gradient at a fraction of its height (0 at its top, 1 at its bottom)
     */
    static int alphaAt(float fraction, int midAlpha) {
        if (fraction <= GRADIENT_MID_FRACTION) {
            return Math.round(midAlpha * smoothStep(fraction / GRADIENT_MID_FRACTION));
        }

        float rest = (fraction - GRADIENT_MID_FRACTION) / (1 - GRADIENT_MID_FRACTION);
        return Math.round(midAlpha + (255 - midAlpha) * smoothStep(rest));
    }

    private static float smoothStep(float x) {
        float clamped = Math.max(0f, Math.min(1f, x));
        return clamped * clamped * (3 - 2 * clamped);
    }

    @Override
    protected void onBoundsChange(Rect bounds) {
        super.onBoundsChange(bounds);

        int top = Math.min(bounds.top + mTopPx, bounds.bottom);
        int[] colors = new int[GRADIENT_STOPS];
        float[] positions = new float[GRADIENT_STOPS];

        for (int i = 0; i < GRADIENT_STOPS; i++) {
            float fraction = i / (float) (GRADIENT_STOPS - 1);
            colors[i] = (alphaAt(fraction, mMidAlpha) << 24) | mEndRgb;
            positions[i] = fraction;
        }

        mGradientPaint.setShader(new LinearGradient(0, top, 0, bounds.bottom, colors, positions, Shader.TileMode.CLAMP));
    }

    @Override
    public void draw(Canvas canvas) {
        Rect bounds = getBounds();
        canvas.drawRect(bounds, mBasePaint);

        int top = Math.min(bounds.top + mTopPx, bounds.bottom);

        if (top < bounds.bottom) {
            canvas.drawRect(bounds.left, top, bounds.right, bounds.bottom, mGradientPaint);
        }
    }

    @Override
    public void setAlpha(int alpha) {
        // Leanback fades the controls by this alpha (PlaybackFragment.setBgAlpha): scale the base dim's own alpha instead of replacing
        // it, and redraw, or the view keeps the last frame and the scrim stays on screen after the controls are gone
        if (alpha == mAlpha) {
            return;
        }

        mAlpha = alpha;
        mBasePaint.setAlpha(mBaseAlpha * alpha / FULL_ALPHA);
        mGradientPaint.setAlpha(alpha);
        invalidateSelf();
    }

    @Override
    public int getAlpha() {
        return mAlpha;
    }

    @Override
    public void setColorFilter(ColorFilter colorFilter) {
        mBasePaint.setColorFilter(colorFilter);
        mGradientPaint.setColorFilter(colorFilter);
    }

    @Override
    public int getOpacity() {
        return PixelFormat.TRANSLUCENT;
    }
}
