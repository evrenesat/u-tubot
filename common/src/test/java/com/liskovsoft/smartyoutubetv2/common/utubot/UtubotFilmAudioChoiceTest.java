package com.liskovsoft.smartyoutubetv2.common.utubot;

import com.google.android.exoplayer2.C;
import com.google.android.exoplayer2.Format;
import com.google.android.exoplayer2.util.MimeTypes;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import java.util.Arrays;
import java.util.Collections;
import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNull;

/**
 * The audio track picked for a film is remembered per title, and found again in another release of the file whose tracks are
 * ordered differently.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotFilmAudioChoiceTest {
    @Test
    public void theChoiceIsKeptPerTitleAcrossStores() {
        UtubotFilmAudioChoice commentary = UtubotFilmAudioChoice.of(track("2", "Commentary", "eng", 2, C.ROLE_FLAG_COMMENTARY));

        new UtubotFilmAudioChoice.Store(RuntimeEnvironment.getApplication()).set("tt0000001", commentary);

        UtubotFilmAudioChoice.Store fresh = new UtubotFilmAudioChoice.Store(RuntimeEnvironment.getApplication());
        assertEquals(commentary, fresh.get("tt0000001"));
        assertNull(fresh.get("tt0000002"));
    }

    @Test
    public void aTrackIsFoundByWhatTheFileSaysNotByItsNumber() {
        UtubotFilmAudioChoice commentary = UtubotFilmAudioChoice.of(track("2", "Commentary", "eng", 2, C.ROLE_FLAG_COMMENTARY));
        List<Format> otherRelease = Arrays.asList(
                track("1", "Commentary", "eng", 2, C.ROLE_FLAG_COMMENTARY),
                track("2", "Main audio 5.1", "eng", 6, 0));

        assertEquals(0, commentary.indexIn(otherRelease));
    }

    @Test
    public void anotherReleaseThatTitlesTheTrackDifferentlyStillMatchesByLanguageChannelsAndKind() {
        UtubotFilmAudioChoice commentary = UtubotFilmAudioChoice.of(track("2", "Commentary", "eng", 2, C.ROLE_FLAG_COMMENTARY));
        List<Format> otherRelease = Arrays.asList(
                track("1", "English 5.1", "eng", 6, 0),
                track("2", "Audio commentary with the director", "eng", 2, C.ROLE_FLAG_COMMENTARY));

        assertEquals(1, commentary.indexIn(otherRelease));
    }

    @Test
    public void aTrackOfAnotherKindIsNeverTheRememberedOne() {
        UtubotFilmAudioChoice commentary = UtubotFilmAudioChoice.of(track("2", "Commentary", "eng", 2, C.ROLE_FLAG_COMMENTARY));

        assertEquals(-1, commentary.indexIn(Collections.singletonList(track("1", "English 2.0", "eng", 2, 0))));
    }

    @Test
    public void aBadStoredValueIsNoChoice() {
        assertNull(UtubotFilmAudioChoice.decode("not a choice"));
        assertNull(UtubotFilmAudioChoice.decode(null));
    }

    private static Format track(String id, String title, String language, int channels, int roleFlags) {
        return Format.createAudioSampleFormat(id, MimeTypes.AUDIO_AAC, null, Format.NO_VALUE, Format.NO_VALUE, channels, 48_000,
                Collections.<byte[]>emptyList(), null, 0, language).copyWithRoleFlags(roleFlags).copyWithLabel(title);
    }
}
