package com.liskovsoft.smartyoutubetv2.common.utubot;

import androidx.annotation.Nullable;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.Deque;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Subtitles written in capitals, put into sentence case. A track is all caps when more than half of its cues with at least
 * {@link #MIN_LETTERS} letters have at least {@link #CAPS_RATIO} of their letters upper case; only such a track is converted, the
 * other tracks are never touched. Converted: the first word of each sentence and of each line, the pronoun I and its contractions
 * (English only), the proper nouns in {@link #names()} and the names learned from the title's mixed-case cues, the rest lower case. A
 * word that already has a lower case letter is kept as it is, and so are brackets (sound tags such as [MUSIC]) and lines of interjections.
 * Turkish follows its dotted and dotless i, Dutch IJ stays a digraph. The shared vectors in ai/subtitle_case_vectors.json pin this file
 * and ai-backend/src/utubot/captions/subtitle_case.py.
 */
public final class UtubotSubtitleCase {
    public static final int MIN_LETTERS = 6;
    public static final double CAPS_RATIO = 0.8;
    static final int TRACK_WINDOW = 50;
    static final int CACHE_MAX = 1024;
    private static final Pattern WORD = Pattern.compile("(?:\\p{L}|\\p{N})+(?:['\u2019](?:\\p{L}|\\p{N})+)*");
    private static final Pattern TOKEN = Pattern.compile("\\[[^\\]\\n]*\\]|\\([^)\\n]*\\)|(?:\\p{Lu}\\.){2,4}|" + WORD.pattern());
    private static final Pattern ACRONYM = Pattern.compile("(?:\\p{Lu}\\.){2,4}");
    private static final Pattern SENTENCE_GAP = Pattern.compile(".*[.!?].*");
    private static final Pattern JOINER_GAP = Pattern.compile("[\\s\\-\u2013\u2014\"'\u201c\u201d\u201e\u00bb\u00ab(\\[]*");
    private static final Pattern BLOCK_BREAK = Pattern.compile("\n[ \t]*\n");
    private static final Set<String> INTERJECTIONS = new HashSet<>(Arrays.asList("ah", "aah", "aaah", "oh", "ooh", "uh", "um", "hm",
            "hmm", "ha", "haha", "hah", "hey", "wow", "whoa", "ow", "ouch", "eh", "shh", "psst", "ok", "okay", "yeah", "yes", "no",
            "ugh", "huh", "yo"));
    private static final Map<String, String> BUILT_IN = builtIn();

    private UtubotSubtitleCase() {
    }

    /** True when the text has at least {@link #MIN_LETTERS} letters and at least {@link #CAPS_RATIO} of them are upper case */
    public static boolean isAllCaps(@Nullable String text) {
        if (text == null) {
            return false;
        }

        int letters = 0;
        int upper = 0;

        for (int i = 0; i < text.length(); ) {
            int cp = text.codePointAt(i);

            if (Character.isLetter(cp)) {
                letters++;
                upper += Character.isUpperCase(cp) ? 1 : 0;
            }

            i += Character.charCount(cp);
        }

        return letters >= MIN_LETTERS && upper >= Math.ceil(letters * CAPS_RATIO);
    }

    /** The case rules of a track's language: Turkish, Dutch, or the root locale for everything else */
    public static Locale locale(@Nullable String lang) {
        String code = lang == null ? "" : lang.trim().toLowerCase(Locale.ROOT);

        if (code.equals("tr") || code.equals("tur") || code.equals("turkish")) {
            return new Locale("tr");
        }

        if (code.equals("nl") || code.equals("nld") || code.equals("dut") || code.equals("dutch")) {
            return new Locale("nl");
        }

        return Locale.ROOT;
    }

    static boolean isEnglish(@Nullable String lang) {
        String code = lang == null ? "" : lang.trim().toLowerCase(Locale.ROOT);

        return code.isEmpty() || code.equals("en") || code.equals("eng") || code.equals("english");
    }

    /** Whether the whole track is in capitals: more than half of its eligible cues are all caps (a track with none is not) */
    public static boolean isCapsTrack(List<String> texts) {
        int eligible = 0;
        int caps = 0;

        for (String text : texts) {
            if (letters(text) >= MIN_LETTERS) {
                eligible++;
                caps += isAllCaps(text) ? 1 : 0;
            }
        }

        return eligible > 0 && caps * 2 > eligible;
    }

    /** The proper nouns of the title: the capitalised words that stand mid-sentence in the title's mixed-case cues, by folded key */
    public static Map<String, String> learnNames(List<String> texts) {
        Map<String, String> names = new HashMap<>();

        for (String text : texts) {
            if (isAllCaps(text)) {
                continue;
            }

            Matcher matcher = WORD.matcher(text);

            while (matcher.find()) {
                String word = matcher.group();

                if (!atSentenceStart(text, matcher.start()) && Character.isUpperCase(word.codePointAt(0)) && word.length() > 1) {
                    names.put(fold(word, Locale.ROOT), word);
                }
            }
        }

        return names;
    }

    /** A WebVTT file whose cue texts are put into sentence case when the file is an all-caps track; timings and header stay */
    public static String normalizeVtt(String vtt, @Nullable String lang, @Nullable Map<String, String> learned) {
        String[] blocks = BLOCK_BREAK.split(vtt, -1);
        List<String> texts = new ArrayList<>();

        for (String block : blocks) {
            int timing = timingLine(block.split("\n", -1));

            if (timing >= 0) {
                texts.add(cueText(block.split("\n", -1), timing));
            }
        }

        if (!isCapsTrack(texts)) {
            return vtt;
        }

        Track track = new Track(lang, learned);
        StringBuilder out = new StringBuilder(vtt.length());

        for (int b = 0; b < blocks.length; b++) {
            String[] lines = blocks[b].split("\n", -1);
            int timing = timingLine(lines);

            if (b > 0) {
                out.append("\n\n");
            }

            if (timing < 0) {
                out.append(blocks[b]);
                continue;
            }

            for (int i = 0; i <= timing; i++) {
                out.append(i > 0 ? "\n" : "").append(lines[i]);
            }

            if (timing + 1 < lines.length) {
                out.append('\n').append(track.apply(cueText(lines, timing)));
            }
        }

        return out.toString();
    }

    private static int timingLine(String[] lines) {
        for (int i = 0; i < lines.length; i++) {
            if (lines[i].contains("-->")) {
                return i;
            }
        }

        return -1;
    }

    private static String cueText(String[] lines, int timing) {
        return String.join("\n", Arrays.copyOfRange(lines, timing + 1, lines.length));
    }

    /**
     * One track read cue by cue. The verdict is the majority over the last {@link #TRACK_WINDOW} eligible cues; before any eligible
     * cue, a cue is converted only when it is all caps itself. The converted cues are cached per track.
     */
    public static final class Track {
        private final Locale locale;
        private final boolean english;
        private final Map<String, String> names;
        private final Deque<Boolean> window = new ArrayDeque<>();
        private final Map<String, String> cache = new LinkedHashMap<String, String>(16, 0.75f, true) {
            @Override
            protected boolean removeEldestEntry(Map.Entry<String, String> eldest) {
                return size() > CACHE_MAX;
            }
        };
        private int capsInWindow;

        public Track(@Nullable String lang, @Nullable Map<String, String> learned) {
            this.locale = locale(lang);
            this.english = isEnglish(lang);
            this.names = learned == null ? Collections.<String, String>emptyMap() : learned;
        }

        public String apply(@Nullable String text) {
            if (text == null || text.isEmpty()) {
                return text == null ? "" : text;
            }

            boolean eligible = letters(text) >= MIN_LETTERS;
            boolean caps = isAllCaps(text);

            if (eligible) {
                window.addLast(caps);
                capsInWindow += caps ? 1 : 0;

                if (window.size() > TRACK_WINDOW && window.removeFirst()) {
                    capsInWindow--;
                }
            }

            boolean allCaps = window.isEmpty() ? caps : capsInWindow * 2 > window.size();

            if (!allCaps) {
                return text;
            }

            String hit = cache.get(text);

            if (hit == null) {
                hit = convert(text);
                cache.put(text, hit);
            }

            return hit;
        }

        private String convert(String text) {
            if (isInterjectionsOnly(text)) {
                return text;
            }

            String[] lines = text.split("\n", -1);
            StringBuilder out = new StringBuilder(text.length());

            for (int i = 0; i < lines.length; i++) {
                out.append(i > 0 ? "\n" : "").append(convertLine(lines[i]));
            }

            return out.toString();
        }

        private String convertLine(String line) {
            StringBuilder out = new StringBuilder(line.length());
            Matcher matcher = TOKEN.matcher(line);
            int at = 0;
            boolean start = true;

            while (matcher.find()) {
                String gap = line.substring(at, matcher.start());
                start = afterGap(start, gap);
                out.append(gap);
                at = matcher.end();
                String token = matcher.group();

                if (token.startsWith("[") || token.startsWith("(") || ACRONYM.matcher(token).matches()) {
                    out.append(token);
                    start = token.startsWith("[") || token.startsWith("(") ? start : false;
                    continue;
                }

                out.append(word(token, start));
                start = false;
            }

            out.append(line.substring(at));

            return out.toString();
        }

        private boolean afterGap(boolean start, String gap) {
            if (SENTENCE_GAP.matcher(gap.replace("...", "").replace("\u2026", "")).matches()) {
                return true;
            }

            return JOINER_GAP.matcher(gap).matches() ? start : false;
        }

        private String word(String token, boolean start) {
            if (hasLower(token)) {
                return token;
            }

            String key = fold(token, locale);

            if (english && (key.equals("i") || key.startsWith("i'") || key.startsWith("i\u2019"))) {
                return "I" + key.substring(1);
            }

            String name = names.get(key);

            if (name == null) {
                name = BUILT_IN.get(key);
            }

            if (name != null) {
                return name;
            }

            return start ? capitalise(key, locale) : key;
        }

        private boolean isInterjectionsOnly(String text) {
            Matcher matcher = TOKEN.matcher(text);

            while (matcher.find()) {
                String token = matcher.group();

                if (!token.startsWith("[") && !token.startsWith("(") && !INTERJECTIONS.contains(token.toLowerCase(Locale.ROOT))) {
                    return false;
                }
            }

            return true;
        }
    }

    private static boolean atSentenceStart(String text, int at) {
        for (int i = at - 1; i >= 0; i--) {
            char c = text.charAt(i);

            if (c == '\n' || c == '.' || c == '!' || c == '?' || c == '\u2026') {
                return true;
            }

            if (!Character.isWhitespace(c) && "-\"'\u201c\u201e\u00bb([".indexOf(c) < 0) {
                return false;
            }
        }

        return true;
    }

    private static boolean hasLower(String token) {
        for (int i = 0; i < token.length(); i++) {
            if (Character.isLowerCase(token.charAt(i))) {
                return true;
            }
        }

        return false;
    }

    /** The word in lower case with the Turkish dotless and dotted i folded to i, the key of the name tables */
    static String fold(String word, Locale locale) {
        String lower = word.toLowerCase(locale);

        return lower.replace('\u0131', 'i').replace("i\u0307", "i").replace('\u0130', 'i');
    }

    static String capitalise(String key, Locale locale) {
        if (key.isEmpty()) {
            return key;
        }

        if (locale.getLanguage().equals("nl") && key.startsWith("ij")) {
            return "IJ" + key.substring(2);
        }

        int len = Character.charCount(key.codePointAt(0));

        return key.substring(0, len).toUpperCase(locale) + key.substring(len);
    }

    static int letters(@Nullable String text) {
        if (text == null) {
            return 0;
        }

        int count = 0;

        for (int i = 0; i < text.length(); ) {
            int cp = text.codePointAt(i);
            count += Character.isLetter(cp) ? 1 : 0;
            i += Character.charCount(cp);
        }

        return count;
    }

    /** Built-in proper nouns and short forms, by folded key */
    private static Map<String, String> builtIn() {
        Map<String, String> map = new HashMap<>();
        String[] proper = {
                "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday",
                "January", "February", "March", "April", "June", "July", "August", "September", "October", "November", "December",
                "England", "Scotland", "Wales", "Ireland", "France", "Germany", "Spain", "Italy", "Portugal", "Greece", "Russia",
                "China", "Japan", "India", "Canada", "Mexico", "Brazil", "Argentina", "Australia", "Egypt", "Israel", "Iran", "Iraq",
                "Korea", "Turkey", "Netherlands", "Belgium", "Poland", "Sweden", "Norway", "Denmark", "Finland", "America", "Europe",
                "Africa", "Asia", "English", "Turkish", "Dutch", "French", "German", "Spanish", "Italian", "Russian", "Japanese",
                "Chinese", "Arabic", "Greek", "Portuguese", "Latin", "London", "Paris", "Berlin", "Rome", "Amsterdam", "Istanbul",
                "USA", "UK", "TV", "DVD", "FBI", "CIA", "NASA", "OK", "Mr", "Mrs", "Dr"
        };

        for (String name : proper) {
            map.put(fold(name, Locale.ROOT), name);
        }

        return Collections.unmodifiableMap(map);
    }
}
