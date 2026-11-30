package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutList;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutMode;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotModels.CutPreset;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * The cut picker's rows before the server has answered: the list saved from the last fetch, else the presets the app knows itself. The
 * menu opens from this at once; the server's answer then fills in each row's state (ready, building, failed).
 */
final class UtubotCutLocalList {
    static final String HIGHLIGHTS = "cut-highlights-5";
    static final String SKIM_FILM = "cut-skim-film";
    static final String TRAILER = "cut-trailer";
    static final String NO_FILLER_TIGHT = "cut-no-filler-tight";
    static final String NO_FILLER = "cut-no-filler";

    private UtubotCutLocalList() {
    }

    /** What the picker opens with: the cached list when there is one, else the built-in presets of the kind of video */
    static CutList initial(boolean film, @Nullable CutList cached) {
        return cached != null && cached.configured ? cached : builtIn(film);
    }

    /** The presets every server offers, all with no cut yet: choosing one starts the request */
    static CutList builtIn(boolean film) {
        CutList list = new CutList();
        list.configured = true;
        list.defaultMode = CutMode.QUICK;
        CutMode quick = new CutMode();
        quick.id = CutMode.QUICK;
        quick.label = "Quick";
        quick.defaultMode = true;
        list.modes = Collections.singletonList(quick);
        List<CutPreset> presets = new ArrayList<>();

        if (film) {
            presets.add(preset(HIGHLIGHTS, "Highlights in 5 min"));
            presets.add(preset(SKIM_FILM, "Skim the film"));
            presets.add(preset(TRAILER, "Trailer"));
        } else {
            presets.add(preset(NO_FILLER, "No filler"));
            presets.add(preset(NO_FILLER_TIGHT, "No filler · Tight"));
            presets.add(preset("cut-answer", "Just the answer"));
            presets.add(preset("cut-demo", "Only the demo"));
        }

        list.presets = presets;

        return list;
    }

    private static CutPreset preset(String id, String label) {
        CutPreset preset = new CutPreset();
        preset.id = id;
        preset.label = label;

        return preset;
    }
}
