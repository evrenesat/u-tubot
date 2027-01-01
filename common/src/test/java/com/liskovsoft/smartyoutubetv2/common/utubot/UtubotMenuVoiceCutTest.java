package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.app.Activity;
import android.app.Dialog;
import android.content.Context;
import android.view.View;
import android.view.ViewGroup;

import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.shadows.ShadowDialog;

import java.util.List;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertTrue;

/**
 * The video menu's cut rows: Director's cut and, directly after it, the one-press custom cut by voice.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28)
public class UtubotMenuVoiceCutTest {
    private Context mContext;

    @Before
    public void setUp() {
        mContext = RuntimeEnvironment.getApplication();
        UtubotSettings.instance(mContext).setUrl("http://127.0.0.1:9");
        ShadowDialog.reset();
    }

    @Test
    public void cutItems_returnsTheCutsRowAndTheVoiceRowInOrder() {
        List<OptionItem> items = UtubotMenu.cutItems(mContext, Video.from("abcdefghijk"));

        assertEquals(2, items.size());
        assertEquals(mContext.getString(R.string.utubot_cut_menu), items.get(0).getTitle().toString());
        assertEquals("Ask for a custom cut by voice", items.get(1).getTitle().toString());
        assertEquals(mContext.getString(R.string.utubot_cut_voice_direct), items.get(1).getTitle().toString());
    }

    @Test
    public void append_addsNothingWhenTheVideoIsNull() {
        AppDialogPresenter dialog = new AppDialogPresenter(mContext);

        UtubotMenu.append(mContext, dialog, null);

        assertTrue(dialog.isEmpty());
    }

    @Test
    public void append_addsNothingWhenNotConfigured() {
        UtubotSettings.instance(mContext).setUrl("");
        AppDialogPresenter dialog = new AppDialogPresenter(mContext);

        UtubotMenu.append(mContext, dialog, Video.from("abcdefghijk"));

        assertTrue(dialog.isEmpty());
    }

    @Test
    public void theVoiceRow_pressStartsTheSheetWithTheServerDefaultMode() {
        Activity activity = Robolectric.buildActivity(Activity.class).setup().get();
        UtubotSettings.instance(activity).setUrl("http://127.0.0.1:9");
        OptionItem voice = UtubotMenu.cutItems(activity, Video.from("abcdefghijk")).get(1);

        voice.onSelect(true);

        Dialog dialog = ShadowDialog.getLatestDialog();
        assertNotNull(dialog);
        UtubotCutSpeechView view = speechView(dialog);
        assertNotNull(view);
        view.mSpeech.cancel();
        dialog.dismiss();
    }

    @Test
    public void describeByVoice_opensTheSheet() {
        Activity activity = Robolectric.buildActivity(Activity.class).setup().get();
        UtubotSettings.instance(activity).setUrl("http://127.0.0.1:9");

        UtubotMenu.describeByVoice(activity, Video.from("abcdefghijk"), null);

        Dialog dialog = ShadowDialog.getLatestDialog();
        assertNotNull(dialog);
        UtubotCutSpeechView view = speechView(dialog);
        assertNotNull(view);
        view.mSpeech.cancel();
        dialog.dismiss();
    }

    private static UtubotCutSpeechView speechView(Dialog dialog) {
        return find(dialog.getWindow().getDecorView());
    }

    private static UtubotCutSpeechView find(View view) {
        if (view instanceof UtubotCutSpeechView) {
            return (UtubotCutSpeechView) view;
        }

        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;

            for (int i = 0; i < group.getChildCount(); i++) {
                UtubotCutSpeechView found = find(group.getChildAt(i));

                if (found != null) {
                    return found;
                }
            }
        }

        return null;
    }
}
