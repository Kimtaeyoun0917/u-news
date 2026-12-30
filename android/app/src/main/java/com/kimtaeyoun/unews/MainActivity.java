package com.kimtaeyoun.unews;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.NotificationManager;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;

/**
 * U-뉴스 메인 화면.
 * assets/index.html(앱 UI 전체)을 WebView 로 띄우고 UNewsNative 로
 * 뉴스 가져오기·설정 저장·공유·알림·업데이트를 연결한다.
 */
public class MainActivity extends Activity {

    private static final int REQ_NOTIFICATION = 1001;
    private static final int REQ_PICK_BACKUP = 1002;
    private static final String HOME_URL = "file:///android_asset/index.html";

    private WebView web;

    @SuppressLint({"SetJavaScriptEnabled", "AddJavascriptInterface"})
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        // 저장된 설정대로 주기 작업을 다시 예약하고 알림 채널을 만든다.
        UNewsScheduler.rescheduleFromState(this);
        UNewsNotify.ensureChannel(this);

        web = new WebView(this);
        web.setBackgroundColor(Color.parseColor("#F4F6F9"));

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setAllowFileAccess(true);
        s.setAllowContentAccess(false);
        s.setLoadWithOverviewMode(true);
        s.setUseWideViewPort(true);
        s.setBuiltInZoomControls(false);
        s.setDisplayZoomControls(false);
        s.setJavaScriptCanOpenWindowsAutomatically(false);
        s.setSupportMultipleWindows(false);
        s.setMediaPlaybackRequiresUserGesture(false);
        // 화면 테마(라이트/다크)는 앱 UI 가 직접 그린다. 시스템 다크모드 강제 변환은 끈다.
        if (Build.VERSION.SDK_INT >= 29 && Build.VERSION.SDK_INT < 33) {
            s.setForceDark(WebSettings.FORCE_DARK_OFF);
        }
        if (Build.VERSION.SDK_INT >= 33) {
            s.setAlgorithmicDarkeningAllowed(false);
        }
        s.setUserAgentString(s.getUserAgentString() + " UNewsApp");

        web.addJavascriptInterface(new UNewsNative(this, web), "UNewsNative");

        web.setWebChromeClient(new WebChromeClient());
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                // 앱 내부 화면(file:///android_asset/...)만 WebView 안에서 연다.
                return uri == null || !"file".equals(uri.getScheme());
            }
        });
        web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        web.setVerticalScrollBarEnabled(false);

        setContentView(web, new ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        web.loadUrl(HOME_URL);
    }

    // ── JS(UNewsNative)에서 UI 스레드로 넘어오는 동작들 ──────────────────

    void requestNotificationPermissionFromUi() {
        if (Build.VERSION.SDK_INT >= 33) {
            if (checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)
                    != PackageManager.PERMISSION_GRANTED) {
                getSharedPreferences("unews_prefs", MODE_PRIVATE).edit().putBoolean("asked_notif", true).apply();
                requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, REQ_NOTIFICATION);
                return;
            }
        }
        NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
        if (nm != null && !nm.areNotificationsEnabled()) {
            openNotificationSettingsFromUi();
            return;
        }
        notifyJsPermission(true);
    }

    void openNotificationSettingsFromUi() {
        try {
            Intent intent;
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                intent = new Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS);
                intent.putExtra(Settings.EXTRA_APP_PACKAGE, getPackageName());
            } else {
                intent = new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS);
                intent.setData(Uri.parse("package:" + getPackageName()));
            }
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(intent);
        } catch (Exception e) {
            Toast.makeText(this, "알림 설정 화면을 열 수 없어요. 기기 설정 > 앱 > U-뉴스에서 허용해 주세요.",
                    Toast.LENGTH_LONG).show();
        }
    }

    private void notifyJsPermission(boolean granted) {
        if (web != null) {
            web.evaluateJavascript("window.__unewsPerm&&window.__unewsPerm(" + granted + ")", null);
        }
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode != REQ_NOTIFICATION) return;
        boolean granted = grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED;
        notifyJsPermission(granted);
        if (granted) {
            Toast.makeText(this, "알림 권한이 허용되었어요. '테스트 알림 보내기'로 확인해 보세요.", Toast.LENGTH_LONG).show();
        } else {
            Toast.makeText(this, "알림 권한이 꺼져 있어요. 알림을 받으려면 권한을 허용해 주세요.", Toast.LENGTH_LONG).show();
        }
    }

    // ── 백업 파일 불러오기 ────────────────────────────────────────────────

    void pickBackupFromUi() {
        try {
            Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT);
            i.addCategory(Intent.CATEGORY_OPENABLE);
            i.setType("*/*");
            startActivityForResult(i, REQ_PICK_BACKUP);
        } catch (Exception e) {
            notifyJsBackup(false, "파일 선택 화면을 열 수 없어요: " + e.getMessage());
        }
    }

    private void notifyJsBackup(boolean ok, String text) {
        if (web == null) return;
        web.evaluateJavascript("window.__unewsBackup&&window.__unewsBackup(" + ok + "," + JSONObject.quote(text == null ? "" : text) + ")", null);
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode != REQ_PICK_BACKUP) return;
        if (resultCode != RESULT_OK || data == null || data.getData() == null) {
            notifyJsBackup(false, "선택이 취소되었어요.");
            return;
        }
        try {
            InputStream in = getContentResolver().openInputStream(data.getData());
            if (in == null) {
                notifyJsBackup(false, "파일을 열 수 없어요.");
                return;
            }
            ByteArrayOutputStream bos = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            while ((n = in.read(buf)) > 0) {
                bos.write(buf, 0, n);
                if (bos.size() > 2_000_000) break;
            }
            in.close();
            notifyJsBackup(true, new String(bos.toByteArray(), StandardCharsets.UTF_8));
        } catch (Exception e) {
            notifyJsBackup(false, "파일을 읽지 못했어요: " + e.getMessage());
        }
    }

    // ── 생명주기 · 뒤로가기 ────────────────────────────────────────────────

    @Override
    protected void onResume() {
        super.onResume();
        if (web != null) {
            web.onResume();
            web.evaluateJavascript("window.__unewsResume&&window.__unewsResume()", null);
        }
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        if (web != null) {
            web.evaluateJavascript("window.__unewsResume&&window.__unewsResume(true)", null);
        }
    }

    @Override
    protected void onPause() {
        if (web != null) web.onPause();
        super.onPause();
    }

    @Override
    public void onBackPressed() {
        if (web == null) {
            super.onBackPressed();
            return;
        }
        web.evaluateJavascript(
                "(function(){try{return !!(window.__unewsBack&&window.__unewsBack());}catch(e){return false;}})()",
                new ValueCallback<String>() {
                    @Override
                    public void onReceiveValue(String value) {
                        if (!"true".equals(value)) {
                            // 홈 탭 맨 위에서 뒤로가기 → 앱을 종료하지 않고 백그라운드로.
                            moveTaskToBack(true);
                        }
                    }
                });
    }

    @Override
    protected void onDestroy() {
        if (web != null) {
            web.setWebChromeClient(null);
            web.destroy();
            web = null;
        }
        super.onDestroy();
    }
}
