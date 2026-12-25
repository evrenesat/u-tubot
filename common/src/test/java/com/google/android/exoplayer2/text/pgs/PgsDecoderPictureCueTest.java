package com.google.android.exoplayer2.text.pgs;

import com.google.android.exoplayer2.text.Cue;
import com.google.android.exoplayer2.text.Subtitle;
import com.google.android.exoplayer2.text.SubtitleDecoderException;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;

/**
 * The picture subtitles of a film file reach the screen as picture cues: this decoder turns the segments of a PGS stream into cues
 * with a bitmap and no text, which the subtitle view draws (UTB-2266, the refusal the player's decoders do not support is dropped).
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class PgsDecoderPictureCueTest {
    private static final int PALETTE = 0x14;
    private static final int BITMAP = 0x15;
    private static final int IDENTIFIER = 0x16;
    private static final int END = 0x80;

    /** A palette, an identifier, a two by two white bitmap and the end of the presentation: one picture cue comes out */
    @Test
    public void aPgsPresentationDecodesToOnePictureCue() throws SubtitleDecoderException, IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        writeSection(out, PALETTE, palette());
        writeSection(out, IDENTIFIER, identifier());
        writeSection(out, BITMAP, bitmap());
        writeSection(out, END, new byte[0]);

        Subtitle subtitle = new PgsDecoder().decode(out.toByteArray(), out.toByteArray().length, false);
        List<Cue> cues = subtitle.getCues(0);

        assertEquals(1, cues.size());
        Cue cue = cues.get(0);
        assertNull(cue.text);
        assertNotNull(cue.bitmap);
        assertEquals(2, cue.bitmap.getWidth());
        assertEquals(2, cue.bitmap.getHeight());
    }

    /** One entry: index 1 is white (y 255, cb cr 128, opaque) */
    private static byte[] palette() {
        return new byte[]{0, 0, 1, (byte) 255, (byte) 128, (byte) 128, (byte) 255};
    }

    /** A 640x360 plane, the bitmap at 100,300 */
    private static byte[] identifier() {
        byte[] bytes = new byte[19];
        bytes[0] = 2;
        bytes[1] = (byte) 0x80; // plane width 640
        bytes[2] = 1;
        bytes[3] = 104; // plane height 360
        bytes[15] = 0;
        bytes[16] = 100; // bitmap x 100
        bytes[17] = 1;
        bytes[18] = 44; // bitmap y 300

        return bytes;
    }

    /** A base section: a 2x2 bitmap, every pixel index 1 */
    private static byte[] bitmap() {
        return new byte[]{0, 0, 0, (byte) 0x80, 0, 0, 8, 0, 2, 0, 2, 1, 1, 1, 1};
    }

    private static void writeSection(ByteArrayOutputStream out, int type, byte[] payload) throws IOException {
        out.write(type);
        out.write(payload.length >> 8);
        out.write(payload.length);
        out.write(payload);
    }
}
