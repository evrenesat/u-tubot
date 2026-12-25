package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.app.Activity;

import com.google.android.exoplayer2.text.Cue;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;

import java.util.Collections;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

/**
 * The TV's switch for ALL-CAPS subtitles: on by default, kept on this device and passed to the reader of the track at once.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotSubtitleCaseSettingTest {
    private static final String KEY = "subtitle_case";
    private Activity mActivity;
    private UtubotSettings mSettings;

    @Before
    public void setUp() {
        mActivity = Robolectric.buildActivity(Activity.class).setup().get();
        mSettings = UtubotSettings.instance(mActivity);
        StoredSettings.cleared(mSettings).commit();
        UtubotFilmSubtitleText.selectTrack(false, null);
    }

    @Test
    public void theSwitchIsOnUntilTheViewerTurnsItOff() {
        assertTrue(mSettings.isSubtitleCaseEnabled());

        mSettings.setSubtitleCaseEnabled(false);

        assertFalse(mSettings.isSubtitleCaseEnabled());
        assertEquals(false, StoredSettings.prefsOf(mSettings).getBoolean(KEY, true));
        assertEquals(false, mSettings.getSyncedValue(KEY));

        mSettings.setSubtitleCaseEnabled(true);

        assertTrue(mSettings.isSubtitleCaseEnabled());
        assertEquals(true, mSettings.getSyncedValue(KEY));
    }

    @Test
    public void aKeyStringIsNotABooleanAndCannotBeStoredThroughTheSetter() {
        try {
            mSettings.setSyncedValue(KEY, "yes");
            fail("a value that is not a boolean cannot be written through the setter");
        } catch (ClassCastException expected) {
            assertTrue(mSettings.isSubtitleCaseEnabled());
        }
    }

    @Test
    public void theSwitchOffDuringPlaybackLeavesTheCapitalsAlone() {
        UtubotFilmSubtitleText.selectTrack(true, "en");

        mSettings.setSubtitleCaseEnabled(false);

        assertEquals("HELLO THERE, FRIEND.", firstCue());
    }

    @Test
    public void theSwitchOnDuringPlaybackCasedTheCapitals() {
        UtubotFilmSubtitleText.selectTrack(true, "en");
        mSettings.setSubtitleCaseEnabled(false);
        assertEquals("HELLO THERE, FRIEND.", firstCue());

        mSettings.setSubtitleCaseEnabled(true);

        assertEquals("Hello there, friend.", firstCue());
    }

    private String firstCue() {
        UtubotFilmSubtitleText.Reader reader = UtubotFilmSubtitleText.reader();
        List<Cue> out = reader.cues(Collections.singletonList(new Cue("HELLO THERE, FRIEND.")));

        return out.get(0).text.toString();
    }
}