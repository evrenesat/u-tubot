package com.liskovsoft.smartyoutubetv2.tv.ui.dialogs;

import android.app.Fragment;
import android.app.FragmentManager;
import android.app.FragmentTransaction;
import android.content.Context;
import android.os.Bundle;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.leanback.preference.LeanbackPreferenceFragment;
import androidx.leanback.preference.LeanbackSettingsFragment;
import androidx.preference.DialogPreference;
import androidx.preference.ListPreference;
import androidx.preference.MultiSelectListPreference;
import androidx.preference.Preference;
import androidx.preference.PreferenceFragment;
import androidx.preference.PreferenceScreen;
import com.liskovsoft.sharedutils.helpers.Helpers;
import com.liskovsoft.sharedutils.mylogger.Log;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionCategory;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.AppDialogPresenter;
import com.liskovsoft.smartyoutubetv2.common.app.views.AppDialogView;
import com.liskovsoft.smartyoutubetv2.common.misc.MotherActivity;
import com.liskovsoft.smartyoutubetv2.common.utils.Utils;
import com.liskovsoft.smartyoutubetv2.tv.R;
import com.liskovsoft.smartyoutubetv2.tv.ui.dialogs.other.ChatPreference;
import com.liskovsoft.smartyoutubetv2.tv.ui.dialogs.other.ChatPreferenceDialogFragment;
import com.liskovsoft.smartyoutubetv2.tv.ui.dialogs.other.CommentsPreference;
import com.liskovsoft.smartyoutubetv2.tv.ui.dialogs.other.CommentsPreferenceDialogFragment;
import com.liskovsoft.smartyoutubetv2.tv.ui.dialogs.other.RadioListPreferenceDialogFragment;
import com.liskovsoft.smartyoutubetv2.tv.ui.dialogs.other.ReorderListPreference;
import com.liskovsoft.smartyoutubetv2.tv.ui.dialogs.other.ReorderListPreferenceDialogFragment;
import com.liskovsoft.smartyoutubetv2.tv.ui.dialogs.other.StringListPreference;
import com.liskovsoft.smartyoutubetv2.tv.ui.dialogs.other.StringListPreferenceDialogFragment;
import com.liskovsoft.smartyoutubetv2.tv.ui.mod.leanback.preference.LeanbackListPreferenceDialogFragment;
import com.liskovsoft.smartyoutubetv2.tv.util.ViewUtil;

import java.util.ArrayList;
import java.util.List;

@SuppressWarnings("deprecation")
public class AppDialogFragment extends LeanbackSettingsFragment implements AppDialogView {
    private static final String TAG = AppDialogFragment.class.getSimpleName();
    private AppDialogPresenter mPresenter;
    private AppPreferenceManager mManager;
    private boolean mIsTransparent;
    private boolean mIsOverlay;
    private boolean mIsPaused;
    private int mId;
    // The title (without its parent) of each list on the stack: the next one is titled "<Parent> - <Title>"
    private final List<CharSequence> mBaseTitles = new ArrayList<>();
    private boolean mIsNestedTitles;

    private static final String PREFERENCE_FRAGMENT_TAG =
            "androidx.leanback.preference.LeanbackSettingsFragment.PREFERENCE_FRAGMENT";

    @Override
    public void onCreate(@Nullable Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        mPresenter = AppDialogPresenter.instance(getActivity());
        mPresenter.setView(this);
        mManager = new AppPreferenceManager(getActivity());

        // Back closes the top list, its title goes with it
        getChildFragmentManager().addOnBackStackChangedListener(this::syncBaseTitles);
    }

    @Override
    public void onPause() {
        super.onPause();
        Log.d(TAG, "onPause");
        // Workaround for dialog that are destroyed with the delay (e.g. transparent dialogs)
        mIsPaused = true;
    }

    @Override
    public void onResume() {
        super.onResume();
        Log.d(TAG, "onResume");
        // Workaround for dialog that are destroyed with the delay (e.g. transparent dialogs)
        mIsPaused = false;
    }

    @Override
    public void onDestroy() {
        super.onDestroy();
        Log.d(TAG, "onDestroy");
        if (mPresenter.getView() == this) {
            mPresenter.onViewDestroyed();
        }
    }

    @Override
    public void onPreferenceStartInitialScreen() {
        // FIX: Can not perform this action after onSaveInstanceState
        // Possible fix: Unable to add window -- token android.os.BinderProxy is not valid; is your activity running?
        if (!Utils.checkActivity(getActivity())) {
            return;
        }

        try {
            // Fix mPresenter in null after init stage.
            // Seems concurrency between dialogs.
            mPresenter.setView(this);

            mPresenter.onViewInitialized();
        } catch (IllegalStateException e) {
            // NOP
        }
    }

    @Override
    public boolean onPreferenceStartFragment(PreferenceFragment preferenceFragment, Preference preference) {
        // Contains only child fragments.
        return false;
    }

    @Override
    public boolean onPreferenceStartScreen(PreferenceFragment preferenceFragment, PreferenceScreen preferenceScreen) {
        // Contains only child fragments.
        return false;
    }

    private AppPreferenceFragment buildPreferenceFragment(List<OptionCategory> categories, CharSequence title) {
        AppPreferenceFragment fragment = new AppPreferenceFragment();
        fragment.setCategories(categories);
        fragment.setTitle(title);
        fragment.enableTransparent(mIsTransparent);
        fragment.setFocusedItem(mPresenter.getFocusedItem());
        return fragment;
    }

    @Override
    public void show(List<OptionCategory> categories, CharSequence title, boolean isExpandable, boolean isTransparent, boolean isOverlay, int id) {
        if (!Utils.checkActivity(getActivity())) {
            return;
        }

        boolean isSingleCategory = isExpandable && categories != null && categories.size() == 1;
        // Popping the back stack throws once the state is saved (after onPause): then it opens over the lists shown
        boolean isReplace = !isSingleCategory && !mIsPaused && mPresenter.isReplaceEnabled();

        if (isReplace) {
            popBackStackAll();
        }

        // Only root fragment could make other fragments in the stack transparent
        boolean stackIsEmpty = isReplace || getChildFragmentManager() != null && getChildFragmentManager().getBackStackEntryCount() == 0;
        mIsTransparent = stackIsEmpty ? isTransparent : mIsTransparent;
        mIsOverlay = isOverlay;
        mId = id;

        if (isSingleCategory) {
            OptionCategory category = categories.get(0);
            if (category.options != null) {
                onPreferenceDisplayDialog(null, mManager.createPreference(category));
            }
        } else {
            AppPreferenceFragment fragment = buildPreferenceFragment(categories, createTitle(title));

            if (isReplace) {
                replacePreferenceFragment(fragment);
            } else {
                startPreferenceFragment(fragment);
            }

            mBaseTitles.add(title);
        }
    }

    /**
     * The first list: "<prefix> - <title>" when the dialog has a prefix (e.g. "Player - Video").
     * The next ones: "<parent> - <title>" when the dialog titles them (e.g. "General - Playback mode").
     */
    private CharSequence createTitle(CharSequence baseTitle) {
        if (baseTitle == null) {
            return null;
        }

        CharSequence parentTitle;

        if (mBaseTitles.isEmpty()) {
            parentTitle = mPresenter.getTitlePrefix();
            mIsNestedTitles = mPresenter.isNestedTitlesEnabled();
        } else {
            parentTitle = mIsNestedTitles ? mBaseTitles.get(mBaseTitles.size() - 1) : null;
        }

        return parentTitle != null ? String.format("%s - %s", parentTitle, baseTitle) : baseTitle;
    }

    /**
     * A list per back stack entry, plus the first one
     */
    private void syncBaseTitles() {
        int size = getChildFragmentManager().getBackStackEntryCount() + 1;

        while (mBaseTitles.size() > size) {
            mBaseTitles.remove(mBaseTitles.size() - 1);
        }
    }

    @Override
    public boolean onPreferenceDisplayDialog(@Nullable PreferenceFragment caller, @NonNull Preference pref) {
        // Fix: IllegalStateException: Activity has been destroyed
        // Possible fix: Unable to add window -- token android.os.BinderProxy is not valid; is your activity running?
        if (!Utils.checkActivity(getActivity())) {
            return false;
        }

        CharSequence baseTitle = pref.getTitle();

        if (pref instanceof DialogPreference) {
            ((DialogPreference) pref).setDialogTitle(createTitle(baseTitle));
        }

        if (pref instanceof ReorderListPreference) {
            ReorderListPreferenceDialogFragment f = ReorderListPreferenceDialogFragment.newInstance(pref.getKey());
            f.enableTransparent(mIsTransparent);
            f.setTargetFragment(caller, 0);
            f.setPreference(pref);
            startPreferenceFragment(f);
            mBaseTitles.add(baseTitle);

            return true;
        } else if (pref instanceof StringListPreference) {
            StringListPreference listPreference = (StringListPreference) pref;
            StringListPreferenceDialogFragment f = StringListPreferenceDialogFragment.newInstanceStringList(listPreference.getKey());
            f.enableTransparent(mIsTransparent);
            f.setTargetFragment(caller, 0);
            f.setPreference(pref);
            startPreferenceFragment(f);
            mBaseTitles.add(baseTitle);

            return true;
        } else if (pref instanceof ListPreference) {
            ListPreference listPreference = (ListPreference) pref;
            RadioListPreferenceDialogFragment f = RadioListPreferenceDialogFragment.newInstanceSingle(listPreference.getKey());
            f.enableTransparent(mIsTransparent);
            f.setTargetFragment(caller, 0);
            f.setPreference(pref);
            startPreferenceFragment(f);
            mBaseTitles.add(baseTitle);

            return true;
        } else if (pref instanceof ChatPreference) {
            ChatPreference chatPreference = (ChatPreference) pref;
            ChatPreferenceDialogFragment f = ChatPreferenceDialogFragment.newInstance(chatPreference.getChatReceiver(), chatPreference.getKey());
            f.enableTransparent(mIsTransparent);
            f.setTargetFragment(caller, 0);
            f.setPreference(pref);
            startPreferenceFragment(f);
            mBaseTitles.add(baseTitle);

            return true;
        } else if (pref instanceof CommentsPreference) {
            ((MotherActivity) getActivity()).enableThrottleKeyDown(true);
            CommentsPreference commentsPreference = (CommentsPreference) pref;
            CommentsPreferenceDialogFragment f = CommentsPreferenceDialogFragment.newInstance(commentsPreference.getCommentsReceiver(), commentsPreference.getKey());
            f.enableTransparent(mIsTransparent);
            f.setTargetFragment(caller, 0);
            f.setPreference(pref);
            startPreferenceFragment(f);
            mBaseTitles.add(baseTitle);

            return true;
        } else if (pref instanceof MultiSelectListPreference) {
            MultiSelectListPreference listPreference = (MultiSelectListPreference) pref;
            LeanbackListPreferenceDialogFragment f = LeanbackListPreferenceDialogFragment.newInstanceMulti(listPreference.getKey());
            f.setTargetFragment(caller, 0);
            f.setPreference(pref);
            startPreferenceFragment(f);
            mBaseTitles.add(baseTitle);
        }
        // TODO
        // else if (pref instanceof EditTextPreference) {
        //
        //        }
        else {
            // Single button item. Imitate click on it (expandable = true).
            if (pref.getOnPreferenceClickListener() != null) {
                pref.getOnPreferenceClickListener().onPreferenceClick(pref);
            }

            return false;
        }

        // NOTE: Transparent CheckedList should be placed here (just in case you'll need it).

        //return super.onPreferenceDisplayDialog(caller, pref);
        return true;
    }

    /**
     * Fix possible state loss!!!
     */
    @Override
    public void startPreferenceFragment(@NonNull Fragment fragment) {
        final FragmentTransaction transaction = getChildFragmentManager().beginTransaction();
        final Fragment prevFragment =
                getChildFragmentManager().findFragmentByTag(PREFERENCE_FRAGMENT_TAG);
        if (prevFragment != null) {
            transaction
                    .addToBackStack(null)
                    .replace(R.id.settings_preference_fragment_container, fragment,
                            PREFERENCE_FRAGMENT_TAG);
        } else {
            transaction
                    .add(R.id.settings_preference_fragment_container, fragment,
                            PREFERENCE_FRAGMENT_TAG);
        }
        // Fix possible state loss!!!
        transaction.commitAllowingStateLoss();
    }

    /**
     * In place of the list shown: Back doesn't go to it (see AppDialogPresenter#enableReplace)
     */
    private void replacePreferenceFragment(@NonNull Fragment fragment) {
        getChildFragmentManager().beginTransaction()
                .replace(R.id.settings_preference_fragment_container, fragment, PREFERENCE_FRAGMENT_TAG)
                // Fix possible state loss!!!
                .commitAllowingStateLoss();
    }

    /**
     * Down to the first list. Before the next one is committed: the transactions run in order.
     * Even with nothing on the back stack yet: a list still being added (e.g. a row opened just before) is popped too.
     */
    private void popBackStackAll() {
        getChildFragmentManager().popBackStack(null, FragmentManager.POP_BACK_STACK_INCLUSIVE);
        mBaseTitles.clear();
    }

    @Override
    public void finish() {
        if (getActivity() != null) {
            getActivity().finish();
        }
    }

    /**
     * The text of a long text row of the list on top, set in place: the list is not rebuilt, so its focus stays
     */
    @Override
    public void updateLongText(OptionItem item, CharSequence text) {
        Fragment top = getChildFragmentManager().findFragmentByTag(PREFERENCE_FRAGMENT_TAG);

        if (top instanceof AppPreferenceFragment) {
            ((AppPreferenceFragment) top).updateLongText(item, text);
        }
    }

    @Override
    public void goBack() {
        if (canGoBack()) {
            getChildFragmentManager().popBackStack();
        } else {
            finish();
        }
    }

    @Override
    public void clearBackstack() {
        // this manager holds entire back stack
        Helpers.setField(this, "mChildFragmentManager", null);
        mBaseTitles.clear();
    }

    @Override
    public boolean canGoBack() {
        return getChildFragmentManager() != null && getChildFragmentManager().getBackStackEntryCount() > 0;
    }

    @Override
    public boolean isShown() {
        return isVisible() && getUserVisibleHint();
    }

    @Override
    public boolean isTransparent() {
        return mIsTransparent;
    }

    @Override
    public boolean isOverlay() {
        return mIsOverlay;
    }

    @Override
    public boolean isPaused() {
        return mIsPaused;
    }

    @Override
    public int getViewId() {
        return mId;
    }

    public void onFinish() {
        mPresenter.onFinish();
    }
    
    public static class AppPreferenceFragment extends LeanbackPreferenceFragment {
        private static final String TAG = AppPreferenceFragment.class.getSimpleName();
        private List<OptionCategory> mCategories;
        private Context mExtractedContext;
        private AppPreferenceManager mManager;
        private CharSequence mTitle;
        private boolean mIsTransparent;
        private OptionItem mFocusedItem;

        @Override
        public void onCreatePreferences(Bundle bundle, String s) {
            // Note, place in field with different name to avoid field overlapping
            mExtractedContext = (Context) Helpers.getField(this, "mStyledContext");
            // Note, don't use external manager (probable focus lost and visual bugs)
            mManager = new AppPreferenceManager(mExtractedContext);

            initPrefs();

            Log.d(TAG, "onCreatePreferences");
        }

        @Override
        public View onCreateView(LayoutInflater inflater, ViewGroup container, Bundle savedInstanceState) {
            View view = super.onCreateView(inflater, container, savedInstanceState);

            if (mIsTransparent && view != null) {
                // Enable transparent shadow outline on parent (R.id.settings_preference_fragment_container)
                ViewUtil.enableTransparentDialog(getActivity(), getParentFragment().getView());
                // Enable transparency on child fragment itself (isn't attached to parent yet)
                ViewUtil.enableTransparentDialog(getActivity(), view);
            }

            return view;
        }

        private void initPrefs() {
            PreferenceScreen screen = getPreferenceManager().createPreferenceScreen(mExtractedContext);
            setPreferenceScreen(screen);

            screen.setTitle(mTitle);

            addPreferences(screen);
        }

        private void addPreferences(PreferenceScreen screen) {
            Preference focused = null;

            if (mCategories != null) {
                for (OptionCategory category : mCategories) {
                    if (category.options != null) {
                        Preference preference = mManager.createPreference(category);
                        screen.addPreference(preference);

                        if (focused == null && mFocusedItem != null && category.options.contains(mFocusedItem)) {
                            focused = preference;
                        }
                    }
                }
            }

            // Selected once the list is there (see AppDialogPresenter#setFocusedItem)
            if (focused != null) {
                scrollToPreference(focused);
            }
        }

        @Override
        public void onDisplayPreferenceDialog(Preference preference) {
            super.onDisplayPreferenceDialog(preference);
        }

        @Override
        public boolean onPreferenceTreeClick(Preference preference) {
            return super.onPreferenceTreeClick(preference);
        }

        public void setCategories(List<OptionCategory> categories) {
            mCategories = categories;
        }

        public void setTitle(CharSequence title) {
            super.setTitle(title);

            mTitle = title;
        }

        public void enableTransparent(boolean enable) {
            mIsTransparent = enable;
        }

        /**
         * The row that has the focus when the list opens, null for the first one
         */
        public void setFocusedItem(OptionItem item) {
            mFocusedItem = item;
        }

        /**
         * The text of one of its long text rows, set in place (see AppDialogPresenter#updateLongText)
         */
        public void updateLongText(OptionItem item, CharSequence text) {
            if (mManager != null) {
                mManager.updateLongText(item, text);
            }
        }
    }
}