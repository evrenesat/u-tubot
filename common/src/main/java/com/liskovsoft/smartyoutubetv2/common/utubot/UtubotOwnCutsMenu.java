package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import androidx.annotation.Nullable;

import com.liskovsoft.sharedutils.helpers.MessageHelpers;
import com.liskovsoft.sharedutils.rx.RxHelper;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionCategory;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.UiOptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;
import com.liskovsoft.smartyoutubetv2.common.utils.SimpleEditDialog;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.BuildResult;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.OwnCut;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.OwnCuts;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

import io.reactivex.android.schedulers.AndroidSchedulers;
import io.reactivex.disposables.Disposable;

/**
 * "Your cuts": every cut the owner described, one row per description with its state, kept length and parts. Ready ones play, the rest
 * can be ticked and built together ("Build selected"), also descriptions made on other titles ("Use on this film"). A new description
 * is added next to the old ones and never replaces them. The cut picker only holds the one button that opens this list.
 */
final class UtubotOwnCutsMenu {
    private static Disposable sAction;

    private UtubotOwnCutsMenu() {
    }

    static void show(Context context, Video video, @Nullable UtubotCutController controller, String mode) {
        RxHelper.disposeActions(sAction);
        sAction = UtubotManager.instance(context).ownCutsObserve(video.videoId)
                .observeOn(AndroidSchedulers.mainThread())
                .subscribe(cuts -> showList(context, video, controller, mode, cuts),
                        error -> MessageHelpers.showLongMessage(context, context.getString(R.string.utubot_cut_failed,
                                UtubotMenu.describeError(context, error))));
    }

    private static void showList(Context context, Video video, @Nullable UtubotCutController controller, String mode, OwnCuts cuts) {
        AppDialogPresenter dialog = AppDialogPresenter.instance(context);
        dialog.closeDialog();

        // The primary action first: the dialog opens on it
        dialog.appendSingleButton(UiOptionItem.from(context.getString(R.string.utubot_own_cuts_new),
                option -> UtubotMenu.describeByVoice(context, video, mode)));

        if (cuts.isEmpty()) {
            dialog.appendSingleButton(UiOptionItem.from(context.getString(R.string.utubot_own_cuts_none)));
        }

        for (OwnCut cut : cuts.cuts) {
            dialog.appendSingleButton(UiOptionItem.from(cut.name, rowState(context, video, cut),
                    option -> showCut(context, video, cut, controller, mode)));
        }

        List<OwnCut> buildable = cuts.buildable();

        if (!buildable.isEmpty()) {
            List<OptionItem> items = buildItems(context, buildable);
            dialog.appendCategory(OptionCategory.checkedList(context.getString(R.string.utubot_own_cuts_pick), items));
            dialog.appendSingleButton(UiOptionItem.from(context.getString(R.string.utubot_own_cuts_build_selected),
                    option -> buildSelected(context, video, items)));
        }

        dialog.showDialog(context.getString(R.string.utubot_own_cuts_title));
    }

    /** One described cut: its state, Apply or Build, its kept parts and Rename */
    private static void showCut(Context context, Video video, OwnCut cut, @Nullable UtubotCutController controller, String mode) {
        AppDialogPresenter dialog = AppDialogPresenter.instance(context);
        dialog.closeDialog();

        dialog.appendSingleButton(UiOptionItem.from(rowState(context, video, cut)));

        if (cut.isReady()) {
            dialog.appendSingleButton(UiOptionItem.from(context.getString(R.string.utubot_cut_apply),
                    option -> UtubotMenu.applyReadyCut(context, video, cut.cut, controller)));
        } else if (cut.canBuild()) {
            dialog.appendSingleButton(UiOptionItem.from(context.getString(R.string.utubot_cut_describe_build),
                    option -> queue(context, video, Collections.singletonList(cut.key))));
        }

        if (cut.isReady() && !cut.cut.parts.isEmpty()) {
            dialog.appendCategory(UtubotMenu.partsCategory(context, cut.cut, controller));
        }

        dialog.appendSingleButton(UiOptionItem.from(context.getString(R.string.utubot_own_cuts_rename),
                option -> SimpleEditDialog.showName(context, cut.name, cut.name,
                        newName -> {
                            rename(context, video, cut, newName, controller, mode);
                            return true;
                        })));

        dialog.showDialog(cut.name);
    }

    private static void rename(Context context, Video video, OwnCut cut, String name, @Nullable UtubotCutController controller,
                               String mode) {
        RxHelper.disposeActions(sAction);
        sAction = UtubotManager.instance(context).renameOwnCutObserve(cut.key, name.trim())
                .observeOn(AndroidSchedulers.mainThread())
                .subscribe(renamed -> show(context, video, controller, mode),
                        error -> MessageHelpers.showLongMessage(context, context.getString(R.string.utubot_cut_failed,
                                UtubotMenu.describeError(context, error))));
    }

    static List<OptionItem> buildItems(Context context, List<OwnCut> buildable) {
        List<OptionItem> items = new ArrayList<>();

        for (OwnCut cut : buildable) {
            items.add(UiOptionItem.from(cut.name, buildNote(context, cut), option -> { }, false, cut.key));
        }

        return items;
    }

    /** The keys of the ticked rows, in list order */
    static List<String> selectedKeys(List<OptionItem> items) {
        List<String> keys = new ArrayList<>();

        for (OptionItem item : items) {
            if (item.isSelected() && item.getData() instanceof String) {
                keys.add((String) item.getData());
            }
        }

        return keys;
    }

    private static void buildSelected(Context context, Video video, List<OptionItem> items) {
        List<String> keys = selectedKeys(items);

        if (keys.isEmpty()) {
            MessageHelpers.showMessage(context, context.getString(R.string.utubot_own_cuts_select_first));
            return;
        }

        queue(context, video, keys);
    }

    private static void queue(Context context, Video video, List<String> keys) {
        RxHelper.disposeActions(sAction);
        AppDialogPresenter.instance(context).closeDialog();
        sAction = UtubotManager.instance(context).buildOwnCutsObserve(video.videoId, keys, UtubotMeta.from(video))
                .observeOn(AndroidSchedulers.mainThread())
                .subscribe(result -> onQueued(context, video, result),
                        error -> MessageHelpers.showLongMessage(context, context.getString(R.string.utubot_cut_failed,
                                UtubotMenu.describeError(context, error))));
    }

    private static void onQueued(Context context, Video video, BuildResult result) {
        for (String requestId : result.requestIds) {
            UtubotCutNotices.instance(context).ordered(requestId, video.videoId, video.getTitle());
        }

        MessageHelpers.showLongMessage(context, result.refused == 0
                ? context.getString(R.string.utubot_own_cuts_queued, result.queued)
                : context.getString(R.string.utubot_own_cuts_partly, result.queued, result.refused, result.firstError));
    }

    /** The row of a description tried on this video: ready with its length and parts, or the state it is in */
    static String rowState(Context context, Video video, OwnCut cut) {
        if (cut.isReady()) {
            return context.getString(R.string.utubot_own_cuts_ready, UtubotCutController.formatLength(cut.cut.keptMs),
                    UtubotCutController.formatLength(cut.cut.durationMs),
                    context.getResources().getQuantityString(R.plurals.utubot_own_cuts_parts, cut.parts, cut.parts));
        }

        switch (cut.state) {
            case UtubotModels.CutState.BUILDING:
            case UtubotModels.CutState.WAITING:
                return UtubotMenu.buildingText(context, cut.ahead);
            case UtubotModels.CutState.NEEDS_TRANSCRIPT:
                return context.getString(R.string.utubot_cut_state_needs_transcript);
            case UtubotModels.CutState.FAILED:
                return context.getString(R.string.utubot_own_cuts_try_again);
            default:
                return context.getString(R.string.utubot_own_cuts_not_built);
        }
    }

    private static String buildNote(Context context, OwnCut cut) {
        if (UtubotModels.CutState.FAILED.equals(cut.state)) {
            return context.getString(R.string.utubot_own_cuts_try_again);
        }

        return cut.title != null && !cut.title.isEmpty()
                ? context.getString(R.string.utubot_own_cuts_other_title, cut.title)
                : context.getString(R.string.utubot_own_cuts_other);
    }
}
