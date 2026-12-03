package com.liskovsoft.smartyoutubetv2.tv.ui.playback.actions;

import android.content.Context;
import com.liskovsoft.smartyoutubetv2.tv.R;

/**
 * A temporary toggle: fast forward and rewind jumps times ten. Shows its state on the button.
 */
public class SeekBoostAction extends TwoStateAction {
    public SeekBoostAction(Context context) {
        super(context, R.id.action_seek_boost, R.drawable.action_seek_interval);

        String[] labels = new String[2];
        // Note, labels denote the action taken when clicked
        labels[INDEX_OFF] = context.getString(R.string.seek_boost);
        labels[INDEX_ON] = context.getString(R.string.seek_boost);
        setLabels(labels);
    }
}
