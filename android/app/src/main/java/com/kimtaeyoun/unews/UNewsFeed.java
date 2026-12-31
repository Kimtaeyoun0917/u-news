package com.kimtaeyoun.unews;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.zip.GZIPInputStream;

/** 백그라운드 확인 작업에서 쓰는 최소 HTTP·구글 뉴스 RSS 파서. */
final class UNewsFeed {

    static final String UA = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Mobile Safari/537.36 UNews/1.0.0";

    private static final Pattern ITEM = Pattern.compile("<item[\\s>](.*?)</item>", Pattern.DOTALL);
    private static final Pattern TITLE = Pattern.compile("<title>(?:<!\\[CDATA\\[)?(.*?)(?:\\]\\]>)?</title>", Pattern.DOTALL);
    private static final Pattern LINK = Pattern.compile("<link>(?:<!\\[CDATA\\[)?(.*?)(?:\\]\\]>)?</link>", Pattern.DOTALL);
    private static final Pattern DESCRIPTION = Pattern.compile("<description>(?:<!\\[CDATA\\[)?(.*?)(?:\\]\\]>)?</description>", Pattern.DOTALL);
    private static final Pattern DATE = Pattern.compile("<pubDate>(?:<!\\[CDATA\\[)?(.*?)(?:\\]\\]>)?</pubDate>", Pattern.DOTALL);
    private static final Pattern SOURCE = Pattern.compile("<source[^>]*>(?:<!\\[CDATA\\[)?(.*?)(?:\\]\\]>)?</source>", Pattern.DOTALL);

    private UNewsFeed() {
    }

    static String httpGet(String urlStr) throws IOException {
        HttpURLConnection c = null;
        try {
            URL url = new URL(urlStr);
            c = (HttpURLConnection) url.openConnection();
            c.setInstanceFollowRedirects(true);
            c.setConnectTimeout(15000);
            c.setReadTimeout(20000);
            c.setRequestProperty("User-Agent", UA);
            c.setRequestProperty("Accept-Language", "ko-KR,ko;q=0.9");
            int code = c.getResponseCode();
            if (code != HttpURLConnection.HTTP_OK) throw new IOException("HTTP " + code);
            InputStream in = c.getInputStream();
            if ("gzip".equalsIgnoreCase(c.getContentEncoding())) in = new GZIPInputStream(in);
            ByteArrayOutputStream bos = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            while ((n = in.read(buf)) > 0) {
                bos.write(buf, 0, n);
                if (bos.size() > 2_000_000) break;
            }
            in.close();
            return new String(bos.toByteArray(), StandardCharsets.UTF_8);
        } finally {
            if (c != null) c.disconnect();
        }
    }

    static String unescape(String s) {
        if (s == null) return "";
        return s.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", "\"")
                .replace("&#39;", "'").replace("&#x27;", "'").replace("&apos;", "'")
                .replace("&nbsp;", " ").replace("&amp;", "&");
    }

    static String stripTags(String s) {
        if (s == null) return "";
        String out = s;
        for (int i = 0; i < 4; i++) {
            String before = out;
            out = out.replaceAll("(?is)<script.*?</script>", " ").replaceAll("(?is)<style.*?</style>", " ");
            out = out.replaceAll("<[^>]*>", " ");
            out = unescape(out);
            if (out.equals(before)) break;
        }
        return out.replaceAll("<[^>]*>", " ").replaceAll("[\\u00a0\\s]+", " ").trim();
    }

    /** 구글 뉴스 RSS(XML)에서 제목·링크·언론사·시각을 뽑는다. */
    static JSONArray parseGoogleNews(String xml, int limit) {
        JSONArray out = new JSONArray();
        if (xml == null) return out;
        Matcher m = ITEM.matcher(xml);
        while (m.find() && out.length() < limit) {
            String block = m.group(1);
            String title = tag(TITLE, block);
            String link = tag(LINK, block);
            String desc = stripTags(tag(DESCRIPTION, block));
            String date = tag(DATE, block);
            String source = tag(SOURCE, block);
            title = stripTags(title);
            source = stripTags(source);
            if (!source.isEmpty() && title.endsWith(" - " + source)) {
                title = title.substring(0, title.length() - (" - " + source).length()).trim();
            }
            if (title.isEmpty() || link.isEmpty()) continue;
            try {
                JSONObject it = new JSONObject();
                it.put("id", link);
                it.put("title", title);
                it.put("link", link);
                it.put("summary", desc);
                it.put("press", source.isEmpty() ? "구글 뉴스" : source);
                it.put("pubDate", date.trim());
                out.put(it);
            } catch (Exception ignored) {
            }
        }
        return out;
    }

    private static String tag(Pattern p, String block) {
        Matcher m = p.matcher(block);
        if (!m.find()) return "";
        return m.group(1) == null ? "" : m.group(1).trim();
    }
}
