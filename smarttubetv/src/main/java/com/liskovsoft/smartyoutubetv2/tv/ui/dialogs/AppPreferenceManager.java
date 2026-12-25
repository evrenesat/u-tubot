package com.liskovsoft.smartyoutubetv2.tv.ui.dialogs;

import android.content.Context;
import android.text.TextUtils;
import androidx.preference.DialogPreference;
import androidx.preference.ListPreference;
import androidx.preference.MultiSelectListPreference;
import androidx.preference.Preference;
import androidx.preference.SwitchPreference;
import com.liskovsoft.sharedutils.helpers.MessageHelpers;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionCategory;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionItem;
import com.liskovsoft.smartyoutubetv2.common.misc.Skins;
import com.liskovsoft.smartyoutubetv2.common.utils.Utils;
import com.liskovsoft.smartyoutubetv2.tv.R;
import com.liskovsoft.smartyoutubetv2.tv.ui.dialogs.other.ChatPreference;
import com.liskovsoft.smartyoutubetv2.tv.ui.dialogs.other.CommentsPreference;
import com.liskovsoft.smartyoutubetv2.tv.ui.dialogs.other.DependentListPreference;
import com.liskovsoft.smartyoutubetv2.tv.ui.dialogs.other.QrCodePreference;
import com.liskovsoft.smartyoutubetv2.tv.ui.dialogs.other.RadioListPreference;
import com.liskovsoft.smartyoutubetv2.tv.ui.dialogs.other.ReorderListPreference;
import com.liskovsoft.smartyoutubetv2.tv.ui.dialogs.other.StringListPreference;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

public class AppPreferenceManager {
    private final Context mContext;
    private final Runnable mOnChange;
    // A switch or a radio option -> the preferences that are enabled only while it's on (see OptionItem.setRequired)
    private final Map<OptionItem, List<Preference>> mDependents = new HashMap<>();
    // A preference -> the items it requires, any one of them enables it
    private final Map<Preference, OptionItem[]> mRequirements = new HashMap<>();
    // A long text row's item -> its preference, for the text set in place (see updateLongText)
    private final Map<OptionItem, Preference> mLongTexts = new HashMap<>();
    // The current value of a list under its title, in a skin that shows it (see SkinTraits)
    private final boolean mShowValues;
    // The preferences whose summary is their value, not a summary of their own
    private final Set<Preference> mValueSummaries = new HashSet<>();

    public static class ListPreferenceData {
        public final CharSequence[] entries;
        public final CharSequence[] values;
        public final String defaultValue;
        public final Set<String> defaultValues;

        public ListPreferenceData(CharSequence[] entries, CharSequence[] values, String defaultValue, Set<String> defaultValues) {
            this.entries = entries;
            this.values = values;
            this.defaultValue = defaultValue;
            this.defaultValues = defaultValues;
        }
    }

    public AppPreferenceManager(Context context) {
        this(context, null);
    }

    public AppPreferenceManager(Context context, Runnable onChange) {
        mContext = context;
        mOnChange = onChange;
        mShowValues = Skins.getTraits().showsListValuesAsSummary();
    }

    public Preference createPreference(OptionCategory category) {
        Preference pref = createPreferenceInt(category);
        bindRequiredSwitch(category, pref);
        return pref;
    }

    /**
     * Grey out a preference while none of the switches or radio options its items require is on.<br/>
     * Checkbox lists keep their per item check instead.
     */
    private void bindRequiredSwitch(OptionCategory category, Preference pref) {
        if (pref == null || category.type == OptionCategory.TYPE_CHECKBOX_LIST || category.options == null || category.options.isEmpty()) {
            return;
        }

        OptionItem[] required = category.options.get(0).getRequired();

        if (required == null || required.length == 0 || required[0] == null) {
            return;
        }

        mRequirements.put(pref, required);
        pref.setEnabled(isAnySelected(required, null, null));

        for (OptionItem requiredItem : required) {
            List<Preference> dependents = mDependents.get(requiredItem);

            if (dependents == null) {
                dependents = new ArrayList<>();
                mDependents.put(requiredItem, dependents);
            }

            dependents.add(pref);
        }
    }

    /**
     * Re-check the preferences that require the changed items
     * @param radioOptions the radio list the change came from (its options keep a stale selection) or null
     * @param radioValue the newly selected radio option
     */
    private void updateDependents(List<OptionItem> changedItems, List<OptionItem> radioOptions, Object radioValue) {
        for (OptionItem changedItem : changedItems) {
            List<Preference> dependents = mDependents.get(changedItem);

            if (dependents == null) {
                continue;
            }

            for (Preference dependent : dependents) {
                dependent.setEnabled(isAnySelected(mRequirements.get(dependent), radioOptions, radioValue));
            }
        }
    }

    private static boolean isAnySelected(OptionItem[] items, List<OptionItem> radioOptions, Object radioValue) {
        if (items == null) {
            return true;
        }

        for (OptionItem item : items) {
            boolean isSelected = radioOptions != null && radioOptions.contains(item) ? radioValue.equals(item.toString()) : item.isSelected();

            if (isSelected) {
                return true;
            }
        }

        return false;
    }

    private Preference createPreferenceInt(OptionCategory category) {
        switch (category.type) {
            case OptionCategory.TYPE_CHECKBOX_LIST:
                return createCheckedListPreference(category);
            case OptionCategory.TYPE_RADIO_LIST:
                return createRadioListPreference(category);
            case OptionCategory.TYPE_STRING_LIST:
                return createStringListPreference(category);
            case OptionCategory.TYPE_REORDER_LIST:
                return createReorderListPreference(category);
            case OptionCategory.TYPE_SINGLE_SWITCH:
                return createSwitchPreference(category);
            case OptionCategory.TYPE_SINGLE_BUTTON:
                return createButtonPreference(category);
            case OptionCategory.TYPE_LONG_TEXT:
                return createLongTextPreference(category);
            case OptionCategory.TYPE_CHAT:
                return createChatPreference(category);
            case OptionCategory.TYPE_COMMENTS:
                return createCommentsPreference(category);
            case OptionCategory.TYPE_QR_CODE:
                return createQrCodePreference(category);
        }

        throw  new IllegalStateException("Can't find matched preference for type: " + category.type);
    }

    /**
     * The values are the places of the items: the listener gets them in the new order (see ReorderListPreferenceDialogFragment)
     */
    private Preference createReorderListPreference(OptionCategory category) {
        ReorderListPreference pref = new ReorderListPreference(mContext);

        initDialogPreference(category, pref);

        int size = category.options.size();
        CharSequence[] titles = new CharSequence[size];
        CharSequence[] values = new CharSequence[size];

        for (int i = 0; i < size; i++) {
            titles[i] = category.options.get(i).getTitle();
            values[i] = String.valueOf(i);
        }

        pref.setEntries(titles);
        pref.setEntryValues(values);

        pref.setOnPreferenceChangeListener((preference, newValue) -> {
            if (category.onReorder != null && newValue instanceof List) {
                List<OptionItem> items = new ArrayList<>();

                for (Object value : (List<?>) newValue) {
                    items.add(category.options.get(Integer.parseInt(value.toString())));
                }

                category.onReorder.onReorder(items);
            }

            return true;
        });

        return pref;
    }

    private Preference createStringListPreference(OptionCategory category) {
        MultiSelectListPreference pref = new StringListPreference(mContext);

        initMultiSelectListPreference(category, pref);

        return pref;
    }

    private Preference createLongTextPreference(OptionCategory category) {
        StringListPreference pref = new StringListPreference(mContext);

        pref.setDialogMessage(category.options.get(0).getTitle());
        pref.setLinkified(category.isLinkified);

        initMultiSelectListPreference(category, pref);

        mLongTexts.put(category.options.get(0), pref);

        return pref;
    }

    /**
     * The text of a long text row, set in place: the row is not rebuilt, so the list keeps its focus (the remote key tester
     * shows the keys as they come). It shows under the row's title and in the row's dialog; setting the summary rebinds the row.
     */
    public void updateLongText(OptionItem item, CharSequence text) {
        Preference pref = mLongTexts.get(item);

        if (pref instanceof DialogPreference) {
            ((DialogPreference) pref).setDialogMessage(text);
            pref.setSummary(text);
        }
    }

    private Preference createChatPreference(OptionCategory category) {
        ChatPreference pref = new ChatPreference(mContext);

        OptionItem optionItem = category.options.get(0);
        pref.setChatReceiver(optionItem.getChatReceiver());

        initDialogPreference(category, pref);

        return pref;
    }

    private Preference createCommentsPreference(OptionCategory category) {
        CommentsPreference pref = new CommentsPreference(mContext);

        OptionItem optionItem = category.options.get(0);
        pref.setCommentsReceiver(optionItem.getCommentsReceiver());

        initDialogPreference(category, pref);

        return pref;
    }

    private Preference createQrCodePreference(OptionCategory category) {
        QrCodePreference pref = new QrCodePreference(mContext);
        pref.setPersistent(false);
        pref.setTitle(category.title);
        pref.setQrCodeText(category.qrCodeText);

        return pref;
    }

    public Preference createButtonPreference(OptionCategory category) {
        Preference result = null;

        if (category.options.size() == 1) {
            OptionItem item = category.options.get(0);
            Preference preference = new Preference(mContext);
            preference.setPersistent(false);
            preference.setTitle(item.getTitle());
            // A second line in a smaller font, e.g. why the button is greyed out
            preference.setSummary(item.getDescription());
            preference.setEnabled(item.isEnabled());
            preference.setOnPreferenceClickListener(pref -> {
                item.onSelect(true);
                return true;
            });

            result = preference;
        }

        return result;
    }

    public Preference createSwitchPreference(OptionCategory category) {
        Preference result = null;

        if (category.options.size() == 1) {
            OptionItem item = category.options.get(0);
            Preference preference = new SwitchPreference(mContext);
            preference.setPersistent(false);
            preference.setTitle(item.getTitle());
            // A second line in a smaller font, as on a button
            preference.setSummary(item.getDescription());
            preference.setDefaultValue(item.isSelected());
            preference.setOnPreferenceChangeListener((pref, newValue) -> {
                item.onSelect((boolean) newValue);

                updateDependents(Collections.singletonList(item), null, null);

                return true;
            });

            result = preference;
        }

        return result;
    }

    public Preference createRadioListPreference(OptionCategory category) {
        RadioListPreference pref = new RadioListPreference(mContext);

        initSingleSelectListPreference(category, pref);

        for (OptionItem item : category.options) {
            if (!item.isEnabled()) {
                pref.setDisabled(item.toString());
            }
        }

        return pref;
    }

    public Preference createCheckedListPreference(OptionCategory category) {
        MultiSelectListPreference pref = hasDependentItems(category) ? new DependentListPreference(mContext) : new MultiSelectListPreference(mContext);

        initMultiSelectListPreference(category, pref);

        if (pref instanceof DependentListPreference) {
            DependentListPreference dependentPref = (DependentListPreference) pref;

            for (OptionItem item : category.options) {
                if (item.getDisabledBy() != null) {
                    dependentPref.setDisabledBy(item.toString(), item.getDisabledBy().toString());
                }

                if (!item.isEnabled()) {
                    dependentPref.setDisabled(item.toString());
                }

                if (item.isNote()) {
                    dependentPref.setNote(item.toString());
                }

                if (item.isSeparator()) {
                    dependentPref.setSeparator(item.toString());
                }

                if (item.isLabel()) {
                    dependentPref.setLabel(item.toString());
                }

                if (item.isMenu()) {
                    // Stays unchecked, the list tells a change by the checked state
                    dependentPref.setMenu(item.toString(), () -> item.onSelect(false));
                }

                if (item.isToggle()) {
                    dependentPref.setToggle(item.toString());
                }

                if (item.getRadio() != null) {
                    Set<String> radioValues = new HashSet<>();

                    for (OptionItem radioItem : item.getRadio()) {
                        radioValues.add(radioItem.toString());
                    }

                    dependentPref.setRadio(item.toString(), radioValues);
                }

                if (item.getSelectAll() != null) {
                    Set<String> allValues = new HashSet<>();

                    for (OptionItem otherItem : item.getSelectAll()) {
                        allValues.add(otherItem.toString());
                    }

                    dependentPref.setSelectAll(item.toString(), allValues);
                }
            }
        }

        return pref;
    }

    private static boolean hasDependentItems(OptionCategory category) {
        for (OptionItem item : category.options) {
            if (item.getDisabledBy() != null || !item.isEnabled() || item.isNote() || item.isSeparator() || item.isLabel() || item.isMenu() || item.isToggle()
                    || item.getRadio() != null || item.getSelectAll() != null) {
                return true;
            }
        }

        return false;
    }

    private static boolean hasSelectAllItem(List<OptionItem> items) {
        for (OptionItem item : items) {
            if (item.getSelectAll() != null) {
                return true;
            }
        }

        return false;
    }

    private void initSingleSelectListPreference(OptionCategory category, ListPreference pref) {
        initDialogPreference(category, pref);

        ListPreferenceData prefData = createListPreferenceData(category.options);

        pref.setEntries(prefData.entries);
        pref.setEntryValues(prefData.values);
        pref.setValue(prefData.defaultValue);

        showValue(pref, prefData.defaultValue != null ? titleOf(category.options, prefData.defaultValue) : null);

        pref.setOnPreferenceChangeListener((preference, newValue) -> {
            for (OptionItem optionItem : category.options) {
                if (newValue.equals(optionItem.toString())) {
                    optionItem.onSelect(true);
                    showValue(preference, optionItem.getTitle());
                    break;
                }
            }

            updateDependents(category.options, category.options, newValue);

            return true;
        });
    }

    private void initMultiSelectListPreference(OptionCategory category, MultiSelectListPreference pref) {
        initDialogPreference(category, pref);

        ListPreferenceData prefData = createListPreferenceData(category.options);

        pref.setEntries(prefData.entries);
        pref.setEntryValues(prefData.values);
        pref.setValues(prefData.defaultValues);

        if (category.type == OptionCategory.TYPE_CHECKBOX_LIST) {
            showValue(pref, selectedTitles(category.options));
        }

        pref.setOnPreferenceChangeListener((preference, newValue) -> {
            if (newValue instanceof Set && hasSelectAllItem(category.options)) {
                // "All" changes its items at once, and an item changes "All". Not used with radio items.
                Set<?> values = (Set<?>) newValue;

                for (OptionItem item : category.options) {
                    boolean isSelected = values.contains(item.toString());

                    if (item.isSelected() != isSelected) {
                        item.onSelect(isSelected);
                    }
                }

                return true;
            }

            if (newValue instanceof Set) {
                Set<?> values = ((Set<?>) newValue); // All checked items. That don't means that this items is pressed recently.
                for (OptionItem item : category.options) {
                    boolean isSelected = false;
                    for (Object value : values) {
                        isSelected = value.equals(item.toString());
                        if (isSelected) {
                            break;
                        }
                    }

                    if (item.isSelected() != isSelected) {
                        if (isSelected) {
                            OptionItem[] requiredItems = item.getRequired();

                            if (requiredItems != null) {
                                for (OptionItem requiredItem : requiredItems) {
                                    if (!requiredItem.isSelected()) {
                                        MessageHelpers.showMessage(mContext, mContext.getString(R.string.require_checked, requiredItem.getTitle()));
                                    }
                                }
                            }

                            OptionItem[] radioItems = item.getRadio();

                            if (radioItems != null) {
                                for (OptionItem radioItem : radioItems) {
                                    radioItem.onSelect(false);
                                }

                                if (mOnChange != null) {
                                    mOnChange.run();
                                }
                            }
                        }

                        item.onSelect(isSelected);

                        if (category.type == OptionCategory.TYPE_CHECKBOX_LIST) {
                            showValue(preference, selectedTitles(category.options));
                        }

                        return true;
                    }
                }
            }

            return false;
        });
    }

    private void showValue(Preference pref, CharSequence value) {
        // Never over a summary of its own (e.g. a description)
        if (!mShowValues || (pref.getSummary() != null && !mValueSummaries.contains(pref))) {
            return;
        }

        pref.setSummary(value);
        mValueSummaries.add(pref);
    }

    private static CharSequence titleOf(List<OptionItem> items, String value) {
        for (OptionItem item : items) {
            if (value.equals(item.toString())) {
                return item.getTitle();
            }
        }

        return null;
    }

    private CharSequence selectedTitles(List<OptionItem> items) {
        List<CharSequence> titles = new ArrayList<>();

        for (OptionItem item : items) {
            if (item.isSelected()) {
                titles.add(item.getTitle());
            }
        }

        return titles.isEmpty() ? mContext.getString(R.string.modern_off) : TextUtils.join(", ", titles);
    }

    public ListPreferenceData createListPreferenceData(List<OptionItem> items) {
        CharSequence[] titles = new CharSequence[items.size()];
        CharSequence[] hashes = new CharSequence[items.size()];
        String defaultValue = null;
        Set<String> defaultValues = new HashSet<>(); // used in multi set lists

        for (int i = 0; i < items.size(); i++) {
            OptionItem optionItem = items.get(i);

            CharSequence title = optionItem.getTitle();
            String value = optionItem.toString();

            // Note, multi lists don't have individual (per item) descriptions. So, append description to title.
            if (optionItem.getDescription() != null) {
                title = TextUtils.concat(title, "\n", Utils.italic(optionItem.getDescription()));
            }

            titles[i] = title;
            hashes[i] = value;

            if (optionItem.isSelected()) {
                defaultValue = value;
                defaultValues.add(value);
            }
        }

        return new ListPreferenceData(titles, hashes, defaultValue, defaultValues);
    }

    private void initDialogPreference(OptionCategory category, DialogPreference pref) {
        pref.setPersistent(false);
        pref.setTitle(category.title);
        pref.setDialogTitle(category.title);
        pref.setKey(category.toString());
    }
}
