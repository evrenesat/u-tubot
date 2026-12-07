package com.liskovsoft.smartyoutubetv2.common.app.presenters.settings;

import java.text.Normalizer;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;

/**
 * Ranks the entries of the settings index for a query. Every word of the query must match one of the fields: the title
 * counts most, then the dialog title, then the section path, then the help text. Case and accents don't count (any language), and a word of
 * the title may match in order with letters skipped (e.g. "rfrsh" for "Refresh").
 */
public final class SettingsSearch {
    static final int TITLE_CONTAINS = 300;
    static final int DIALOG_CONTAINS = 250;
    static final int PATH_CONTAINS = 200;
    static final int HELP_CONTAINS = 100;
    static final int TITLE_FUZZY = 50;
    static final int MAX_RESULTS = 30;

    private SettingsSearch() {
    }

    /**
     * @return the entries that match every word of the query, best first; the order of the index breaks a tie
     */
    public static List<SettingsIndex.Entry> rank(String query, List<SettingsIndex.Entry> entries) {
        List<String> words = words(query);
        List<Scored> scored = new ArrayList<>();

        if (words.isEmpty()) {
            return new ArrayList<>();
        }

        for (int i = 0; i < entries.size(); i++) {
            SettingsIndex.Entry entry = entries.get(i);
            int score = 0;

            for (String word : words) {
                int wordScore = score(word, entry);
                if (wordScore == 0) {
                    score = 0;
                    break;
                }
                score += wordScore;
            }

            if (score > 0) {
                scored.add(new Scored(entry, score, i));
            }
        }

        Collections.sort(scored, Comparator
                .comparingInt((Scored s) -> -s.score)
                .thenComparingInt(s -> s.entry.title.length())
                .thenComparingInt(s -> s.index));

        List<SettingsIndex.Entry> result = new ArrayList<>();

        for (int i = 0; i < scored.size() && i < MAX_RESULTS; i++) {
            result.add(scored.get(i).entry);
        }

        return result;
    }

    /**
     * @return the normalized words of the text, empty for a blank text
     */
    static List<String> words(String text) {
        List<String> words = new ArrayList<>();

        if (text == null) {
            return words;
        }

        for (String word : normalize(text).split("\\s+")) {
            if (!word.isEmpty()) {
                words.add(word);
            }
        }

        return words;
    }

    /**
     * Lower case without accents: "Émission" and "emission" are the same
     */
    static String normalize(String text) {
        String decomposed = Normalizer.normalize(text, Normalizer.Form.NFD);
        return decomposed.replaceAll("\\p{M}+", "").toLowerCase(Locale.ROOT).trim();
    }

    private static int score(String word, SettingsIndex.Entry entry) {
        if (normalize(entry.title).contains(word)) {
            return TITLE_CONTAINS;
        }

        if (normalize(entry.dialogTitle).contains(word)) {
            return DIALOG_CONTAINS;
        }

        if (normalize(entry.path).contains(word)) {
            return PATH_CONTAINS;
        }

        if (normalize(entry.help).contains(word)) {
            return HELP_CONTAINS;
        }

        return isSubsequence(word, normalize(entry.title)) ? TITLE_FUZZY : 0;
    }

    private static boolean isSubsequence(String word, String text) {
        int next = 0;

        for (int i = 0; i < text.length() && next < word.length(); i++) {
            if (text.charAt(i) == word.charAt(next)) {
                next++;
            }
        }

        return next == word.length();
    }

    private static final class Scored {
        final SettingsIndex.Entry entry;
        final int score;
        final int index;

        Scored(SettingsIndex.Entry entry, int score, int index) {
            this.entry = entry;
            this.score = score;
            this.index = index;
        }
    }
}
