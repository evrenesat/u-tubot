package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import com.liskovsoft.sharedutils.helpers.MessageHelpers;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.UiOptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;
import com.liskovsoft.smartyoutubetv2.common.utils.Utils;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotProgressConflicts.Conflict;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotProgressConflicts.Option;

import java.io.IOException;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.atomic.AtomicBoolean;

import io.reactivex.Single;
import io.reactivex.android.schedulers.AndroidSchedulers;
import io.reactivex.disposables.Disposable;
import io.reactivex.schedulers.Schedulers;

/**
 * "Different progress for <title>": the three positions of a conflict, Furthest focused. Shown one conflict at a time, never during playback.
 * Furthest asks once more, with "Remember my choice" (it sets the rule to furthest); This TV and Other answer at once and remember nothing.
 * Back snoozes the conflict until the films browse opens again or the app starts. A single resolve runs at a time; the dialog waits for it.
 */
public final class UtubotProgressConflictDialog {
    /** The conflicts Back closed for now: they wait until the films browse opens or the app starts again */
    private static final Set<String> sSnoozed = Collections.synchronizedSet(new HashSet<>());
    private static final AtomicBoolean sResolving = new AtomicBoolean(false);
    private static Disposable sResolve;

    private UtubotProgressConflictDialog() {
    }

    /** Called on app start and when the films browse opens: the snoozed conflicts come back */
    public static void wake() {
        sSnoozed.clear();
    }

    /**
     * The one choke point of the dialog: it is never shown during playback nor while the app is in the background. Pure, so the rule is
     * tested with the flags set.
     */
    static boolean mayShow(boolean inForeground, boolean playerScreen) {
        return inForeground && !playerScreen;
    }

    /** Shows the first pending conflict on this screen; false when there is none, a dialog is up, a resolve is running, or the player or background is up */
    public static boolean showNext(Context screen) {
        if (!mayShow(Utils.isAppInForegroundFixed(), UtubotUiHost.isPlayerScreen())) {
            return false;
        }

        UtubotFilmsProgress progress = new UtubotFilmsProgress(screen);

        if (!UtubotSettings.instance(screen).getFilmsProgressConflict().equals(UtubotProgressConflicts.MODE_ASK)) {
            return false;
        }

        Conflict next = UtubotProgressConflicts.nextToShow(progress.conflicts().pending(), sSnoozed, sResolving.get());

        if (next == null || AppDialogPresenter.instance(screen).isDialogShown()) {
            return false;
        }

        show(screen, next);

        return true;
    }

    private static void show(Context screen, Conflict conflict) {
        AppDialogPresenter dialog = AppDialogPresenter.instance(screen);
        List<Option> options = UtubotProgressConflicts.options(conflict, System.currentTimeMillis(),
                screen.getString(R.string.utubot_progress_conflict_furthest, ""), screen.getString(R.string.utubot_progress_conflict_this_tv, ""),
                screen.getString(R.string.utubot_progress_conflict_other, ""));
        String title = screen.getString(R.string.utubot_progress_conflict_title, conflict.name());

        OptionItem question = UiOptionItem.from(title);
        question.setEnabled(false);
        dialog.appendSingleButton(question);

        OptionItem focused = null;

        for (Option option : options) {
            OptionItem row = UiOptionItem.from(option.label, item -> {
                if (UtubotProgressConflicts.CHOICE_FURTHEST.equals(option.choice)) {
                    confirmFurthest(screen, conflict);
                } else {
                    answer(screen, conflict, option.choice, false);
                }
            });
            dialog.appendSingleButton(row);

            if (UtubotProgressConflicts.CHOICE_FURTHEST.equals(option.choice)) {
                focused = row;
            }
        }

        if (focused != null) {
            dialog.setFocusedItem(focused);
        }

        dialog.enableTransparent(true);
        dialog.enableExpandable(false);
        dialog.showDialog(title, () -> sSnoozed.add(conflict.id));
    }

    /** The Furthest answer asks once more, with the remember switch that sets the rule to furthest */
    private static void confirmFurthest(Context screen, Conflict conflict) {
        AppDialogPresenter dialog = AppDialogPresenter.instance(screen);
        dialog.closeDialog();
        final boolean[] remember = {false};
        dialog.appendSingleSwitch(UiOptionItem.from(screen.getString(R.string.utubot_progress_conflict_remember), item -> remember[0] = item.isSelected(),
                false));
        dialog.appendSingleButton(UiOptionItem.from(screen.getString(R.string.utubot_progress_conflict_apply),
                item -> answer(screen, conflict, UtubotProgressConflicts.CHOICE_FURTHEST, remember[0])));
        dialog.enableTransparent(true);
        dialog.enableExpandable(false);
        dialog.showDialog(screen.getString(R.string.utubot_progress_conflict_title, conflict.name()), () -> sSnoozed.add(conflict.id));
    }

    /**
     * Sends the viewer's choice in the background, then one sync round. A remembered Furthest also sets the rule on this TV and the server.
     * Only one resolve runs at a time, on its own subscription; a second answer waits for the first.
     */
    private static void answer(Context screen, Conflict conflict, String choice, boolean remember) {
        AppDialogPresenter.instance(screen).closeDialog();
        Context app = screen.getApplicationContext();

        if (!sResolving.compareAndSet(false, true)) {
            return;
        }

        sResolve = Single.fromCallable(() -> resolve(app, conflict.id, choice, UtubotProgressConflicts.rememberedRule(choice, remember) != null))
                .subscribeOn(Schedulers.io())
                .observeOn(AndroidSchedulers.mainThread())
                .doFinally(() -> sResolving.set(false))
                .subscribe(stored -> {
                    String rule = UtubotProgressConflicts.rememberedRule(choice, remember);

                    if (rule != null) {
                        UtubotSettings.instance(app).setFilmsProgressConflict(rule);
                    }

                    UtubotFilmProgressSync.flushAsync(app);
                }, error -> MessageHelpers.showLongMessage(app, error.getMessage()));
    }

    /**
     * Sends the choice, keeps the row the server stored and drops the conflict from this TV's list. With {@code remember} the rule is
     * also saved on the server. Blocking: call it off the main thread.
     */
    static UtubotFilmsProgress.Entry resolve(Context app, String id, String choice, boolean remember) throws IOException {
        UtubotSettings settings = UtubotSettings.instance(app);
        UtubotClient client = new UtubotClient(settings.getUrl(), settings.getToken()).quiet();
        UtubotFilmsProgress progress = new UtubotFilmsProgress(app);
        UtubotFilmsProgress.Entry stored = client.resolveProgressConflict(id, choice);

        progress.merge(stored);
        progress.conflicts().remove(id);

        if (remember) {
            client.setProgressConflictMode(UtubotProgressConflicts.MODE_FURTHEST);
        }

        return stored;
    }
}
