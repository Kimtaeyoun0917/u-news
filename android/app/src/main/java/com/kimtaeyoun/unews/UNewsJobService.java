package com.kimtaeyoun.unews;

import android.app.job.JobParameters;
import android.app.job.JobService;
import android.content.SharedPreferences;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.UnsupportedEncodingException;
import java.net.URLEncoder;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.LinkedHashSet;
import java.util.List;

/**
 * 설정한 검색 주기마다 도는 백그라운드 확인 작업.
 * 구독 키워드(최대 4개)와 선택 지역(최대 1개)의 구글 뉴스 RSS 를 확인해,
 * 지난번 확인 뒤 새로 올라온 기사를 알림으로 띄운다. (방해 금지 시간·알림 꺼짐은 건너뜀)
 */
public class UNewsJobService extends JobService {

    static final String KEY_SEEN = "job_seen_ids";
    static final String KEY_SEEDED = "job_seeded";
    static final int MAX_SEEN = 800;

    @Override
    public boolean onStartJob(final JobParameters params) {
        new Thread(new Runnable() {
            @Override
            public void run() {
                try {
                    checkAndNotify();
                } catch (Exception ignored) {
                } finally {
                    jobFinished(params, false);
                }
            }
        }).start();
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters params) {
        return false;
    }

    private void checkAndNotify() throws Exception {
        SharedPreferences sp = UNewsScheduler.prefs(this);
        String stateStr = sp.getString(UNewsScheduler.KEY_STATE, null);
        if (stateStr == null) return;
        JSONObject st = new JSONObject(stateStr);
        JSONObject settings = st.optJSONObject("settings");
        if (settings == null) settings = new JSONObject();

        if (!settings.optBoolean("notify", true)) return;
        if (settings.optBoolean("quiet", true)) {
            int hour = Calendar.getInstance().get(Calendar.HOUR_OF_DAY);
            if (hour >= 22 || hour < 7) return;
        }

        JSONObject sources = st.optJSONObject("sources");
        if (sources != null && !sources.optBoolean("google", true)) return;

        List<String> queries = new ArrayList<>();
        JSONArray kws = st.optJSONArray("keywords");
        if (kws != null) {
            for (int i = 0; i < kws.length() && queries.size() < 4; i++) {
                JSONObject k = kws.optJSONObject(i);
                if (k == null || !k.optBoolean("on", true)) continue;
                String text = k.optString("text", "").trim();
                if (!text.isEmpty() && !queries.contains(text)) queries.add(text);
            }
        }
        JSONArray regs = st.optJSONArray("regions");
        if (regs != null) {
            for (int i = 0; i < regs.length() && queries.size() < 5; i++) {
                JSONObject r = regs.optJSONObject(i);
                if (r == null || !r.optBoolean("on", true)) continue;
                String q = r.optString("query", r.optString("name", "")).trim();
                if (!q.isEmpty() && !queries.contains(q)) queries.add(q);
            }
        }
        if (queries.isEmpty()) return;

        boolean muteOn = settings.optBoolean("muteFilter", false);
        List<String> mutes = new ArrayList<>();
        JSONArray ma = st.optJSONArray("mutes");
        if (ma != null) {
            for (int i = 0; i < ma.length(); i++) {
                String s = ma.optString(i, "").trim();
                if (!s.isEmpty()) mutes.add(s.toLowerCase());
            }
        }

        LinkedHashSet<String> seen = loadSeen(sp);
        boolean seeded = sp.getBoolean(KEY_SEEDED, false);
        List<String> newLines = new ArrayList<>();

        for (String q : queries) {
            String url = "https://news.google.com/rss/search?q=" + enc(q) + "&hl=ko&gl=KR&ceid=KR:ko";
            JSONArray items;
            try {
                items = UNewsFeed.parseGoogleNews(UNewsFeed.httpGet(url), 15);
            } catch (Exception e) {
                continue;
            }
            for (int i = 0; i < items.length(); i++) {
                JSONObject it = items.optJSONObject(i);
                if (it == null) continue;
                String id = it.optString("id", "");
                String title = it.optString("title", "");
                if (id.isEmpty() || seen.contains(id)) continue;
                seen.add(id);
                if (seeded) {
                    if (muteOn && isMuted(title, mutes)) continue;
                    newLines.add(title + " · " + it.optString("press", ""));
                }
            }
        }

        saveSeen(sp, seen);
        if (!seeded) {
            sp.edit().putBoolean(KEY_SEEDED, true).apply();
            return;
        }
        if (newLines.isEmpty()) return;
        if (!UNewsNotify.hasPermission(this)) return;
        UNewsNotify.showNewArticles(this, newLines);
    }

    private static boolean isMuted(String title, List<String> mutes) {
        String t = title.toLowerCase();
        for (String m : mutes) if (t.contains(m)) return true;
        return false;
    }

    private static String enc(String s) {
        try {
            return URLEncoder.encode(s, "UTF-8");
        } catch (UnsupportedEncodingException e) {
            return s;
        }
    }

    private static LinkedHashSet<String> loadSeen(SharedPreferences sp) {
        LinkedHashSet<String> set = new LinkedHashSet<>();
        try {
            JSONArray arr = new JSONArray(sp.getString(KEY_SEEN, "[]"));
            for (int i = 0; i < arr.length(); i++) set.add(arr.optString(i, ""));
        } catch (Exception ignored) {
        }
        return set;
    }

    private static void saveSeen(SharedPreferences sp, LinkedHashSet<String> set) {
        List<String> list = new ArrayList<>(set);
        if (list.size() > MAX_SEEN) list = list.subList(list.size() - MAX_SEEN, list.size());
        JSONArray arr = new JSONArray();
        for (String s : list) arr.put(s);
        sp.edit().putString(KEY_SEEN, arr.toString()).apply();
    }
}
