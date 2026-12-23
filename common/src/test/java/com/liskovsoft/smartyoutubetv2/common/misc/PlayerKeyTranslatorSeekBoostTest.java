package com.liskovsoft.smartyoutubetv2.common.misc;

import android.view.KeyEvent;

import org.junit.Test;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

/**
 * The green remote key is the fast seek toggle; the keys around it keep their own jobs.
 */
public class PlayerKeyTranslatorSeekBoostTest {
    @Test
    public void greenKey_isTheSeekBoostKey() {
        assertEquals(KeyEvent.KEYCODE_PROG_GREEN, PlayerKeyTranslator.SEEK_BOOST_KEY);
        assertEquals(184, PlayerKeyTranslator.SEEK_BOOST_KEY);
        assertTrue(PlayerKeyTranslator.isSeekBoostKey(KeyEvent.KEYCODE_PROG_GREEN));
    }

    @Test
    public void otherKeys_areNotTheSeekBoostKey() {
        assertFalse(PlayerKeyTranslator.isSeekBoostKey(KeyEvent.KEYCODE_PROG_RED));
        assertFalse(PlayerKeyTranslator.isSeekBoostKey(KeyEvent.KEYCODE_MEDIA_FAST_FORWARD));
        assertFalse(PlayerKeyTranslator.isSeekBoostKey(KeyEvent.KEYCODE_MEDIA_REWIND));
        assertFalse(PlayerKeyTranslator.isSeekBoostKey(KeyEvent.KEYCODE_DPAD_CENTER));
        assertFalse(PlayerKeyTranslator.isSeekBoostKey(KeyEvent.KEYCODE_PERIOD));
    }
}
