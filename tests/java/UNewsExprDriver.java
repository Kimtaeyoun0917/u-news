package com.kimtaeyoun.unews;

import java.io.BufferedReader;
import java.io.FileInputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;

/**
 * 테스트 드라이버 — UTF-8 TSV(표현식 \t 제목 \t 요약)를 읽어 UNewsExpr 결과를 한 줄씩 출력한다.
 * tests/java_expr_test.py 가 JS 파서와 같은 결과인지 대조할 때 실행한다.
 */
public class UNewsExprDriver {
    public static void main(String[] args) throws Exception {
        String path = args.length > 0 ? args[0] : null;
        BufferedReader br = new BufferedReader(new InputStreamReader(
                path == null ? System.in : new FileInputStream(path), StandardCharsets.UTF_8));
        String line;
        while ((line = br.readLine()) != null) {
            if (line.isEmpty()) continue;
            String[] f = line.split("\t", -1);
            String expr = f.length > 0 ? f[0] : "";
            String title = f.length > 1 ? f[1] : "";
            String summary = f.length > 2 ? f[2] : "";
            UNewsExpr.Parsed p = UNewsExpr.parse(expr);
            boolean m = UNewsExpr.matches(expr, title, summary);
            String s = UNewsExpr.simplify(expr);
            System.out.println("RESULT\t" + (m ? "1" : "0") + "\t" + (p.ok ? "1" : "0") + "\t" + p.error + "\t" + s);
        }
        br.close();
    }
}
