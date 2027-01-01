package com.liskovsoft.smartyoutubetv2.tv.presenter;

import android.app.Activity;
import android.content.res.Resources;
import android.view.LayoutInflater;
import android.view.View;
import android.widget.TextView;

import com.liskovsoft.smartyoutubetv2.tv.R;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.ConscryptMode;

import static org.junit.Assert.assertEquals;

/**
 * The selected Inbox row's text follows the focus onto its white background (UTB-3989): the title is dark and the meta and
 * ready lines are the darker secondary colour when the row is focused, and today's colours when it is not.
 */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 28, application = android.app.Application.class)
@ConscryptMode(ConscryptMode.Mode.OFF)
public class InboxRowPresenterFocusTest {
    @Test
    public void theFocusedRowTextIsDarkOnTheWhiteSelection() {
        Activity activity = Robolectric.buildActivity(Activity.class).setup().get();
        View root = LayoutInflater.from(activity).inflate(R.layout.modern_inbox_row, null);
        TextView title = root.findViewById(R.id.modern_inbox_title);
        TextView meta = root.findViewById(R.id.modern_inbox_meta);
        TextView ready = root.findViewById(R.id.modern_inbox_ready);
        Resources res = activity.getResources();

        assertEquals(res.getColor(R.color.modern_text_primary), title.getCurrentTextColor());
        assertEquals(res.getColor(R.color.modern_text_secondary), meta.getCurrentTextColor());
        assertEquals(res.getColor(R.color.modern_text_secondary), ready.getCurrentTextColor());

        root.requestFocus();
        root.refreshDrawableState();

        assertEquals(res.getColor(R.color.modern_on_light), title.getCurrentTextColor());
        assertEquals(res.getColor(R.color.modern_text_on_light_secondary), meta.getCurrentTextColor());
        assertEquals(res.getColor(R.color.modern_text_on_light_secondary), ready.getCurrentTextColor());
    }
}
