package com.kimtaeyoun.unews;

import android.app.job.JobInfo;
import android.app.job.JobScheduler;
import android.content.ComponentName;
import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONObject;

/**
 * 설정의 '검색 주기'에 맞춰 주기 작업(JobScheduler)을 예약한다.
 * Android 의 setPeriodic 최소 주기는 15분이라 30분 이상만 예약한다. 0 이면 수동만(예약 취소).
 */
final class UNewsScheduler {

    static final int JOB_ID = 7351;
    static final String PREFS = "unews_prefs";
    static final String KEY_STATE = "state";

    private UNewsScheduler() {
    }

    static SharedPreferences prefs(Context ctx) {
        return ctx.getApplicationContext().getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    static void apply(Context ctx, int intervalMinutes, boolean wifiOnly) {
        try {
            JobScheduler js = (JobScheduler) ctx.getApplicationContext()
                    .getSystemService(Context.JOB_SCHEDULER_SERVICE);
            if (js == null) return;
            js.cancel(JOB_ID);
            if (intervalMinutes <= 0) return; // 수동만
            // JobScheduler 의 setPeriodic 최소 간격은 15분이라 그보다 짧은 값은 15분으로 안전하게 보정한다
            int mins = Math.max(15, Math.min(1440, intervalMinutes));
            long period = mins * 60L * 1000L;
            JobInfo job = new JobInfo.Builder(JOB_ID,
                    new ComponentName(ctx.getApplicationContext(), UNewsJobService.class))
                    .setPeriodic(period)
                    .setPersisted(true)
                    .setRequiredNetworkType(wifiOnly ? JobInfo.NETWORK_TYPE_UNMETERED : JobInfo.NETWORK_TYPE_ANY)
                    .build();
            js.schedule(job);
        } catch (Exception ignored) {
            // 예약 실패해도 앱을 열 때마다 다시 시도한다.
        }
    }

    /** 저장된 상태(JSON)에서 검색 주기·Wi-Fi 전용 설정을 읽어 다시 예약한다(부팅 후 등). */
    static void rescheduleFromState(Context ctx) {
        try {
            String state = prefs(ctx).getString(KEY_STATE, null);
            if (state == null) return;
            JSONObject st = new JSONObject(state);
            JSONObject s = st.optJSONObject("settings");
            if (s == null) return;
            int interval = s.optInt("interval", 60);
            boolean wifiOnly = s.optBoolean("wifiOnly", false);
            apply(ctx, interval, wifiOnly);
        } catch (Exception ignored) {
        }
    }
}
