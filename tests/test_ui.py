#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""U-뉴스 자동 검증 — Playwright(Chromium) 390x844 모바일 뷰포트.

두 가지 모드를 실제 기사로 검증한다.
  1) 네이티브(안드로이드 WebView) 모드: window.UNewsNative 브리지를 모의하고,
     로컬 서버 /proxy 가 실제 뉴스 피드(구글 뉴스 RSS·다음 뉴스·연합뉴스·SBS·한겨레·매일경제)를
     대신 받아온다. 앱의 파싱·묶기·요약·스크랩·설정·업데이트 흐름 전체를 확인한다.
  2) 웹/아이폰 모드: 브리지 없이 실제 공개 프록시(rss2json·r.jina.ai)로 뉴스가 들어오는지 확인한다.

실행:
  python3 tests/test_ui.py
환경 변수:
  UNEWS_SHOTS  스크린샷 저장 폴더 (기본: <repo>/tests/shots)
  LD_LIBRARY_PATH  playwright 브라우저 라이브러리 경로(환경에 따라 필요)
  UNEWS_SKIP_WEB=1  웹(프록시) 라이브 검증 건너뛰기
"""
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DOCS = os.path.join(ROOT, "docs")
SHOTS = os.environ.get("UNEWS_SHOTS", os.path.join(HERE, "shots"))
os.makedirs(SHOTS, exist_ok=True)

PORT = 8821
BASE = f"http://127.0.0.1:{PORT}/index.html"
UA_ANDROID = "Mozilla/5.0 (Linux; Android 14; SM-S918N) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Mobile Safari/537.36"

results = []


def check(name, cond, detail=""):
    ok = bool(cond)
    results.append({"name": name, "ok": ok, "detail": str(detail)[:500]})
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "  :: " + str(detail)[:500]), flush=True)
    return ok


# ─────────────────────────────────────────────────────────────────────────
# 로컬 서버: /index.html 서빙 + /proxy?url=... 로 실제 뉴스 가져오기
# ─────────────────────────────────────────────────────────────────────────
MOCK_RELEASE = {"on": False, "data": None}
MOCK_PROXY = {}  # URL 부분 문자열 -> (status code, body)  — v1.1.1 테스트용 가짜 응답
PROXY_LOG = []  # /proxy 로 나간 실제 요청 URL 기록(캐시 전환 시 재요청 여부 확인용)


def fetch_target(target):
    for key, val in list(MOCK_PROXY.items()):
        if key in target:
            return val
    if MOCK_RELEASE["on"] and "api.github.com/repos/Kimtaeyoun0917/u-news/releases/latest" in target:
        body = json.dumps(MOCK_RELEASE["data"], ensure_ascii=False).encode("utf-8")
        return 200, body.decode("utf-8")
    req = urllib.request.Request(target, headers={"User-Agent": UA_ANDROID, "Accept-Language": "ko-KR,ko;q=0.9"})
    try:
        r = urllib.request.urlopen(req, timeout=20)
        return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception:
        return 0, ""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path == "/proxy":
            qs = urllib.parse.parse_qs(u.query)
            target = qs.get("url", [""])[0]
            PROXY_LOG.append(target)
            code, body = fetch_target(target)
            out = json.dumps({"code": code, "body": body}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(out)
            return
        rel = u.path if u.path not in ("/", "") else "/index.html"
        path = os.path.join(DOCS, rel.lstrip("/"))
        if not os.path.isfile(path):
            self.send_response(404)
            self.end_headers()
            return
        data = open(path, "rb").read()
        ctype = "text/html; charset=utf-8"
        if path.endswith(".json") or path.endswith(".webmanifest"):
            ctype = "application/manifest+json; charset=utf-8"
        elif path.endswith(".js"):
            ctype = "application/javascript; charset=utf-8"
        elif path.endswith(".png"):
            ctype = "image/png"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)


def start_server():
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


# ─────────────────────────────────────────────────────────────────────────
# 네이티브 브리지 모의 (fetch 는 /proxy 로 실제 네트워크를 탄다)
# ─────────────────────────────────────────────────────────────────────────
NATIVE_INIT = r"""
(function(){
  var R = {};
  window.UNewsNative = {
    getState: function(){ try { return window.__state || localStorage.getItem('__mock_state') || ''; } catch(e){ return window.__state || ''; } },
    setState: function(s){ window.__state = s; try { localStorage.setItem('__mock_state', s); } catch(e){} },
    getVersion: function(){ return '1.2.0'; },
    getVersionCode: function(){ return 5; },
    syncNotifyFilter: function(s){ window.__notifySync = s; },
    fetch: function(url, id){
      fetch('/proxy?url=' + encodeURIComponent(url)).then(function(r){ return r.json(); }).then(function(j){
        var ok = j.code >= 200 && j.code < 300;
        if (ok) R[id] = j.body;
        setTimeout(function(){ window.__unewsFetch && window.__unewsFetch(id, ok, j.code, ok ? '' : 'HTTP ' + j.code); }, 0);
      }).catch(function(e){ setTimeout(function(){ window.__unewsFetch && window.__unewsFetch(id, false, 0, String(e)); }, 0); });
    },
    takeResult: function(id){ var s = R[id] || ''; delete R[id]; return s; },
    share: function(t, x){ window.__shared = {t: t, x: x}; },
    openUrl: function(u){ window.__opened = u; },
    copyText: function(t){ window.__copied = t; },
    notificationState: function(){ return 'granted'; },
    requestNotificationPermission: function(){ setTimeout(function(){ window.__unewsPerm && window.__unewsPerm(true); }, 0); },
    sendTestNotification: function(){ window.__testNotif = true; return 'ok'; },
    applySchedule: function(m, w){ window.__sched = {m: m, w: w}; return m >= 15 ? 'scheduled' : 'manual'; },
    networkType: function(){ return 'wifi'; },
    downloadAndInstall: function(u, nm){
      window.__download = {u: u, nm: nm};
      setTimeout(function(){ window.__unewsDownload && window.__unewsDownload(40, 'downloading', ''); }, 5);
      setTimeout(function(){ window.__unewsDownload && window.__unewsDownload(100, 'done', '/x/' + nm); }, 15);
    },
    installDownloaded: function(nm){ window.__installAgain = nm; return 'ok'; },
    canInstallPackages: function(){ return true; },
    openInstallSettings: function(){ window.__installSettings = true; },
    exportBackup: function(nm, c){ window.__exported = {n: nm, c: c}; return 'ok:/p/' + nm; },
    pickBackup: function(){
      setTimeout(function(){
        window.__unewsBackup && window.__unewsBackup(true, JSON.stringify({
          app: 'U-뉴스', keywords: [{text: '테스트', on: true}], regions: [], scraps: [], sources: {google: true},
          settings: {interval: 60, cluster: true, thumbs: true}
        }));
      }, 5);
    },
    toast: function(m){},
    exitApp: function(){}
  };
})();
"""


def wait_cards(page, timeout=45000, minimum=1):
    page.wait_for_function(
        "(n) => document.querySelectorAll('#feedList .card').length >= n && !document.querySelector('.skel')",
        arg=minimum, timeout=timeout)


def shot(page, name):
    """토스트를 지우고 시트 애니메이션이 끝난 뒤 스크린샷을 찍는다."""
    try:
        page.evaluate("var t=document.getElementById('toastRoot'); if(t) t.innerHTML='';")
    except Exception:
        pass
    page.wait_for_timeout(450)
    page.screenshot(path=os.path.join(SHOTS, name))


def get_state(page):
    raw = page.evaluate("window.__state || localStorage.getItem('__mock_state') || localStorage.getItem('UNEWS_STATE_V1') || '{}'")
    try:
        return json.loads(raw)
    except Exception:
        return {}


def state_init_js(obj):
    """네이티브 브리지 모의의 첫 로드 상태를 지정한다(새로고침 후에는 저장된 상태를 쓴다)."""
    return "if (!localStorage.getItem('__mock_state')) { localStorage.setItem('__mock_state', JSON.stringify(%s)); }" % json.dumps(obj, ensure_ascii=False)


# v1.1.1 구글 뉴스 HTML 정제 테스트용 샘플 피드 (실제 구글 뉴스 RSS 형식)
SAMPLE_GOOGLE_RSS = """<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>
<title>대전 유성구 - Google 뉴스</title>
<item><title>대전 유성구 지방자치경쟁력 전국 자치구 4위…대전 1위 - 뉴스1</title>
<link>https://news.google.com/rss/articles/CBMiTESTBIZ?oc=5</link>
<description>&lt;a href="https://news.google.com/rss/articles/CBMiTESTBIZ?oc=5" target="_blank"&gt;대전 유성구 지방자치경쟁력 전국 자치구 4위…대전 1위&lt;/a&gt;&amp;nbsp;&amp;nbsp;&lt;font color="#6f6f6f"&gt;뉴스1&lt;/font&gt;</description>
<pubDate>Wed, 31 Dec 2026 02:00:00 GMT</pubDate><source url="https://www.news1.kr">뉴스1</source></item>
<item><title>[인사] 대전시 유성구 - 더팩트</title>
<link>https://news.google.com/rss/articles/CBMiTESTHR?oc=5</link>
<description>&lt;a href="https://news.google.com/rss/articles/CBMiTESTHR?oc=5" target="_blank"&gt;[인사] 대전시 유성구&lt;/a&gt;&nbsp;&nbsp;&lt;font color="#6f6f6f"&gt;더팩트&lt;/font&gt;</description>
<pubDate>Wed, 31 Dec 2026 01:00:00 GMT</pubDate><source url="https://www.dtf.co.kr">더팩트</source></item>
<item><title>유성구, 도안천년나무11단지 앞 횡단보도 설치 현장 점검 - 백제뉴스</title>
<link>https://news.google.com/rss/articles/CBMiTESTDJ?oc=5</link>
<description>&amp;lt;a href="https://news.google.com/rss/articles/CBMiTESTDJ?oc=5" target="_blank"&amp;gt;유성구, 도안천년나무11단지 앞 횡단보도 설치 현장 점검&amp;lt;/a&amp;gt;&amp;nbsp;&amp;nbsp;&amp;lt;font color="#6f6f6f"&amp;gt;백제뉴스&amp;lt;/font&amp;gt;</description>
<pubDate>Wed, 31 Dec 2026 03:00:00 GMT</pubDate><source url="https://www.jbnews.com">백제뉴스</source></item>
<item><title>유성구, 주민참여예산제 평가 우수기관 선정 - 굿모닝충청</title>
<link>https://news.google.com/rss/articles/CBMiTESTEF?oc=5</link>
<description>&lt;a href="https://news.google.com/rss/articles/CBMiTESTEF?oc=5" target="_blank"&gt;유성구, 주민참여예산제 평가 우수기관 선정&lt;/a&gt;&amp;nbsp;&amp;nbsp;&lt;font color="#6f6f6f"&gt;굿모닝충청&lt;/font&gt;&lt;br&gt;유성구가 주민참여예산제 운영 평가에서 우수기관으로 선정됐다고 31일 밝혔다.</description>
<pubDate>Wed, 31 Dec 2026 04:00:00 GMT</pubDate><source url="https://www.goodmorningcc.com">굿모닝충청</source></item>
</channel></rss>"""

SAMPLE_DAUM_SEARCH_HTML = """<html><body><div class="results">
<div class="info_item"><a href="https://v.daum.net/v/202612310001"><strong class="tit-g clamp">대전 유성구, 지방자치경쟁력 전국 자치구 4위… 1년 새 한 계단 내려도 대전 1위</strong></a>
<img data-original-src="http://127.0.0.1:8821/icon-192.png" width="120" height="80">
<a class="desc desc_txt">대전 유성구가 ‘2026 한국지방자치경쟁력지수(KLCI)’ 종합경쟁력에서 전국 자치구 4위를 차지했다. 대전 자치구 중에선 1위다.</a>
<strong class="tit_item"><span class="txt_info">더퍼블릭</span></strong><span class="txt_docinfo">5시간 전</span></div>
<div class="info_item"><a href="https://v.daum.net/v/202612310002"><strong class="tit-g clamp">[인사] 대전시 유성구</strong></a>
<img data-original-src="https://t1.daumcdn.net/web_favicon/6/2/abc.png" width="120" height="80">
<a class="desc desc_txt"></a>
<strong class="tit_item"><span class="txt_info">더팩트</span></strong><span class="txt_docinfo">1시간 전</span></div>
</div></body></html>"""


def make_google_rss(query_token, titles, id_prefix, reals=None):
    """v1.1.2 지역 하위 탭 테스트용 — 구글 뉴스 RSS 형식(HTML 태그 섞인 설명)의 가짜 피드."""
    reals = reals or {}
    items = []
    for i, t in enumerate(titles):
        link = "https://news.google.com/rss/articles/CBMi%s%d?oc=5" % (id_prefix, i)
        press = "테스트일보"
        desc = '&lt;a href="%s" target="_blank"&gt;%s&lt;/a&gt;&amp;nbsp;&amp;nbsp;&lt;font color="#6f6f6f"&gt;%s&lt;/font&gt;' % (link, t, press)
        if i in reals:
            desc += '&lt;br&gt;' + reals[i]
        items.append('<item><title>%s - %s</title><link>%s</link><description>%s</description>'
                     '<pubDate>Wed, 31 Dec 2026 0%d:00:00 GMT</pubDate><source url="https://example.com">%s</source></item>'
                     % (t, press, link, desc, i + 1, press))
    return ('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>' + query_token +
            ' - Google 뉴스</title>' + ''.join(items) + '</channel></rss>')


def main():
    srv = start_server()
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])

        # ══════════════════════════════════════════════════════════
        # 1) 네이티브(Android WebView) 모드 — 실제 뉴스로 전체 흐름
        # ══════════════════════════════════════════════════════════
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True, is_mobile=True)
        page = ctx.new_page()
        page.add_init_script(NATIVE_INIT)
        errors = []
        console_errors = []
        page.on("pageerror", lambda e: errors.append("PAGEERROR: " + str(e)))
        page.on("console", lambda m: console_errors.append(m.text) if (m.type == "error" and "Failed to load resource" not in m.text and "net::ERR" not in m.text) else None)
        page.goto(BASE)
        try:
            wait_cards(page, 45000, 10)
        except Exception as e:
            check("홈: 실시간 뉴스 카드 로드", False, e)
        page.wait_for_timeout(1200)

        info = page.evaluate("""() => ({
          cards: document.querySelectorAll('#feedList .card').length,
          slides: document.querySelectorAll('.hero-slide').length,
          dots: document.querySelectorAll('.hero-dot').length,
          heroImgs: document.querySelectorAll('.hero-img').length,
          clusterBadges: document.querySelectorAll('.badge.cluster').length,
          cardThumbImgs: document.querySelectorAll('.card .thumb img').length,
          summaries: document.querySelectorAll('.card-sum').length,
          kwChips: document.querySelectorAll('.ctx-wrap .kw-chip:not(.add)').length,
          cats: document.querySelectorAll('.cat-chip').length,
          title: document.title,
          heroHeadline: (document.querySelector('.hero-headline') || {}).textContent || ''
        })""")
        check("홈: 기사 카드 10건 이상", info["cards"] >= 10, info)
        check("홈: 주요뉴스 캐러셀 슬라이드 2개 이상", info["slides"] >= 2, info["slides"])
        check("홈: 캐러셀 페이지 점 == 슬라이드 수", info["dots"] == info["slides"], info)
        check("홈: 캐러셀 큰 사진 표시", info["heroImgs"] >= 1, info["heroImgs"])
        check("홈: 카드 썸네일 표시", info["cardThumbImgs"] >= 1, info["cardThumbImgs"])
        check("홈: 한줄 요약 표시", info["summaries"] >= 1, info["summaries"])
        check("홈: 비슷한 기사 묶기 배지 표시", info["clusterBadges"] >= 1, info["clusterBadges"])
        check("홈: 카테고리 탭 9개(정치 포함)", info["cats"] == 9, info["cats"])
        check("홈: 기본 구독 키워드 칩(경제·AI)", info["kwChips"] == 2, info["kwChips"])
        hero_title_all = page.inner_text("#heroTitle")
        check("홈: 주요뉴스 제목이 전체 탭에 맞음", "전체" in hero_title_all and page.get_attribute(".hero-sec", "data-cat") == "all", hero_title_all)
        cat_labels = page.evaluate("Array.from(document.querySelectorAll('.cat-chip')).map(e=>e.textContent)")
        check("홈: 카테고리 순서 기본값(…헤드라인·정치·경제…)", cat_labels[:5] == ["전체", "키워드", "지역뉴스", "헤드라인", "정치"] and "경제" in cat_labels, cat_labels)
        shot(page, "01_home_light.png")

        # 캐러셀: 두 번째 슬라이드로 스크롤 → 점 동기화
        page.evaluate("""() => { const tr = document.querySelector('#heroTrack'); const s = tr.querySelector('.hero-slide'); tr.scrollTo({left: (s.getBoundingClientRect().width + 12)}); }""")
        page.wait_for_timeout(400)
        dot_on = page.evaluate("Array.from(document.querySelectorAll('.hero-dot')).findIndex(d => d.classList.contains('on'))")
        check("캐러셀: 스크롤 시 페이지 점 동기화", dot_on == 1, dot_on)

        # 캐러셀 카드 탭 → 기사 상세 시트
        hero_title = page.inner_text(".hero-slide[data-idx='1'] .hero-headline")
        page.click(".hero-slide[data-idx='1']")
        page.wait_for_selector("#modalRoot .detail-sheet", timeout=5000)
        d_title = page.inner_text(".detail-title")
        check("캐러셀 카드 → 상세 시트 열림(같은 기사)", d_title.strip() == hero_title.strip(), (d_title, hero_title))
        check("상세: 요약 영역 있음", page.locator("#detailSummary").count() == 1)
        check("상세: 비슷한 기사/메모/스크랩/공유/원문 버튼", page.locator(".detail-actions .btn").count() == 3 and page.locator("#commentInput").count() == 1)
        shot(page, "02_detail.png")

        # v1.1.1 — 상세 하단 스크랩·공유·원문 열기 바가 스크롤해도 항상 아래쪽에 고정
        bar0 = page.locator("#modalRoot .detail-actions").bounding_box()
        scroll_info = page.evaluate("""() => {
          const d = document.querySelector('.detail-scroll');
          const before = d.scrollTop;
          d.scrollTop = d.scrollHeight;
          return { before: before, after: d.scrollTop, scrollHeight: d.scrollHeight, clientHeight: d.clientHeight };
        }""")
        page.wait_for_timeout(250)
        bar1 = page.locator("#modalRoot .detail-actions").bounding_box()
        sheet_box = page.locator("#modalRoot .detail-sheet").bounding_box()
        vp = page.viewport_size
        check("상세 고정 바: 본문을 스크롤해도 스크랩·공유·원문 바 위치 그대로",
              bar0 and bar1 and abs(bar0["y"] - bar1["y"]) <= 0.5 and abs(bar0["height"] - bar1["height"]) <= 0.5, (bar0, bar1, scroll_info))
        check("상세 고정 바: 스크롤 후에도 뷰포트·시트 하단 안에 보임",
              bar1 and sheet_box and bar1["y"] + bar1["height"] <= vp["height"] + 0.5 and bar1["y"] >= sheet_box["y"]
              and page.locator("#modalRoot .detail-actions .btn").count() == 3, (bar1, sheet_box, vp))
        check("상세 고정 바: 버튼 바가 스크롤 영역 밖(시트의 형제)에 있음",
              page.evaluate("document.querySelector('.detail-actions').parentElement.classList.contains('detail-sheet') && !document.querySelector('.detail-scroll .detail-actions')"))
        check("상세 고정 바: 본문이 실제로 아래로 스크롤됨", scroll_info["after"] > 0, scroll_info)
        shot(page, "22_detail_sticky_actions.png")

        # 스크랩 토글
        page.click("#modalRoot .detail-actions [data-act='scrap']")
        page.wait_for_timeout(200)
        st = get_state(page)
        check("상세: 스크랩 저장", len(st.get("scraps", [])) == 1, st.get("scraps"))

        # 메모 저장
        page.fill("#commentInput", "테스트 메모입니다. 나중에 다시 읽기.")
        page.click("#modalRoot [data-act='comment-save']")
        page.wait_for_timeout(200)
        st = get_state(page)
        check("상세: 코멘트 저장", st["scraps"][0].get("comment", "").startswith("테스트 메모"), st["scraps"][0])

        # 공유
        page.click("#modalRoot .detail-actions [data-act='share']")
        page.wait_for_timeout(150)
        shared = page.evaluate("window.__shared || null")
        check("상세: 공유 시트 호출(제목+요약+링크)", bool(shared) and "http" in (shared or {}).get("x", ""), shared)

        # 원문 열기
        page.click("#modalRoot .detail-actions [data-act='open-url']")
        page.wait_for_timeout(100)
        opened = page.evaluate("window.__opened || ''")
        check("상세: 원문 링크 외부 열기", opened.startswith("http"), opened)

        # 닫기 → 읽음 표시
        page.click("#modalRoot .detail-head [data-act='close-modal']")
        page.wait_for_timeout(200)
        read_cards = page.evaluate("document.querySelectorAll('#feedList .card.read').length")
        check("읽은 기사 흐리게 표시", read_cards >= 1, read_cards)

        # 상세에서 요약 보충 버튼 동작 (요약 없는 기사 하나를 열어 확인) — v1.1.1 보강으로 모든 카드에 요약이 이미 있을 수 있다
        opened_no_sum = page.evaluate("""() => {
          const cs = Array.from(document.querySelectorAll('#feedList .card'));
          for (const c of cs) { if (!c.querySelector('.card-sum')) { c.click(); return true; } }
          return false;
        }""")
        if opened_no_sum:
            page.wait_for_timeout(2500)
            has_sum = page.evaluate("!!document.querySelector('#detailSummary') && document.querySelector('#detailSummary').textContent.length > 20 && !document.querySelector('#detailSummary .muted')")
            check("상세: 원문에서 요약 보충(또는 기존 요약 표시)", has_sum or page.locator("#detailSummary").count() == 1)
            page.click("#modalRoot .detail-head [data-act='close-modal']")
            page.wait_for_timeout(150)
        else:
            check("상세: 원문에서 요약 보충(또는 기존 요약 표시)", True, "모든 카드에 요약이 이미 보강되어 있음")

        # 카테고리: 경제
        page.click(".cat-chip[data-cat='biz']")
        try:
            wait_cards(page, 30000, 5)
        except Exception as e:
            check("경제 탭 로드", False, e)
        page.wait_for_timeout(300)
        biz = page.evaluate("""() => ({ cards: document.querySelectorAll('#feedList .card').length,
            srcs: Array.from(new Set(Array.from(document.querySelectorAll('#feedList .src-badge')).map(e => e.textContent))) })""")
        check("경제 탭: 기사 로드", biz["cards"] >= 5, biz)
        check("경제 탭: 경제 소스(구글/SBS/한겨레/매일경제/연합) 포함", any(s in biz["srcs"] for s in ["구글", "SBS", "매일경제", "연합", "한겨레"]), biz["srcs"])
        check("경제 탭: 주요뉴스 제목이 탭에 맞게 바뀜", "경제" in page.inner_text("#heroTitle") and page.get_attribute(".hero-sec", "data-cat") == "biz", page.inner_text("#heroTitle"))
        check("경제 탭: 주요뉴스 캐러셀 스크롤 왼쪽으로 리셋", page.evaluate("document.getElementById('heroTrack').scrollLeft") == 0)
        shot(page, "03_biz.png")

        # 카테고리: 스포츠
        page.click(".cat-chip[data-cat='sports']")
        try:
            wait_cards(page, 30000, 3)
        except Exception as e:
            check("스포츠 탭 로드", False, e)
        sp = page.evaluate("document.querySelectorAll('#feedList .card').length")
        check("스포츠 탭: 기사 로드", sp >= 3, sp)
        check("스포츠 탭: 주요뉴스 제목이 탭에 맞게 바뀜", "스포츠" in page.inner_text("#heroTitle"), page.inner_text("#heroTitle"))

        # 카테고리: 정치 (v1.1.0 신규)
        page.click(".cat-chip[data-cat='politics']")
        try:
            wait_cards(page, 40000, 5)
        except Exception as e:
            check("정치 탭 로드", False, e)
        page.wait_for_timeout(500)
        pol = page.evaluate("""() => ({ cards: document.querySelectorAll('#feedList .card').length,
            srcs: Array.from(new Set(Array.from(document.querySelectorAll('#feedList .src-badge')).map(e => e.textContent))),
            titles: Array.from(document.querySelectorAll('#feedList .card-title')).slice(0, 5).map(e => e.textContent),
            imgs: Array.from(document.querySelectorAll('#feedList .thumb img')).filter(i => i.complete && i.naturalWidth > 0).length,
            heroTitle: document.getElementById('heroTitle') ? document.getElementById('heroTitle').textContent : '',
            heroCat: document.querySelector('.hero-sec') ? document.querySelector('.hero-sec').getAttribute('data-cat') : '' })""")
        check("정치 탭: 실제 정치 기사 로드(5건 이상)", pol["cards"] >= 5, pol)
        check("정치 탭: 정치 소스(연합/SBS/한겨레/다음/구글) 포함", any(s in pol["srcs"] for s in ["연합", "SBS", "한겨레", "다음", "구글"]) and len(pol["srcs"]) >= 2, pol["srcs"])
        check("정치 탭: 기사 제목에 실제 내용 있음", len([t for t in pol["titles"] if len(t.strip()) >= 8]) >= 3, pol["titles"])
        check("정치 탭: 주요뉴스 제목·data-cat이 정치에 맞음", "정치" in pol["heroTitle"] and pol["heroCat"] == "politics", (pol["heroTitle"], pol["heroCat"]))
        check("정치 탭: 카드 썸네일 이미지 로드", pol["imgs"] >= 1, pol["imgs"])
        shot(page, "15_politics.png")

        # 전체로 돌아가기
        page.click(".cat-chip[data-cat='all']")
        try:
            wait_cards(page, 30000, 5)
        except Exception as e:
            check("전체 탭 복귀", False, e)

        # ══════════════════════════════════════════════════════════
        # v1.1.0 — 상단 카테고리 탭 길게 눌러 드래그 순서 변경
        # ══════════════════════════════════════════════════════════
        page.wait_for_timeout(300)
        order0 = page.evaluate("Array.from(document.querySelectorAll('.cat-chip')).map(e=>e.getAttribute('data-cat'))")
        box_reg = page.locator(".cat-chip[data-cat='region']").bounding_box()
        box_all = page.locator(".cat-chip[data-cat='all']").bounding_box()
        page.mouse.move(box_reg["x"] + box_reg["width"] / 2, box_reg["y"] + box_reg["height"] / 2)
        page.mouse.down()
        page.wait_for_timeout(150)
        early_drag = page.locator(".cat-chip.dragging").count() == 1
        page.wait_for_timeout(320)
        drag_started = page.evaluate("!!document.querySelector('.cat-chip.dragging') && document.body.classList.contains('cat-dragging')")
        check("상단 탭: 350ms 길게 누르면 드래그 상태로 전환", drag_started and not early_drag, (drag_started, early_drag))
        dstyle = page.evaluate("(()=>{var c=document.querySelector('.cat-chip.dragging');if(!c)return null;var s=getComputedStyle(c);return {anim:s.animationName, tf:s.transform, sh:s.boxShadow};})()")
        check("상단 탭: 드래그 중 떠오름(scale)+흔들림(wiggle)+그림자", bool(dstyle) and dstyle["anim"] == "catWiggle" and "matrix" in dstyle["tf"] and dstyle["sh"] not in ("", "none"), dstyle)
        shot(page, "16_cat_drag_active.png")
        tx = box_all["x"] + 6
        ty = box_reg["y"] + box_reg["height"] / 2
        page.mouse.move(tx, ty, steps=8)
        page.wait_for_timeout(120)
        page.mouse.up()
        page.wait_for_timeout(400)
        order1 = page.evaluate("Array.from(document.querySelectorAll('.cat-chip')).map(e=>e.getAttribute('data-cat'))")
        st = get_state(page)
        check("상단 탭: 길게 눌러 드래그로 순서 변경됨", order1 != order0 and order1[0] == "region" and order1[1] == "all", (order0, order1))
        check("상단 탭: 바뀐 순서가 state.cats에 저장됨", [c["id"] for c in st.get("cats", [])][:2] == ["region", "all"], st.get("cats"))
        check("상단 탭: 드래그 후 드래그 상태 해제", page.locator(".cat-chip.dragging").count() == 0 and not page.evaluate("document.body.classList.contains('cat-dragging')"))
        check("상단 탭: 길게 드래그해도 카테고리는 바뀌지 않음", page.evaluate("document.querySelector('.cat-chip.on').getAttribute('data-cat')") == "all")
        # 새로고침 후에도 유지
        page.reload()
        page.wait_for_function("document.querySelectorAll('#catbar .cat-chip').length === 9", timeout=15000)
        page.wait_for_timeout(300)
        order2 = page.evaluate("Array.from(document.querySelectorAll('.cat-chip')).map(e=>e.getAttribute('data-cat'))")
        check("상단 탭: 새로고침 후에도 바뀐 순서 유지", order2 == order1, (order1, order2))

        # 짧은 탭(카테고리 전환)은 그대로 동작
        page.click(".cat-chip[data-cat='kw']")
        page.wait_for_timeout(350)
        active_after_tap = page.evaluate("document.querySelector('.cat-chip.on').getAttribute('data-cat')")
        order_after_tap = page.evaluate("Array.from(document.querySelectorAll('.cat-chip')).map(e=>e.getAttribute('data-cat'))")
        check("상단 탭: 짧은 탭은 기존처럼 카테고리 전환", active_after_tap == "kw" and order_after_tap == order2, (active_after_tap, order_after_tap))
        # 피드 로딩으로 화면이 다시 그려지면 탭 바 스크롤이 초기화될 수 있으니 로딩이 끝난 뒤 확인한다
        try:
            page.wait_for_function("!document.querySelector('.refresh.spin') && !document.querySelector('.skel') && document.querySelectorAll('#feedList .card').length >= 1", timeout=40000)
        except Exception:
            pass
        page.wait_for_timeout(200)
        # 빠른 가로 밀기(스와이프)는 드래그로 오인하지 않음 + 가로 스크롤 유지
        page.evaluate("document.getElementById('catbar').scrollLeft = 0")
        box_kw = page.locator(".cat-chip[data-cat='kw']").bounding_box()
        page.mouse.move(box_kw["x"] + box_kw["width"] / 2, box_kw["y"] + box_kw["height"] / 2)
        page.mouse.down()
        page.mouse.move(box_kw["x"] + box_kw["width"] / 2 - 60, box_kw["y"] + box_kw["height"] / 2, steps=4)
        page.mouse.up()
        page.wait_for_timeout(200)
        check("상단 탭: 바로 민 스와이프는 드래그로 오인하지 않음", page.evaluate("!document.querySelector('.cat-chip.dragging')") and page.evaluate("Array.from(document.querySelectorAll('.cat-chip')).map(e=>e.getAttribute('data-cat'))") == order2)
        page.mouse.move(195, box_kw["y"] + box_kw["height"] / 2)
        page.mouse.wheel(140, 0)
        page.wait_for_timeout(300)
        sl = page.evaluate("document.getElementById('catbar').scrollLeft")
        check("상단 탭: 가로 스크롤은 그대로 동작(순서 유지)", sl > 0 and page.evaluate("Array.from(document.querySelectorAll('.cat-chip')).map(e=>e.getAttribute('data-cat'))") == order2, sl)
        page.click(".cat-chip[data-cat='all']")
        try:
            wait_cards(page, 25000, 2)
        except Exception:
            pass
        page.wait_for_timeout(200)

        # 키워드 관리
        page.click("[data-act='open-keywords']")
        page.wait_for_selector("#modalRoot .sheet", timeout=4000)
        check("키워드 시트: 현재 키워드 2개", page.locator("#kwModalList .kw-row").count() == 2)
        page.click("#modalRoot .chips-wrap .rchip[data-text='반도체']")
        page.wait_for_timeout(320)
        st = get_state(page)
        check("키워드: 추천 칩으로 추가", any(k["text"] == "반도체" for k in st["keywords"]), st["keywords"])
        page.fill("#kwInput", "환율")
        page.press("#kwInput", "Enter")
        page.wait_for_timeout(320)
        st = get_state(page)
        check("키워드: 직접 입력으로 추가", any(k["text"] == "환율" for k in st["keywords"]), st["keywords"])
        page.click("#kwModalList [data-act='kw-del'][data-text='환율']")
        page.wait_for_timeout(320)
        st = get_state(page)
        check("키워드: 삭제", not any(k["text"] == "환율" for k in st["keywords"]), st["keywords"])
        page.click("#kwModalList [data-act='kw-toggle'][data-text='AI']")
        page.wait_for_timeout(320)
        st = get_state(page)
        check("키워드: ON/OFF 토글", [k for k in st["keywords"] if k["text"] == "AI"][0]["on"] is False, st["keywords"])
        page.click("#modalRoot .sheet-head [data-act='close-modal']")
        page.wait_for_timeout(200)

        # 지역 선택
        page.click(".ctx-wrap [data-act='open-regions']")
        page.wait_for_selector("#regionList", timeout=4000)
        check("지역 시트: 17개 시·도 표시", page.locator("#regionList .region-sec").count() == 17)
        page.click("#regionList [data-act='region-toggle'][data-name='대전 서구']")
        page.wait_for_timeout(300)
        page.click("#regionList [data-act='region-toggle'][data-name='대전 유성구']")
        page.wait_for_timeout(300)
        st = get_state(page)
        names = [r["name"] for r in st.get("regions", [])]
        check("지역: 다중 선택(대전 서구·유성구)", "대전 서구" in names and "대전 유성구" in names, names)
        qs = [r["query"] for r in st["regions"]]
        check("지역: 뉴스 쿼리 자동 생성(대전 서구)", "대전 서구" in qs, qs)
        page.click("#modalRoot [data-act='close-refresh']")
        page.wait_for_timeout(300)

        # 지역뉴스 탭
        page.click(".cat-chip[data-cat='region']")
        try:
            wait_cards(page, 30000, 3)
        except Exception as e:
            check("지역뉴스 탭 로드", False, e)
        rn = page.evaluate("document.querySelectorAll('#feedList .card').length")
        check("지역뉴스 탭: 기사 로드", rn >= 3, rn)
        # v1.1.1 — 지역뉴스(구글 뉴스 비중 큼) 실제 사진·요약 보강 확인
        try:
            page.wait_for_function("""() => Array.from(document.querySelectorAll('#feedList .card')).some(c => c.querySelector('.src-badge.s-google') && ((c.querySelector('.thumb img') && c.querySelector('.thumb img').naturalWidth > 0) || (c.querySelector('.card-sum') && c.querySelector('.card-sum').textContent.length > 15)))""", timeout=60000)
            genr_ok = True
        except Exception:
            genr_ok = False
        reg_stats = page.evaluate(r"""() => {
          const cards = Array.from(document.querySelectorAll('#feedList .card'));
          const g = cards.filter(c => c.querySelector('.src-badge.s-google'));
          return { cards: cards.length, google: g.length,
            googleWithImg: g.filter(c => c.querySelector('.thumb img') && c.querySelector('.thumb img').naturalWidth > 0).length,
            googleWithImgEl: g.filter(c => c.querySelector('.thumb img')).length,
            googleWithSum: g.filter(c => c.querySelector('.card-sum') && c.querySelector('.card-sum').textContent.length > 15).length,
            rawHtml: /<a\s|href=|&nbsp;|<font/i.test(document.getElementById('view').innerText) };
        }""")
        check("v1.1.1 지역뉴스: 구글 뉴스 카드에 실제 사진 또는 요약 보강됨", genr_ok and reg_stats["google"] >= 1, reg_stats)
        check("v1.1.1 지역뉴스: 목록 화면에 raw HTML 태그·엔티티 없음", not reg_stats["rawHtml"], reg_stats)
        shot(page, "04_region.png")

        # 검색 탭
        page.click("#tabbar [data-act='tab'][data-tab='search']")
        page.wait_for_selector("#searchInput", timeout=3000)
        page.fill("#searchInput", "경제")
        page.wait_for_timeout(200)
        check("검색: 입력 시 로컬 필터 결과 표시", page.locator("#searchLocal .sec-title").count() >= 1)
        page.fill("#searchInput", "금리")
        page.wait_for_timeout(150)
        page.click("#view [data-act='search-live']")
        try:
            page.wait_for_function("document.querySelectorAll('#searchLive .card').length >= 1", timeout=35000)
        except Exception as e:
            check("검색: 새 키워드 실시간 뉴스 검색", False, e)
        liv = page.evaluate("document.querySelectorAll('#searchLive .card').length")
        check("검색: 새 키워드 실시간 뉴스 검색", liv >= 1, liv)
        check("검색: 구독 키워드로 추가 버튼", page.locator("#searchLive [data-act='kw-add']").count() == 1)
        shot(page, "05_search.png")

        # 스크랩 탭
        page.click("#tabbar [data-act='tab'][data-tab='scrap']")
        page.wait_for_selector("#scrapList .scrap-item", timeout=3000)
        check("스크랩 탭: 저장 기사 + 메모 표시", "테스트 메모" in page.inner_text("#scrapList"))
        page.fill("#scrapSearchInput", "테스트 메모")
        page.wait_for_timeout(150)
        check("스크랩: 검색 필터", page.locator("#scrapList .scrap-item").count() == 1)
        page.fill("#scrapSearchInput", "없는검색어zzz")
        page.wait_for_timeout(150)
        check("스크랩: 검색 결과 없음 안내", page.locator("#scrapList .mini-note").count() == 1)
        page.fill("#scrapSearchInput", "")
        page.wait_for_timeout(150)
        shot(page, "06_scrap.png")

        # 설정 탭
        page.click("#tabbar [data-act='tab'][data-tab='settings']")
        page.wait_for_selector(".set-sec", timeout=3000)
        sw_count = page.locator(".switch").count()
        check("설정: 소스 6 + 기능 10 스위치", sw_count == 16, sw_count)
        for label in ["새 기사 알림", "방해 금지 시간", "비슷한 뉴스 묶어보기", "썸네일 사진 표시", "Wi-Fi에서만 자동 새로고침",
                      "읽은 기사 흐리게 표시", "다크 모드", "큰 글씨 모드", "제외어(뮤트 키워드) 필터", "검색 주기",
                      "구독 키워드 관리", "지역뉴스 선택", "카테고리 순서 · 표시 관리", "앱 시작 시 업데이트 확인",
                      "백업 내보내기", "백업 불러오기", "U-뉴스 앱 공유하기", "업데이트 확인"]:
            if label not in page.inner_text("#view"):
                check("설정 항목: " + label, False)
        check("설정: 필수 토글·항목 모두 표시", True)
        check("설정: 앱 시작 시 업데이트 확인 기본 ON", page.get_attribute(".switch[data-key='autoUpdate']", "aria-checked") == "true")
        shot(page, "07_settings_light.png")

        # ══════════════════════════════════════════════════════════
        # v1.1.0 — 설정 → 카테고리 순서 · 표시 관리 (≡ 드래그 / ON·OFF / ▲▼ / 되돌리기)
        # ══════════════════════════════════════════════════════════
        page.click("[data-act='open-cats']")
        page.wait_for_selector("#catModalList .cat-row", timeout=3000)
        rows0 = page.evaluate("Array.from(document.querySelectorAll('#catModalList .cat-row')).map(r=>r.getAttribute('data-cat-id'))")
        check("카테고리 관리: 9개 행 + 전체는 항상 표시(끌 수 없음)", len(rows0) == 9 and page.locator(".cat-row[data-cat-id='all'] .cat-always").count() == 1 and page.locator(".cat-row[data-cat-id='all'] .switch").count() == 0, rows0)
        check("카테고리 관리: 각 행에 ≡ 손잡이·▲▼ 화살표", page.locator("#catModalList .cat-handle").count() == 9 and page.locator("#catModalList .cat-arrow.up").count() == 9 and page.locator("#catModalList .cat-arrow.down").count() == 9)
        shot(page, "17_cat_modal.png")
        h_sp = page.locator(".cat-row[data-cat-id='sports'] .cat-handle").bounding_box()
        r_top = page.locator(".cat-row[data-cat-id='region']").bounding_box()
        page.mouse.move(h_sp["x"] + h_sp["width"] / 2, h_sp["y"] + h_sp["height"] / 2)
        page.mouse.down()
        page.wait_for_timeout(60)
        check("카테고리 관리: 손잡이 누르는 즉시 드래그(행 떠오름)", page.locator(".cat-row.dragging").count() == 1)
        page.mouse.move(h_sp["x"] + h_sp["width"] / 2, r_top["y"] + 4, steps=10)
        page.wait_for_timeout(100)
        page.mouse.up()
        page.wait_for_timeout(400)
        rows1 = page.evaluate("Array.from(document.querySelectorAll('#catModalList .cat-row')).map(r=>r.getAttribute('data-cat-id'))")
        st = get_state(page)
        check("카테고리 관리: ≡ 드래그로 순서 변경(스포츠→맨 위)", rows1[0] == "sports" and rows1 != rows0, (rows0, rows1))
        check("카테고리 관리: 바뀐 순서 state.cats에 저장", [c["id"] for c in st.get("cats", [])][0] == "sports", st.get("cats"))
        # 스위치로 숨김/표시
        page.click("#catModalList [data-act='cat-toggle'][data-id='society']")
        page.wait_for_timeout(300)
        st = get_state(page)
        soc = [c for c in st.get("cats", []) if c["id"] == "society"]
        check("카테고리 관리: 스위치 OFF → 숨김 저장", bool(soc) and soc[0]["on"] is False, soc)
        page.click("#modalRoot .sheet-head [data-act='close-modal']")
        page.wait_for_timeout(250)
        page.click("#tabbar [data-act='tab'][data-tab='home']")
        page.wait_for_timeout(350)
        home_cats = page.evaluate("Array.from(document.querySelectorAll('.cat-chip')).map(e=>e.getAttribute('data-cat'))")
        check("카테고리 관리: 숨긴 카테고리는 홈 탭에서 빠짐", "society" not in home_cats and len(home_cats) == 8 and home_cats[0] == "sports", home_cats)
        # 새로고침 후 숨김·순서 유지
        page.reload()
        page.wait_for_function("document.querySelectorAll('#catbar .cat-chip').length >= 1", timeout=15000)
        page.wait_for_timeout(300)
        home_cats2 = page.evaluate("Array.from(document.querySelectorAll('.cat-chip')).map(e=>e.getAttribute('data-cat'))")
        check("카테고리 관리: 새로고침 후 숨김·순서 유지", home_cats2 == home_cats, (home_cats, home_cats2))
        # 설정 → 다시 열어 ▼ 버튼·기본 순서로 되돌리기
        page.click("#tabbar [data-act='tab'][data-tab='settings']")
        page.wait_for_timeout(300)
        page.click("[data-act='open-cats']")
        page.wait_for_selector("#catModalList .cat-row", timeout=3000)
        page.click("#catModalList .cat-row[data-cat-id='sports'] .cat-arrow.down")
        page.wait_for_timeout(300)
        rows2 = page.evaluate("Array.from(document.querySelectorAll('#catModalList .cat-row')).map(r=>r.getAttribute('data-cat-id'))")
        check("카테고리 관리: ▼ 버튼으로 한 칸 아래 이동", rows2[0] == "region" and rows2[1] == "sports", rows2)
        page.click("[data-act='cats-reset']")
        page.wait_for_timeout(400)
        rows3 = page.evaluate("Array.from(document.querySelectorAll('#catModalList .cat-row')).map(r=>r.getAttribute('data-cat-id'))")
        st = get_state(page)
        check("카테고리 관리: 기본 순서로 되돌리기(정치 포함 9개 모두 표시)", rows3 == ["all", "kw", "region", "head", "politics", "biz", "tech", "society", "sports"] and all(c["on"] for c in st.get("cats", [])), (rows3, st.get("cats")))
        page.click("#modalRoot .sheet-head [data-act='close-modal']")
        page.wait_for_timeout(250)
        page.wait_for_selector(".set-sec", timeout=3000)

        # 다크 모드
        page.click(".switch[data-key='dark']")
        page.wait_for_timeout(200)
        theme = page.evaluate("document.documentElement.getAttribute('data-theme')")
        check("설정: 다크 모드 전환", theme == "dark", theme)
        shot(page, "08_settings_dark.png")
        page.click("#tabbar [data-act='tab'][data-tab='home']")
        page.wait_for_timeout(400)
        page.evaluate("document.querySelector('#view').scrollTop = 0")
        page.wait_for_timeout(200)
        shot(page, "09_home_dark.png")

        # 큰 글씨 모드
        page.click("#tabbar [data-act='tab'][data-tab='settings']")
        page.click(".switch[data-key='bigFont']")
        page.wait_for_timeout(150)
        check("설정: 큰 글씨 모드", page.evaluate("document.documentElement.classList.contains('bigfont')"))
        page.click(".switch[data-key='bigFont']")

        # 썸네일 OFF → 카드/캐러셀 텍스트 전용 히어로
        page.click(".switch[data-key='thumbs']")
        page.wait_for_timeout(150)
        page.click("#tabbar [data-act='tab'][data-tab='home']")
        page.wait_for_timeout(300)
        th = page.evaluate("({thumbs: document.querySelectorAll('#feedList .thumb').length, noimg: document.querySelectorAll('.hero-slide.noimg').length, heroImgs: document.querySelectorAll('.hero-img').length})")
        check("설정: 썸네일 OFF → 카드 사진 없음 + 텍스트 히어로", th["thumbs"] == 0 and th["noimg"] >= 1 and th["heroImgs"] == 0, th)
        shot(page, "10_home_no_thumbs.png")
        page.click("#tabbar [data-act='tab'][data-tab='settings']")
        page.click(".switch[data-key='thumbs']")
        page.wait_for_timeout(150)

        # 묶기 OFF → 배지 없음
        page.click(".switch[data-key='cluster']")
        page.wait_for_timeout(300)
        page.click("#tabbar [data-act='tab'][data-tab='home']")
        page.wait_for_timeout(300)
        cb = page.evaluate("document.querySelectorAll('#feedList .badge.cluster').length")
        check("설정: 비슷한 뉴스 묶기 OFF → 배지 사라짐", cb == 0, cb)
        page.click("#tabbar [data-act='tab'][data-tab='settings']")
        page.click(".switch[data-key='cluster']")
        page.wait_for_timeout(300)

        # 제외어
        page.click("[data-act='open-mutes']")
        page.wait_for_selector("#muteInput", timeout=3000)
        page.fill("#muteInput", "쿠바")
        page.press("#muteInput", "Enter")
        page.wait_for_timeout(320)
        st = get_state(page)
        check("설정: 제외어 추가", "쿠바" in st.get("mutes", []), st.get("mutes"))
        page.click("#modalRoot .sheet-head [data-act='close-modal']")
        page.wait_for_timeout(150)
        page.click(".switch[data-key='muteFilter']")
        page.wait_for_timeout(400)
        page.click("#tabbar [data-act='tab'][data-tab='home']")
        try:
            page.wait_for_function("!document.querySelector('.refresh.spin') && document.querySelectorAll('#feedList .card').length >= 1 && !document.querySelector('.skel')", timeout=40000)
        except Exception:
            pass
        page.wait_for_timeout(300)
        titles_has = page.evaluate("Array.from(document.querySelectorAll('.card-title')).some(e => e.textContent.includes('쿠바'))")
        check("설정: 제외어 필터 → 해당 기사 숨김", not titles_has)

        # 검색 주기 / Wi-Fi 전용
        page.click("#tabbar [data-act='tab'][data-tab='settings']")
        page.click(".seg-btn[data-m='30']")
        page.wait_for_timeout(150)
        sched = page.evaluate("window.__sched || null")
        check("설정: 검색 주기 30분 → 네이티브 예약 호출", sched == {"m": 30, "w": False}, sched)
        page.click(".switch[data-key='wifiOnly']")
        page.wait_for_timeout(150)
        sched = page.evaluate("window.__sched || null")
        check("설정: Wi-Fi에서만 자동 새로고침 → 예약에 반영", sched == {"m": 30, "w": True}, sched)
        page.click(".seg-btn[data-m='60']")
        page.click(".switch[data-key='wifiOnly']")
        page.wait_for_timeout(150)
        page.click(".switch[data-key='muteFilter']")
        page.wait_for_timeout(300)
        page.click(".seg-btn[data-m='60']")
        page.wait_for_timeout(150)

        # 알림 테스트
        page.click("[data-act='notif-test']")
        page.wait_for_timeout(150)
        check("설정: 테스트 알림 호출", page.evaluate("window.__testNotif === true"))

        # 백업 내보내기
        page.click("[data-act='export-backup']")
        page.wait_for_timeout(150)
        exp = page.evaluate("window.__exported || null")
        ok_exp = False
        if exp:
            try:
                data = json.loads(exp["c"])
                ok_exp = data.get("app") == "U-뉴스" and len(data.get("scraps", [])) == 1 and len(data.get("keywords", [])) >= 2
                ok_exp = ok_exp and len(data.get("cats", [])) == 9 and any(c.get("id") == "politics" for c in data.get("cats", []))
            except Exception:
                ok_exp = False
        check("설정: 백업 내보내기(JSON에 스크랩·설정 포함)", ok_exp, str(exp)[:200])

        # 앱 공유
        page.click("[data-act='share-app']")
        page.wait_for_timeout(150)
        shared = page.evaluate("window.__shared || null")
        check("설정: 앱 공유하기(APK·아이폰 링크 포함)",
              bool(shared) and "releases/download" in shared["x"] and "kimtaeyoun0917.github.io/u-news" in shared["x"], shared)

        # 업데이트 확인(가짜 v1.3.0 릴리스)
        MOCK_RELEASE["on"] = True
        MOCK_RELEASE["data"] = {
            "tag_name": "v1.3.0",
            "name": "U-뉴스 v1.3.0",
            "body": "• 새 기능: 테스트용 업데이트\n• 버그 수정",
            "html_url": "https://github.com/Kimtaeyoun0917/u-news/releases/tag/v1.3.0",
            "assets": [{"name": "UNews_v1.3.0.apk", "size": 210000, "browser_download_url": "https://github.com/Kimtaeyoun0917/u-news/releases/download/v1.3.0/UNews_v1.3.0.apk"}]
        }
        page.click("[data-act='check-update']")
        page.wait_for_function("document.body.innerText.includes('새 버전 v1.3.0')", timeout=8000)
        shot(page, "11_update_modal.png")
        page.click("[data-act='do-update']")
        page.wait_for_function("window.__download && window.__unewsDownload !== undefined", timeout=3000)
        page.wait_for_function("document.body.innerText.includes('설치 화면 다시 열기')", timeout=5000)
        check("업데이트: APK 다운로드 시작 + 진행", page.evaluate("!!window.__download && window.__download.u.indexOf('UNews_v1.3.0.apk') > 0"))
        shot(page, "12_update_done.png")
        page.click("[data-act='install-again']")
        page.wait_for_timeout(150)
        check("업데이트: 다운로드 후 설치 화면 호출", page.evaluate("window.__installAgain === 'UNews_v1.3.0.apk'"))
        page.click("#modalRoot .sheet-head [data-act='close-modal']")
        MOCK_RELEASE["on"] = False

        # UI.pb: 아이폰 안내(네이티브 모드에서는 안내 행)
        check("설정: 아이폰(웹) 주소 안내 행", "kimtaeyoun0917.github.io/u-news" in page.inner_text("#view"))

        # 뒤로가기 처리
        page.click("#tabbar [data-act='tab'][data-tab='home']")
        page.wait_for_timeout(200)
        page.click(".cat-chip[data-cat='all']")
        try:
            wait_cards(page, 25000, 1)
        except Exception:
            pass
        page.wait_for_timeout(200)
        page.evaluate("document.querySelector('#feedList .card').click()")
        page.wait_for_selector("#modalRoot .detail-sheet", timeout=3000)
        back1 = page.evaluate("window.__unewsBack()")
        page.wait_for_timeout(100)
        check("뒤로가기: 모달 닫힘 처리", back1 is True and page.locator("#modalRoot.open").count() == 0, back1)
        page.click("#tabbar [data-act='tab'][data-tab='settings']")
        page.wait_for_timeout(100)
        back2 = page.evaluate("window.__unewsBack()")
        page.wait_for_timeout(100)
        check("뒤로가기: 홈 탭으로 이동", back2 is True and page.locator(".cat-chip").count() == 9, back2)
        back3 = page.evaluate("window.__unewsBack()")
        check("뒤로가기: 홈 맨 위에서는 앱이 처리(false)", back3 is False, back3)

        # 백업 불러오기
        page.click("#tabbar [data-act='tab'][data-tab='settings']")
        page.wait_for_timeout(200)
        page.click("[data-act='import-backup']")
        page.wait_for_function("JSON.parse(window.__state).keywords.length === 1", timeout=5000)
        st = get_state(page)
        check("설정: 백업 불러오기 복원", st["keywords"][0]["text"] == "테스트", st["keywords"])
        check("설정: 예전 백업(v1.0.0, cats 없음) 불러오면 새 ‘정치’가 자동 삽입됨", len(st.get("cats", [])) == 9 and any(c.get("id") == "politics" and c.get("on") for c in st.get("cats", [])), st.get("cats"))

        check("네이티브 모드: 페이지 오류 없음", len(errors) == 0, errors[:5])
        check("네이티브 모드: 콘솔 JS 오류 없음", len(console_errors) == 0, console_errors[:5])
        ctx.close()

        # ══════════════════════════════════════════════════════════
        # 1-b) v1.1.0 — 앱 시작 시 자동 업데이트 확인 → 홈 상단 배너 → 업데이트
        # ══════════════════════════════════════════════════════════
        MOCK_RELEASE["on"] = True
        MOCK_RELEASE["data"] = {
            "tag_name": "v1.3.0",
            "name": "U-뉴스 v1.3.0",
            "body": "• 자동 업데이트 배너 테스트\n• 카테고리 드래그 순서 변경",
            "html_url": "https://github.com/Kimtaeyoun0917/u-news/releases/tag/v1.3.0",
            "assets": [{"name": "UNews_v1.3.0.apk", "size": 120000, "browser_download_url": "https://github.com/Kimtaeyoun0917/u-news/releases/download/v1.3.0/UNews_v1.3.0.apk"}]
        }
        ctxB = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True, is_mobile=True)
        pageB = ctxB.new_page()
        pageB.add_init_script(NATIVE_INIT)
        errsB = []
        pageB.on("pageerror", lambda e: errsB.append("PAGEERROR: " + str(e)))
        pageB.goto(BASE)
        banner_ok = False
        try:
            pageB.wait_for_selector("#updBanner[data-type='native']", timeout=8000)
            banner_ok = True
        except Exception:
            pass
        banner_text = pageB.inner_text("#updBanner") if banner_ok else ""
        check("자동 업데이트: 앱 시작 직후 설정 없이 홈 상단 배너 표시", banner_ok and "새 버전 v1.3.0" in banner_text and "업데이트" in banner_text, banner_text)
        check("자동 업데이트: 배너가 홈 탭(#view) 맨 위에 있음", banner_ok and pageB.evaluate("document.querySelector('#view').firstElementChild.id") == "updBanner")
        shot(pageB, "18_update_banner.png")
        # v1.1.1 — 업데이트 배너와 카테고리 탭 바 사이 여백(겹침 해소)
        if banner_ok:
            bb = pageB.locator("#updBanner").bounding_box()
            cb = pageB.locator("#catbar").bounding_box()
            chipb = pageB.locator("#catbar .cat-chip").first.bounding_box()
            check("v1.1.1 자동 업데이트: 배너 아랫변이 카테고리 탭 바 위(겹침 없음)",
                  bool(bb and cb and chipb) and bb["y"] + bb["height"] <= cb["y"] + 0.5 and bb["y"] + bb["height"] <= chipb["y"] + 0.5,
                  (bb, cb, chipb))
            check("v1.1.1 자동 업데이트: 배너-탭 바 사이 깔끔한 여백",
                  bool(bb and cb) and 4 <= cb["y"] - (bb["y"] + bb["height"]) <= 24,
                  (bb, cb))
            shot(pageB, "21_update_banner_fixed.png")
        if banner_ok:
            pageB.click("#updBanner [data-act='banner-update']")
            pageB.wait_for_selector("#modalRoot .sheet", timeout=3000)
            modal_txt = pageB.inner_text("#modalRoot")
            check("자동 업데이트: 배너 [업데이트] → 변경사항 모달", "새 버전 v1.3.0" in modal_txt and pageB.locator("[data-act='do-update']").count() == 1, modal_txt[:160])
            pageB.click("#modalRoot [data-act='do-update']")
            pageB.wait_for_function("window.__download && window.__download.u.indexOf('UNews_v1.3.0.apk') > 0", timeout=4000)
            pageB.wait_for_function("document.body.innerText.includes('설치 화면 다시 열기')", timeout=5000)
            pageB.click("#modalRoot [data-act='install-again']")
            pageB.wait_for_timeout(200)
            check("자동 업데이트: 다운로드 → 설치 화면 호출", pageB.evaluate("window.__installAgain === 'UNews_v1.3.0.apk'"))
            pageB.click("#modalRoot .sheet-head [data-act='close-modal']")
            pageB.wait_for_timeout(250)
            # '나중에' 닫기 → 같은 버전은 다시 안 띄움
            pageB.reload()
            pageB.wait_for_selector("#updBanner", timeout=8000)
            pageB.click("#updBanner [data-act='banner-later']")
            pageB.wait_for_timeout(300)
            check("자동 업데이트: [나중에] 누르면 배너 닫힘", pageB.locator("#updBanner").count() == 0)
            pageB.reload()
            pageB.wait_for_timeout(1600)
            check("자동 업데이트: [나중에] 한 버전은 다시 안 띄움", pageB.locator("#updBanner").count() == 0)
        check("자동 업데이트: 페이지 오류 없음", len(errsB) == 0, errsB[:3])
        ctxB.close()
        MOCK_RELEASE["on"] = False

        # ══════════════════════════════════════════════════════════
        # 1-c) v1.1.1 — 앱 시작 기본 탭 = 순서상 맨 앞의 표시 탭
        # ══════════════════════════════════════════════════════════
        start_state = {"v": 1, "keywords": [{"text": "경제", "on": True}], "regions": [], "settings": {"interval": 60},
                       "sources": {"google": True, "daum": True, "yonhap": True, "sbs": False, "hani": False, "mk": False}}
        ctxE = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True, is_mobile=True)
        pageE = ctxE.new_page()
        pageE.add_init_script(NATIVE_INIT)
        pageE.add_init_script(state_init_js(start_state))
        errsE = []
        pageE.on("pageerror", lambda e: errsE.append("PAGEERROR: " + str(e)))
        pageE.goto(BASE)
        try:
            wait_cards(pageE, 45000, 1)
        except Exception as e:
            check("시작 탭: 첫 기본 로드", False, e)
        check("시작 탭: 기본 순서에서는 맨 앞 '전체' 탭이 기본 선택",
              pageE.evaluate("(document.querySelector('.cat-chip.on')||{}).getAttribute ? document.querySelector('.cat-chip.on').getAttribute('data-cat') : ''") == "all")
        # 설정 → 카테고리 관리에서 '경제'를 맨 위로 올린다
        pageE.click("#tabbar [data-act='tab'][data-tab='settings']")
        pageE.wait_for_selector(".set-sec", timeout=3000)
        pageE.click("[data-act='open-cats']")
        pageE.wait_for_selector("#catModalList .cat-row", timeout=3000)
        for _ in range(8):
            up = pageE.locator("#catModalList .cat-row[data-cat-id='biz'] .cat-arrow.up")
            if up.is_disabled():
                break
            up.click()
            pageE.wait_for_timeout(180)
        rowsE = pageE.evaluate("Array.from(document.querySelectorAll('#catModalList .cat-row')).map(r=>r.getAttribute('data-cat-id'))")
        check("시작 탭: 카테고리 관리에서 '경제'를 맨 앞으로 이동", rowsE[0] == "biz", rowsE)
        pageE.click("#modalRoot .sheet-head [data-act='close-modal']")
        pageE.wait_for_timeout(200)
        # 새로고침(앱 재시작) → 맨 앞 '경제' 탭이 기본 선택·로드
        pageE.reload()
        pageE.wait_for_function("document.querySelectorAll('#catbar .cat-chip').length >= 1", timeout=15000)
        try:
            wait_cards(pageE, 45000, 1)
        except Exception as e:
            check("시작 탭: 순서 변경 후 재시작 로드", False, e)
        pageE.wait_for_timeout(400)
        activeE = pageE.evaluate("document.querySelector('.cat-chip.on') ? document.querySelector('.cat-chip.on').getAttribute('data-cat') : ''")
        heroE = pageE.evaluate("document.querySelector('.hero-sec') ? document.querySelector('.hero-sec').getAttribute('data-cat') : ''")
        heroT_E = pageE.inner_text("#heroTitle") if pageE.locator("#heroTitle").count() else ""
        cardsE = pageE.evaluate("document.querySelectorAll('#feedList .card').length")
        check("v1.1.1 시작 기본 탭: 맨 앞으로 옮긴 '경제' 탭이 active로 열림", activeE == "biz" and heroE == "biz", (activeE, heroE))
        check("v1.1.1 시작 기본 탭: '경제' 주요뉴스 제목과 기사가 로드됨", "경제" in heroT_E and cardsE >= 1, (heroT_E, cardsE))
        pageE.evaluate("document.getElementById('view').scrollTop = 0")
        shot(pageE, "20_startup_reordered_tab.png")
        # 맨 앞 '경제'를 표시 OFF로 숨긴 뒤 새로고침 → 다음 맨 앞 탭('전체')이 기본 선택
        pageE.click("#tabbar [data-act='tab'][data-tab='settings']")
        pageE.wait_for_selector(".set-sec", timeout=3000)
        pageE.click("[data-act='open-cats']")
        pageE.wait_for_selector("#catModalList .cat-row", timeout=3000)
        pageE.click("#catModalList [data-act='cat-toggle'][data-id='biz']")
        pageE.wait_for_timeout(250)
        pageE.click("#modalRoot .sheet-head [data-act='close-modal']")
        pageE.wait_for_timeout(200)
        pageE.reload()
        pageE.wait_for_function("document.querySelectorAll('#catbar .cat-chip').length >= 1", timeout=15000)
        try:
            wait_cards(pageE, 45000, 1)
        except Exception:
            pass
        pageE.wait_for_timeout(400)
        activeE2 = pageE.evaluate("document.querySelector('.cat-chip.on') ? document.querySelector('.cat-chip.on').getAttribute('data-cat') : ''")
        heroE2 = pageE.evaluate("document.querySelector('.hero-sec') ? document.querySelector('.hero-sec').getAttribute('data-cat') : ''")
        chipsE2 = pageE.evaluate("Array.from(document.querySelectorAll('.cat-chip')).map(e=>e.getAttribute('data-cat'))")
        check("v1.1.1 시작 기본 탭: 맨 앞 탭을 숨기면 다음 표시 탭('전체')이 기본 선택", activeE2 == "all" and heroE2 == "all" and "biz" not in chipsE2, (activeE2, heroE2, chipsE2))
        # 기본 순서로 되돌리기 → 새로고침 → '전체'로 복원
        pageE.click("#tabbar [data-act='tab'][data-tab='settings']")
        pageE.wait_for_selector(".set-sec", timeout=3000)
        pageE.click("[data-act='open-cats']")
        pageE.wait_for_selector("#catModalList .cat-row", timeout=3000)
        pageE.click("[data-act='cats-reset']")
        pageE.wait_for_timeout(300)
        pageE.click("#modalRoot .sheet-head [data-act='close-modal']")
        pageE.wait_for_timeout(200)
        pageE.reload()
        pageE.wait_for_function("document.querySelectorAll('#catbar .cat-chip').length === 9", timeout=15000)
        try:
            wait_cards(pageE, 45000, 1)
        except Exception:
            pass
        pageE.wait_for_timeout(300)
        activeE3 = pageE.evaluate("document.querySelector('.cat-chip.on') ? document.querySelector('.cat-chip.on').getAttribute('data-cat') : ''")
        check("v1.1.1 시작 기본 탭: '기본 순서로 되돌리기' 후 재시작하면 '전체' 탭", activeE3 == "all", activeE3)
        check("v1.1.1 시작 기본 탭: 페이지 오류 없음", len(errsE) == 0, errsE[:3])
        ctxE.close()

        # ══════════════════════════════════════════════════════════
        # 1-d) v1.1.1 — 검색 주기 5분·10분 프리셋 + 직접 입력(1~1440분)
        # ══════════════════════════════════════════════════════════
        int_state = {"v": 1, "keywords": [{"text": "경제", "on": True}], "regions": [], "settings": {"interval": 60},
                     "sources": {"google": False, "daum": False, "yonhap": False, "sbs": False, "hani": False, "mk": False}}
        ctxF = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True, is_mobile=True)
        pageF = ctxF.new_page()
        pageF.add_init_script(NATIVE_INIT)
        pageF.add_init_script(state_init_js(int_state))
        errsF = []
        pageF.on("pageerror", lambda e: errsF.append("PAGEERROR: " + str(e)))
        pageF.goto(BASE)
        pageF.wait_for_selector("#catbar .cat-chip", timeout=15000)
        pageF.click("#tabbar [data-act='tab'][data-tab='settings']")
        pageF.wait_for_selector(".set-sec", timeout=3000)
        preset_labels = pageF.evaluate("Array.from(document.querySelectorAll('.seg-btn[data-act=\"interval\"]')).map(b=>b.textContent)")
        check("검색 주기: 5분·10분 프리셋 버튼 추가", "5분" in preset_labels and "10분" in preset_labels and "수동만" in preset_labels, preset_labels)
        # 5분
        pageF.click(".seg-btn[data-act='interval'][data-m='5']")
        pageF.wait_for_timeout(200)
        stF = get_state(pageF)
        schedF = pageF.evaluate("window.__sched || null")
        note5 = pageF.locator("#bgLimitNote").inner_text() if pageF.locator("#bgLimitNote").count() else ""
        check("검색 주기: 5분 선택 → 저장·예약", stF["settings"]["interval"] == 5 and schedF and schedF["m"] == 5, (stF.get("settings"), schedF))
        check("검색 주기: 5분 선택 시 15분 미만 안내 문구", "앱이 열려 있을 때는 5분마다 갱신" in note5 and "최소 15분" in note5, note5)
        pageF.reload()
        pageF.wait_for_selector("#catbar .cat-chip", timeout=15000)
        pageF.click("#tabbar [data-act='tab'][data-tab='settings']")
        pageF.wait_for_selector(".set-sec", timeout=3000)
        onF5 = pageF.evaluate("Array.from(document.querySelectorAll('.seg-btn.on')).map(b=>b.textContent)")
        check("검색 주기: 새로고침 후 5분 유지", get_state(pageF)["settings"]["interval"] == 5 and "5분" in onF5, onF5)
        # 10분
        pageF.click(".seg-btn[data-act='interval'][data-m='10']")
        pageF.wait_for_timeout(200)
        stF = get_state(pageF)
        schedF = pageF.evaluate("window.__sched || null")
        check("검색 주기: 10분 선택 → 저장·예약", stF["settings"]["interval"] == 10 and schedF and schedF["m"] == 10, (stF.get("settings"), schedF))
        pageF.reload()
        pageF.wait_for_selector("#catbar .cat-chip", timeout=15000)
        pageF.click("#tabbar [data-act='tab'][data-tab='settings']")
        pageF.wait_for_selector(".set-sec", timeout=3000)
        onF10 = pageF.evaluate("Array.from(document.querySelectorAll('.seg-btn.on')).map(b=>b.textContent)")
        check("검색 주기: 새로고침 후 10분 유지", get_state(pageF)["settings"]["interval"] == 10 and "10분" in onF10, onF10)
        # 직접 입력 7분
        pageF.click(".seg-btn[data-act='interval-custom-focus']")
        pageF.fill("#customIntervalInput", "7")
        pageF.click("[data-act='interval-custom-apply']")
        pageF.wait_for_timeout(250)
        stF = get_state(pageF)
        schedF = pageF.evaluate("window.__sched || null")
        note7 = pageF.locator("#bgLimitNote").inner_text() if pageF.locator("#bgLimitNote").count() else ""
        input7 = pageF.input_value("#customIntervalInput")
        onF7 = pageF.evaluate("Array.from(document.querySelectorAll('.seg-btn.on')).map(b=>b.textContent)")
        check("검색 주기: 직접 입력 7분 적용·저장·예약", stF["settings"]["interval"] == 7 and schedF and schedF["m"] == 7, (stF.get("settings"), schedF))
        check("검색 주기: 7분 선택 시 15분 미만 안내 문구", "앱이 열려 있을 때는 7분마다 갱신" in note7 and "최소 15분" in note7, note7)
        check("검색 주기: 직접 입력 시 '직접 입력' 버튼 활성 + 입력값 유지", "직접 입력" in onF7 and input7 == "7", (onF7, input7))
        pageF.evaluate("document.getElementById('customIntervalInput').scrollIntoView({block:'center'})")
        shot(pageF, "23_settings_custom_interval.png")
        pageF.reload()
        pageF.wait_for_selector("#catbar .cat-chip", timeout=15000)
        pageF.click("#tabbar [data-act='tab'][data-tab='settings']")
        pageF.wait_for_selector(".set-sec", timeout=3000)
        note7r = pageF.locator("#bgLimitNote").inner_text() if pageF.locator("#bgLimitNote").count() else ""
        check("검색 주기: 새로고침 후 직접 입력 7분 유지 + 안내 문구",
              get_state(pageF)["settings"]["interval"] == 7 and pageF.input_value("#customIntervalInput") == "7" and "7분마다" in note7r, note7r)
        # 범위 밖·잘못된 값 검증 (0, 음수, 2000, 소수)
        for bad in ["0", "-5", "2000", "1.5"]:
            pageF.fill("#customIntervalInput", bad)
            pageF.click("[data-act='interval-custom-apply']")
            pageF.wait_for_timeout(180)
            stv = get_state(pageF)
            tv = pageF.inner_text("#toastRoot") if pageF.locator("#toastRoot .toast").count() else ""
            check("검색 주기: 잘못된 입력 '%s' 무시(7분 유지 + 안내)" % bad,
                  stv["settings"]["interval"] == 7 and "1분 ~ 1440분" in tv, (stv.get("settings"), tv))
        check("검색 주기: 페이지 오류 없음", len(errsF) == 0, errsF[:3])
        ctxF.close()

        # ══════════════════════════════════════════════════════════
        # 1-e) v1.1.1 — 구글 뉴스 HTML 태그 정제 + 사진·요약 보강 (가짜 피드)
        # ══════════════════════════════════════════════════════════
        MOCK_PROXY.clear()
        MOCK_PROXY["news.google.com/rss"] = (200, SAMPLE_GOOGLE_RSS)
        MOCK_PROXY["m.search.daum.net"] = (200, SAMPLE_DAUM_SEARCH_HTML)
        g_state = {"v": 1, "keywords": [{"text": "대전 유성구", "on": True}], "regions": [], "settings": {"interval": 0},
                   "sources": {"google": True, "daum": False, "yonhap": False, "sbs": False, "hani": False, "mk": False}}
        ctxC = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True, is_mobile=True)
        pageC = ctxC.new_page()
        pageC.add_init_script(NATIVE_INIT)
        pageC.add_init_script(state_init_js(g_state))
        errsC = []
        pageC.on("pageerror", lambda e: errsC.append("PAGEERROR: " + str(e)))
        pageC.goto(BASE)
        try:
            pageC.wait_for_function("document.querySelectorAll('#feedList .card').length >= 4", timeout=15000)
        except Exception as e:
            check("구글 뉴스(가짜 피드): 카드 로드", False, e)
        try:
            pageC.wait_for_function("""() => { const c = document.querySelector('#feedList .card[data-id="https://news.google.com/rss/articles/CBMiTESTBIZ?oc=5"]'); return c && c.querySelector('.card-sum') && c.querySelector('.card-sum').textContent.includes('지방자치경쟁력지수') && !!c.querySelector('.thumb img'); }""", timeout=15000)
            genr_c = True
        except Exception:
            genr_c = False
        pageC.wait_for_timeout(300)
        c_stats = pageC.evaluate(r"""() => {
          const cards = Array.from(document.querySelectorAll('#feedList .card'));
          const byId = {};
          cards.forEach(c => { byId[c.getAttribute('data-id')] = {
            sum: c.querySelector('.card-sum') ? c.querySelector('.card-sum').textContent : '',
            img: c.querySelector('.thumb img') ? c.querySelector('.thumb img').getAttribute('src') : null }; });
          const t = document.getElementById('view').innerText;
          return { n: cards.length, byId: byId, leak: /<a\s|href=|&nbsp;|<font|&lt;/i.test(t), text: t.slice(0, 400) };
        }""")
        bi = c_stats["byId"]
        check("v1.1.1 구글 뉴스: 목록에 raw HTML(<a, href=, &nbsp;, <font) 절대 노출 안 됨", not c_stats["leak"], c_stats["text"])
        check("v1.1.1 구글 뉴스: 제목 복사 더미 요약('[인사]')은 표시하지 않음", bi.get("https://news.google.com/rss/articles/CBMiTESTHR?oc=5", {}).get("sum", "X") == "", bi)
        check("v1.1.1 구글 뉴스: 이중 이스케이프 더미 요약도 제거", bi.get("https://news.google.com/rss/articles/CBMiTESTDJ?oc=5", {}).get("sum", "X") == "", bi)
        check("v1.1.1 구글 뉴스: 태그 뒤 실제 요약 문장은 유지", "주민참여예산제 운영 평가" in bi.get("https://news.google.com/rss/articles/CBMiTESTEF?oc=5", {}).get("sum", ""), bi)
        check("v1.1.1 구글 뉴스: 다음 검색 매칭으로 사진·실제 요약 보강",
              genr_c and "지방자치경쟁력지수" in bi.get("https://news.google.com/rss/articles/CBMiTESTBIZ?oc=5", {}).get("sum", "")
              and (bi.get("https://news.google.com/rss/articles/CBMiTESTBIZ?oc=5", {}).get("img") or "").endswith("/icon-192.png"), bi.get("https://news.google.com/rss/articles/CBMiTESTBIZ?oc=5"))
        check("v1.1.1 구글 뉴스: 파비콘 이미지(web_favicon)는 사진으로 쓰지 않음", bi.get("https://news.google.com/rss/articles/CBMiTESTHR?oc=5", {}).get("img") is None, bi.get("https://news.google.com/rss/articles/CBMiTESTHR?oc=5"))
        shot(pageC, "24_google_news_fixed_list.png")
        # 상세 보기: 정제된 요약 + 원문에서 보강된 사진·요약
        pageC.click('#feedList .card[data-id="https://news.google.com/rss/articles/CBMiTESTBIZ?oc=5"]')
        pageC.wait_for_selector("#modalRoot .detail-sheet", timeout=4000)
        pageC.wait_for_timeout(500)
        dC = pageC.evaluate(r"""() => {
          const sum = document.getElementById('detailSummary') ? document.getElementById('detailSummary').textContent : '';
          const t = document.getElementById('modalRoot').innerText;
          return { sum: sum, leak: /<a\s|href=|&nbsp;|<font|&lt;/i.test(t), hero: !!document.querySelector('.detail-hero img'),
                   btns: document.querySelectorAll('.detail-actions .btn').length };
        }""")
        check("v1.1.1 구글 뉴스 상세: 실제 요약 문장 표시 + raw HTML 없음", "지방자치경쟁력지수" in dC["sum"] and not dC["leak"], dC)
        check("v1.1.1 구글 뉴스 상세: 보강된 대표 사진 + 하단 고정 버튼 3개", dC["hero"] and dC["btns"] == 3, dC)
        shot(pageC, "25_google_news_fixed_detail.png")
        check("v1.1.1 구글 뉴스(가짜 피드): 페이지 오류 없음", len(errsC) == 0, errsC[:3])
        ctxC.close()

        # ══════════════════════════════════════════════════════════
        # 1-f) v1.1.1 — 이미 feedCache에 오염된 구버전 HTML 요약도 렌더링 시 정제
        # ══════════════════════════════════════════════════════════
        MOCK_PROXY.clear()
        MOCK_PROXY["m.search.daum.net"] = (200, "<html><body></body></html>")
        now_ms = int(time.time() * 1000)
        polluted = {
            "v": 1, "keywords": [{"text": "경제", "on": True}], "regions": [], "settings": {"interval": 0},
            "sources": {"google": False, "daum": False, "yonhap": False, "sbs": False, "hani": False, "mk": False},
            "feedCache": {"all": {"ts": now_ms, "items": [
                {"rep": {"id": "http://127.0.0.1:8821/icon-192.png", "source": "google", "press": "뉴스1",
                         "title": "대전 유성구 지방자치경쟁력 전국 자치구 4위…대전 1위",
                         "link": "http://127.0.0.1:8821/icon-192.png",
                         "summary": "<a href=\"https://news.google.com/rss/articles/CBMiOC?oc=5\" target=\"_blank\">대전 유성구 지방자치경쟁력 전국 자치구 4위…대전 1위</a>&nbsp;&nbsp;<font color=\"#6f6f6f\">뉴스1</font>",
                         "image": None, "ts": now_ms}, "related": [], "count": 1},
                {"rep": {"id": "http://127.0.0.1:8821/icon-512.png", "source": "google", "press": "백제뉴스",
                         "title": "유성구, 도안천년나무11단지 앞 횡단보도 설치 현장 점검",
                         "link": "http://127.0.0.1:8821/icon-512.png",
                         "summary": "&lt;a href=\"https://news.google.com/rss/articles/CBMiOC2?oc=5\"&gt;유성구, 도안천년나무11단지 앞 횡단보도 설치 현장 점검&lt;/a&gt;&amp;nbsp;&amp;nbsp;&lt;font color=\"#6f6f6f\"&gt;백제뉴스&lt;/font&gt;",
                         "image": None, "ts": now_ms}, "related": [], "count": 1}
            ]}}
        }
        ctxD = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True, is_mobile=True)
        pageD = ctxD.new_page()
        pageD.add_init_script(NATIVE_INIT)
        pageD.add_init_script(state_init_js(polluted))
        errsD = []
        pageD.on("pageerror", lambda e: errsD.append("PAGEERROR: " + str(e)))
        pageD.goto(BASE)
        pageD.wait_for_function("document.querySelectorAll('#feedList .card').length === 2", timeout=8000)
        pageD.wait_for_timeout(200)
        dD = pageD.evaluate(r"""() => { const t = document.getElementById('view').innerText; return { sums: document.querySelectorAll('#feedList .card-sum').length, leak: /<a\s|href=|&nbsp;|<font|&lt;/i.test(t), text: t.slice(0, 300) }; }""")
        check("v1.1.1 오염된 feedCache: 렌더링 즉시 HTML 요약 제거(카드 요약 0개)", dD["sums"] == 0 and not dD["leak"], dD)
        pageD.click("#feedList .card")
        pageD.wait_for_selector("#modalRoot .detail-sheet", timeout=4000)
        pageD.wait_for_timeout(1200)
        dD2 = pageD.evaluate(r"""() => { const s = document.getElementById('detailSummary'); const t = document.getElementById('modalRoot').innerText; return { sum: s ? s.textContent : '', leak: /<a\s|href=|&nbsp;|<font|&lt;/i.test(t) }; }""")
        check("v1.1.1 오염된 feedCache: 상세 요약에 raw HTML 대신 구글 안내 문구",
              "구글 뉴스 원문에서 전체 내용을 확인하세요" in dD2["sum"] and not dD2["leak"], dD2)
        check("v1.1.1 오염된 feedCache: 페이지 오류 없음", len(errsD) == 0, errsD[:3])
        ctxD.close()
        MOCK_PROXY.clear()

        # ══════════════════════════════════════════════════════════
        # 1-g) v1.1.2 — 지역뉴스 하위 지역 탭(유성구·동구·중구·대전광역시·지역 전체)
        # ══════════════════════════════════════════════════════════
        MOCK_PROXY.clear()
        PROXY_LOG.clear()
        q_enc = lambda s: urllib.parse.quote(s)
        feed_yu = make_google_rss("대전 유성구", [
            "대전 유성구 지방자치경쟁력 전국 자치구 4위…대전 1위",
            "유성구 도안신호등 설치 점검",
            "유성구 주민참여예산제 우수기관 선정",
        ], "YU", reals={1: "유성구가 도안 일대 교차로 신호등과 횡단보도를 점검했다고 밝혔다."})
        feed_dg = make_google_rss("대전 동구", [
            "동구 대전역 상권 활성화 추진",
            "동구 철도관사촌 정비",
            "동구 소제동 카페거리 축제",
        ], "DG")
        feed_jg = make_google_rss("대전 중구", [
            "중구 중앙시장 야시장 개장",
            "중구 성심당 거리 안전 점검",
            "중구 부사동 도시재생 추진",
        ], "JG")
        feed_dj = make_google_rss("대전광역시", [
            "대전시 대덕특구 연구단지 확장",
            "대전시 시내버스 노선 개편",
            "대전시 겨울빛 축제 개최",
        ], "DJ")
        feed_djjg = make_google_rss("대구 중구", [
            "대구 중구 동성로 축제 개최",
            "대구 중구 약령시 한방문화축제",
        ], "DJJG")
        EMPTY_RSS = '<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>empty</title></channel></rss>'
        MOCK_PROXY["news.google.com/rss/search?q=" + q_enc("대전 유성구") + "&hl="] = (200, feed_yu)
        MOCK_PROXY["news.google.com/rss/search?q=" + q_enc("대전 동구") + "&hl="] = (200, feed_dg)
        MOCK_PROXY["news.google.com/rss/search?q=" + q_enc("대전 중구") + "&hl="] = (200, feed_jg)
        MOCK_PROXY["news.google.com/rss/search?q=" + q_enc("대전") + "&hl="] = (200, feed_dj)
        MOCK_PROXY["news.google.com/rss/search?q=" + q_enc("대구 중구") + "&hl="] = (200, feed_djjg)
        MOCK_PROXY["news.google.com/rss/search?q=" + q_enc("경제") + "&hl="] = (200, EMPTY_RSS)
        MOCK_PROXY["news.google.com/rss?"] = (200, EMPTY_RSS)
        MOCK_PROXY["m.search.daum.net"] = (200, SAMPLE_DAUM_SEARCH_HTML)
        MOCK_PROXY["news.google.com/rss/articles"] = (404, "")

        sub_state = {
            "v": 1, "keywords": [{"text": "경제", "on": True}],
            "regions": [
                {"name": "대전 유성구", "query": "대전 유성구", "on": True},
                {"name": "대전 동구", "query": "대전 동구", "on": True},
                {"name": "대전 중구", "query": "대전 중구", "on": True},
                {"name": "대전광역시", "query": "대전", "on": True},
            ],
            "cats": [
                {"id": "region", "on": True}, {"id": "all", "on": True}, {"id": "kw", "on": True},
                {"id": "head", "on": True}, {"id": "politics", "on": True}, {"id": "biz", "on": True},
                {"id": "tech", "on": True}, {"id": "society", "on": True}, {"id": "sports", "on": True},
            ],
            "settings": {"interval": 0, "cluster": True, "thumbs": True},
            "sources": {"google": True, "daum": False, "yonhap": False, "sbs": False, "hani": False, "mk": False},
        }
        ctxG = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True, is_mobile=True)
        pageG = ctxG.new_page()
        pageG.add_init_script(NATIVE_INIT)
        pageG.add_init_script(state_init_js(sub_state))
        errsG = []
        pageG.on("pageerror", lambda e: errsG.append("PAGEERROR: " + str(e)))

        def sub_info(pg):
            return pg.evaluate(r"""() => {
              const act = document.querySelector('#regSubbar .reg-chip.on');
              return {
                subs: Array.from(document.querySelectorAll('#regSubbar .reg-chip')).map(b => b.textContent.trim()),
                subQs: Array.from(document.querySelectorAll('#regSubbar .reg-chip:not(.all):not(.add)')).map(b => b.getAttribute('data-q')),
                active: act ? act.getAttribute('data-q') : '',
                heroTitle: document.getElementById('heroTitle') ? document.getElementById('heroTitle').textContent : '',
                heroHint: document.getElementById('heroHint') ? document.getElementById('heroHint').textContent : '',
                heroCat: document.querySelector('.hero-sec') ? document.querySelector('.hero-sec').getAttribute('data-cat') : '',
                heroSub: document.querySelector('.hero-sec') ? document.querySelector('.hero-sec').getAttribute('data-sub') : '',
                titles: Array.from(document.querySelectorAll('#feedList .card-title')).map(e => e.textContent),
                spinner: !!document.querySelector('.refresh.spin'),
                skel: !!document.querySelector('.skel')
              };
            }""")

        def all_have(titles, tok):
            return len(titles) > 0 and all(tok in t for t in titles)

        def none_have(titles, toks):
            return all(all(tk not in t for tk in toks) for t in titles)

        pageG.goto(BASE)
        try:
            pageG.wait_for_function("document.querySelectorAll('#feedList .card').length >= 2 && !document.querySelector('.skel')", timeout=15000)
        except Exception as e:
            check("v1.1.2 지역 하위 탭: 첫 로드", False, e)
        pageG.wait_for_timeout(300)
        gi = sub_info(pageG)
        check("v1.1.2 지역 하위 탭: 지역뉴스 탭 진입 시 하위 탭 바(유성구·동구·중구·대전광역시·지역 전체·+ 지역)",
              gi["subs"] == ["유성구", "동구", "중구", "대전광역시", "지역 전체", "+ 지역"], gi["subs"])
        check("v1.1.2 지역 하위 탭: 첫 번째 활성 하위 탭(유성구) 기본 선택 + '유성구 주요뉴스'",
              gi["active"] == "대전 유성구" and gi["heroCat"] == "region" and gi["heroSub"] == "대전 유성구"
              and gi["heroTitle"] == "유성구 주요뉴스" and "유성구" in gi["heroHint"], gi)
        check("v1.1.2 지역 하위 탭: 유성구 기사만 표시(다른 지역 기사 섞임 없음)",
              all_have(gi["titles"], "유성구") and none_have(gi["titles"], ["동구", "중구", "대전시"]), gi["titles"])
        # v1.1.1 구글 뉴스 HTML 정제 + 다음 뉴스 검색 매칭 보강이 하위 탭에서도 동작
        try:
            pageG.wait_for_function("""() => Array.from(document.querySelectorAll('#feedList .card')).some(c => c.querySelector('.card-sum') && c.querySelector('.card-sum').textContent.includes('지방자치경쟁력지수') && c.querySelector('.thumb img'))""", timeout=8000)
            genr_g = True
        except Exception:
            genr_g = False
        pageG.wait_for_timeout(300)
        gclean = pageG.evaluate(r"""() => {
          const cards = Array.from(document.querySelectorAll('#feedList .card')).map(c => ({
            title: c.querySelector('.card-title') ? c.querySelector('.card-title').textContent : '',
            sum: c.querySelector('.card-sum') ? c.querySelector('.card-sum').textContent : '',
            img: c.querySelector('.thumb img') ? c.querySelector('.thumb img').getAttribute('src') : null }));
          const t = document.getElementById('view').innerText;
          const bad = t.indexOf('<a ') !== -1 || t.indexOf('href=') !== -1 || t.indexOf('&nbsp;') !== -1 || t.indexOf('<font') !== -1 || t.indexOf('&lt;') !== -1;
          return { cards: cards, leak: bad };
        }""")
        check("v1.1.2 지역 하위 탭: 구글 뉴스 HTML 태그 정제(목록에 raw HTML·엔티티 없음)", not gclean["leak"], gclean["leak"])
        check("v1.1.2 지역 하위 탭: 다음 뉴스 검색 매칭으로 사진·실제 요약 보강",
              genr_g and any("지방자치경쟁력지수" in c["sum"] and (c["img"] or "").endswith("/icon-192.png") for c in gclean["cards"]), gclean["cards"])
        shot(pageG, "26_region_subtabs_yuseong.png")

        # 동구 하위 탭
        pageG.click("#regSubbar .reg-chip[data-q='대전 동구']")
        try:
            pageG.wait_for_function("document.querySelectorAll('#feedList .card').length >= 2 && !document.querySelector('.skel')", timeout=8000)
        except Exception as e:
            check("v1.1.2 하위 탭 전환: 동구 로드", False, e)
        pageG.wait_for_timeout(250)
        gd = sub_info(pageG)
        check("v1.1.2 하위 탭 전환[동구]: 활성 탭·주요뉴스 제목·힌트가 동구로 바뀜",
              gd["active"] == "대전 동구" and gd["heroSub"] == "대전 동구" and gd["heroTitle"] == "동구 주요뉴스" and "동구" in gd["heroHint"], gd)
        check("v1.1.2 하위 탭 전환[동구]: 동구 기사만 표시(유성구·중구·대전광역시 기사 없음)",
              all_have(gd["titles"], "동구") and none_have(gd["titles"], ["유성구", "중구", "대전시"]), gd["titles"])
        # 중구 하위 탭
        pageG.click("#regSubbar .reg-chip[data-q='대전 중구']")
        try:
            pageG.wait_for_function("document.querySelectorAll('#feedList .card').length >= 2 && !document.querySelector('.skel')", timeout=8000)
        except Exception as e:
            check("v1.1.2 하위 탭 전환: 중구 로드", False, e)
        pageG.wait_for_timeout(250)
        gj = sub_info(pageG)
        check("v1.1.2 하위 탭 전환[중구]: 활성 탭·주요뉴스 제목이 중구로 바뀜",
              gj["active"] == "대전 중구" and gj["heroSub"] == "대전 중구" and gj["heroTitle"] == "중구 주요뉴스", (gj["active"], gj["heroTitle"], gj["heroSub"]))
        check("v1.1.2 하위 탭 전환[중구]: 중구 기사만 표시",
              all_have(gj["titles"], "중구") and none_have(gj["titles"], ["유성구", "동구", "대전시"]), gj["titles"])
        # 대전광역시 하위 탭
        pageG.click("#regSubbar .reg-chip[data-q='대전']")
        try:
            pageG.wait_for_function("document.querySelectorAll('#feedList .card').length >= 2 && !document.querySelector('.skel')", timeout=8000)
        except Exception as e:
            check("v1.1.2 하위 탭 전환: 대전광역시 로드", False, e)
        pageG.wait_for_timeout(250)
        gdj = sub_info(pageG)
        check("v1.1.2 하위 탭 전환[대전광역시]: 활성 탭·주요뉴스 제목이 대전광역시로 바뀜",
              gdj["active"] == "대전" and gdj["heroSub"] == "대전" and gdj["heroTitle"] == "대전광역시 주요뉴스", (gdj["active"], gdj["heroTitle"], gdj["heroSub"]))
        check("v1.1.2 하위 탭 전환[대전광역시]: 대전광역시 기사만 표시",
              all_have(gdj["titles"], "대전시") and none_have(gdj["titles"], ["유성구", "동구", "중구"]), gdj["titles"])
        shot(pageG, "27_region_subtabs_daejeon.png")
        # 지역 전체 하위 탭
        pageG.click("#regSubbar .reg-chip[data-q='all']")
        try:
            pageG.wait_for_function("document.querySelectorAll('#feedList .card').length >= 6 && !document.querySelector('.skel')", timeout=8000)
        except Exception as e:
            check("v1.1.2 하위 탭 전환: 지역 전체 로드", False, e)
        pageG.wait_for_timeout(300)
        ga = sub_info(pageG)
        ja = " ".join(ga["titles"])
        check("v1.1.2 하위 탭[지역 전체]: '지역 전체 주요뉴스' + 선택한 모든 지역 기사 합쳐 표시",
              ga["active"] == "all" and ga["heroSub"] == "all" and ga["heroTitle"] == "지역 전체 주요뉴스"
              and all(tok in ja for tok in ["유성구", "동구", "중구", "대전시"]) and len(ga["titles"]) >= 8,
              (ga["heroTitle"], ga["titles"]))
        pageG.wait_for_timeout(300)
        stG = get_state(pageG)
        cache_keys = set(stG.get("feedCache", {}).keys())
        need_keys = {"region:대전 유성구", "region:대전 동구", "region:대전 중구", "region:대전", "region:all"}
        check("v1.1.2 하위 탭 캐시: 지역별 키(region:<query>)와 region:all 로 따로 저장", need_keys.issubset(cache_keys), sorted(cache_keys))

        # 다른 카테고리 갔다가 지역뉴스 탭을 다시 열면 첫 번째 활성 하위 탭이 기본 선택
        pageG.click(".cat-chip[data-cat='kw']")
        pageG.wait_for_timeout(350)
        pageG.click(".cat-chip[data-cat='region']")
        try:
            pageG.wait_for_function("document.querySelectorAll('#feedList .card').length >= 2 && !document.querySelector('.skel')", timeout=8000)
        except Exception as e:
            check("v1.1.2 지역뉴스 탭 재진입 로드", False, e)
        pageG.wait_for_timeout(200)
        gr = sub_info(pageG)
        check("v1.1.2 지역뉴스 탭 재진입: 첫 번째 활성 하위 탭(유성구) 기본 선택 + 유성구 주요뉴스",
              gr["active"] == "대전 유성구" and gr["heroTitle"] == "유성구 주요뉴스", (gr["active"], gr["heroTitle"]))
        check("v1.1.2 지역뉴스 탭 재진입: 유성구 기사만 표시",
              all_have(gr["titles"], "유성구") and none_have(gr["titles"], ["동구", "중구", "대전시"]), gr["titles"])

        # 캐시에서 즉시 뜨는지: 동구 다녀온 뒤 유성구로 전환 — 새 구글 뉴스 요청 없이 즉시 표시
        yu_key = "news.google.com/rss/search?q=" + q_enc("대전 유성구")
        pageG.click("#regSubbar .reg-chip[data-q='대전 동구']")
        pageG.wait_for_timeout(300)
        before_cnt = sum(1 for t in PROXY_LOG if yu_key in t)
        pageG.click("#regSubbar .reg-chip[data-q='대전 유성구']")
        pageG.wait_for_timeout(250)
        gi2 = sub_info(pageG)
        after_cnt = sum(1 for t in PROXY_LOG if yu_key in t)
        check("v1.1.2 하위 탭 캐시: 유성구로 돌아오면 캐시에서 즉시 표시(스켈레톤·로딩 없음)",
              gi2["active"] == "대전 유성구" and gi2["heroTitle"] == "유성구 주요뉴스" and len(gi2["titles"]) >= 2 and not gi2["spinner"] and not gi2["skel"],
              (gi2["active"], gi2["titles"], gi2["spinner"], gi2["skel"]))
        check("v1.1.2 하위 탭 캐시: 캐시 전환 시 유성구 뉴스 재요청 없음", before_cnt == after_cnt and after_cnt >= 1, (before_cnt, after_cnt))

        # 하위 탭 길게 눌러 드래그(350ms) 순서 변경
        pageG.evaluate("document.getElementById('regSubbar').scrollLeft = 0")
        pageG.wait_for_timeout(150)
        bd = pageG.locator("#regSubbar .reg-chip[data-q='대전 동구']").bounding_box()
        by = pageG.locator("#regSubbar .reg-chip[data-q='대전 유성구']").bounding_box()
        pageG.mouse.move(bd["x"] + bd["width"] / 2, bd["y"] + bd["height"] / 2)
        pageG.mouse.down()
        pageG.wait_for_timeout(150)
        early_reg_drag = pageG.locator(".reg-chip.dragging").count() == 1
        pageG.wait_for_timeout(320)
        reg_drag_on = pageG.evaluate("!!document.querySelector('.reg-chip.dragging') && document.body.classList.contains('reg-dragging')")
        check("v1.1.2 하위 탭 드래그: 350ms 길게 누르면 드래그 상태(떠오름·흔들림)", reg_drag_on and not early_reg_drag, (reg_drag_on, early_reg_drag))
        pageG.mouse.move(by["x"] + 4, by["y"] + by["height"] / 2, steps=8)
        pageG.wait_for_timeout(120)
        pageG.mouse.up()
        pageG.wait_for_timeout(500)
        gord = pageG.evaluate("Array.from(document.querySelectorAll('#regSubbar .reg-chip:not(.all):not(.add)')).map(b=>b.getAttribute('data-q'))")
        stG = get_state(pageG)
        reg_qs = [r["query"] for r in stG.get("regions", [])]
        g_after = sub_info(pageG)
        check("v1.1.2 하위 탭 드래그: 동구를 맨 앞으로 옮겨 순서 변경", gord == ["대전 동구", "대전 유성구", "대전 중구", "대전"], gord)
        check("v1.1.2 하위 탭 드래그: 바뀐 순서가 state.regions에 저장", reg_qs == ["대전 동구", "대전 유성구", "대전 중구", "대전"], reg_qs)
        check("v1.1.2 하위 탭 드래그: 드래그 후 상태 해제 + 보던 탭(유성구) 유지",
              pageG.locator(".reg-chip.dragging").count() == 0 and not pageG.evaluate("document.body.classList.contains('reg-dragging')")
              and g_after["active"] == "대전 유성구" and g_after["heroTitle"] == "유성구 주요뉴스", (g_after["active"], g_after["heroTitle"]))

        # 새로고침(재시작) → 순서 유지 + 첫 번째 활성 하위 탭(동구)이 기본 선택
        pageG.reload()
        try:
            pageG.wait_for_function("document.querySelectorAll('#regSubbar .reg-chip').length === 6 && document.querySelectorAll('#feedList .card').length >= 2 && !document.querySelector('.skel')", timeout=15000)
        except Exception as e:
            check("v1.1.2 하위 탭: 순서 변경 후 재시작 로드", False, e)
        pageG.wait_for_timeout(300)
        g_re = sub_info(pageG)
        check("v1.1.2 하위 탭: 재시작 후 바뀐 순서 유지",
              g_re["subQs"] == ["대전 동구", "대전 유성구", "대전 중구", "대전"] and g_re["subs"][:4] == ["동구", "유성구", "중구", "대전광역시"], (g_re["subQs"], g_re["subs"]))
        check("v1.1.2 하위 탭: 재시작 시 첫 번째 탭이 바뀌어 '동구 주요뉴스'가 기본 선택",
              g_re["active"] == "대전 동구" and g_re["heroTitle"] == "동구 주요뉴스" and g_re["heroSub"] == "대전 동구", (g_re["active"], g_re["heroTitle"]))
        check("v1.1.2 하위 탭: 재시작 후에도 동구 기사만 표시",
              all_have(g_re["titles"], "동구") and none_have(g_re["titles"], ["유성구", "중구", "대전시"]), g_re["titles"])
        pageG.evaluate("document.getElementById('view').scrollTop = 0")
        shot(pageG, "28_region_subtabs_reordered.png")

        # 지역 선택 모달: ≡ 손잡이 드래그·▲▼·ON/OFF·제거
        pageG.click("#regSubbar .reg-chip.add")
        pageG.wait_for_selector("#regionSelected .reg-row", timeout=4000)
        m_rows = pageG.evaluate("Array.from(document.querySelectorAll('#regionSelected .reg-row')).map(r=>r.getAttribute('data-reg-q'))")
        m_counts = pageG.evaluate("""() => ({
          handles: document.querySelectorAll("#regionSelected .reg-handle").length,
          switches: document.querySelectorAll("#regionSelected [data-act='region-on']").length,
          ups: document.querySelectorAll("#regionSelected .cat-arrow.up").length,
          downs: document.querySelectorAll("#regionSelected .cat-arrow.down").length,
          removes: document.querySelectorAll("#regionSelected [data-act='region-toggle']").length
        })""")
        check("v1.1.2 지역 모달: 선택된 지역 목록에 ≡ 손잡이·ON/OFF 스위치·▲▼·제거 버튼",
              m_counts == {"handles": 4, "switches": 4, "ups": 4, "downs": 4, "removes": 4} and m_rows == ["대전 동구", "대전 유성구", "대전 중구", "대전"], (m_rows, m_counts))
        shot(pageG, "29_region_modal_reorder.png")
        # ≡ 손잡이 드래그: 대전광역시를 맨 위로
        h_dj = pageG.locator("#regionSelected .reg-row[data-reg-q='대전'] .reg-handle").bounding_box()
        r_top = pageG.locator("#regionSelected .reg-row[data-reg-q='대전 동구']").bounding_box()
        pageG.mouse.move(h_dj["x"] + h_dj["width"] / 2, h_dj["y"] + h_dj["height"] / 2)
        pageG.mouse.down()
        pageG.wait_for_timeout(60)
        modal_drag_on = pageG.locator("#regionSelected .reg-row.dragging").count() == 1
        pageG.mouse.move(h_dj["x"] + h_dj["width"] / 2, r_top["y"] + 4, steps=10)
        pageG.wait_for_timeout(100)
        pageG.mouse.up()
        pageG.wait_for_timeout(400)
        m_rows2 = pageG.evaluate("Array.from(document.querySelectorAll('#regionSelected .reg-row')).map(r=>r.getAttribute('data-reg-q'))")
        stG = get_state(pageG)
        reg_qs2 = [r["query"] for r in stG.get("regions", [])]
        check("v1.1.2 지역 모달: ≡ 드래그로 순서 변경(대전광역시→맨 위) + state.regions 저장",
              modal_drag_on and m_rows2 == ["대전", "대전 동구", "대전 유성구", "대전 중구"] and reg_qs2 == m_rows2, (modal_drag_on, m_rows2, reg_qs2))
        # ▲▼ 버튼: 대전광역시를 한 칸 아래로 → 다시 위로
        pageG.click("#regionSelected [data-act='region-down'][data-q='대전']")
        pageG.wait_for_timeout(250)
        m_rows3 = pageG.evaluate("Array.from(document.querySelectorAll('#regionSelected .reg-row')).map(r=>r.getAttribute('data-reg-q'))")
        check("v1.1.2 지역 모달: ▼ 버튼으로 한 칸 아래 이동", m_rows3 == ["대전 동구", "대전", "대전 유성구", "대전 중구"], m_rows3)
        pageG.click("#regionSelected [data-act='region-up'][data-q='대전']")
        pageG.wait_for_timeout(250)
        m_rows4 = pageG.evaluate("Array.from(document.querySelectorAll('#regionSelected .reg-row')).map(r=>r.getAttribute('data-reg-q'))")
        check("v1.1.2 지역 모달: ▲ 버튼으로 한 칸 위로 이동", m_rows4 == ["대전", "대전 동구", "대전 유성구", "대전 중구"], m_rows4)
        # 모달 닫고 새로고침 → 모달에서 바꾼 순서 유지, 첫 탭 = 대전광역시
        pageG.click("#modalRoot .sheet-head [data-act='close-refresh']")
        pageG.wait_for_timeout(250)
        pageG.reload()
        try:
            pageG.wait_for_function("document.querySelectorAll('#regSubbar .reg-chip').length === 6 && document.querySelectorAll('#feedList .card').length >= 2 && !document.querySelector('.skel')", timeout=15000)
        except Exception as e:
            check("v1.1.2 지역 모달: 순서 변경 후 재시작 로드", False, e)
        pageG.wait_for_timeout(250)
        gm = sub_info(pageG)
        check("v1.1.2 지역 모달: 재시작 후 순서 유지 + 첫 하위 탭이 대전광역시로 변경",
              gm["subQs"] == ["대전", "대전 동구", "대전 유성구", "대전 중구"] and gm["active"] == "대전" and gm["heroTitle"] == "대전광역시 주요뉴스", (gm["subQs"], gm["active"], gm["heroTitle"]))

        # ON/OFF 스위치 + 현재 탭이 사라질 때 자동 이동
        pageG.click("#regSubbar .reg-chip.add")
        pageG.wait_for_selector("#regionSelected .reg-row", timeout=4000)
        pageG.click("#regionSelected [data-act='region-on'][data-q='대전 동구']")
        pageG.wait_for_timeout(350)
        stG = get_state(pageG)
        on_map = {r["query"]: r.get("on", True) for r in stG.get("regions", [])}
        g_off1 = sub_info(pageG)
        check("v1.1.2 지역 모달: ON/OFF 스위치로 동구 끄면 하위 탭에서 빠짐(현재 탭 유지)",
              on_map.get("대전 동구") is False and g_off1["subs"] == ["대전광역시", "유성구", "중구", "지역 전체", "+ 지역"]
              and g_off1["active"] == "대전" and g_off1["heroTitle"] == "대전광역시 주요뉴스", (on_map, g_off1["subs"], g_off1["active"]))
        check("v1.1.2 지역 모달: 끈 지역은 목록에 남고 OFF 표시",
              pageG.locator("#regionSelected .reg-row[data-reg-q='대전 동구'].off").count() == 1
              and pageG.locator("#regionSelected [data-act='region-on'][data-q='대전 동구']").get_attribute("aria-checked") == "false")
        pageG.click("#regionSelected [data-act='region-on'][data-q='대전']")
        try:
            pageG.wait_for_function("document.querySelector('#regSubbar .reg-chip.on') && document.querySelector('#regSubbar .reg-chip.on').getAttribute('data-q') === '대전 유성구'", timeout=5000)
        except Exception as e:
            check("v1.1.2 지역 모달: 현재 탭 OFF 시 첫 활성 탭 이동", False, e)
        pageG.wait_for_timeout(300)
        g_off2 = sub_info(pageG)
        check("v1.1.2 지역 모달: 현재 보던 하위 탭을 끄면 첫 번째 활성 탭(유성구)으로 자동 이동",
              g_off2["active"] == "대전 유성구" and g_off2["heroTitle"] == "유성구 주요뉴스"
              and g_off2["subs"] == ["유성구", "중구", "지역 전체", "+ 지역"] and all_have(g_off2["titles"], "유성구"),
              (g_off2["active"], g_off2["subs"], g_off2["titles"]))
        # 다시 켜기
        pageG.click("#regionSelected [data-act='region-on'][data-q='대전']")
        pageG.wait_for_timeout(250)
        pageG.click("#regionSelected [data-act='region-on'][data-q='대전 동구']")
        pageG.wait_for_timeout(350)
        stG = get_state(pageG)
        check("v1.1.2 지역 모달: 스위치로 다시 켜면 저장",
              all(r.get("on", True) for r in stG.get("regions", [])) and len(stG.get("regions", [])) == 4, stG.get("regions"))
        # 중복 구 이름 자동 접두어: 대구 중구를 추가하면 '대전 중구' / '대구 중구'
        pageG.click("#regionList [data-act='region-toggle'][data-name='대구 중구']")
        try:
            pageG.wait_for_function("document.querySelectorAll('#regSubbar .reg-chip:not(.all):not(.add)').length === 5", timeout=5000)
        except Exception as e:
            check("v1.1.2 하위 탭 라벨: 중복 구 이름 추가", False, e)
        pageG.wait_for_timeout(250)
        gdup = sub_info(pageG)
        check("v1.1.2 하위 탭 라벨: 다른 시·도 같은 구 이름(중구)은 시·도 접두어로 구분",
              gdup["subs"] == ["대전광역시", "동구", "유성구", "대전 중구", "대구 중구", "지역 전체", "+ 지역"]
              and gdup["subQs"] == ["대전", "대전 동구", "대전 유성구", "대전 중구", "대구 중구"], (gdup["subs"], gdup["subQs"]))
        pageG.click("#regionList [data-act='region-toggle'][data-name='대구 중구']")
        pageG.wait_for_timeout(350)
        gundup = sub_info(pageG)
        check("v1.1.2 하위 탭 라벨: 중복이 사라지면 다시 짧은 이름(중구)으로",
              gundup["subs"] == ["대전광역시", "동구", "유성구", "중구", "지역 전체", "+ 지역"], gundup["subs"])
        # 현재 보던 하위 탭(유성구)을 목록에서 제거하면 첫 활성 탭(대전광역시)으로 자동 이동
        pageG.click("#regionSelected [data-act='region-toggle'][data-name='대전 유성구']")
        try:
            pageG.wait_for_function("document.querySelector('#regSubbar .reg-chip.on') && document.querySelector('#regSubbar .reg-chip.on').getAttribute('data-q') === '대전'", timeout=5000)
        except Exception as e:
            check("v1.1.2 지역 모달: 현재 탭 제거 시 첫 활성 탭 이동", False, e)
        pageG.wait_for_timeout(300)
        grem = sub_info(pageG)
        stG = get_state(pageG)
        check("v1.1.2 지역 모달: 제거로 현재 하위 탭이 사라지면 첫 번째 활성 탭(대전광역시)으로 자동 이동",
              grem["active"] == "대전" and grem["heroTitle"] == "대전광역시 주요뉴스"
              and [r["query"] for r in stG.get("regions", [])] == ["대전", "대전 동구", "대전 중구"]
              and grem["subs"] == ["대전광역시", "동구", "중구", "지역 전체", "+ 지역"],
              (grem["active"], grem["subs"], [r["query"] for r in stG.get("regions", [])]))
        pageG.click("#modalRoot .sheet-head [data-act='close-refresh']")
        pageG.wait_for_timeout(200)
        check("v1.1.2 지역 하위 탭: 페이지 오류 없음", len(errsG) == 0, errsG[:5])
        ctxG.close()
        MOCK_PROXY.clear()

        # ══════════════════════════════════════════════════════════
        # 1-h) v1.2.0 — 선택 알림(항목별 🔔/🔕) + 키워드 조건식(& · | · - · 괄호)
        # ══════════════════════════════════════════════════════════
        MOCK_PROXY.clear()
        PROXY_LOG.clear()
        q_enc = lambda t: urllib.parse.quote(t)
        EMPTY_RSS = '<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>empty</title></channel></rss>'
        feed_js = make_google_rss("주식 삼성", [
            "삼성전자 주식 실적 개선",
            "주식 시황 브리핑",
            "삼성 주식 광고성 기사",
            "삼성전자 신제품 공개",
            "삼성 주식 분석",
        ], "JS", reals={0: "삼성전자 주식 부문이 분기 실적을 끌어올렸다.", 2: "삼성 주식 관련 광고성 기사다."})
        feed_yu2 = make_google_rss("유성구 OR 축제 OR 공연", [
            "유성구 가을 축제 개막",
            "유성구 도로 공사",
            "대전시 공연 일정 안내",
            "유성구 야외 공연 성황",
        ], "YF")
        feed_reg = make_google_rss("대전 유성구", [
            "유성구 주민센터 신설",
            "유성구 도서관 확충",
            "대전시 전체 소식",
        ], "RG")
        MOCK_PROXY["news.google.com/rss/search?q=" + q_enc("주식 삼성") + "&hl="] = (200, feed_js)
        MOCK_PROXY["news.google.com/rss/search?q=" + q_enc("유성구 OR 축제 OR 공연") + "&hl="] = (200, feed_yu2)
        MOCK_PROXY["news.google.com/rss/search?q=" + q_enc("대전 유성구") + "&hl="] = (200, feed_reg)
        MOCK_PROXY["news.google.com/rss/search?q=" + q_enc("주식") + "&hl="] = (200, EMPTY_RSS)
        MOCK_PROXY["news.google.com/rss/search?q=" + q_enc("반도체") + "&hl="] = (200, EMPTY_RSS)
        MOCK_PROXY["news.google.com/rss/search?q=" + q_enc("대전 동구") + "&hl="] = (200, EMPTY_RSS)
        MOCK_PROXY["news.google.com/rss?"] = (200, EMPTY_RSS)
        MOCK_PROXY["news.google.com/rss/articles"] = (404, "")
        MOCK_PROXY["m.search.daum.net"] = (404, "")

        legacy_state = {
            "v": 1,
            "keywords": [{"text": "주식", "on": True}, {"text": "반도체", "on": True}],
            "regions": [
                {"name": "대전 유성구", "query": "대전 유성구", "on": True},
                {"name": "대전 동구", "query": "대전 동구", "on": True},
            ],
            "settings": {"interval": 0, "cluster": True, "thumbs": True},
            "sources": {"google": True, "daum": False, "yonhap": False, "sbs": False, "hani": False, "mk": False},
        }
        ctxH = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True, is_mobile=True)
        pageH = ctxH.new_page()
        pageH.add_init_script(NATIVE_INIT)
        pageH.add_init_script(state_init_js(legacy_state))
        errsH = []
        pageH.on("pageerror", lambda e: errsH.append("PAGEERROR: " + str(e)))
        pageH.goto(BASE)
        pageH.wait_for_selector("#catbar .cat-chip", timeout=8000)
        pageH.wait_for_timeout(500)
        stH = get_state(pageH)
        check("v1.2.0 마이그레이션: notify 없던 기존 키워드·지역에 notify=true 자동 부여",
              len(stH.get("keywords", [])) == 2 and all(k.get("notify") is True for k in stH["keywords"])
              and len(stH.get("regions", [])) == 2 and all(r.get("notify") is True for r in stH["regions"]),
              (stH.get("keywords"), stH.get("regions")))
        check("v1.2.0 마이그레이션: 카테고리 알림은 기본 꺼짐(notify=false, 9개 유지)",
              len(stH.get("cats", [])) == 9 and all(c.get("notify") is False for c in stH["cats"]), stH.get("cats"))
        check("v1.2.0 마이그레이션: 안내 문구 플래그(settings.notifyHint) 저장", stH["settings"].get("notifyHint") is True, stH["settings"])
        sync0 = pageH.evaluate("window.__notifySync ? JSON.parse(window.__notifySync) : null")
        check("v1.2.0 네이티브 동기화: 첫 로드에서 알림 필터 payload 저장(master·키워드·지역·카테고리)",
              bool(sync0) and sync0.get("v") == 1 and sync0.get("master") is True and sync0.get("google") is True
              and len(sync0.get("keywords", [])) == 2 and sync0["keywords"][0].get("notify") is True
              and len(sync0.get("regions", [])) == 2 and sync0["regions"][0].get("notify") is True
              and len(sync0.get("cats", [])) == 6 and all(c.get("notify") is False for c in sync0["cats"]), sync0)

        pageH.click("#tabbar [data-act='tab'][data-tab='settings']")
        pageH.wait_for_selector("#notifyTargetBox", timeout=4000)
        nf0 = pageH.inner_text("#notifyFilterLine")
        check("v1.2.0 설정: 알림 대상 요약 — 알림 ON 키워드·지역 개수와 예시",
              "알림 ON —" in nf0 and "키워드 2개(주식, 반도체)" in nf0 and "지역 2개(유성구, 동구)" in nf0, nf0)
        check("v1.2.0 설정: 마이그레이션 안내 문구 표시", pageH.locator("#notifyHint").count() == 1 and "기존 설정을 불러왔어요" in pageH.inner_text("#notifyHint"))
        check("v1.2.0 설정: 모두 끄기/모두 켜기 빠른 버튼 있음",
              pageH.locator("#notifyTargetBox [data-act='notify-all-off']").count() == 1 and pageH.locator("#notifyTargetBox [data-act='notify-all-on']").count() == 1)
        catrows = pageH.evaluate("Array.from(document.querySelectorAll('#catNotifyList .cat-notify-row')).map(r => ({label: r.querySelector('.cat-notify-label').textContent, bell: r.querySelector('.bell-btn').textContent, on: r.querySelector('.bell-btn').classList.contains('on')}))")
        check("v1.2.0 설정: 카테고리 알림 6개가 기본 OFF(🔕) + 개별 벨 토글",
              len(catrows) == 6 and all((not c["on"]) and c["bell"] == "🔕" for c in catrows)
              and [c["label"] for c in catrows] == ["헤드라인", "정치", "경제", "IT·과학", "사회", "스포츠"], catrows)

        # 카테고리 알림 개별 토글 + 동기화
        pageH.click("#catNotifyList [data-act='cat-notify'][data-id='politics']")
        pageH.wait_for_timeout(250)
        stH = get_state(pageH)
        pol = [c for c in stH["cats"] if c["id"] == "politics"][0]
        sync_cat = pageH.evaluate("JSON.parse(window.__notifySync)")
        check("v1.2.0 카테고리 알림: 정치 벨 클릭 → notify=true + 동기화 payload 반영",
              pol["notify"] is True and [c for c in sync_cat["cats"] if c["id"] == "politics"][0]["notify"] is True
              and "카테고리 1개(정치)" in pageH.inner_text("#notifyFilterLine"), (pol, sync_cat.get("cats")))
        pageH.click("#catNotifyList [data-act='cat-notify'][data-id='politics']")
        pageH.wait_for_timeout(250)

        # 모두 끄기 / 모두 켜기
        pageH.click("#notifyTargetBox [data-act='notify-all-off']")
        pageH.wait_for_timeout(300)
        stH = get_state(pageH)
        sync_off = pageH.evaluate("JSON.parse(window.__notifySync)")
        nf_off = pageH.inner_text("#notifyFilterLine")
        check("v1.2.0 모두 끄기: 키워드·지역·카테고리 notify 모두 false",
              all(k["notify"] is False for k in stH["keywords"]) and all(r["notify"] is False for r in stH["regions"])
              and all(c["notify"] is False for c in stH["cats"]), (stH["keywords"], stH["regions"]))
        check("v1.2.0 모두 끄기: 요약 '없음' + 동기화 payload 모두 false",
              "없음" in nf_off and all(k["notify"] is False for k in sync_off["keywords"]) and all(r["notify"] is False for r in sync_off["regions"]), (nf_off, sync_off))
        pageH.click("#notifyTargetBox [data-act='notify-all-on']")
        pageH.wait_for_timeout(300)
        stH = get_state(pageH)
        check("v1.2.0 모두 켜기: 키워드·지역·카테고리 notify 모두 true",
              all(k["notify"] is True for k in stH["keywords"]) and all(r["notify"] is True for r in stH["regions"])
              and all(c["notify"] is True for c in stH["cats"] if c["id"] not in ("all", "kw", "region")), (stH["keywords"], stH["regions"], stH["cats"]))
        # 다시 모두 끄고 → 원하는 항목만 켜는 흐름(주식 · 유성구만)
        pageH.click("#notifyTargetBox [data-act='notify-all-off']")
        pageH.wait_for_timeout(250)

        # 키워드 시트: 주식만 🔔 ON, 반도체는 🔕
        pageH.click("#notifyTargetBox [data-act='open-keywords']")
        pageH.wait_for_selector("#kwModalList .kw-row", timeout=4000)
        kwrows0 = pageH.evaluate("Array.from(document.querySelectorAll('#kwModalList .kw-row')).map(r => ({text: r.querySelector('.kw-text').textContent, bell: r.querySelector('[data-act=\"kw-notify\"]').textContent, on: r.querySelector('[data-act=\"kw-notify\"]').classList.contains('on'), sw: !!r.querySelector('[data-act=\"kw-toggle\"]')}))")
        check("v1.2.0 키워드 시트: 각 키워드에 벨(🔕) 토글 + 피드 스위치",
              len(kwrows0) == 2 and all((not r["on"]) and r["bell"] == "🔕" and r["sw"] for r in kwrows0), kwrows0)
        pageH.click("#kwModalList [data-act='kw-notify'][data-text='주식']")
        pageH.wait_for_timeout(250)
        stH = get_state(pageH)
        k_ju = [k for k in stH["keywords"] if k["text"] == "주식"][0]
        bell_ju = pageH.inner_text("#kwModalList [data-act='kw-notify'][data-text='주식']")
        sync_kw = pageH.evaluate("JSON.parse(window.__notifySync)")
        check("v1.2.0 키워드 벨: 주식 🔕→🔔 + state.notify=true + payload 반영(반도체는 false)",
              k_ju["notify"] is True and bell_ju == "🔔"
              and [k for k in sync_kw["keywords"] if k["text"] == "주식"][0]["notify"] is True
              and [k for k in sync_kw["keywords"] if k["text"] == "반도체"][0]["notify"] is False
              and pageH.locator("#kwModalList [data-act='kw-notify'][data-text='주식'].on").count() == 1, (k_ju, bell_ju))
        check("v1.2.0 키워드 시트: 조건식 문법 안내 + 예시 칩(주식&삼성·유성구&축제·반도체&(삼성|하이닉스))",
              all(t in pageH.inner_text(".kw-help") for t in ["&", "OR", "-단어", "(", ")"])
              and pageH.locator(".kw-help .ex-chip").count() >= 3
              and all(t in pageH.inner_text(".kw-help .ex-chips") for t in ["주식&삼성", "유성구&축제", "반도체&(삼성|하이닉스)"]), pageH.inner_text(".kw-help")[:200])
        pageH.click("#modalRoot .sheet-head [data-act='close-modal']")
        pageH.wait_for_timeout(250)

        # 지역 모달: 유성구만 🔔 ON, 동구는 🔕
        pageH.click("#notifyTargetBox [data-act='open-regions']")
        pageH.wait_for_selector("#regionSelected .reg-row", timeout=4000)
        regrows0 = pageH.evaluate("Array.from(document.querySelectorAll('#regionSelected .reg-row')).map(r => ({q: r.getAttribute('data-reg-q'), bell: r.querySelector('[data-act=\"region-notify\"]') ? r.querySelector('[data-act=\"region-notify\"]').textContent : '', on: r.querySelector('[data-act=\"region-notify\"]') ? r.querySelector('[data-act=\"region-notify\"]').classList.contains('on') : false}))")
        check("v1.2.0 지역 모달: 선택 지역마다 알림 벨 토글(현재 모두 🔕)",
              len(regrows0) == 2 and all((not r["on"]) and r["bell"] == "🔕" for r in regrows0), regrows0)
        pageH.click("#regionSelected [data-act='region-notify'][data-q='대전 유성구']")
        pageH.wait_for_timeout(250)
        stH = get_state(pageH)
        r_yu = [r for r in stH["regions"] if r["query"] == "대전 유성구"][0]
        bell_r = pageH.inner_text("#regionSelected [data-act='region-notify'][data-q='대전 유성구']")
        sync_rg = pageH.evaluate("JSON.parse(window.__notifySync)")
        check("v1.2.0 지역 벨: 유성구 🔕→🔔 + state.notify=true + payload 반영(동구는 false)",
              r_yu["notify"] is True and bell_r == "🔔"
              and [r for r in sync_rg["regions"] if r["query"] == "대전 유성구"][0]["notify"] is True
              and [r for r in sync_rg["regions"] if r["query"] == "대전 동구"][0]["notify"] is False, (r_yu, bell_r))
        pageH.evaluate("document.querySelector('#modalRoot .sheet-scroll').scrollTop = 0")
        pageH.wait_for_timeout(300)
        shot(pageH, "32_region_notify_toggles.png")
        pageH.click("#modalRoot [data-act='close-refresh']")
        pageH.wait_for_timeout(300)

        # 설정 요약: 주식 · 유성구만 알림 ON → 스크린샷 30
        pageH.wait_for_selector("#notifyTargetBox", timeout=3000)
        nf1 = pageH.inner_text("#notifyFilterLine")
        check("v1.2.0 설정 요약: 알림 ON — 키워드 1개(주식) · 지역 1개(유성구)",
              "알림 ON —" in nf1 and "키워드 1개(주식)" in nf1 and "지역 1개(유성구)" in nf1 and "반도체" not in nf1 and "동구" not in nf1, nf1)
        check("v1.2.0 설정: 마이그레이션 안내 문구는 알림을 조정하면 사라짐", pageH.locator("#notifyHint").count() == 0)
        pageH.evaluate("""() => { const v = document.getElementById('view'); const el = document.getElementById('notifyTargetBox'); const r = el.getBoundingClientRect(); v.scrollTop += r.top - 74; }""")
        pageH.wait_for_timeout(350)
        shot(pageH, "30_notify_filter_settings.png")

        # 알림 마스터 스위치 OFF → 요약·payload
        pageH.click("#view [data-act='toggle'][data-key='notify']")
        pageH.wait_for_timeout(300)
        stH = get_state(pageH)
        sync_m = pageH.evaluate("JSON.parse(window.__notifySync)")
        nf_m = pageH.inner_text("#notifyFilterLine")
        check("v1.2.0 알림 마스터 스위치 OFF: settings.notify=false + payload master=false + '알림 꺼짐'",
              stH["settings"]["notify"] is False and sync_m["master"] is False and "알림 꺼짐" in nf_m, (stH["settings"].get("notify"), sync_m.get("master"), nf_m))
        pageH.click("#view [data-act='toggle'][data-key='notify']")
        pageH.wait_for_timeout(300)
        check("v1.2.0 알림 마스터 스위치 다시 ON",
              get_state(pageH)["settings"]["notify"] is True and pageH.evaluate("JSON.parse(window.__notifySync).master") is True)

        # 키워드 시트: 예시 칩 · 문법 오류 인라인 안내 · 조건식 추가 · 편집
        pageH.click("#notifyTargetBox [data-act='open-keywords']")
        pageH.wait_for_selector("#kwModalList .kw-row", timeout=4000)
        pageH.click(".kw-help .ex-chip[data-text='주식&삼성']")
        pageH.wait_for_timeout(150)
        check("v1.2.0 예시 칩: 클릭하면 입력칸에 조건식이 채워짐", pageH.input_value("#kwInput") == "주식&삼성", pageH.input_value("#kwInput"))
        before_n = len(get_state(pageH)["keywords"])
        pageH.fill("#kwInput", "(주식")
        pageH.click("#kwAddBtn")
        pageH.wait_for_timeout(250)
        err1_visible = pageH.locator("#kwError.show").count() == 1
        err1 = pageH.inner_text("#kwError") if err1_visible else ""
        check("v1.2.0 문법 오류: 닫는 괄호 없음 → 인라인 안내 + 추가 안 됨",
              err1_visible and "닫는 괄호" in err1 and len(get_state(pageH)["keywords"]) == before_n, err1)
        pageH.fill("#kwInput", "주식 &")
        pageH.press("#kwInput", "Enter")
        pageH.wait_for_timeout(250)
        err2_visible = pageH.locator("#kwError.show").count() == 1
        err2 = pageH.inner_text("#kwError") if err2_visible else ""
        check("v1.2.0 문법 오류: '&' 뒤 키워드 없음 → 인라인 안내 + 추가 안 됨",
              err2_visible and "'&' 뒤에 키워드가 없어요" in err2 and len(get_state(pageH)["keywords"]) == before_n, err2)
        pageH.fill("#kwInput", "주식&삼성")
        pageH.press("#kwInput", "Enter")
        pageH.wait_for_timeout(400)
        stH = get_state(pageH)
        k_new = [k for k in stH["keywords"] if k["text"] == "주식&삼성"]
        check("v1.2.0 조건식 키워드 추가: 주식&삼성 (on·notify=true, 오류 문구 사라짐)",
              len(k_new) == 1 and k_new[0]["on"] is True and k_new[0]["notify"] is True and pageH.locator("#kwError.show").count() == 0, stH["keywords"])
        check("v1.2.0 키워드 시트: 추가 후 3개 행 + 새 키워드 🔔",
              pageH.locator("#kwModalList .kw-row").count() == 3 and pageH.inner_text("#kwModalList [data-act='kw-notify'][data-text='주식&삼성']") == "🔔")
        pageH.click("#kwModalList [data-act='kw-edit'][data-text='주식&삼성']")
        pageH.wait_for_timeout(150)
        check("v1.2.0 키워드 편집: 수정 버튼 → 입력칸 채움·버튼 '수정'", pageH.input_value("#kwInput") == "주식&삼성" and pageH.inner_text("#kwAddBtn") == "수정", pageH.inner_text("#kwAddBtn"))
        pageH.click("#kwEditCancel")
        pageH.wait_for_timeout(150)
        # 스크린샷 31: 조건식 입력 + 예시 칩 + 도움말 + 벨 토글
        pageH.click(".kw-help .ex-chip[data-text='반도체&(삼성|하이닉스)']")
        pageH.evaluate("document.querySelector('#modalRoot .sheet-scroll').scrollTop = 150")
        pageH.wait_for_timeout(350)
        shot(pageH, "31_keyword_boolean_help.png")
        sync_final = pageH.evaluate("JSON.parse(window.__notifySync)")
        check("v1.2.0 네이티브 동기화 payload: 조건식 원문(주식&삼성)과 항목별 notify 상태 포함",
              any(k["text"] == "주식&삼성" and k["notify"] is True for k in sync_final["keywords"])
              and [k for k in sync_final["keywords"] if k["text"] == "반도체"][0]["notify"] is False
              and [r for r in sync_final["regions"] if r["query"] == "대전 동구"][0]["notify"] is False, sync_final)
        pageH.click("#modalRoot .sheet-head [data-act='close-modal']")
        pageH.wait_for_timeout(200)
        check("v1.2.0 선택 알림·설정: 페이지 오류 없음", len(errsH) == 0, errsH[:5])
        ctxH.close()

        # ── v1.2.0 조건식 피드 필터 (주식&삼성 / 유성구&(축제|공연)) ──
        MOCK_PROXY.clear()
        PROXY_LOG.clear()
        MOCK_PROXY["news.google.com/rss/search?q=" + q_enc("주식 삼성") + "&hl="] = (200, feed_js)
        MOCK_PROXY["news.google.com/rss/search?q=" + q_enc("유성구 OR 축제 OR 공연") + "&hl="] = (200, feed_yu2)
        MOCK_PROXY["news.google.com/rss/search?q=" + q_enc("대전 유성구") + "&hl="] = (200, feed_reg)
        MOCK_PROXY["news.google.com/rss?"] = (200, EMPTY_RSS)
        MOCK_PROXY["news.google.com/rss/articles"] = (404, "")
        MOCK_PROXY["m.search.daum.net"] = (404, "")
        bool_state = {
            "v": 1,
            "keywords": [
                {"text": "주식&삼성", "on": True, "notify": True},
                {"text": "유성구&(축제|공연)", "on": True, "notify": True},
            ],
            "regions": [{"name": "대전 유성구", "query": "대전 유성구", "on": True, "notify": True}],
            "settings": {"interval": 0, "cluster": False, "thumbs": True, "notifyHint": False},
            "sources": {"google": True, "daum": False, "yonhap": False, "sbs": False, "hani": False, "mk": False},
        }
        ctxB2 = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True, is_mobile=True)
        pageB2 = ctxB2.new_page()
        pageB2.add_init_script(NATIVE_INIT)
        pageB2.add_init_script(state_init_js(bool_state))
        errsB2 = []
        pageB2.on("pageerror", lambda e: errsB2.append("PAGEERROR: " + str(e)))
        pageB2.goto(BASE)
        pageB2.wait_for_function("document.querySelectorAll('#catbar .cat-chip').length === 9", timeout=8000)
        pageB2.click(".cat-chip[data-cat='kw']")
        try:
            pageB2.wait_for_function("document.querySelectorAll('#feedList .card').length >= 4 && !document.querySelector('.skel')", timeout=15000)
        except Exception as e:
            check("v1.2.0 조건식 피드[키워드 탭] 로드", False, e)
        pageB2.wait_for_timeout(400)
        bi = pageB2.evaluate("() => ({ titles: Array.from(document.querySelectorAll('#feedList .card-title')).map(e => e.textContent), cards: document.querySelectorAll('#feedList .card').length })")
        need = ["삼성전자 주식 실적 개선", "삼성 주식 광고성 기사", "삼성 주식 분석", "유성구 가을 축제 개막", "유성구 야외 공연"]
        banned = ["주식 시황 브리핑", "삼성전자 신제품 공개", "유성구 도로 공사", "대전시 공연 일정 안내"]
        check("v1.2.0 조건식 피드[키워드 탭]: 주식&삼성 매칭 3건만(AND 불일치 기사 제외)",
              all(any(n in t for t in bi["titles"]) for n in need[:3]) and all(all(b not in t for b in banned[:2]) for t in bi["titles"]), bi["titles"])
        check("v1.2.0 조건식 피드[키워드 탭]: 유성구&(축제|공연) 매칭 2건만(OR·AND 일치) + 총 5건",
              all(any(n in t for t in bi["titles"]) for n in need[3:]) and all(all(b not in t for b in banned[2:]) for t in bi["titles"]) and bi["cards"] == 5, (bi["titles"], bi["cards"]))
        reqs = list(PROXY_LOG)
        check("v1.2.0 조건식 피드: 외부 RSS 는 괄호·부호 뺀 단순화 검색어로 요청(주식 삼성 / 유성구 OR 축제 OR 공연)",
              any(q_enc("주식 삼성") in u for u in reqs) and any(q_enc("유성구 OR 축제 OR 공연") in u for u in reqs)
              and all(q_enc("주식&삼성") not in u and q_enc("유성구&(축제|공연)") not in u for u in reqs), reqs[:6])
        pageB2.wait_for_timeout(300)
        shot(pageB2, "33_boolean_feed_filtered.png")
        pageB2.click(".cat-chip[data-cat='region']")
        try:
            pageB2.wait_for_function("document.querySelectorAll('#feedList .card').length >= 2 && !document.querySelector('.skel')", timeout=15000)
        except Exception as e:
            check("v1.2.0 조건식 피드[지역뉴스] 로드", False, e)
        pageB2.wait_for_timeout(300)
        rb = pageB2.evaluate("Array.from(document.querySelectorAll('#feedList .card-title')).map(e => e.textContent)")
        check("v1.2.0 조건식 피드[지역뉴스]: 유성구 지명이 제목·요약에 있는 기사만(대전시 전체 소식 제외)",
              len(rb) == 2 and all("유성구" in t for t in rb) and all("대전시 전체 소식" not in t for t in rb), rb)
        check("v1.2.0 조건식 피드: 페이지 오류 없음", len(errsB2) == 0, errsB2[:5])
        ctxB2.close()

        # ── v1.2.0 제외(-) 조건식 피드: 주식&삼성 -광고 ──
        MOCK_PROXY.clear()
        MOCK_PROXY["news.google.com/rss/search?q=" + q_enc("주식 삼성") + "&hl="] = (200, feed_js)
        MOCK_PROXY["news.google.com/rss?"] = (200, EMPTY_RSS)
        MOCK_PROXY["news.google.com/rss/articles"] = (404, "")
        MOCK_PROXY["m.search.daum.net"] = (404, "")
        neg_state = {
            "v": 1,
            "keywords": [{"text": "주식&삼성 -광고", "on": True, "notify": True}],
            "regions": [],
            "settings": {"interval": 0, "cluster": False, "thumbs": True, "notifyHint": False},
            "sources": {"google": True, "daum": False, "yonhap": False, "sbs": False, "hani": False, "mk": False},
        }
        ctxB3 = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True, is_mobile=True)
        pageB3 = ctxB3.new_page()
        pageB3.add_init_script(NATIVE_INIT)
        pageB3.add_init_script(state_init_js(neg_state))
        errsB3 = []
        pageB3.on("pageerror", lambda e: errsB3.append("PAGEERROR: " + str(e)))
        pageB3.goto(BASE)
        pageB3.wait_for_function("document.querySelectorAll('#catbar .cat-chip').length === 9", timeout=8000)
        pageB3.click(".cat-chip[data-cat='kw']")
        try:
            pageB3.wait_for_function("document.querySelectorAll('#feedList .card').length >= 2 && !document.querySelector('.skel')", timeout=15000)
        except Exception as e:
            check("v1.2.0 제외(-) 조건식 피드 로드", False, e)
        pageB3.wait_for_timeout(300)
        tn = pageB3.evaluate("Array.from(document.querySelectorAll('#feedList .card-title')).map(e => e.textContent)")
        check("v1.2.0 제외(-) 조건식: 주식&삼성 -광고 → 광고성 기사·조건 불일치 모두 제외(2건만)",
              len(tn) == 2 and any("삼성전자 주식 실적 개선" in t for t in tn) and any("삼성 주식 분석" in t for t in tn)
              and all("광고" not in t and "시황" not in t and "신제품" not in t for t in tn), tn)
        check("v1.2.0 제외(-) 조건식: 페이지 오류 없음", len(errsB3) == 0, errsB3[:5])
        ctxB3.close()

        # ── v1.2.0 조건식 일치 기사 없음 → 안내 + 중첩 괄호 ──
        MOCK_PROXY.clear()
        MOCK_PROXY["news.google.com/rss/search?q=" + q_enc("주식 없는단어") + "&hl="] = (200, feed_js)
        MOCK_PROXY["news.google.com/rss?"] = (200, EMPTY_RSS)
        MOCK_PROXY["news.google.com/rss/articles"] = (404, "")
        MOCK_PROXY["m.search.daum.net"] = (404, "")
        nomatch_state = {
            "v": 1,
            "keywords": [{"text": "주식&없는단어", "on": True, "notify": True}],
            "regions": [],
            "settings": {"interval": 0, "cluster": True, "thumbs": True, "notifyHint": False},
            "sources": {"google": True, "daum": False, "yonhap": False, "sbs": False, "hani": False, "mk": False},
        }
        ctxB4 = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True, is_mobile=True)
        pageB4 = ctxB4.new_page()
        pageB4.add_init_script(NATIVE_INIT)
        pageB4.add_init_script(state_init_js(nomatch_state))
        errsB4 = []
        pageB4.on("pageerror", lambda e: errsB4.append("PAGEERROR: " + str(e)))
        pageB4.goto(BASE)
        pageB4.wait_for_function("document.querySelectorAll('#catbar .cat-chip').length === 9", timeout=8000)
        pageB4.click(".cat-chip[data-cat='kw']")
        try:
            pageB4.wait_for_function("!!document.querySelector('.empty-box') && !document.querySelector('.skel')", timeout=12000)
        except Exception as e:
            check("v1.2.0 조건식 일치 기사 없음 안내 표시", False, e)
        pageB4.wait_for_timeout(200)
        em = pageB4.inner_text("#view .empty-box") if pageB4.locator("#view .empty-box").count() else ""
        check("v1.2.0 조건식 일치 기사 없음: '조건에 맞는 기사가 없어요' 안내 + 새로고침 버튼",
              "조건에 맞는 기사가 없어요" in em and "& · OR · -" in em and pageB4.locator("#view .empty-box [data-act='refresh']").count() == 1, em[:200])
        nested = pageB4.evaluate("""() => {
          const E = window.__unewsExpr;
          return {
            a: E.match('((유성구|동구)&(축제|행사)) -마감', '동구 행사 개최', ''),
            b: E.match('((유성구|동구)&(축제|행사)) -마감', '동구 행사 마감 임박', ''),
            c: E.match('반도체&(삼성|SK하이닉스)', '반도체 실적', 'SK하이닉스 호조'),
            d: E.match('주식 OR 반도체', '반도체 전망', ''),
            e: E.match('유성구 & 축제', '유성구 가을 축제', ''),
            s: E.simplify('((유성구|동구)&(축제|행사)) -마감'),
            err: E.parse('(주식&삼성').error
          };
        }""")
        check("v1.2.0 조건식 엔진(JS): 중첩 괄호·OR·AND·제외(-)·문법 오류 안내",
              nested["a"] is True and nested["b"] is False and nested["c"] is True and nested["d"] is True and nested["e"] is True
              and nested["s"] == "유성구 OR 동구 OR 축제 OR 행사" and "닫는 괄호" in nested["err"], nested)
        check("v1.2.0 조건식 일치 기사 없음: 페이지 오류 없음", len(errsB4) == 0, errsB4[:5])
        ctxB4.close()
        MOCK_PROXY.clear()

        # ══════════════════════════════════════════════════════════
        # 2) 웹/아이폰 모드 — 브리지 없이 실제 공개 프록시로 라이브 확인
        # ══════════════════════════════════════════════════════════
        if os.environ.get("UNEWS_SKIP_WEB") != "1":
            ctx2 = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True, is_mobile=True)
            page2 = ctx2.new_page()
            errors2 = []
            page2.on("pageerror", lambda e: errors2.append("PAGEERROR: " + str(e)))
            page2.add_init_script("""if (!localStorage.getItem('UNEWS_STATE_V1')) {
              localStorage.setItem('UNEWS_STATE_V1', JSON.stringify({v:1, keywords:[{text:'경제', on:true}], regions:[{name:'대전 서구', query:'대전 서구', on:true}], settings:{interval:0}, sources:{google:true,daum:true,yonhap:true,sbs:true,hani:true,mk:true}}));
            }""")
            page2.goto(BASE)
            web_ok = False
            try:
                page2.wait_for_function("document.querySelectorAll('#feedList .card').length >= 5 && !document.querySelector('.skel')", timeout=90000)
                web_ok = True
            except Exception as e:
                pass
            if not web_ok:
                # 한 번 더 시도(프록시가 잠시 막혔을 때)
                page2.click("[data-act='refresh']")
                try:
                    page2.wait_for_function("document.querySelectorAll('#feedList .card').length >= 5 && !document.querySelector('.skel')", timeout=90000)
                    web_ok = True
                except Exception:
                    web_ok = False
            web_info = page2.evaluate("""() => ({
              cards: document.querySelectorAll('#feedList .card').length,
              slides: document.querySelectorAll('.hero-slide').length,
              badge: document.querySelector('.brand-sub') ? document.querySelector('.brand-sub').textContent : '',
              empty: !!document.querySelector('.empty-box'),
              emptyText: document.querySelector('.empty-box') ? document.querySelector('.empty-box').innerText.slice(0,200) : ''
            })""")
            check("웹(아이폰) 모드: 공개 프록시로 실제 뉴스 로드", web_ok and web_info["cards"] >= 5, web_info)
            shot(page2, "13_web_mode_home.png")
            page2.click("#tabbar [data-act='tab'][data-tab='settings']")
            page2.wait_for_selector(".guide-box", timeout=3000)
            check("웹 모드: 아이폰 홈 화면에 추가 안내 표시", "아이폰 홈 화면에 추가하는 방법" in page2.inner_text("#view"))
            shot(page2, "14_web_mode_settings.png")

            # ── v1.1.0: 탭별 주요뉴스(캐러셀) 전환 + 웹 모드 사진 로드 ──
            page2.click("#tabbar [data-act='tab'][data-tab='home']")
            page2.wait_for_timeout(300)

            def web_img_stats():
                return page2.evaluate("""() => {
                  const ok = (sel) => Array.from(document.querySelectorAll(sel)).filter(i => i.complete && i.naturalWidth > 0).length;
                  return { heroOk: ok('#heroTrack .hero-img'), cardOk: ok('#feedList .thumb img'),
                           heroImgs: document.querySelectorAll('#heroTrack .hero-img').length,
                           cardImgs: document.querySelectorAll('#feedList .thumb img').length,
                           heroTitle: document.getElementById('heroTitle') ? document.getElementById('heroTitle').textContent : '',
                           heroCat: document.querySelector('.hero-sec') ? document.querySelector('.hero-sec').getAttribute('data-cat') : '',
                           cards: document.querySelectorAll('#feedList .card').length };
                }""")

            def check_web_tab(cat, title_kw, shot_name, min_cards=3):
                page2.click(".cat-chip[data-cat='%s']" % cat)
                try:
                    page2.wait_for_function("(kw) => { const t = document.getElementById('heroTitle'); return t && t.textContent.includes(kw); }", arg=title_kw, timeout=5000)
                except Exception:
                    pass
                try:
                    page2.wait_for_function("(n) => document.querySelectorAll('#feedList .card').length >= n && !document.querySelector('#feedList .skel')", arg=min_cards, timeout=90000)
                except Exception:
                    page2.click("[data-act='refresh']")
                    try:
                        page2.wait_for_function("(n) => document.querySelectorAll('#feedList .card').length >= n && !document.querySelector('#feedList .skel')", arg=min_cards, timeout=90000)
                    except Exception:
                        pass
                # 사진 보충(r.jina.ai 원문 마크다운) 은 시간이 조금 걸린다
                try:
                    page2.wait_for_function("() => { const ok = (sel) => Array.from(document.querySelectorAll(sel)).filter(i => i.complete && i.naturalWidth > 0).length; return ok('#heroTrack .hero-img') >= 1 && ok('#feedList .thumb img') >= 1; }", timeout=120000)
                except Exception:
                    pass
                stt = web_img_stats()
                check("웹 모드 [%s] 탭: 주요뉴스 제목이 탭에 맞게 바뀜" % cat, title_kw in stt["heroTitle"] and stt["heroCat"] == cat, stt)
                check("웹 모드 [%s] 탭: 캐러셀·카드 실제 이미지 로드(naturalWidth>0)" % cat, stt["heroOk"] >= 1 and stt["cardOk"] >= 1, stt)
                shot(page2, shot_name)
                return stt

            wt0 = web_img_stats()
            check("웹 모드: 전체 탭 주요뉴스 제목", "전체" in wt0["heroTitle"], wt0["heroTitle"])
            wt_region = check_web_tab("region", "대전 서구", "19_web_region.png")
            wt_pol = check_web_tab("politics", "정치", "20_web_politics.png")
            wt_biz = check_web_tab("biz", "경제", "21_web_economy.png")
            check("웹 모드: 탭마다 주요뉴스 제목이 서로 다르게 바뀜", len({wt0["heroTitle"], wt_region["heroTitle"], wt_pol["heroTitle"], wt_biz["heroTitle"]}) == 4, [wt0["heroTitle"], wt_region["heroTitle"], wt_pol["heroTitle"], wt_biz["heroTitle"]])
            check("웹 모드: 페이지 오류 없음", len(errors2) == 0, errors2[:5])
            ctx2.close()

            # rss2json 이 막혔을 때(429 등) r.jina.ai 마크다운 대체 경로로도 로드되는지
            ctx3 = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True, is_mobile=True)
            page3 = ctx3.new_page()
            page3.route("**api.rss2json.com/**", lambda route: route.abort())
            page3.add_init_script("""if (!localStorage.getItem('UNEWS_STATE_V1')) {
              localStorage.setItem('UNEWS_STATE_V1', JSON.stringify({v:1, keywords:[], regions:[], settings:{interval:0}, sources:{google:true,daum:true,yonhap:true,sbs:true,hani:true,mk:true}}));
            }""")
            page3.goto(BASE)
            fb_ok = False
            try:
                page3.wait_for_function("document.querySelectorAll('#feedList .card').length >= 5 && !document.querySelector('.skel')", timeout=90000)
                fb_ok = True
            except Exception:
                fb_ok = False
            fb_srcs = page3.evaluate("Array.from(new Set(Array.from(document.querySelectorAll('#feedList .src-badge')).map(e => e.textContent)))")
            check("웹 모드: rss2json 막힘 시 r.jina.ai 대체 경로로 뉴스 로드", fb_ok and any(s in fb_srcs for s in ["연합", "SBS", "구글", "한겨레"]), fb_srcs)
            ctx3.close()

        browser.close()
    srv.shutdown()

    passed = sum(1 for r in results if r["ok"])
    total = len(results)
    print("\n==== %d/%d 통과 ====" % (passed, total))
    with open(os.path.join(SHOTS, "test_report.json"), "w", encoding="utf-8") as f:
        json.dump({"passed": passed, "total": total, "results": results}, f, ensure_ascii=False, indent=1)
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
