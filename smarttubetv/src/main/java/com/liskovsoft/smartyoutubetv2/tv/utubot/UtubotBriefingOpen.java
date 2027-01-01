package com.liskovsoft.smartyoutubetv2.tv.utubot;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotBriefingPage;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotScreen;

/**
 * Starts the briefing screen for a stored briefing id. The screen that is up opens it when there is one, so it stays in
 * the app's task and Back returns to that screen; from the background the app context opens it in its own task.
 */
public final class UtubotBriefingOpen {
    private UtubotBriefingOpen() {
    }

    public static boolean open(Context context, String briefingId) {
        if (context == null || !UtubotBriefingPage.isBriefingId(briefingId)) {
            return false;
        }

        Context opener = UtubotScreen.screenContext();

        if (opener == null) {
            opener = context.getApplicationContext();
        }

        try {
            Intent intent = new Intent(opener, UtubotBriefingActivity.class);
            intent.putExtra(UtubotBriefingPage.EXTRA_BRIEFING_ID, briefingId);

            if (!(opener instanceof Activity)) {
                intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            }

            opener.startActivity(intent);
            return true;
        } catch (RuntimeException e) {
            return false;
        }
    }
}
