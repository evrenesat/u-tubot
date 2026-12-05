package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import com.liskovsoft.sharedutils.helpers.MessageHelpers;
import com.liskovsoft.sharedutils.rx.RxHelper;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.UiOptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotProgressConflicts.Conflict;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotProgressConflicts.Option;

import java.io.IOException;
import java.util.List;

import io.reactivex.Single;
import io.reactivex.android.schedulers.AndroidSchedulers;
import io.reactivex.disposables.Disposable;
import io.reactivex.schedulers.Schedulers;

/**
 * "Different progress for <title>": the three positions of a conflict, Furthest focused, and "Remember my choice". Shown one conflict at a
 * time, never during playback; the answer is sent to the server, then one sync round runs. Queued conflicts follow the one answered.
 */
public final class UtubotProgressConflictDialog {
    private static Disposable sAction;

    private UtubotProgressConflictDialog() {
    }

    /** Shows the first pending conflict on this screen; false when there is none or a dialog is up (the caller tries again later) */
    public static boolean showNext(Context screen) {
        UtubotFilmsProgress progress = new UtubotFilmsProgress(screen);

        if (!UtubotSettings.instance(screen).getFilmsProgressConflict().equals(UtubotProgressConflicts.MODE_ASK)) {
            return false;
        }

        List<Conflict> pending = progress.conflicts().pending();

        if (pending.isEmpty() || AppDialogPresenter.instance(screen).isDialogShown()) {
            return false;
        }

        show(screen, pending.get(0));

        return true;
    }

    private static void show(Context screen, Conflict conflict) {
        AppDialogPresenter dialog = AppDialogPresenter.instance(screen);
        List<Option> options = UtubotProgressConflicts.options(conflict, System.currentTimeMillis(),
                screen.getString(R.string.utubot_progress_conflict_furthest, ""), screen.getString(R.string.utubot_progress_conflict_this_tv, ""),
                screen.getString(R.string.utubot_progress_conflict_other, ""));
        final String[] remember = {""};

        OptionItem question = UiOptionItem.from(screen.getString(R.string.utubot_progress_conflict_title, conflict.name()));
        question.setEnabled(false);
        dialog.appendSingleButton(question);

        OptionItem focused = null;

        for (Option option : options) {
            OptionItem row = UiOptionItem.from(option.label, item -> answer(screen, dialog, conflict, option.choice, remember[0]));
            dialog.appendSingleButton(row);

            if (UtubotProgressConflicts.CHOICE_FURTHEST.equals(option.choice)) {
                focused = row;
            }
        }

        dialog.appendSingleSwitch(UiOptionItem.from(screen.getString(R.string.utubot_progress_conflict_remember), item -> {
            remember[0] = item.isSelected() ? UtubotProgressConflicts.MODE_FURTHEST : "";
        }, false));

        if (focused != null) {
            dialog.setFocusedItem(focused);
        }

        dialog.enableTransparent(true);
        dialog.enableExpandable(false);
        dialog.showDialog(screen.getString(R.string.utubot_progress_conflict_title, conflict.name()));
    }

    private static void answer(Context screen, AppDialogPresenter dialog, Conflict conflict, String choice, String remember) {
        dialog.closeDialog();
        Context app = screen.getApplicationContext();

        if (!remember.isEmpty()) {
            UtubotSettings.instance(app).setFilmsProgressConflict(remember);
            UtubotSettingsSyncRunner.requestNow(app);
        }

        RxHelper.disposeActions(sAction);
        sAction = Single.fromCallable(() -> resolve(app, conflict.id, choice))
                .subscribeOn(Schedulers.io())
                .observeOn(AndroidSchedulers.mainThread())
                .subscribe(stored -> UtubotFilmProgressSync.flushAsync(app), error -> MessageHelpers.showLongMessage(app, error.getMessage()));
    }

    /** Sends the choice and keeps the row the server stored; the conflict leaves this TV's list. Blocking: call it off the main thread. */
    static UtubotFilmsProgress.Entry resolve(Context app, String id, String choice) throws IOException {
        UtubotSettings settings = UtubotSettings.instance(app);
        UtubotClient client = new UtubotClient(settings.getUrl(), settings.getToken()).quiet();
        UtubotFilmsProgress progress = new UtubotFilmsProgress(app);
        UtubotFilmsProgress.Entry stored = client.resolveProgressConflict(id, choice);

        progress.merge(stored);
        progress.setBase(id, stored.updatedAt);
        progress.conflicts().remove(id);

        return stored;
    }
}
