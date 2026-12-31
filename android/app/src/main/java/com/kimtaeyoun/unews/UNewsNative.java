package com.kimtaeyoun.unews;

import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.Uri;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;
import android.widget.Toast;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.zip.GZIPInputStream;

/**
 * WebView(assets/index.html) ↔ 네이티브 다리.
 *
 * JS → 네이티브: window.UNewsNative.*
 * 네이티브 → JS 콜백:
 *   window.__unewsFetch(id, ok, status, error)
 *   window.__unewsPerm(granted)
 *   window.__unewsDownload(progress, state, message)   state: downloading|done|need_permission|error
 *   window.__unewsBackup(ok, textOrError)
 */
public final class UNewsNative {

    private static final String PREFS = "unews_prefs";
    private static final String KEY_STATE = "state";
    private static final String UA = UNewsFeed.UA;
    private static final int MAX_BODY = 2_000_000;

    private final MainActivity activity;
    private final WebView web;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ExecutorService pool = Executors.newFixedThreadPool(4);
    private final ConcurrentHashMap<String, String> results = new ConcurrentHashMap<>();

    UNewsNative(MainActivity activity, WebView web) {
        this.activity = activity;
        this.web = web;
    }

    private static String q(String s) {
        return JSONObject.quote(s == null ? "" : s);
    }

    private SharedPreferences prefs() {
        return activity.getApplicationContext().getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    private void eval(final String js) {
        main.post(new Runnable() {
            @Override
            public void run() {
                if (web != null) web.evaluateJavascript(js, null);
            }
        });
    }

    // ── 상태 저장(설정·스크랩·메모 모두 기기 안 SharedPreferences 에만) ──────────

    @JavascriptInterface
    public String getState() {
        return prefs().getString(KEY_STATE, "");
    }

    @JavascriptInterface
    public void setState(String json) {
        prefs().edit().putString(KEY_STATE, json == null ? "" : json).apply();
    }

    /** JS가 넘기는 알림 대상 필터(키워드·지역·카테고리 notify, AND/OR 조건식 포함)를 저장한다.
     *  백그라운드 JobService 가 앱이 꺼져 있어도 같은 기준으로 알림을 거른다. */
    @JavascriptInterface
    public void syncNotifyFilter(String json) {
        prefs().edit().putString("notify_filter", json == null ? "" : json).apply();
    }

    @JavascriptInterface
    public String getVersion() {
        try {
            PackageInfo pi = activity.getPackageManager().getPackageInfo(activity.getPackageName(), 0);
            return pi.versionName == null ? "" : pi.versionName;
        } catch (Exception e) {
            return "";
        }
    }

    @JavascriptInterface
    public int getVersionCode() {
        try {
            PackageInfo pi = activity.getPackageManager().getPackageInfo(activity.getPackageName(), 0);
            if (Build.VERSION.SDK_INT >= 28) return (int) pi.getLongVersionCode();
            return pi.versionCode;
        } catch (Exception e) {
            return 0;
        }
    }

    // ── HTTP 가져오기 (CORS 없이 기기에서 직접) ──────────────────────────────

    @JavascriptInterface
    public void fetch(final String url, final String id) {
        if (url == null || id == null) return;
        if (!(url.startsWith("https://") || url.startsWith("http://"))) {
            eval("window.__unewsFetch&&window.__unewsFetch(" + q(id) + ",false,0," + q("지원하지 않는 주소") + ")");
            return;
        }
        pool.submit(new Runnable() {
            @Override
            public void run() {
                int status = 0;
                String body = null;
                String err = "";
                HttpURLConnection c = null;
                try {
                    c = (HttpURLConnection) new URL(url).openConnection();
                    c.setInstanceFollowRedirects(true);
                    c.setConnectTimeout(12000);
                    c.setReadTimeout(15000);
                    c.setRequestProperty("User-Agent", UA);
                    c.setRequestProperty("Accept-Language", "ko-KR,ko;q=0.9");
                    status = c.getResponseCode();
                    if (status >= 200 && status < 300) {
                        InputStream in = c.getInputStream();
                        if ("gzip".equalsIgnoreCase(c.getContentEncoding())) in = new GZIPInputStream(in);
                        body = readAll(in, MAX_BODY);
                        results.put(id, body);
                    } else {
                        err = "HTTP " + status;
                    }
                } catch (Exception e) {
                    err = e.getClass().getSimpleName() + ": " + e.getMessage();
                } finally {
                    if (c != null) c.disconnect();
                }
                final boolean ok = body != null;
                final String ferr = err == null ? "" : err;
                final int fstatus = status;
                main.post(new Runnable() {
                    @Override
                    public void run() {
                        if (web != null) {
                            web.evaluateJavascript("window.__unewsFetch&&window.__unewsFetch(" + q(id) + "," + ok + "," + fstatus + "," + q(ferr) + ")", null);
                        }
                    }
                });
            }
        });
    }

    @JavascriptInterface
    public String takeResult(String id) {
        if (id == null) return "";
        String s = results.remove(id);
        return s == null ? "" : s;
    }

    private static String readAll(InputStream in, int max) throws Exception {
        ByteArrayOutputStream bos = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int n;
        while ((n = in.read(buf)) > 0) {
            bos.write(buf, 0, n);
            if (bos.size() > max) break;
        }
        in.close();
        return new String(bos.toByteArray(), StandardCharsets.UTF_8);
    }

    // ── 공유·링크 열기·복사 ─────────────────────────────────────────────────

    @JavascriptInterface
    public void share(final String title, final String text) {
        main.post(new Runnable() {
            @Override
            public void run() {
                try {
                    Intent i = new Intent(Intent.ACTION_SEND);
                    i.setType("text/plain");
                    if (title != null && !title.isEmpty()) i.putExtra(Intent.EXTRA_SUBJECT, title);
                    i.putExtra(Intent.EXTRA_TEXT, text == null ? "" : text);
                    activity.startActivity(Intent.createChooser(i, "공유하기"));
                } catch (Exception e) {
                    Toast.makeText(activity, "공유 화면을 열 수 없어요.", Toast.LENGTH_SHORT).show();
                }
            }
        });
    }

    @JavascriptInterface
    public void openUrl(final String url) {
        main.post(new Runnable() {
            @Override
            public void run() {
                try {
                    if (url == null || !(url.startsWith("https://") || url.startsWith("http://"))) return;
                    Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
                    i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    activity.startActivity(i);
                } catch (Exception e) {
                    Toast.makeText(activity, "링크를 열 수 있는 브라우저가 없어요.", Toast.LENGTH_SHORT).show();
                }
            }
        });
    }

    @JavascriptInterface
    public void copyText(final String text) {
        main.post(new Runnable() {
            @Override
            public void run() {
                try {
                    ClipboardManager cm = (ClipboardManager) activity.getSystemService(Context.CLIPBOARD_SERVICE);
                    if (cm != null) cm.setPrimaryClip(ClipData.newPlainText("U-뉴스", text == null ? "" : text));
                } catch (Exception ignored) {
                }
            }
        });
    }

    @JavascriptInterface
    public void toast(final String msg) {
        main.post(new Runnable() {
            @Override
            public void run() {
                Toast.makeText(activity, msg == null ? "" : msg, Toast.LENGTH_SHORT).show();
            }
        });
    }

    // ── 알림 ────────────────────────────────────────────────────────────────

    @JavascriptInterface
    public String notificationState() {
        if (Build.VERSION.SDK_INT >= 33
                && activity.checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS)
                != android.content.pm.PackageManager.PERMISSION_GRANTED) {
            return prefs().getBoolean("asked_notif", false) ? "denied" : "prompt";
        }
        if (!UNewsNotify.hasPermission(activity)) return "denied";
        return "granted";
    }

    @JavascriptInterface
    public void requestNotificationPermission() {
        main.post(new Runnable() {
            @Override
            public void run() {
                activity.requestNotificationPermissionFromUi();
            }
        });
    }

    @JavascriptInterface
    public String sendTestNotification() {
        if (!UNewsNotify.hasPermission(activity)) return "no_permission";
        UNewsNotify.showTest(activity);
        return "ok";
    }

    // ── 검색 주기 예약 ──────────────────────────────────────────────────────

    @JavascriptInterface
    public String applySchedule(int intervalMinutes, boolean wifiOnly) {
        UNewsScheduler.apply(activity, intervalMinutes, wifiOnly);
        return intervalMinutes > 0 ? "scheduled" : "manual";
    }

    @JavascriptInterface
    public String networkType() {
        try {
            ConnectivityManager cm = (ConnectivityManager) activity.getSystemService(Context.CONNECTIVITY_SERVICE);
            if (cm == null) return "none";
            Network n = cm.getActiveNetwork();
            if (n == null) return "none";
            NetworkCapabilities nc = cm.getNetworkCapabilities(n);
            if (nc == null) return "none";
            if (nc.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)
                    || nc.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)) return "wifi";
            if (nc.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)) return "mobile";
            return "none";
        } catch (Exception e) {
            return "none";
        }
    }

    // ── 앱 내 업데이트(APK 내려받기 → 설치 화면) ──────────────────────────────

    @JavascriptInterface
    public boolean canInstallPackages() {
        try {
            return Build.VERSION.SDK_INT < 26 || activity.getPackageManager().canRequestPackageInstalls();
        } catch (Exception e) {
            return false;
        }
    }

    @JavascriptInterface
    public void openInstallSettings() {
        main.post(new Runnable() {
            @Override
            public void run() {
                try {
                    Intent i = new Intent(android.provider.Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                            Uri.parse("package:" + activity.getPackageName()));
                    i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    activity.startActivity(i);
                } catch (Exception e) {
                    Toast.makeText(activity, "설정 > 앱 > U-뉴스 > 알 수 없는 앱 설치를 허용해 주세요.", Toast.LENGTH_LONG).show();
                }
            }
        });
    }

    private void emitDownload(final int pct, final String state, final String msg) {
        eval("window.__unewsDownload&&window.__unewsDownload(" + pct + "," + q(state) + "," + q(msg) + ")");
    }

    private static String safeName(String name) {
        if (name == null) return "u-news-update.apk";
        String n = name.replaceAll("[^A-Za-z0-9._-]", "_");
        if (n.isEmpty() || n.startsWith(".")) n = "u-news-update.apk";
        return n;
    }

    @JavascriptInterface
    public void downloadAndInstall(final String url, final String fileName) {
        if (url == null || !url.startsWith("https://")) {
            emitDownload(0, "error", "다운로드 주소가 올바르지 않아요.");
            return;
        }
        final String name = safeName(fileName);
        new Thread(new Runnable() {
            @Override
            public void run() {
                HttpURLConnection c = null;
                try {
                    c = (HttpURLConnection) new URL(url).openConnection();
                    c.setInstanceFollowRedirects(true);
                    c.setConnectTimeout(15000);
                    c.setReadTimeout(30000);
                    c.setRequestProperty("User-Agent", UA);
                    int code = c.getResponseCode();
                    if (code != 200) {
                        emitDownload(0, "error", "다운로드 실패 (HTTP " + code + ")");
                        return;
                    }
                    long total = c.getContentLengthLong();
                    File out = new File(UNewsFileProvider.updatesDir(activity), name);
                    File tmp = new File(out.getAbsolutePath() + ".part");
                    InputStream in = c.getInputStream();
                    if ("gzip".equalsIgnoreCase(c.getContentEncoding())) in = new GZIPInputStream(in);
                    OutputStream os = new FileOutputStream(tmp);
                    byte[] buf = new byte[16384];
                    long done = 0;
                    int lastPct = -1;
                    int n;
                    while ((n = in.read(buf)) > 0) {
                        os.write(buf, 0, n);
                        done += n;
                        int pct = total > 0 ? (int) Math.min(99, done * 100 / total) : -1;
                        if (pct != lastPct && pct >= 0) {
                            lastPct = pct;
                            emitDownload(pct, "downloading", "");
                        } else if (pct < 0 && (done % (256 * 1024)) < n) {
                            emitDownload(-1, "downloading", String.valueOf(done));
                        }
                    }
                    os.flush();
                    os.close();
                    in.close();
                    if (out.exists()) out.delete();
                    if (!tmp.renameTo(out)) {
                        emitDownload(0, "error", "파일을 저장하지 못했어요.");
                        return;
                    }
                    emitDownload(100, "done", out.getAbsolutePath());
                    if (!canInstallPackages()) {
                        openInstallSettings();
                        emitDownload(100, "need_permission", "설정에서 'U-뉴스'의 알 수 없는 앱 설치를 허용한 뒤 다시 시도해 주세요.");
                        return;
                    }
                    installApkFile(out);
                } catch (Exception e) {
                    emitDownload(0, "error", "다운로드 중 오류: " + e.getMessage());
                } finally {
                    if (c != null) c.disconnect();
                }
            }
        }).start();
    }

    @JavascriptInterface
    public String installDownloaded(String fileName) {
        File f = new File(UNewsFileProvider.updatesDir(activity), safeName(fileName));
        if (!f.exists()) return "missing";
        if (!canInstallPackages()) {
            openInstallSettings();
            return "need_permission";
        }
        installApkFile(f);
        return "ok";
    }

    private void installApkFile(File f) {
        main.post(new Runnable() {
            @Override
            public void run() {
                try {
                    Uri uri = UNewsFileProvider.uriFor(f);
                    Intent i = new Intent(Intent.ACTION_VIEW);
                    i.setDataAndType(uri, "application/vnd.android.package-archive");
                    i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
                    activity.startActivity(i);
                } catch (Exception e) {
                    Toast.makeText(activity, "설치 화면을 열 수 없어요: " + e.getMessage(), Toast.LENGTH_LONG).show();
                }
            }
        });
    }

    // ── 백업 내보내기·불러오기 ──────────────────────────────────────────────

    @JavascriptInterface
    public String exportBackup(final String fileName, final String content) {
        try {
            final File f = new File(UNewsFileProvider.backupDir(activity), safeName(fileName));
            FileOutputStream fos = new FileOutputStream(f);
            fos.write((content == null ? "{}" : content).getBytes(StandardCharsets.UTF_8));
            fos.close();
            main.post(new Runnable() {
                @Override
                public void run() {
                    try {
                        Uri uri = UNewsFileProvider.uriFor(f);
                        Intent i = new Intent(Intent.ACTION_SEND);
                        i.setType("application/json");
                        i.putExtra(Intent.EXTRA_STREAM, uri);
                        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                        activity.startActivity(Intent.createChooser(i, "백업 파일 내보내기"));
                    } catch (Exception ignored) {
                    }
                }
            });
            return "ok:" + f.getAbsolutePath();
        } catch (Exception e) {
            return "error:" + e.getMessage();
        }
    }

    @JavascriptInterface
    public void pickBackup() {
        main.post(new Runnable() {
            @Override
            public void run() {
                activity.pickBackupFromUi();
            }
        });
    }
}
