package com.liskovsoft.smartyoutubetv2.common.app.presenters;

import android.annotation.SuppressLint;
import android.content.Context;
import android.os.Handler;
import android.os.Looper;

import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionCategory;
import com.liskovsoft.smartyoutubetv2.common.app.models.playback.ui.OptionItem;
import com.liskovsoft.smartyoutubetv2.common.app.presenters.base.BasePresenter;
import com.liskovsoft.smartyoutubetv2.common.app.views.AppDialogView;
import com.liskovsoft.smartyoutubetv2.common.utils.Utils;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

public class AppDialogPresenter extends BasePresenter<AppDialogView> {
    /**
     * Gets the dialogs a settings index build would show, instead of showing them (test-only, see the settings index asset test)
     */
    public interface Recorder {
        void onDialog(CharSequence title, List<OptionCategory> categories, boolean isNestedTitlesEnabled, CharSequence titlePrefix);
    }

    @SuppressLint("StaticFieldLeak")
    private static AppDialogPresenter sInstance;
    private Recorder mRecorder;
    private Thread mRecorderThread;
    private final Handler mHandler;
    private final Runnable mCloseDialog = this::closeDialog;
    private final Set<Runnable> mOnStart = new HashSet<>();
    private final Set<Runnable> mOnFinish = new HashSet<>();
    private CharSequence mTitle;
    private long mTimeoutMs;
    private boolean mIsTransparent;
    private boolean mIsOverlay;
    private List<OptionCategory> mCategories;
    private boolean mIsExpandable = true;
    private int mId;
    private CharSequence mTitlePrefix;
    private boolean mIsNestedTitlesEnabled;
    private OptionItem mFocusedItem;
    private boolean mIsReplace;

    private CharSequence mBackupTitle;
    private List<OptionCategory> mBackupCategories;
    private int mBackupId;
    private boolean mBackupIsTransparent;
    private boolean mBackupIsOverlay;
    private boolean mBackupIsExpandable;
    private CharSequence mBackupTitlePrefix;
    private boolean mBackupIsNestedTitlesEnabled;
    private OptionItem mBackupFocusedItem;
    private boolean mBackupIsReplace;

    public AppDialogPresenter(Context context) {
        super(context);
        mCategories = new ArrayList<>();
        mHandler = new Handler(Looper.getMainLooper());
    }

    public static AppDialogPresenter instance(Context context) {
        if (sInstance == null) {
            sInstance = new AppDialogPresenter(context);
        }

        sInstance.setContext(context);

        return sInstance;
    }

    /**
     * Called when user pressed back button.
     */
    @Override
    public void onFinish() {
        super.onFinish();
        Utils.runMyCallbacks(mOnFinish);
        clear();
    }

    private void clear() {
        mTimeoutMs = 0;
        mHandler.removeCallbacks(mCloseDialog);
        resetData();
        mBackupCategories = null; // Mem leak fix (UiOption callback holds PlaybackActivity)
        mBackupFocusedItem = null; // Same
        mOnStart.clear();
        mOnFinish.clear();
    }

    /**
     * Doubled items fix / Empty dialog fix (multiple overlapped dialogs)
     */
    private void backupData() {
        mBackupCategories = mCategories;
        mBackupTitle = mTitle;
        mBackupId = mId;
        mBackupIsExpandable = mIsExpandable;
        mBackupIsTransparent = mIsTransparent;
        mBackupIsOverlay = mIsOverlay;
        mBackupTitlePrefix = mTitlePrefix;
        mBackupIsNestedTitlesEnabled = mIsNestedTitlesEnabled;
        mBackupFocusedItem = mFocusedItem;
        mBackupIsReplace = mIsReplace;
    }

    private void resetData() {
        mCategories = new ArrayList<>();
        mIsExpandable = true;
        mIsTransparent = false;
        mIsOverlay = false;
        mId = 0;
        mTitle = null;
        mFocusedItem = null;
        mIsReplace = false;
    }

    @Override
    public void onViewInitialized() {
        getView().show(mBackupCategories, mBackupTitle, mBackupIsExpandable, mBackupIsTransparent, mBackupIsOverlay, mBackupId);
        Utils.runMyCallbacks(mOnStart);
    }

    /**
     * Called after {@link #onFinish}
     */
    @Override
    public void onViewDestroyed() {
        super.onViewDestroyed();
        clear();
    }

    public void showDialog() {
        showDialog(null, null);
    }

    public void showDialog(CharSequence dialogTitle) {
        showDialog(dialogTitle, null);
    }

    public void showDialog(Runnable onFinish) {
        showDialog(null, onFinish);
    }

    public void showDialog(CharSequence dialogTitle, Runnable onFinish) {
        if (isRecording()) {
            mRecorder.onDialog(dialogTitle, mCategories, mIsNestedTitlesEnabled, mTitlePrefix);
            resetData();
            if (onFinish != null) {
                onFinish.run();
            }
            return;
        }

        mTitle = dialogTitle;
        mOnFinish.add(onFinish);
        
        backupData(); // overlapped dialog fix
        resetData(); // prepare to new call

        if (getView() != null) {
            onViewInitialized();
        }

        getViewManager().startView(AppDialogView.class, true);

        setupTimeout();
    }

    /**
     * The next dialog is titled "<prefix> - <title>", e.g. "Player - Video" for the Video card of the Player settings.
     * Null stops it.
     */
    public void setTitlePrefix(CharSequence prefix) {
        mTitlePrefix = prefix;
    }

    /**
     * The lists opened inside the next dialog are titled "<parent> - <title>", e.g. "General - Playback mode".
     * The rows that open them keep their own title.
     */
    public void enableNestedTitles(boolean enable) {
        mIsNestedTitlesEnabled = enable;
    }

    /**
     * The row of the next dialog that has the focus when it opens, instead of the first one: e.g. the one opened last,
     * when the dialog is opened again after it. Of the items appended to it.
     */
    public void setFocusedItem(OptionItem item) {
        mFocusedItem = item;
    }

    /**
     * Of the dialog shown: null for the first row
     */
    public OptionItem getFocusedItem() {
        return mBackupFocusedItem;
    }

    /**
     * The next dialog takes the place of the lists shown, the ones Back goes to included, instead of opening over them:
     * e.g. a list built again after a change in it. Of a list (not of a single category opened right away).
     */
    public void enableReplace(boolean enable) {
        mIsReplace = enable;
    }

    /**
     * Of the dialog shown
     */
    public boolean isReplaceEnabled() {
        return mBackupIsReplace;
    }

    /**
     * Of the dialog shown
     */
    public CharSequence getTitlePrefix() {
        return mBackupTitlePrefix;
    }

    /**
     * Of the dialog shown
     */
    public boolean isNestedTitlesEnabled() {
        return mBackupIsNestedTitlesEnabled;
    }

    /**
     * Until null: the dialogs go to the recorder and none is shown (e.g. the walk of the settings index).
     * Only the calls from the thread that sets the recorder are recorded.
     */
    public void setRecorder(Recorder recorder) {
        mRecorder = recorder;
        mRecorderThread = recorder != null ? Thread.currentThread() : null;
    }

    /**
     * True when the current call comes from the walk that set the recorder
     */
    public boolean isRecording() {
        return mRecorder != null && Thread.currentThread() == mRecorderThread;
    }

    public void closeDialog() {
        if (getView() != null) {
            getView().finish();
        }
    }

    /**
     * The text of a long text row of the list shown, set in place: the list is not rebuilt, so its rows and its focus stay
     * (Settings → u·tubot → Remote → Test remote keys shows the keys as they come)
     */
    public void updateLongText(OptionItem item, CharSequence text) {
        if (getView() != null) {
            getView().updateLongText(item, text);
        }
    }

    public void goBack() {
        if (getView() != null) {
            getView().goBack();
        }
    }

    public void clearBackstack() {
        if (getView() != null) {
            getView().clearBackstack();
        }
    }

    public boolean isDialogShown() {
        // Also check that current dialog almost closed (new view start is pending from a menu item)
        // Hmm. Maybe current dialog is pending. Check that view is null.
        // Also check that we aren't started the same view (nested dialog).
        return (getViewManager().isVisible(getView()) && getView() != null && !getView().isPaused()) ||
                getViewManager().isViewPending(AppDialogView.class);
    }

    public boolean isCommentsDialogShown() {
        return isDialogShown() && isTypeComments();
    }

    public void appendCategory(OptionCategory category) {
        mCategories.add(category);
    }

    public void appendRadioCategory(CharSequence categoryTitle, List<OptionItem> items) {
        mCategories.add(OptionCategory.radioList(categoryTitle, items));
    }

    public void appendCheckedCategory(CharSequence categoryTitle, List<OptionItem> items) {
        mCategories.add(OptionCategory.checkedList(categoryTitle, items));
    }

    /**
     * Its items are moved up and down, see {@link OptionCategory#reorderList}
     */
    public void appendReorderCategory(CharSequence categoryTitle, List<OptionItem> items, OptionCategory.OnReorder onReorder) {
        mCategories.add(OptionCategory.reorderList(categoryTitle, items, onReorder));
    }

    public void appendStringsCategory(CharSequence categoryTitle, List<OptionItem> items) {
        mCategories.add(OptionCategory.stringList(categoryTitle, items));
    }

    public void appendLongTextCategory(CharSequence categoryTitle, OptionItem item) {
        mCategories.add(OptionCategory.longText(categoryTitle, item));
    }

    /**
     * @param isLinkified its addresses and time codes are links
     */
    public void appendLongTextCategory(CharSequence categoryTitle, OptionItem item, boolean isLinkified) {
        mCategories.add(OptionCategory.longText(categoryTitle, item, isLinkified));
    }

    public void appendChatCategory(CharSequence categoryTitle, OptionItem item) {
        mCategories.add(OptionCategory.chat(categoryTitle, item));
    }

    public void appendCommentsCategory(CharSequence categoryTitle, OptionItem item) {
        mCategories.add(OptionCategory.comments(categoryTitle, item));
    }

    public void appendSingleSwitch(OptionItem optionItem) {
        mCategories.add(OptionCategory.singleSwitch(optionItem));
    }

    public void appendSingleButton(OptionItem optionItem) {
        mCategories.add(OptionCategory.singleButton(optionItem));
    }

    /**
     * A QR code of the text (e.g. an address) with its title above it
     */
    public void appendQrCode(CharSequence title, String text) {
        mCategories.add(OptionCategory.qrCode(title, text));
    }

    public void showDialogMessage(String dialogTitle, Runnable onClose, int timeoutMs) {
        showDialog(dialogTitle, onClose);

        new Handler(Looper.getMainLooper()).postDelayed(() -> {
            if (getView() != null) {
                getView().finish();
            }
        }, timeoutMs);
    }

    public void setCloseTimeoutMs(long timeoutMs) {
        mTimeoutMs = timeoutMs;
    }

    public void setOnStart(Runnable onStart) {
        Utils.addMyCallback(mOnStart, onStart);
    }

    public void setOnFinish(Runnable onFinish) {
        Utils.addMyCallback(mOnFinish, onFinish);
    }

    public void enableTransparent(boolean enable) {
        mIsTransparent = enable;
    }

    /**
     * Close the dialog on movements keys
     */
    public void enableOverlay(boolean enable) {
        mIsOverlay = enable;
    }

    public boolean isTransparent() {
        return getView() != null && getView().isTransparent();
    }

    public boolean isOverlay() {
        return getView() != null && getView().isOverlay();
    }

    public boolean isComments() {
        if (mBackupCategories == null || mBackupCategories.isEmpty()) {
            return false;
        }

        OptionCategory optionCategory = mBackupCategories.get(0);

        return optionCategory.type == OptionCategory.TYPE_COMMENTS;
    }

    /**
     * Show a category contents instead of title if a single category has been added
     */
    public void enableExpandable(boolean enable) {
        mIsExpandable = enable;
    }

    public void setId(int id) {
        mId = id;
    }

    public int getId() {
        return getView() != null ? getView().getViewId() : mId;
    }

    public boolean isEmpty() {
        return mCategories == null || mCategories.isEmpty();
    }

    private void setupTimeout() {
        mHandler.removeCallbacks(mCloseDialog);

        if (mTimeoutMs > 0) {
            mHandler.postDelayed(mCloseDialog, mTimeoutMs);
        }
    }

    private boolean isTypeComments() {
        if (mBackupCategories == null) {
            return false;
        }

        boolean isComments = false;

        for (OptionCategory category : mBackupCategories) {
            if (category.type == OptionCategory.TYPE_COMMENTS) {
                isComments = true;
                break;
            }
        }

        return isComments;
    }
}
