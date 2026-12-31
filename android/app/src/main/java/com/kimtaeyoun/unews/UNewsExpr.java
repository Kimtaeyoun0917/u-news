package com.kimtaeyoun.unews;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * 키워드 조건식 파서 · 평가 — docs/index.html 의 JS 파서와 같은 규칙(AOSP 의존성 없는 순수 Java).
 *
 *   AND: &  &&  AND  (또는 띄어쓰기 나열)      OR: |  ||  OR      NOT: -단어      그룹: ( )
 *
 * 예) 주식&삼성 / 유성구&(축제|공연) / 주식&삼성 -광고 / "AI 반도체"|반도체
 */
final class UNewsExpr {

    private UNewsExpr() {
    }

    private static final class Tok {
        final String t;   // TERM | AND | OR | NOT | ( | )
        final String v;   // TERM 일 때의 단어
        Tok(String t, String v) { this.t = t; this.v = v; }
    }

    private static final class Node {
        final String type;   // term | group | not | and | or
        final String value;
        final Node left, right, child;
        Node(String type, String value, Node left, Node right, Node child) {
            this.type = type; this.value = value; this.left = left; this.right = right; this.child = child;
        }
    }

    private static final class ExprError extends Exception {
        ExprError(String m) { super(m); }
    }

    static final class Parsed {
        final boolean ok;
        final String error;
        final Node ast;
        final boolean hasOp, hasParen, hasOr;
        final List<String> positives;
        Parsed(boolean ok, String error, Node ast, boolean hasOp, boolean hasParen, boolean hasOr, List<String> positives) {
            this.ok = ok; this.error = error; this.ast = ast;
            this.hasOp = hasOp; this.hasParen = hasParen; this.hasOr = hasOr; this.positives = positives;
        }
    }

    private static boolean isExprBoundary(char c) {
        return Character.isWhitespace(c) || c == '(' || c == '&' || c == '|' || c == ',' || c == ')';
    }

    private static List<Tok> tokenize(String s) throws ExprError {
        List<Tok> toks = new ArrayList<>();
        int i = 0, n = s.length();
        boolean expectOperand = true;
        while (i < n) {
            char ch = s.charAt(i);
            if (Character.isWhitespace(ch) || ch == ',') { i++; continue; }
            if (ch == '(') { toks.add(new Tok("(", null)); i++; expectOperand = true; continue; }
            if (ch == ')') { toks.add(new Tok(")", null)); i++; expectOperand = false; continue; }
            if (ch == '&') {
                if (i + 1 < n && s.charAt(i + 1) == '&') i += 2; else i++;
                toks.add(new Tok("AND", "&")); expectOperand = true; continue;
            }
            if (ch == '|') {
                if (i + 1 < n && s.charAt(i + 1) == '|') i += 2; else i++;
                toks.add(new Tok("OR", "|")); expectOperand = true; continue;
            }
            if (ch == '-' && (i == 0 || isExprBoundary(s.charAt(i - 1)))) { toks.add(new Tok("NOT", "-")); i++; continue; }
            if (ch == '"') {
                int j = s.indexOf('"', i + 1);
                if (j < 0) throw new ExprError("따옴표(\")가 닫히지 않았어요");
                String phrase = s.substring(i + 1, j).trim();
                if (phrase.isEmpty()) throw new ExprError("따옴표 안에 키워드를 넣어 주세요");
                toks.add(new Tok("TERM", phrase));
                i = j + 1; expectOperand = false; continue;
            }
            int start = i;
            while (i < n) {
                char c = s.charAt(i);
                if (Character.isWhitespace(c) || c == '(' || c == ')' || c == '&' || c == '|' || c == ',') break;
                i++;
            }
            String w = s.substring(start, i);
            if (w.equalsIgnoreCase("and")) { toks.add(new Tok("AND", w)); expectOperand = true; }
            else if (w.equalsIgnoreCase("or")) { toks.add(new Tok("OR", w)); expectOperand = true; }
            else { toks.add(new Tok("TERM", w)); expectOperand = false; }
        }
        return toks;
    }

    private static final class Parser {
        final List<Tok> toks;
        int pos = 0;
        boolean hasOp = false, hasParen = false, hasOr = false;
        final Map<String, String> positives = new LinkedHashMap<>();

        Parser(List<Tok> toks) { this.toks = toks; }

        Tok peek() { return pos < toks.size() ? toks.get(pos) : null; }

        static boolean startsOperand(Tok t) {
            return t != null && ("TERM".equals(t.t) || "(".equals(t.t) || "NOT".equals(t.t));
        }

        Node parseOr() throws ExprError {
            Node left = parseAnd();
            while (peek() != null && "OR".equals(peek().t)) {
                hasOr = true; hasOp = true; pos++;
                if (peek() == null) throw new ExprError("'|' 뒤에 키워드가 없어요");
                Node right = parseAnd();
                left = new Node("or", null, left, right, null);
            }
            return left;
        }

        Node parseAnd() throws ExprError {
            Node left = parseUnary();
            while (true) {
                Tok t = peek();
                if (t == null) break;
                if ("AND".equals(t.t)) {
                    hasOp = true; pos++;
                    if (peek() == null) throw new ExprError("'&' 뒤에 키워드가 없어요");
                    Node right = parseUnary();
                    left = new Node("and", null, left, right, null);
                } else if (startsOperand(t)) {
                    // 띄어쓰기만 있는 나열은 AND(모두 포함)로 본다
                    Node right = parseUnary();
                    left = new Node("and", null, left, right, null);
                } else break;
            }
            return left;
        }

        Node parseUnary() throws ExprError {
            Tok t = peek();
            if (t == null) throw new ExprError("키워드나 괄호가 필요해요");
            if ("NOT".equals(t.t)) { hasOp = true; pos++; return new Node("not", null, null, null, parseUnary()); }
            return parsePrimary();
        }

        Node parsePrimary() throws ExprError {
            Tok t = peek();
            if (t == null) throw new ExprError("키워드나 괄호가 필요해요");
            if ("TERM".equals(t.t)) { pos++; return new Node("term", t.v, null, null, null); }
            if ("(".equals(t.t)) {
                hasParen = true; pos++;
                Node e = parseOr();
                Tok close = peek();
                if (close == null || !")".equals(close.t)) throw new ExprError("닫는 괄호 ) 가 필요해요");
                pos++;
                return new Node("group", null, null, null, e);
            }
            if (")".equals(t.t)) throw new ExprError("여는 괄호 ( 가 부족해요");
            if ("AND".equals(t.t)) throw new ExprError("'&' 앞에 키워드가 없어요");
            if ("OR".equals(t.t)) throw new ExprError("'|' 앞에 키워드가 없어요");
            throw new ExprError("조건식을 읽지 못했어요");
        }

        void collectPositive(Node node) {
            if (node == null) return;
            if ("term".equals(node.type)) {
                String key = node.value.toLowerCase(Locale.ROOT);
                if (!positives.containsKey(key)) positives.put(key, node.value);
            } else if ("group".equals(node.type)) collectPositive(node.child);
            else if ("not".equals(node.type)) { /* 제외어는 검색어에 넣지 않는다 */ }
            else { collectPositive(node.left); collectPositive(node.right); }
        }
    }

    static Parsed parse(String src) {
        String text = src == null ? "" : src.trim();
        if (text.isEmpty()) return new Parsed(false, "키워드를 입력해 주세요", null, false, false, false, new ArrayList<String>());
        try {
            List<Tok> toks = tokenize(text);
            Parser p = new Parser(toks);
            Node ast = p.parseOr();
            Tok rest = p.peek();
            if (rest != null) {
                if (")".equals(rest.t)) throw new ExprError("여는 괄호 ( 가 부족해요");
                if ("AND".equals(rest.t)) throw new ExprError("'&' 뒤에 키워드가 없어요");
                if ("OR".equals(rest.t)) throw new ExprError("'|' 뒤에 키워드가 없어요");
                throw new ExprError("조건식을 읽지 못했어요");
            }
            p.collectPositive(ast);
            return new Parsed(true, "", ast, p.hasOp, p.hasParen, p.hasOr, new ArrayList<>(p.positives.values()));
        } catch (ExprError e) {
            return new Parsed(false, e.getMessage(), null, false, false, false, new ArrayList<String>());
        } catch (Exception e) {
            return new Parsed(false, "조건식을 읽지 못했어요", null, false, false, false, new ArrayList<String>());
        }
    }

    private static boolean eval(Node node, String hay) {
        if (node == null) return false;
        switch (node.type) {
            case "term": return hay.contains(node.value.toLowerCase(Locale.ROOT));
            case "group": return eval(node.child, hay);
            case "not": return !eval(node.child, hay);
            case "and": return eval(node.left, hay) && eval(node.right, hay);
            case "or": return eval(node.left, hay) || eval(node.right, hay);
            default: return false;
        }
    }

    /** 제목+요약이 조건식과 맞는지. 식이 문법에 맞지 않으면 전체 문구 부분 일치로 안전하게 대체한다. */
    static boolean matches(String expr, String title, String summary) {
        String raw = expr == null ? "" : expr.trim();
        if (raw.isEmpty()) return false;
        String hay = ((title == null ? "" : title) + " " + (summary == null ? "" : summary)).toLowerCase(Locale.ROOT);
        Parsed p = parse(raw);
        if (!p.ok) return hay.contains(raw.toLowerCase(Locale.ROOT));
        return eval(p.ast, hay);
    }

    /** 외부 RSS/검색에 보낼 넓은 검색어. 단순 키워드(띄어쓰기 포함)는 원문 그대로 돌려준다. */
    static String simplify(String expr) {
        String raw = expr == null ? "" : expr.trim();
        if (raw.isEmpty()) return "";
        Parsed p = parse(raw);
        if (!p.ok) return raw;
        if (!p.hasOp && !p.hasParen) return raw;
        if (p.positives.isEmpty()) return "";
        StringBuilder sb = new StringBuilder();
        String sep = p.hasOr ? " OR " : " ";
        for (String t : p.positives) {
            if (sb.length() > 0) sb.append(sep);
            sb.append(t);
        }
        return sb.toString();
    }

    /** 지역 검색어에서 기사 매칭에 쓸 핵심 지명(마지막 단어): "대전 유성구" → "유성구", "대전" → "대전". */
    static String regionFilterTerm(String q) {
        String s = q == null ? "" : q.trim();
        if (s.isEmpty()) return "";
        String[] parts = s.split("\\s+");
        return parts[parts.length - 1];
    }
}
