package com.liskovsoft.smartyoutubetv2.common.utubot;

import android.content.Context;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.app.models.data.Video;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionCategory;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.UiOptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;

import java.util.ArrayList;
import java.util.List;

/**
 * The small menu of a film poster (long-press OK): details, remove from Continue watching, and the toggles Watched, Want to watch, Like and Dislike. Nothing of the YouTube video menu.
 */
public final class UtubotFilmMenu {
    /** One line of the menu */
    public static final class Entry {
        public final String label;
        public final Runnable action;

        Entry(String label, Runnable action) {
            this.label = label;
            this.action = action;
        }
    }

    private UtubotFilmMenu() {
    }

    /** The lines of the menu of a poster; none for the search tile. {@code onChanged} runs after a line changed what the rows show. */
    public static List<Entry> entries(Context context, Video card, @Nullable Runnable onChanged) {
        List<Entry> entries = new ArrayList<>();
        UtubotFilmCard film = card.filmCard;

        if (film == null || "search".equals(film.type) || UtubotFilmsBrowse.isSearchNote(card)) {
            return entries;
        }

        entries.add(new Entry(context.getString(R.string.utubot_film_menu_details), () -> UtubotFilmsBrowse.open(context, card)));
        entries.add(new Entry(context.getString(R.string.utubot_film_menu_remove), () -> {
            new UtubotFilmsProgress(context).removeFromContinue(film.id, System.currentTimeMillis());
            UtubotFilmProgressSync.flushAsync(context);
            changed(onChanged);
        }));

        UtubotFilmStates states = new UtubotFilmStates(context);

        if (!UtubotStremioClient.TYPE_SERIES.equals(film.type)) {
            boolean watched = states.isOn(film.id, UtubotFilmStates.WATCHED);
            entries.add(new Entry(label(context, UtubotFilmStates.WATCHED, watched), () -> {
                if (!watched) {
                    new UtubotFilmsProgress(context).markWatched(film.id, film.type, film.name, film.poster, System.currentTimeMillis());
                    UtubotFilmProgressSync.flushAsync(context);
                }

                toggle(context, film, UtubotFilmStates.WATCHED);
                changed(onChanged);
            }));
        }

        for (String state : new String[] {UtubotFilmStates.WANT_TO_WATCH, UtubotFilmStates.LIKED, UtubotFilmStates.DISLIKED}) {
            entries.add(new Entry(label(context, state, states.isOn(film.id, state)), () -> {
                toggle(context, film, state);
                changed(onChanged);
            }));
        }

        return entries;
    }

    /** The line of a toggle: what pressing it does, from its current value */
    public static String label(Context context, String state, boolean on) {
        switch (state) {
            case UtubotFilmStates.WATCHED:
                return context.getString(on ? R.string.utubot_film_menu_unwatched : R.string.utubot_film_menu_watched);
            case UtubotFilmStates.WANT_TO_WATCH:
                return context.getString(on ? R.string.utubot_film_menu_unwant : R.string.utubot_film_menu_want);
            case UtubotFilmStates.LIKED:
                return context.getString(on ? R.string.utubot_film_menu_unlike : R.string.utubot_film_menu_like);
            default:
                return context.getString(on ? R.string.utubot_film_menu_undislike : R.string.utubot_film_menu_dislike);
        }
    }

    /** Flips one state of a title at once on this TV and sends it to the server in the background */
    public static void toggle(Context context, UtubotFilmCard film, String state) {
        UtubotFilmStates states = new UtubotFilmStates(context);
        states.set(film.id, "", state, !states.isOn(film.id, state), film.type, film.name, film.poster, System.currentTimeMillis());
        UtubotFilmStatesSync.flushAsync(context);
    }

    public static void show(Context context, Video card, @Nullable Runnable onChanged) {
        List<Entry> entries = entries(context, card, onChanged);

        if (entries.isEmpty()) {
            return;
        }

        AppDialogPresenter dialog = AppDialogPresenter.instance(context);

        for (Entry entry : entries) {
            dialog.appendCategory(OptionCategory.singleButton(UiOptionItem.from(entry.label, option -> {
                dialog.closeDialog();
                entry.action.run();
            })));
        }

        dialog.showDialog(card.filmCard.name);
    }

    private static void changed(@Nullable Runnable onChanged) {
        if (onChanged != null) {
            onChanged.run();
        }
    }
}
