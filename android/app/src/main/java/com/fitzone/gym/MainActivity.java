package com.fitzone.gym;

import android.Manifest;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.print.PrintManager;
import android.util.Log;
import android.view.Gravity;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.webkit.CookieManager;
import android.webkit.JavascriptInterface;
import android.webkit.PermissionRequest;
import android.webkit.URLUtil;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.Proxy;
import java.net.URL;
import java.util.Arrays;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class MainActivity extends Activity {
    private static final ExecutorService BACKGROUND = Executors.newSingleThreadExecutor();
    private static final int PICK_FILE = 41;
    private static final int SAVE_DOWNLOAD = 42;
    private static final int CAMERA = 43;
    private static final int SURFACE = Color.rgb(16, 16, 16);

    private FrameLayout content;
    private WebView web;
    private Uri origin;
    private ValueCallback<Uri[]> fileChoice;
    private PermissionRequest cameraRequest;
    private String pendingDownload;

    @Override
    public void onCreate(Bundle state) {
        super.onCreate(state);
        content = new FrameLayout(this);
        content.setBackgroundColor(SURFACE);
        content.setOnApplyWindowInsetsListener((view, insets) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets safe = insets.getInsets(
                        WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                view.setPadding(safe.left, safe.top, safe.right, safe.bottom);
            }
            return insets;
        });
        setContentView(content);
        if (state != null) {
            pendingDownload = state.getString("download");
        }
        startBackend();
    }

    private void startBackend() {
        showStatus("Opening FitZone…", false);
        BACKGROUND.execute(() -> {
            try {
                if (!Python.isStarted()) {
                    Python.start(new AndroidPlatform(getApplicationContext()));
                }
                PyObject device = Python.getInstance().getModule("fitzone_device");
                String directory = new java.io.File(getNoBackupFilesDir(), "fitzone").getAbsolutePath();
                String url = device.callAttr("start", directory).toString();
                String cookie = device.callAttr("cookie").toString();
                runOnUiThread(() -> {
                    if (!isDestroyed() && !isFinishing()) openApp(url, cookie);
                });
            } catch (Exception failure) {
                Log.e("FitZone", "Unable to start the local server", failure);
                runOnUiThread(() -> {
                    if (!isDestroyed() && !isFinishing()) {
                        showStatus("FitZone could not open. Check available storage and try again.", true);
                    }
                });
            }
        });
    }

    private void clearContent() {
        if (web != null) {
            web.removeJavascriptInterface("FitZoneDevice");
            content.removeView(web);
            web.destroy();
            web = null;
        }
        content.removeAllViews();
    }

    private void showStatus(String message, boolean retry) {
        clearContent();
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setGravity(Gravity.CENTER);
        int padding = (int) (24 * getResources().getDisplayMetrics().density);
        box.setPadding(padding, padding, padding, padding);
        TextView label = new TextView(this);
        label.setText(message);
        label.setTextSize(17);
        label.setTextColor(Color.WHITE);
        label.setGravity(Gravity.CENTER);
        box.addView(label);
        if (retry) {
            Button button = new Button(this);
            button.setText("Try again");
            button.setOnClickListener(view -> startBackend());
            box.addView(button);
        }
        content.addView(box, new FrameLayout.LayoutParams(-1, -1));
    }

    private void openApp(String url, String deviceCookie) {
        clearContent();
        origin = Uri.parse(url);
        WebView current = new WebView(this);
        web = current;
        web.setBackgroundColor(SURFACE);
        web.setLayoutParams(new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        if (Build.VERSION.SDK_INT >= 26) settings.setSafeBrowsingEnabled(false);
        web.setWebViewClient(new LocalPages());
        web.setWebChromeClient(new LocalControls());
        if ((getApplicationInfo().flags & ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
            WebView.setWebContentsDebuggingEnabled(true);
        }
        web.addJavascriptInterface(new DeviceActions(), "FitZoneDevice");
        web.setDownloadListener((link, userAgent, disposition, mimeType, size) ->
                saveDownload(link, disposition, mimeType));
        CookieManager cookies = CookieManager.getInstance();
        cookies.setAcceptThirdPartyCookies(web, false);
        content.addView(web);
        cookies.setCookie(url, deviceCookie, written -> {
            if (current != web) return;
            if (Boolean.TRUE.equals(written)) {
                current.loadUrl(url + "/device/launch");
            } else {
                showStatus("FitZone could not open its private session.", true);
            }
        });
    }

    private boolean isLocal(Uri uri) {
        return origin != null && uri != null && "http".equals(uri.getScheme())
                && "127.0.0.1".equals(uri.getHost()) && uri.getUserInfo() == null
                && origin.getPort() == uri.getPort();
    }

    private final class LocalPages extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            Uri uri = request.getUrl();
            if (isLocal(uri)) return false;
            if (request.isForMainFrame() && request.hasGesture() && "tel".equals(uri.getScheme())) {
                try {
                    startActivity(new Intent(Intent.ACTION_DIAL, uri));
                } catch (ActivityNotFoundException failure) {
                    toast("No phone dialer is available.");
                }
            }
            return true;
        }

        @Override
        public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
            if (isLocal(request.getUrl())) return null;
            return new WebResourceResponse("text/plain", "UTF-8", new ByteArrayInputStream(new byte[0]));
        }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
            if (request.isForMainFrame() && view == web) {
                view.post(() -> {
                    if (view == web) showStatus("FitZone could not load the local page.", true);
                });
            }
        }

        @Override
        public void onPageFinished(WebView view, String url) {
            if (view == web && isLocal(Uri.parse(url))) {
                view.evaluateJavascript("window.print = () => FitZoneDevice.printPage();", null);
                CookieManager.getInstance().flush();
            }
        }
    }

    public final class DeviceActions {
        @JavascriptInterface
        public void printPage() {
            runOnUiThread(() -> {
                if (web == null || web.getUrl() == null || !isLocal(Uri.parse(web.getUrl()))) return;
                PrintManager manager = getSystemService(PrintManager.class);
                if (manager != null) {
                    String name = "FitZone";
                    manager.print(name, web.createPrintDocumentAdapter(name), null);
                }
            });
        }
    }

    private final class LocalControls extends WebChromeClient {
        @Override
        public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback,
                                         FileChooserParams params) {
            if (fileChoice != null) fileChoice.onReceiveValue(null);
            fileChoice = callback;
            try {
                startActivityForResult(params.createIntent(), PICK_FILE);
            } catch (ActivityNotFoundException failure) {
                fileChoice = null;
                callback.onReceiveValue(null);
                toast("No file picker is available.");
            }
            return true;
        }

        @Override
        public void onPermissionRequest(PermissionRequest request) {
            runOnUiThread(() -> {
                if (!isLocal(request.getOrigin()) || !Arrays.equals(request.getResources(),
                        new String[]{PermissionRequest.RESOURCE_VIDEO_CAPTURE})) {
                    request.deny();
                    return;
                }
                if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
                    request.grant(request.getResources());
                } else if (cameraRequest == null) {
                    cameraRequest = request;
                    requestPermissions(new String[]{Manifest.permission.CAMERA}, CAMERA);
                } else {
                    request.deny();
                }
            });
        }

        @Override
        public void onPermissionRequestCanceled(PermissionRequest request) {
            if (cameraRequest == request) cameraRequest = null;
        }
    }

    @Override
    public void onRequestPermissionsResult(int request, String[] names, int[] results) {
        super.onRequestPermissionsResult(request, names, results);
        if (request != CAMERA || cameraRequest == null) return;
        if (results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) {
            cameraRequest.grant(cameraRequest.getResources());
        } else {
            cameraRequest.deny();
        }
        cameraRequest = null;
    }

    private void saveDownload(String url, String disposition, String mimeType) {
        if (!isLocal(Uri.parse(url)) || pendingDownload != null) return;
        Intent create = new Intent(Intent.ACTION_CREATE_DOCUMENT);
        create.addCategory(Intent.CATEGORY_OPENABLE);
        create.setType(mimeType == null || mimeType.isEmpty() ? "application/octet-stream" : mimeType);
        create.putExtra(Intent.EXTRA_TITLE, URLUtil.guessFileName(url, disposition, mimeType));
        pendingDownload = url;
        try {
            startActivityForResult(create, SAVE_DOWNLOAD);
        } catch (ActivityNotFoundException failure) {
            pendingDownload = null;
            toast("No file picker is available.");
        }
    }

    @Override
    protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        state.putString("download", pendingDownload);
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request == PICK_FILE && fileChoice != null) {
            fileChoice.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, data));
            fileChoice = null;
        } else if (request == SAVE_DOWNLOAD) {
            String url = pendingDownload;
            pendingDownload = null;
            if (result == RESULT_OK && data != null && data.getData() != null && url != null) {
                Uri destination = data.getData();
                BACKGROUND.execute(() -> download(url, destination));
            }
        }
    }

    private void download(String url, Uri destination) {
        HttpURLConnection connection = null;
        try {
            if (!isLocal(Uri.parse(url))) throw new IOException("The local server has moved");
            connection = (HttpURLConnection) new URL(url).openConnection(Proxy.NO_PROXY);
            connection.setConnectTimeout(10000);
            connection.setReadTimeout(60000);
            connection.setInstanceFollowRedirects(false);
            String cookies = CookieManager.getInstance().getCookie(url);
            if (cookies != null) connection.setRequestProperty("Cookie", cookies);
            if (connection.getResponseCode() != 200 || connection.getHeaderField("Content-Disposition") == null) {
                throw new IOException("The requested file is unavailable");
            }
            try (InputStream input = connection.getInputStream();
                 OutputStream output = getContentResolver().openOutputStream(destination, "wt")) {
                if (output == null) throw new IOException("Cannot open the selected location");
                byte[] buffer = new byte[16384];
                int size;
                while ((size = input.read(buffer)) != -1) output.write(buffer, 0, size);
            }
            runOnUiThread(() -> toast("File saved."));
        } catch (IOException | SecurityException failure) {
            Log.w("FitZone", "File export failed", failure);
            runOnUiThread(() -> toast("The file could not be saved. Open the report and try again."));
        } finally {
            if (connection != null) connection.disconnect();
        }
    }

    private void toast(String message) {
        Toast.makeText(this, message, Toast.LENGTH_LONG).show();
    }

    @Override
    public void onBackPressed() {
        if (web != null && web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }

    @Override
    protected void onDestroy() {
        if (fileChoice != null) fileChoice.onReceiveValue(null);
        if (cameraRequest != null) cameraRequest.deny();
        clearContent();
        super.onDestroy();
    }
}
