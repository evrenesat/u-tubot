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
 * The small menu of a film poster (long-press OK): details, remove from Continue watching, mark watched. Nothing of the YouTube video menu.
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

        if (film == null || "search".equals(film.type)) {
            return entries;
        }

        entries.add(new Entry(context.getString(R.string.utubot_film_menu_details), () -> UtubotFilmsBrowse.open(context, card)));
        entries.add(new Entry(context.getString(R.string.utubot_film_menu_remove), () -> {
            new UtubotFilmsProgress(context).removeFromContinue(film.id, System.currentTimeMillis());
            changed(onChanged);
        }));

        if (!UtubotStremioClient.TYPE_SERIES.equals(film.type)) {
            entries.add(new Entry(context.getString(R.string.utubot_film_menu_watched), () -> {
                new UtubotFilmsProgress(context).markWatched(film.id, film.type, film.name, film.poster, System.currentTimeMillis());
                changed(onChanged);
            }));
        }

        return entries;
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
