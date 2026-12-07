package com.liskovsoft.smartyoutubetv2.common.app.presenters.service;

import android.app.Application;
import android.content.Context;

import com.liskovsoft.smartyoutubetv2.common.R;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

import static org.junit.Assert.assertEquals;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 33, application = Application.class)
public class SectionLabelsTest {
    private final Context mContext = RuntimeEnvironment.getApplication();

    @Test
    public void youtubeHomeSectionLabelIsPinned() {
        assertEquals("YouTube home", mContext.getString(R.string.header_home));
    }

    @Test
    public void searchScopeHintIsPinned() {
        assertEquals("Films, series and YouTube", mContext.getString(R.string.search_films_series_youtube_hint));
    }
}
