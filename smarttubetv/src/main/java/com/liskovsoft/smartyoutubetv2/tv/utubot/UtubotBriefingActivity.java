package com.liskovsoft.smartyoutubetv2.tv.utubot;

import android.annotation.SuppressLint;
import android.content.pm.PackageInfo;
import android.os.Build;
import android.os.Bundle;
import android.view.ViewGroup;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import androidx.annotation.RequiresApi;

import com.liskovsoft.sharedutils.helpers.MessageHelpers;
import com.liskovsoft.smartyoutubetv2.common.R;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotBriefingPage;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotPlayerLog;
import com.liskovsoft.smartyoutubetv2.common.utubot.UtubotSettings;
import com.liskovsoft.smartyoutubetv2.tv.ui.common.LeanbackActivity;

/**
 * Shows a briefing: the backend's template (GET /briefing/) in a WebView that fills the screen. The page takes the remote's
 * Left, Right and OK; Back leaves the briefing and returns to the screen it was opened from. Only the backend's own address
 * loads here, and a renderer that dies closes the screen, not the app.
 */
public class UtubotBriefingActivity extends LeanbackActivity {
    private WebView mWebView;

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    public void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        String baseUrl = UtubotSettings.instance(this).getUrl();
        String url = UtubotBriefingPage.demoUrl(baseUrl);

        if (url == null) {
            MessageHelpers.showLongMessage(this, R.string.utubot_briefing_unavailable);
            finishReally();
            return;
        }

        try {
            mWebView = new WebView(this);
        } catch (Exception e) {
            // No WebView on this TV (its provider is missing or disabled)
            MessageHelpers.showLongMessage(this, R.string.utubot_briefing_unavailable);
            finishReally();
            return;
        }

        logWebViewPackage();

        mWebView.setBackgroundColor(0xFF000000);

        WebSettings settings = mWebView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setUseWideViewPort(true);
        settings.setLoadWithOverviewMode(true);

        mWebView.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return !UtubotBriefingPage.isOwnOrigin(baseUrl, request.getUrl().toString());
            }

            @RequiresApi(api = Build.VERSION_CODES.O)
            @Override
            public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
                onWebViewGone(view);
                return true;
            }
        });

        setContentView(mWebView, new ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        mWebView.requestFocus();
        mWebView.loadUrl(url);
    }

    @Override
    public void onBackPressed() {
        finishReally();
    }

    @Override
    public void finishReally() {
        super.finishReally();

        if (mWebView != null) {
            mWebView.destroy();
            mWebView = null;
        }
    }

    private void logWebViewPackage() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) {
            return;
        }

        PackageInfo webView = WebView.getCurrentWebViewPackage();
        UtubotPlayerLog.event("briefing webview", webView != null ? webView.packageName + " " + webView.versionName : "none");
    }

    private void onWebViewGone(WebView webView) {
        if (webView.getParent() instanceof ViewGroup) {
            ((ViewGroup) webView.getParent()).removeView(webView);
        }

        webView.destroy();

        if (webView == mWebView) {
            mWebView = null;
        }

        MessageHelpers.showLongMessage(this, R.string.utubot_briefing_unavailable);
        finishReally();
    }
}
