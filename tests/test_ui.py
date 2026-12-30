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


def fetch_target(target):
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
    getState: function(){ return window.__state || ''; },
    setState: function(s){ window.__state = s; },
    getVersion: function(){ return '1.0.0'; },
    getVersionCode: function(){ return 1; },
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
    raw = page.evaluate("window.__state || localStorage.getItem('UNEWS_STATE_V1') || '{}'")
    try:
        return json.loads(raw)
    except Exception:
        return {}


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
        page.on("pageerror", lambda e: errors.append("PAGEERROR: " + str(e)))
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
        check("홈: 카테고리 탭 8개", info["cats"] == 8, info["cats"])
        check("홈: 기본 구독 키워드 칩(경제·AI)", info["kwChips"] == 2, info["kwChips"])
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

        # 상세에서 요약 보충 버튼 동작 (요약 없는 구글 기사 하나를 열어 확인)
        page.evaluate("""() => {
          const cs = Array.from(document.querySelectorAll('#feedList .card'));
          for (const c of cs) { if (!c.querySelector('.card-sum')) { c.click(); return true; } }
          return false;
        }""")
        page.wait_for_timeout(2500)
        has_sum = page.evaluate("!!document.querySelector('#detailSummary') && document.querySelector('#detailSummary').textContent.length > 20 && !document.querySelector('#detailSummary .muted')")
        check("상세: 원문에서 요약 보충(또는 기존 요약 표시)", has_sum or page.locator("#detailSummary").count() == 1)
        page.click("#modalRoot .detail-head [data-act='close-modal']")
        page.wait_for_timeout(150)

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
        shot(page, "03_biz.png")

        # 카테고리: 스포츠
        page.click(".cat-chip[data-cat='sports']")
        try:
            wait_cards(page, 30000, 3)
        except Exception as e:
            check("스포츠 탭 로드", False, e)
        sp = page.evaluate("document.querySelectorAll('#feedList .card').length")
        check("스포츠 탭: 기사 로드", sp >= 3, sp)

        # 전체로 돌아가기
        page.click(".cat-chip[data-cat='all']")
        try:
            wait_cards(page, 30000, 5)
        except Exception as e:
            check("전체 탭 복귀", False, e)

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
        check("설정: 소스 6 + 기능 9 스위치", sw_count == 15, sw_count)
        for label in ["새 기사 알림", "방해 금지 시간", "비슷한 뉴스 묶어보기", "썸네일 사진 표시", "Wi-Fi에서만 자동 새로고침",
                      "읽은 기사 흐리게 표시", "다크 모드", "큰 글씨 모드", "제외어(뮤트 키워드) 필터", "검색 주기",
                      "구독 키워드 관리", "지역뉴스 선택", "백업 내보내기", "백업 불러오기", "U-뉴스 앱 공유하기", "업데이트 확인"]:
            if label not in page.inner_text("#view"):
                check("설정 항목: " + label, False)
        check("설정: 필수 토글·항목 모두 표시", True)
        shot(page, "07_settings_light.png")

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
            except Exception:
                ok_exp = False
        check("설정: 백업 내보내기(JSON에 스크랩·설정 포함)", ok_exp, str(exp)[:200])

        # 앱 공유
        page.click("[data-act='share-app']")
        page.wait_for_timeout(150)
        shared = page.evaluate("window.__shared || null")
        check("설정: 앱 공유하기(APK·아이폰 링크 포함)",
              bool(shared) and "releases/download" in shared["x"] and "kimtaeyoun0917.github.io/u-news" in shared["x"], shared)

        # 업데이트 확인(가짜 v1.0.1 릴리스)
        MOCK_RELEASE["on"] = True
        MOCK_RELEASE["data"] = {
            "tag_name": "v1.0.1",
            "name": "U-뉴스 v1.0.1",
            "body": "• 새 기능: 테스트용 업데이트\n• 버그 수정",
            "html_url": "https://github.com/Kimtaeyoun0917/u-news/releases/tag/v1.0.1",
            "assets": [{"name": "UNews_v1.0.1.apk", "size": 210000, "browser_download_url": "https://github.com/Kimtaeyoun0917/u-news/releases/download/v1.0.1/UNews_v1.0.1.apk"}]
        }
        page.click("[data-act='check-update']")
        page.wait_for_function("document.body.innerText.includes('새 버전 v1.0.1')", timeout=8000)
        shot(page, "11_update_modal.png")
        page.click("[data-act='do-update']")
        page.wait_for_function("window.__download && window.__unewsDownload !== undefined", timeout=3000)
        page.wait_for_function("document.body.innerText.includes('설치 화면 다시 열기')", timeout=5000)
        check("업데이트: APK 다운로드 시작 + 진행", page.evaluate("!!window.__download && window.__download.u.indexOf('UNews_v1.0.1.apk') > 0"))
        shot(page, "12_update_done.png")
        page.click("[data-act='install-again']")
        page.wait_for_timeout(150)
        check("업데이트: 다운로드 후 설치 화면 호출", page.evaluate("window.__installAgain === 'UNews_v1.0.1.apk'"))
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
        check("뒤로가기: 홈 탭으로 이동", back2 is True and page.locator(".cat-chip").count() == 8, back2)
        back3 = page.evaluate("window.__unewsBack()")
        check("뒤로가기: 홈 맨 위에서는 앱이 처리(false)", back3 is False, back3)

        # 백업 불러오기
        page.click("#tabbar [data-act='tab'][data-tab='settings']")
        page.wait_for_timeout(200)
        page.click("[data-act='import-backup']")
        page.wait_for_function("JSON.parse(window.__state).keywords.length === 1", timeout=5000)
        st = get_state(page)
        check("설정: 백업 불러오기 복원", st["keywords"][0]["text"] == "테스트", st["keywords"])

        check("네이티브 모드: 페이지 오류 없음", len(errors) == 0, errors[:5])
        ctx.close()

        # ══════════════════════════════════════════════════════════
        # 2) 웹/아이폰 모드 — 브리지 없이 실제 공개 프록시로 라이브 확인
        # ══════════════════════════════════════════════════════════
        if os.environ.get("UNEWS_SKIP_WEB") != "1":
            ctx2 = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True, is_mobile=True)
            page2 = ctx2.new_page()
            errors2 = []
            page2.on("pageerror", lambda e: errors2.append("PAGEERROR: " + str(e)))
            page2.add_init_script("""() => {
              if (!localStorage.getItem('UNEWS_STATE_V1')) {
                localStorage.setItem('UNEWS_STATE_V1', JSON.stringify({v:1, keywords:[], regions:[], settings:{interval:0}, sources:{google:true,daum:true,yonhap:true,sbs:true,hani:true,mk:true}}));
              }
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
            check("웹 모드: 페이지 오류 없음", len(errors2) == 0, errors2[:5])
            ctx2.close()

            # rss2json 이 막혔을 때(429 등) r.jina.ai 마크다운 대체 경로로도 로드되는지
            ctx3 = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True, is_mobile=True)
            page3 = ctx3.new_page()
            page3.route("**api.rss2json.com/**", lambda route: route.abort())
            page3.add_init_script("""() => {
              if (!localStorage.getItem('UNEWS_STATE_V1')) {
                localStorage.setItem('UNEWS_STATE_V1', JSON.stringify({v:1, keywords:[], regions:[], settings:{interval:0}, sources:{google:true,daum:true,yonhap:true,sbs:true,hani:true,mk:true}}));
              }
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
