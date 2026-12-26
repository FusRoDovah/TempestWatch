package com.fusrodovah.tempesttrack;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.ProgressBar;
import android.widget.TextView;

import androidx.core.graphics.Insets;
import androidx.core.graphics.ColorUtils;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.core.view.WindowInsetsControllerCompat;

/** The window: TempestTrack's page in a WebView, with the back key, the system bars and the file choosers. */
public class MainActivity extends Activity {
    private static final int PICTURE = 8;
    final Files files = new Files(this);
    private FrameLayout root;
    private WebView web;
    private String address;
    private String page; // what a touched notification wants to show
    private ValueCallback<Uri[]> picture;

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        Host.activity = this;
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        getWindow().getAttributes().layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
        root = new FrameLayout(this);
        root.setBackgroundColor(getColor(R.color.base));
        root.addView(new ProgressBar(this), new FrameLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.CENTER));
        ViewCompat.setOnApplyWindowInsetsListener(root, (view, insets) -> {
            int kinds = WindowInsetsCompat.Type.displayCutout() | WindowInsetsCompat.Type.ime() | WindowInsetsCompat.Type.systemBars();
            Insets room = insets.getInsets(kinds);
            view.setPadding(room.left, room.top, room.right, room.bottom);
            return WindowInsetsCompat.CONSUMED;
        });
        setContentView(root);
        page = saved == null ? getIntent().getStringExtra("page") : null;
        new Thread(() -> {
            try {
                String found = Host.start();
                runOnUiThread(() -> show(found));
            } catch (RuntimeException problem) {
                Log.e("TempestTrack", "The program did not start", problem);
                runOnUiThread(() -> failed(problem));
            }
        }, "start").start();
    }

    private void failed(Throwable problem) {
        TextView text = new TextView(this);
        text.setPadding(48, 96, 48, 48);
        text.setTextIsSelectable(true);
        text.setText("TempestTrack could not start.\n\n" + problem.getMessage());
        root.removeAllViews();
        root.addView(text);
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        page = intent.getStringExtra("page");
        if (web != null && wanted()) tell("location.hash = " + org.json.JSONObject.quote(page));
    }

    /** Other apps can start this one with any text, so only an address of a page counts. */
    private boolean wanted() {
        return page != null && page.matches("#/[a-z]+(/[0-9A-Za-z-]+)?");
    }

    /** Android 13 and newer ask the user whether an app may send notifications. Once, at the first start. */
    private void askForNotifications() {
        if (Build.VERSION.SDK_INT < 33 || checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED) return;
        SharedPreferences notes = getPreferences(MODE_PRIVATE);
        if (notes.getBoolean("asked", false)) return;
        notes.edit().putBoolean("asked", true).apply();
        requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 9);
    }

    @SuppressLint("SetJavaScriptEnabled")
    private void show(String found) {
        if (isDestroyed()) return;
        address = found;
        WebView.setWebContentsDebuggingEnabled(BuildConfig.DEBUG);
        web = new WebView(this);
        web.setBackgroundColor(Color.TRANSPARENT);
        web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setTextZoom(100);
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return !request.getUrl().toString().startsWith(address.substring(0, address.lastIndexOf('/')));
            }

            @Override
            public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
                recreate();
                return true;
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> answer, FileChooserParams params) {
                if (picture != null) picture.onReceiveValue(null);
                picture = answer;
                Intent question = params.createIntent();
                // Backups have endings the system does not know, so it would grey them out.
                if (!String.join(",", params.getAcceptTypes()).contains("image/")) question.setType("*/*").removeExtra(Intent.EXTRA_MIME_TYPES);
                startActivityForResult(question, PICTURE);
                return true;
            }
        });
        root.removeAllViews();
        root.addView(web);
        web.loadUrl(wanted() ? found + page : found);
        askForNotifications();
    }

    void tell(String script) {
        runOnUiThread(() -> { if (web != null) web.evaluateJavascript(script, null); });
    }

    void screen(String background) {
        int color = Color.parseColor(background);
        root.setBackgroundColor(color);
        WindowInsetsControllerCompat bars = WindowCompat.getInsetsController(getWindow(), root);
        boolean light = ColorUtils.calculateLuminance(color) > 0.5;
        bars.setAppearanceLightStatusBars(light);
        bars.setAppearanceLightNavigationBars(light);
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        if (request == Files.REQUEST) files.answered(result, data);
        else if (request == PICTURE && picture != null) {
            picture.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, data));
            picture = null;
        }
    }

    /** The page closes what is open first (dialog, menu), then goes back a page, then the app goes away. */
    @Override
    @SuppressWarnings("deprecation")
    @SuppressLint("GestureBackNavigation")
    public void onBackPressed() {
        if (web == null) { super.onBackPressed(); return; }
        web.evaluateJavascript("window.appBack ? window.appBack() : false", done -> {
            if ("true".equals(done)) return;
            if (web.canGoBack()) web.goBack(); else moveTaskToBack(true);
        });
    }

    @Override
    protected void onDestroy() {
        if (Host.activity == this) Host.activity = null;
        if (web != null) { root.removeAllViews(); web.destroy(); web = null; }
        super.onDestroy();
    }
}
