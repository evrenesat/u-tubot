package com.liskovsoft.smartyoutubetv2.tv.ui.modern.search;

import android.app.Application;
import android.content.res.Resources;
import android.view.LayoutInflater;
import android.view.View;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.TextView;

import com.liskovsoft.smartyoutubetv2.tv.R;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.ConscryptMode;

import static org.junit.Assert.assertEquals;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 33, application = Application.class)
@ConscryptMode(ConscryptMode.Mode.OFF)
public class ModernSearchScopeAlignmentTest {
    private static final int FIELD_TEXT_PADDING_DP = 16;

    @Test
    public void scopeHintStartsWhereTheBoxTextStarts() {
        Resources res = RuntimeEnvironment.getApplication().getResources();
        View root = LayoutInflater.from(RuntimeEnvironment.getApplication())
                .inflate(R.layout.modern_search, new FrameLayout(RuntimeEnvironment.getApplication()), false);
        EditText field = root.findViewById(R.id.modern_search_field);
        TextView scope = root.findViewById(R.id.modern_search_scope);

        int boxTextStart = res.getDimensionPixelSize(R.dimen.modern_content_left)
                + res.getDimensionPixelSize(R.dimen.modern_search_mic_size)
                + res.getDimensionPixelSize(R.dimen.modern_search_box_gap)
                + dpToPx(res, FIELD_TEXT_PADDING_DP);

        assertEquals(dpToPx(res, FIELD_TEXT_PADDING_DP), field.getPaddingStart());
        assertEquals(boxTextStart, res.getDimensionPixelSize(R.dimen.modern_search_scope_left));
        assertEquals(dpToPx(res, 139), boxTextStart);
    }

    private static int dpToPx(Resources res, int dp) {
        return Math.round(dp * res.getDisplayMetrics().density);
    }
}
