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
 *
 * JS가 동기화한 알림 필터(notify_filter: keywords·regions·cats 의 notify, 조건식 원문)를 읽어
 * <b>알림 대상으로 선택(🔔)한</b> 키워드·지역·카테고리만 확인한다.
 *   - 키워드: 조건식(& | - 괄호)을 넓은 검색어로 변환해 받고, 제목+요약에 식을 정확히 평가해 맞는 기사만 알림.
 *   - 지역: 지역 검색어 그대로 받고, 지명(예: 유성구)이 제목·요약에 있는 기사만 알림.
 *   - 카테고리: 기본 꺼짐. notify=true 인 카테고리 탭의 주제 피드(구글 뉴스)를 확인한다.
 * 지난번 확인 뒤 새로 올라온 기사만 알림으로 띄운다. (방해 금지 시간·알림 꺼짐은 건너뜀)
 */
public class UNewsJobService extends JobService {

    static final String KEY_SEEN = "job_seen_ids";
    static final String KEY_SEEDED = "job_seeded";
    static final String KEY_FILTER = "notify_filter";
    static final int MAX_SEEN = 800;
    static final int MAX_TARGETS = 12;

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

        // JS가 동기화한 필터를 우선 쓰고, 없으면(업데이트 직후 첫 실행 등) state 에서 같은 구조를 만든다.
        JSONObject filter = null;
        String fstr = sp.getString(KEY_FILTER, null);
        if (fstr != null && !fstr.isEmpty()) {
            try { filter = new JSONObject(fstr); } catch (Exception ignored) { }
        }
        if (filter == null) filter = buildFilterFromState(st, settings);

        if (!filter.optBoolean("master", settings.optBoolean("notify", true))) return;
        if (filter.optBoolean("quiet", settings.optBoolean("quiet", true))) {
            int hour = Calendar.getInstance().get(Calendar.HOUR_OF_DAY);
            if (hour >= 22 || hour < 7) return;
        }
        if (!filter.optBoolean("google", true)) return;

        List<String[]> targets = new ArrayList<>(); // [url, expr(없으면 null)]
        JSONArray kws = filter.optJSONArray("keywords");
        if (kws != null) {
            for (int i = 0; i < kws.length() && targets.size() < MAX_TARGETS; i++) {
                JSONObject k = kws.optJSONObject(i);
                if (k == null || !k.optBoolean("on", true) || !k.optBoolean("notify", true)) continue;
                String text = k.optString("text", "").trim();
                if (text.isEmpty()) continue;
                String q = UNewsExpr.simplify(text);
                if (q.isEmpty()) continue;
                targets.add(new String[]{googleSearchUrl(q), text});
            }
        }
        JSONArray regs = filter.optJSONArray("regions");
        if (regs != null) {
            for (int i = 0; i < regs.length() && targets.size() < MAX_TARGETS; i++) {
                JSONObject r = regs.optJSONObject(i);
                if (r == null || !r.optBoolean("on", true) || !r.optBoolean("notify", true)) continue;
                String q = r.optString("query", r.optString("name", "")).trim();
                if (q.isEmpty()) continue;
                targets.add(new String[]{googleSearchUrl(q), UNewsExpr.regionFilterTerm(q)});
            }
        }
        JSONArray cats = filter.optJSONArray("cats");
        if (cats != null) {
            for (int i = 0; i < cats.length() && targets.size() < MAX_TARGETS; i++) {
                JSONObject c = cats.optJSONObject(i);
                if (c == null || !c.optBoolean("on", true) || !c.optBoolean("notify", false)) continue;
                String url = categoryUrl(c.optString("id", ""));
                if (url != null) targets.add(new String[]{url, null});
            }
        }
        if (targets.isEmpty()) return;

        boolean muteOn = filter.optBoolean("muteOn", settings.optBoolean("muteFilter", false));
        List<String> mutes = new ArrayList<>();
        JSONArray ma = filter.optJSONArray("mutes");
        if (ma == null) ma = st.optJSONArray("mutes");
        if (ma != null) {
            for (int i = 0; i < ma.length(); i++) {
                String s = ma.optString(i, "").trim();
                if (!s.isEmpty()) mutes.add(s.toLowerCase());
            }
        }

        LinkedHashSet<String> seen = loadSeen(sp);
        boolean seeded = sp.getBoolean(KEY_SEEDED, false);
        List<String> newLines = new ArrayList<>();

        for (String[] tg : targets) {
            String url = tg[0];
            String expr = tg[1];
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
                if (id.isEmpty()) continue;
                if (!seeded) {
                    // 첫 실행: 지금 올라와 있는 기사는 알림 없이 '이미 본 것'으로만 기록한다.
                    seen.add(id);
                    continue;
                }
                if (seen.contains(id)) continue;
                if (expr != null && !expr.isEmpty()) {
                    String summary = it.optString("summary", "");
                    if (!UNewsExpr.matches(expr, title, summary)) {
                        // 이 검색어의 조건과 맞지 않는 기사 — seen 에 넣지 않아 다른 키워드·지역에서는 매칭될 수 있게 한다.
                        continue;
                    }
                }
                if (muteOn && isMuted(title, mutes)) { seen.add(id); continue; }
                seen.add(id);
                newLines.add(title + " · " + it.optString("press", ""));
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

    /** state JSON 에서 JS 의 notifyFilterPayload 와 같은 구조를 만든다(예전 데이터는 키워드·지역 알림 ON, 카테고리 OFF). */
    private static JSONObject buildFilterFromState(JSONObject st, JSONObject settings) throws Exception {
        JSONObject f = new JSONObject();
        f.put("master", settings.optBoolean("notify", true));
        f.put("quiet", settings.optBoolean("quiet", true));
        f.put("muteOn", settings.optBoolean("muteFilter", false));
        JSONArray mutes = st.optJSONArray("mutes");
        f.put("mutes", mutes == null ? new JSONArray() : mutes);
        JSONObject src = st.optJSONObject("sources");
        f.put("google", src == null || src.optBoolean("google", true));

        JSONArray kws = new JSONArray();
        JSONArray sk = st.optJSONArray("keywords");
        if (sk != null) {
            for (int i = 0; i < sk.length(); i++) {
                JSONObject k = sk.optJSONObject(i);
                if (k == null) continue;
                JSONObject o = new JSONObject();
                o.put("text", k.optString("text", ""));
                o.put("on", k.optBoolean("on", true));
                o.put("notify", k.optBoolean("notify", true));
                kws.put(o);
            }
        }
        f.put("keywords", kws);

        JSONArray regs = new JSONArray();
        JSONArray sr = st.optJSONArray("regions");
        if (sr != null) {
            for (int i = 0; i < sr.length(); i++) {
                JSONObject r = sr.optJSONObject(i);
                if (r == null) continue;
                JSONObject o = new JSONObject();
                o.put("name", r.optString("name", ""));
                o.put("query", r.optString("query", r.optString("name", "")));
                o.put("on", r.optBoolean("on", true));
                o.put("notify", r.optBoolean("notify", true));
                regs.put(o);
            }
        }
        f.put("regions", regs);

        JSONArray cats = new JSONArray();
        JSONArray sc = st.optJSONArray("cats");
        if (sc != null) {
            for (int i = 0; i < sc.length(); i++) {
                JSONObject c = sc.optJSONObject(i);
                if (c == null) continue;
                String id = c.optString("id", "");
                if (id.isEmpty() || "all".equals(id) || "kw".equals(id) || "region".equals(id)) continue;
                JSONObject o = new JSONObject();
                o.put("id", id);
                o.put("on", c.optBoolean("on", true));
                o.put("notify", c.optBoolean("notify", false));
                cats.put(o);
            }
        }
        f.put("cats", cats);
        return f;
    }

    private static String googleSearchUrl(String q) {
        return "https://news.google.com/rss/search?q=" + enc(q) + "&hl=ko&gl=KR&ceid=KR:ko";
    }

    private static String categoryUrl(String id) {
        String hi = "?hl=ko&gl=KR&ceid=KR:ko";
        if ("head".equals(id)) return "https://news.google.com/rss" + hi;
        String topic = null;
        if ("politics".equals(id)) topic = "POLITICS";
        else if ("biz".equals(id)) topic = "BUSINESS";
        else if ("tech".equals(id)) topic = "TECHNOLOGY";
        else if ("society".equals(id)) topic = "NATION";
        else if ("sports".equals(id)) topic = "SPORTS";
        if (topic == null) return null;
        return "https://news.google.com/rss/headlines/section/topic/" + topic + hi;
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
