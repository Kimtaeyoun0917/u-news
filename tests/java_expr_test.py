#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""U-뉴스 v1.2.0 — 키워드 조건식 파서 검증 (Android Java UNewsExpr ↔ 웹 JS 파서 대조).

같은 테스트 벡터를
  1) Java(UNewsExpr.java + tests/java/UNewsExprDriver.java, javac 17 로 컴파일)
  2) JS(docs/index.html 의 window.__unewsExpr, Playwright Chromium)
양쪽에 넣어 match · simplify · 문법 오류 여부가 기대값과 모두 같은지 확인한다.

실행:
  LD_LIBRARY_PATH=/workspace/.pwlibs/usr/lib/x86_64-linux-gnu python3 tests/java_expr_test.py
환경 변수:
  JAVA_HOME  JDK 17 경로 (기본: /workspace/work/apk-build/jdk-17.0.21.1+2)
  UNEWS_SHOTS 결과 로그·JSON 저장 폴더 (기본: tests/shots)
"""
import functools
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DOCS = os.path.join(ROOT, "docs")
SRC = os.path.join(ROOT, "android", "app", "src", "main", "java", "com", "kimtaeyoun", "unews", "UNewsExpr.java")
DRIVER = os.path.join(HERE, "java", "UNewsExprDriver.java")
SHOTS = os.environ.get("UNEWS_SHOTS", os.path.join(HERE, "shots"))
os.makedirs(SHOTS, exist_ok=True)
JAVA_HOME = os.environ.get("JAVA_HOME", "/workspace/work/apk-build/jdk-17.0.21.1+2")

# (식, 제목, 요약, 기대 match, 기대 simplify, 기대 parse 성공 여부)
VECTORS = [
    ("주식&삼성", "삼성전자 주식 실적 개선", "", True, "주식 삼성", True),
    ("주식&삼성", "주식 시황 브리핑", "", False, "주식 삼성", True),
    ("주식 & 삼성", "삼성 주식 매수", "", True, "주식 삼성", True),
    ("주식 && 삼성", "삼성 주식 매수", "", True, "주식 삼성", True),
    ("반도체 AND 수출", "반도체 수출 호조", "", True, "반도체 수출", True),
    ("유성구 | 대덕구", "대덕구 축제 개최", "", True, "유성구 OR 대덕구", True),
    ("유성구 || 대덕구", "서구 행사 안내", "", False, "유성구 OR 대덕구", True),
    ("유성구 OR 대덕구", "유성구 소식", "", True, "유성구 OR 대덕구", True),
    ("주식&삼성 -광고", "삼성 주식 광고성 기사", "", False, "주식 삼성", True),
    ("주식&삼성 -광고", "삼성 주식 분석", "", True, "주식 삼성", True),
    ("유성구&(축제|공연)", "유성구 가을 축제", "", True, "유성구 OR 축제 OR 공연", True),
    ("유성구&(축제|공연)", "유성구 도로 공사", "", False, "유성구 OR 축제 OR 공연", True),
    ("(유성구|서구)&축제", "서구 봄 축제", "", True, "유성구 OR 서구 OR 축제", True),
    ("반도체&(삼성|SK하이닉스)", "반도체 실적 발표", "SK하이닉스 호조", True, "반도체 OR 삼성 OR SK하이닉스", True),
    ("반도체&(삼성|하이닉스)", "반도체 위기론", "", False, "반도체 OR 삼성 OR 하이닉스", True),
    ("주식 삼성", "주식 삼성 동반", "", True, "주식 삼성", True),
    ('"AI 반도체"', "AI 반도체 투자 확대", "", True, '"AI 반도체"', True),
    ('"AI 반도체"', "AI 와 반도체", "", False, '"AI 반도체"', True),
    ("((유성구|동구)&(축제|행사)) -마감", "동구 행사 개최", "", True, "유성구 OR 동구 OR 축제 OR 행사", True),
    ("((유성구|동구)&(축제|행사)) -마감", "동구 행사 마감 임박", "", False, "유성구 OR 동구 OR 축제 OR 행사", True),
    ("경제", "경제 전망 보고서", "", True, "경제", True),
    ("대전 유성구", "대전 유성구 소식", "", True, "대전 유성구", True),
    ("대전 유성구", "유성구만 소개", "", False, "대전 유성구", True),
    ("-광고", "주식 뉴스", "", True, "", True),
    ("-광고", "광고 기사", "", False, "", True),
    ("코로나-19", "코로나-19 확진", "", True, "코로나-19", True),
    ("ai&반도체", "AI 반도체 투자", "", True, "ai 반도체", True),
    ("주식,,삼성", "삼성 주식", "", True, "주식,,삼성", True),
    # 문법 오류 — parse 실패, match 는 전체 문구 부분일치로 안전 대체
    ("(주식", "주식 뉴스", "", False, "(주식", False),
    ("주식 &", "주식 & 삼성", "", True, "주식 &", False),
    ("& 주식", "주식", "", False, "& 주식", False),
    ("주식 |", "주식", "", False, "주식 |", False),
    ("주식)", "주식", "", False, "주식)", False),
    ('"따옴표', "따옴표", "", False, '"따옴표', False),
]


def check(results, name, cond, detail=""):
    ok = bool(cond)
    results.append({"name": name, "ok": ok, "detail": str(detail)[:400]})
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "  :: " + str(detail)[:400]), flush=True)
    return ok


def run_java():
    tmp = tempfile.mkdtemp(prefix="unews_expr_")
    out_dir = os.path.join(tmp, "classes")
    os.makedirs(out_dir)
    javac = os.path.join(JAVA_HOME, "bin", "javac")
    java = os.path.join(JAVA_HOME, "bin", "java")
    cp = subprocess.run([javac, "-nowarn", "-encoding", "UTF-8", "-source", "11", "-target", "11", "-d", out_dir, SRC, DRIVER],
                        capture_output=True, text=True)
    if cp.returncode != 0:
        raise RuntimeError("javac 실패: " + cp.stdout + cp.stderr)
    tsv = os.path.join(tmp, "vectors.tsv")
    with open(tsv, "w", encoding="utf-8") as f:
        for v in VECTORS:
            f.write("\t".join([v[0], v[1], v[2]]) + "\n")
    rp = subprocess.run([java, "-Dfile.encoding=UTF-8", "-cp", out_dir, "com.kimtaeyoun.unews.UNewsExprDriver", tsv],
                        capture_output=True, text=True)
    if rp.returncode != 0:
        raise RuntimeError("java 실행 실패: " + rp.stdout + rp.stderr)
    rows = []
    for ln in rp.stdout.splitlines():
        if not ln.startswith("RESULT\t"):
            continue
        _, m, ok, err, simp = ln.split("\t", 4)
        rows.append({"match": m == "1", "ok": ok == "1", "error": err, "simplify": simp})
    if len(rows) != len(VECTORS):
        raise RuntimeError("드라이버 결과 줄 수 불일치: %d != %d" % (len(rows), len(VECTORS)))
    return rows


def main():
    results = []
    java_rows = run_java()
    n = 0
    for i, v in enumerate(VECTORS):
        expr, title, summary, exp_m, exp_s, exp_ok = v
        jr = java_rows[i]
        n += 1
        check(results, "Java 조건식 [%d] %s — match=%s simplify=%s" % (i + 1, expr, exp_m, exp_s or "(빈 검색어)"),
              jr["match"] == exp_m and jr["simplify"] == exp_s and jr["ok"] == exp_ok, jr)

    # JS 파서도 같은 벡터로 대조
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    handler = functools.partial(Quiet, directory=DOCS)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    js_rows = []
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        page = browser.new_page()
        errs = []
        page.on("pageerror", lambda e: errs.append(str(e)))
        page.goto("http://127.0.0.1:%d/index.html" % port)
        page.wait_for_function("() => !!(window.__unewsExpr && window.__unewsExpr.match)", timeout=5000)
        js_rows = page.evaluate("""(vectors) => vectors.map(v => {
          const E = window.__unewsExpr;
          const p = E.parse(v[0]);
          return { match: E.match(v[0], v[1], v[2]), ok: p.ok, error: p.error, simplify: E.simplify(v[0]) };
        })""", VECTORS)
        js_errs = errs[:]
        browser.close()
    srv.shutdown()
    check(results, "JS 파서: 페이지 오류 없음", len(js_errs) == 0, js_errs[:3])

    same = 0
    for i, v in enumerate(VECTORS):
        expr, title, summary, exp_m, exp_s, exp_ok = v
        jr, sr = java_rows[i], js_rows[i]
        js_ok = (sr["match"] == exp_m and sr["simplify"] == exp_s and sr["ok"] == exp_ok)
        agree = (jr["match"] == sr["match"] and jr["simplify"] == sr["simplify"] and jr["ok"] == sr["ok"] and jr["error"] == sr["error"])
        n += 1
        if js_ok:
            same += 1
        check(results, "JS 조건식 [%d] %s — Java와 결과·오류문구 동일" % (i + 1, expr), js_ok and agree, {"java": jr, "js": sr})

    passed = sum(1 for r in results if r["ok"])
    total = len(results)
    print("\n==== Java/JS 조건식 검증 %d/%d 통과 (벡터 %d개, JS·Java 완전 일치 %d개) ====" % (passed, total, len(VECTORS), same))
    with open(os.path.join(SHOTS, "java_expr_test.json"), "w", encoding="utf-8") as f:
        json.dump({"passed": passed, "total": total, "vectors": len(VECTORS), "js_java_same": same, "results": results}, f, ensure_ascii=False, indent=1)
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
