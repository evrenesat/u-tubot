package com.liskovsoft.smartyoutubetv2.tv.utubot;

import android.content.Context;

import com.liskovsoft.smartyoutubetv2.tv.R;
import com.liskovsoft.smartyoutubetv2.tv.ui.playback.actions.TwoStateAction;

/**
 * One-press toggle of the active cut in the player control bar: ON when a cut is applied (the label says "Cut off"), OFF when no cut
 * is applied but the last cut is remembered (the label says "Cut on"). Visible only while a cut is or was applied.
 */
public class UtubotCutOnAction extends TwoStateAction {
    public UtubotCutOnAction(Context context) {
        super(context, R.id.action_utubot_cut_on, R.drawable.settings_utubot);

        String[] labels = new String[2];
        // Labels denote the action taken when clicked: ON state means "Cut off" is the action; OFF state means "Cut on"
        labels[INDEX_ON] = context.getString(R.string.utubot_cut_on_off);
        labels[INDEX_OFF] = context.getString(R.string.utubot_cut_off_on);
        setLabels(labels);
    }
}
