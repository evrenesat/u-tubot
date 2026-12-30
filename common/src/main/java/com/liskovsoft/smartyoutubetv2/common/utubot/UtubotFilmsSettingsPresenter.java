package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import com.liskovsoft.sharedutils.helpers.MessageHelpers;
import com.liskovsoft.sharedutils.rx.RxHelper;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionCategory;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.UiOptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.base.BasePresenter;
import com.liskovsoft.smartyoutubetv2.common.exoplayer.other.FilmBufferPlan;

import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.TimeUnit;

import io.reactivex.Single;
import io.reactivex.android.schedulers.AndroidSchedulers;
import io.reactivex.disposables.Disposable;
import io.reactivex.schedulers.Schedulers;

/**
 * Settings -> Films: the films options, no longer behind the "Films developer entry" switch that used to gate them in Updates (issue 373).
 * Show disliked titles, the clock over a film, the progress rule, the few-streams fallback threshold, the film buffer, the stream add-on
 * note and the Stremio sync status.
 */
public class UtubotFilmsSettingsPresenter extends BasePresenter<Void> {
    /** The few-streams fallback threshold the list offers, smallest first */
    static final int[] FEW_STREAMS_CHOICES_MINUTES = {1, 2, 3, 5, 10};

    private final UtubotSettings mSettings;
    private Disposable mAction;

    private UtubotFilmsSettingsPresenter(Context context) {
        super(context);
        mSettings = UtubotSettings.instance(context);
    }

    public static UtubotFilmsSettingsPresenter instance(Context context) {
        return new UtubotFilmsSettingsPresenter(context);
    }

    public void show() {
        Context context = getContext();
        AppDialogPresenter dialog = AppDialogPresenter.instance(context);

        for (OptionCategory category : buildCategories()) {
            dialog.appendCategory(category);
        }

        dialog.showDialog(context.getString(R.string.utubot_films));
    }

    /**
     * The Films options, always in this order: show disliked titles, clock on films, when progress differs, few-streams fallback,
     * film buffer, stream add-on, Stremio sync
     */
    List<OptionCategory> buildCategories() {
        Context context = getContext();
        List<OptionCategory> categories = new ArrayList<>();

        categories.add(OptionCategory.singleSwitch(UiOptionItem.from(context.getString(R.string.utubot_films_show_disliked),
                context.getString(R.string.utubot_films_show_disliked_desc),
                option -> mSettings.setFilmsShowDisliked(option.isSelected()), mSettings.isFilmsShowDisliked())));
        categories.add(OptionCategory.singleSwitch(UiOptionItem.from(context.getString(R.string.utubot_films_clock),
                context.getString(R.string.utubot_films_clock_desc),
                option -> mSettings.setFilmClockEnabled(option.isSelected()), mSettings.isFilmClockEnabled())));
        categories.add(OptionCategory.singleButton(UiOptionItem.from(context.getString(R.string.utubot_films_progress_conflict),
                progressConflictLabel(context), option -> showProgressConflict())));
        categories.add(OptionCategory.singleButton(UiOptionItem.from(context.getString(R.string.utubot_films_few_streams),
                context.getString(R.string.utubot_films_few_streams_value, mSettings.getFilmsFewStreams()),
                option -> showFewStreams())));
        categories.add(OptionCategory.singleButton(UiOptionItem.from(context.getString(R.string.utubot_films_buffer),
                filmBufferLabel(context), option -> showFilmBuffer())));
        categories.add(OptionCategory.singleButton(UiOptionItem.from(context.getString(R.string.utubot_films_addon), addonNote(context),
                option -> UtubotFilmsDeveloperPresenter.instance(context).show())));
        categories.add(OptionCategory.singleButton(UiOptionItem.from(context.getString(R.string.utubot_films_stremio_sync),
                stremioStatus(context), option -> syncStremio())));

        return categories;
    }

    private String addonNote(Context context) {
        return mSettings.getFilmsAddonUrl().isEmpty() ? context.getString(R.string.utubot_token_unset) : context.getString(R.string.utubot_token_set);
    }

    private String progressConflictLabel(Context context) {
        switch (mSettings.getFilmsProgressConflict()) {
            case UtubotProgressConflicts.MODE_FURTHEST:
                return context.getString(R.string.utubot_films_progress_conflict_furthest);
            case UtubotProgressConflicts.MODE_NEWEST:
                return context.getString(R.string.utubot_films_progress_conflict_newest);
            default:
                return context.getString(R.string.utubot_films_progress_conflict_ask);
        }
    }

    /** The three modes: ask (the default), always the furthest, always the newest. The choice is kept on this TV and sent with the settings sync. */
    private void showProgressConflict() {
        Context context = getContext();
        AppDialogPresenter dialog = AppDialogPresenter.instance(context);
        List<OptionItem> options = new ArrayList<>();
        String[] modes = {UtubotProgressConflicts.MODE_ASK, UtubotProgressConflicts.MODE_FURTHEST, UtubotProgressConflicts.MODE_NEWEST};
        int[] labels = {R.string.utubot_films_progress_conflict_ask, R.string.utubot_films_progress_conflict_furthest,
                R.string.utubot_films_progress_conflict_newest};

        for (int i = 0; i < modes.length; i++) {
            String mode = modes[i];
            options.add(UiOptionItem.from(context.getString(labels[i]), option -> {
                saveProgressConflict(mode);
                dialog.closeDialog();
                show();
            }, mode.equals(mSettings.getFilmsProgressConflict())));
        }

        dialog.appendRadioCategory(context.getString(R.string.utubot_films_progress_conflict), options);
        dialog.showDialog(context.getString(R.string.utubot_films_progress_conflict));
    }

    /** Keeps the rule on this TV and sends it to the server, which decides the conflicts; a failed send is shown and the TV keeps its choice */
    void saveProgressConflict(String mode) {
        Context context = getContext();
        mSettings.setFilmsProgressConflict(mode);
        RxHelper.disposeActions(mAction);
        mAction = Single.fromCallable(() -> {
            UtubotClient client = new UtubotClient(mSettings.getUrl(), mSettings.getToken()).quiet();

            return client.setProgressConflictMode(mode);
        })
                .subscribeOn(Schedulers.io())
                .observeOn(AndroidSchedulers.mainThread())
                .subscribe(kept -> {
                }, error -> MessageHelpers.showLongMessage(context, error.getMessage()));
    }

    private void showFewStreams() {
        Context context = getContext();
        AppDialogPresenter dialog = AppDialogPresenter.instance(context);
        List<OptionItem> options = new ArrayList<>();

        for (int value : FEW_STREAMS_CHOICES_MINUTES) {
            options.add(UiOptionItem.from(context.getString(R.string.utubot_films_few_streams_value, value),
                    option -> mSettings.setFilmsFewStreams(value), value == mSettings.getFilmsFewStreams()));
        }

        dialog.appendRadioCategory(context.getString(R.string.utubot_films_few_streams), options);
        dialog.showDialog(context.getString(R.string.utubot_films_few_streams));
    }

    /** The three Film buffer choices: Auto (the default), High and Highest. Kept on this TV, not synced. */
    private void showFilmBuffer() {
        Context context = getContext();
        AppDialogPresenter dialog = AppDialogPresenter.instance(context);
        List<OptionItem> options = new ArrayList<>();
        FilmBufferPlan.Level[] levels = {FilmBufferPlan.Level.AUTO, FilmBufferPlan.Level.HIGH, FilmBufferPlan.Level.HIGHEST};
        int[] labels = {R.string.utubot_films_buffer_auto, R.string.utubot_films_buffer_high, R.string.utubot_films_buffer_highest};

        for (int i = 0; i < levels.length; i++) {
            String value = levels[i].wire();
            options.add(UiOptionItem.from(context.getString(labels[i]),
                    context.getString(R.string.utubot_films_buffer_desc),
                    option -> mSettings.setFilmBuffer(value), value.equals(mSettings.getFilmBuffer())));
        }

        dialog.appendRadioCategory(context.getString(R.string.utubot_films_buffer), options);
        dialog.showDialog(context.getString(R.string.utubot_films_buffer));
    }

    private String filmBufferLabel(Context context) {
        switch (FilmBufferPlan.Level.fromWire(mSettings.getFilmBuffer())) {
            case HIGH:
                return context.getString(R.string.utubot_films_buffer_high);
            case HIGHEST:
                return context.getString(R.string.utubot_films_buffer_highest);
            default:
                return context.getString(R.string.utubot_films_buffer_auto);
        }
    }

    /**
     * "Synced 4 min ago", "Not synced yet", or that the TV is not signed in. Offline: no request, just what the store remembers.
     */
    private String stremioStatus(Context context) {
        if (!mSettings.isConfigured()) {
            return context.getString(R.string.utubot_films_stremio_sync_off);
        }

        long synced = new UtubotFilmsWatchlist(context).syncedAtMs();

        if (synced == 0) {
            return context.getString(R.string.utubot_films_stremio_sync_none);
        }

        return context.getString(R.string.utubot_films_stremio_sync_ok, formatAgo(context, System.currentTimeMillis() - synced));
    }

    private void syncStremio() {
        Context context = getContext();

        if (!mSettings.isConfigured()) {
            MessageHelpers.showLongMessage(context, context.getString(R.string.utubot_not_configured));
            return;
        }

        MessageHelpers.showMessage(context, context.getString(R.string.utubot_films_stremio_syncing));
        RxHelper.disposeActions(mAction);
        mAction = Single.fromCallable(() -> UtubotFilmsLibrarySync.outcomeInApp(context.getApplicationContext(), 0))
                .subscribeOn(Schedulers.io())
                .observeOn(AndroidSchedulers.mainThread())
                .subscribe(outcome -> {
                    show();

                    if (outcome.isFailed()) {
                        MessageHelpers.showLongMessage(context, outcome.notice);
                    } else {
                        MessageHelpers.showMessage(context, context.getString(R.string.utubot_films_stremio_synced));
                    }
                }, error -> {
                    show();
                    MessageHelpers.showLongMessage(context, context.getString(R.string.utubot_films_stremio_sync_failed, error.getMessage()));
                });
    }

    static String formatAgo(Context context, long ageMs) {
        long minutes = ageMs / TimeUnit.MINUTES.toMillis(1);

        if (minutes < 1) {
            return context.getString(R.string.utubot_sync_just_now);
        }

        return minutes < 60 ? context.getString(R.string.utubot_sync_minutes_ago, (int) minutes)
                : context.getString(R.string.utubot_sync_hours_ago, (int) (minutes / 60));
    }
}
