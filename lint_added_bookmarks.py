#!/usr/bin/env python3
"""이번에 추가한 북마크 줄의 형식 검사.

  python3 lint_added_bookmarks.py [--base REV] [FILE ...]
        REV(기본값 HEAD) 대비 작업 트리에 추가된 줄만 본다. FILE 생략 시 모든 .md.

오류(종료 코드 1, 고친 뒤 다시 실행):
  - 요약 한 줄이 500자를 넘음
  - 요약에 GitHub star 수가 있음
  - 제목이 자리표시자(Facebook, LinkedIn, Loading… 등)이거나 주소 그대로임
  - URL에 추적 파라미터가 남아 있음
경고(종료 코드 0, 맞는지 확인):
  - 요약 한 줄이 300자를 넘음 (기본은 100자 이내, 내용이 많을 때만 300자까지)
  - 요약에 (언어, 라이선스) 꼬리표가 있음
  - 요약에 `curl … | sh` 식 설치 명령이 있음
  - 같은 들여쓰기에서 요약 줄 뒤에 링크 줄이 옴 (링크 먼저, 요약 나중)
  - 알파벳순 도구 목록에서 앞뒤 항목과 순서가 어긋남
  - http:// 주소, m. 호스트, youtu.be 주소
"""
import re
import subprocess
import sys

sys.dont_write_bytecode = True

from check_duplicate_urls import SKIP, TRACKING, urls_in

MAX_SUMMARY, LONG_SUMMARY = 500, 300
STARS = re.compile(r"\d[\d.,]*\s?[kK만천]?\+?\s*(?:stars?\b|스타\b|개의? 별)", re.IGNORECASE)
LICENSE_TAG = re.compile(r"\([^()]*\b(?:MIT|Apache[- ]2\.0|AGPL|GPL|BSD|MPL)\b[^()]*\)")
INSTALL_PIPE = re.compile(r"\b(?:curl|wget|irm)\b[^|`]*\|\s*(?:sudo\s+)?(?:ba|z)?sh\b|\|\s*iex\b")
PLACEHOLDER = re.compile(
    r"^(?:facebook|linkedin|youtube|instagram|x|twitter|loading\W*|log ?in|로그인|just a moment\W*"
    r"|untitled|제목 없음|home|404.*|access denied|attention required.*)$",
    re.IGNORECASE,
)
ITEM = re.compile(r"^(\s*)\* (.*)$")
LINK_ITEM = re.compile(r"^\[(.*)\]\((https?://[^\s)]+)\)")
TOOL_TITLE = re.compile(r"^[\w.@+/-]+(?::| —| -) ")


def added_lines(base, paths):
    diff = subprocess.run(
        ["git", "diff", "-U0", base, "--", *(paths or ["*.md"])], capture_output=True, text=True, check=True
    ).stdout
    out, name, n = {}, None, 0
    for line in diff.split("\n"):
        if line.startswith("+++ "):
            name = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("@@"):
            n = int(re.search(r"\+(\d+)", line).group(1))
        elif line.startswith("+") and name and name not in SKIP:
            out.setdefault(name, []).append(n)
            n += 1
    return out


def visible_length(text):
    """링크의 주소 부분은 빼고 센다."""
    return len(re.sub(r"\]\([^)]*\)", "]", text))


def title_of(body):
    """`* ` 뒤 본문에서 정렬·표시용 제목을 뽑는다."""
    m = LINK_ITEM.match(body)
    return m.group(1) if m else re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", body)


def sort_key(title):
    return re.sub(r"^[^0-9a-z가-힣]+", "", title.lower().replace("-", ""))


def is_tool(body):
    m = LINK_ITEM.match(body)
    if not m:
        return False
    return "github.com/" in m.group(2) or bool(TOOL_TITLE.match(m.group(1)))


def neighbours(lines, i):
    """같은 섹션에서 앞뒤의 최상위 항목 줄 번호."""
    prev = nxt = None
    j = i - 1
    while j >= 0 and not lines[j].startswith("#"):
        if lines[j].startswith("* "):
            prev = j
            break
        j -= 1
    j = i + 1
    while j < len(lines) and not lines[j].startswith("#"):
        if lines[j].startswith("* "):
            nxt = j
            break
        j += 1
    return prev, nxt


def previous_sibling(lines, i, indent):
    j = i - 1
    while j >= 0:
        m = ITEM.match(lines[j])
        if not m:
            return None
        if len(m.group(1)) < indent:
            return None
        if len(m.group(1)) == indent:
            return m.group(2)
        j -= 1
    return None


def main(argv):
    base = "HEAD"
    if argv[:1] == ["--base"]:
        base, argv = argv[1], argv[2:]
    errors, warnings = [], []

    def report(bucket, name, n, kind, text):
        bucket.append(f"{name}:{n}  {kind}: {text.strip()[:100]}")

    for name, numbers in added_lines(base, argv).items():
        with open(name, encoding="utf-8", errors="replace") as f:
            lines = f.read().split("\n")
        added = set(numbers)
        for n in numbers:
            if n > len(lines):
                continue
            line = lines[n - 1]
            m = ITEM.match(line)
            if not m:
                continue
            indent, body = len(m.group(1)), m.group(2)
            link = LINK_ITEM.match(body)
            for url in urls_in(line):
                query = url.split("?", 1)[1].split("#")[0] if "?" in url else ""
                if any(TRACKING.match(part.split("=")[0]) for part in query.split("&") if part):
                    report(errors, name, n, "추적 파라미터", url)
                if re.match(r"https?://(?:www\.|m\.)?(?:youtube\.com|youtu\.be)/", url) and re.search(r"[?&](?:si|feature)=", url):
                    report(errors, name, n, "추적 파라미터", url)
                if url.startswith("http://"):
                    report(warnings, name, n, "http 주소", url)
                if re.match(r"https?://(?:m|mobile)\.", url) or "//youtu.be/" in url:
                    report(warnings, name, n, "모바일·단축 주소", url)
            if link:
                title = link.group(1).strip()
                if PLACEHOLDER.match(title) or title.startswith(("http://", "https://")):
                    report(errors, name, n, "자리표시자 제목", body)
            if indent > 0 and not link:  # 요약 줄
                length = visible_length(body)
                if length > MAX_SUMMARY:
                    report(errors, name, n, f"요약 {length}자(최대 {MAX_SUMMARY}자)", body)
                elif length > LONG_SUMMARY:
                    report(warnings, name, n, f"요약 {length}자({LONG_SUMMARY}자 초과)", body)
                if STARS.search(body):
                    report(errors, name, n, "star 수", body)
                if LICENSE_TAG.search(body):
                    report(warnings, name, n, "라이선스 꼬리표", body)
                if INSTALL_PIPE.search(body):
                    report(warnings, name, n, "설치 파이프 명령", body)
            if indent > 0 and link:
                sibling = previous_sibling(lines, n - 1, indent)
                if sibling is not None and not sibling.startswith("["):
                    report(warnings, name, n, "요약 뒤 링크", body)
            if indent == 0 and is_tool(body):
                key = sort_key(title_of(body))
                prev, nxt = neighbours(lines, n - 1)
                wrong = None
                if prev is not None and (prev + 1) not in added and is_tool(lines[prev][2:]):
                    if sort_key(title_of(lines[prev][2:])) > key:
                        wrong = f"앞 항목보다 앞서야 함 ← {lines[prev][2:60]}"
                if nxt is not None and (nxt + 1) not in added and is_tool(lines[nxt][2:]):
                    if sort_key(title_of(lines[nxt][2:])) < key:
                        wrong = f"뒤 항목보다 뒤여야 함 → {lines[nxt][2:60]}"
                if wrong:
                    report(warnings, name, n, "알파벳 순서", f"{title_of(body)[:40]} — {wrong}")
    for row in errors:
        print("오류  " + row)
    for row in warnings:
        print("경고  " + row)
    print(f"형식 검사: 오류 {len(errors)}건, 경고 {len(warnings)}건")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
