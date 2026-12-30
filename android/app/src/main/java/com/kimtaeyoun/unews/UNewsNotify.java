package com.kimtaeyoun.unews;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.os.Build;

import java.util.List;

/** 상단 알림 채널과 알림 표시를 담당한다(프레임워크 NotificationManager 만 사용). */
final class UNewsNotify {

    static final String CHANNEL_ID = "unews_alerts_v1";
    static final int TEST_ID = 910001;
    static final int NEW_ARTICLES_ID = 910002;

    private UNewsNotify() {
    }

    static boolean hasPermission(Context ctx) {
        if (Build.VERSION.SDK_INT >= 33
                && ctx.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            return false;
        }
        NotificationManager nm = (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
        return nm != null && nm.areNotificationsEnabled();
    }

    static void ensureChannel(Context ctx) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationManager nm = (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm == null) return;
            if (nm.getNotificationChannel(CHANNEL_ID) == null) {
                NotificationChannel ch = new NotificationChannel(
                        CHANNEL_ID, "U-뉴스 새 기사 알림", NotificationManager.IMPORTANCE_HIGH);
                ch.setDescription("구독한 키워드와 지역의 새 기사를 알려드립니다.");
                ch.enableVibration(true);
                ch.setShowBadge(true);
                nm.createNotificationChannel(ch);
            }
        }
    }

    static void showTest(Context ctx) {
        ensureChannel(ctx);
        post(ctx, TEST_ID, "U-뉴스 알림 테스트",
                "알림이 잘 보여요. 구독 키워드·지역의 새 기사가 올라오면 이렇게 알려드릴게요.",
                "알림이 잘 보여요.\n구독 키워드·지역의 새 기사가 올라오면 이렇게 알려드릴게요.");
    }

    static void showNewArticles(Context ctx, List<String> lines) {
        if (lines == null || lines.isEmpty()) return;
        ensureChannel(ctx);
        int count = lines.size();
        StringBuilder big = new StringBuilder();
        int shown = 0;
        for (String l : lines) {
            if (shown >= 5) break;
            if (big.length() > 0) big.append('\n');
            big.append("• ").append(l);
            shown++;
        }
        if (count > shown) big.append("\n외 ").append(count - shown).append("건");
        String text = lines.get(0);
        if (count > 1) text = text + " 외 " + (count - 1) + "건";
        post(ctx, NEW_ARTICLES_ID, "U-뉴스 새 기사 " + count + "건", text, big.toString());
    }

    private static void post(Context ctx, int notifId, String heading, String preview, String big) {
        NotificationManager nm = (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
        if (nm == null) return;

        Intent open = new Intent(ctx, MainActivity.class);
        open.setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);

        int flags = PendingIntent.FLAG_UPDATE_CURRENT;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) flags |= PendingIntent.FLAG_IMMUTABLE;
        PendingIntent pi = PendingIntent.getActivity(ctx, notifId, open, flags);

        Notification.Builder b;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            b = new Notification.Builder(ctx, CHANNEL_ID);
        } else {
            b = new Notification.Builder(ctx);
        }
        b.setSmallIcon(R.drawable.ic_stat_unews)
                .setColor(Color.parseColor("#2F6BFF"))
                .setContentTitle(heading)
                .setContentText(preview)
                .setStyle(new Notification.BigTextStyle().bigText(big))
                .setAutoCancel(true)
                .setContentIntent(pi)
                .setShowWhen(true);
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) {
            b.setPriority(Notification.PRIORITY_HIGH);
            b.setDefaults(Notification.DEFAULT_ALL);
        }
        try {
            nm.notify(notifId, b.build());
        } catch (SecurityException ignored) {
            // 알림 권한이 없으면 조용히 넘어간다.
        }
    }
}
