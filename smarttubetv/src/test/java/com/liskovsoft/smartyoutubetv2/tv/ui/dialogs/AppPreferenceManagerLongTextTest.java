package com.liskovsoft.smartyoutubetv2.tv.ui.dialogs;

import android.app.Application;
import android.content.Context;

import androidx.preference.DialogPreference;
import androidx.preference.Preference;

import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionCategory;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.UiOptionItem;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.ConscryptMode;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNull;

/**
 * The remote key tester shows the keys as they come: the text of its row is set in place, the list is not rebuilt (a rebuild
 * per key would put the focus back on the first row, and "Use this key for the menu" could never be pressed)
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 33, application = Application.class)
// The app's Conscrypt has no native library here, and no TLS is used
@ConscryptMode(ConscryptMode.Mode.OFF)
public class AppPreferenceManagerLongTextTest {
    @Test
    public void theTextOfALongTextRowIsSetInPlace() {
        AppPreferenceManager manager = new AppPreferenceManager(context());
        OptionItem keys = UiOptionItem.from("No key yet");
        Preference row = manager.createPreference(OptionCategory.longText("Press keys", keys, false));

        manager.updateLongText(keys, "KEYCODE_PROG_YELLOW 185  down  repeat 0");

        // Under the row's title, and in the row's dialog
        assertEquals("KEYCODE_PROG_YELLOW 185  down  repeat 0", row.getSummary().toString());
        assertEquals("KEYCODE_PROG_YELLOW 185  down  repeat 0", ((DialogPreference) row).getDialogMessage().toString());
    }

    @Test
    public void theRowOfAnotherItemKeepsItsText() {
        AppPreferenceManager manager = new AppPreferenceManager(context());
        OptionItem keys = UiOptionItem.from("No key yet");
        OptionItem other = UiOptionItem.from("Always on");
        Preference row = manager.createPreference(OptionCategory.longText("Press keys", keys, false));
        Preference otherRow = manager.createPreference(OptionCategory.longText("Always on", other, false));

        manager.updateLongText(keys, "KEYCODE_BACK 4  down  repeat 0");

        assertEquals("KEYCODE_BACK 4  down  repeat 0", row.getSummary().toString());
        assertNull(otherRow.getSummary());
    }

    @Test
    public void aRowThatIsNotALongTextIsLeftAlone() {
        AppPreferenceManager manager = new AppPreferenceManager(context());
        OptionItem button = UiOptionItem.from("Use this key for the menu", option -> { });
        Preference row = manager.createPreference(OptionCategory.singleButton(button));

        manager.updateLongText(button, "KEYCODE_BACK 4  down  repeat 0");

        assertNull(row.getSummary());
        assertEquals("Use this key for the menu", row.getTitle().toString());
    }

    private static Context context() {
        return RuntimeEnvironment.getApplication();
    }
}