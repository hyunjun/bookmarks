#!/usr/bin/env python3
"""북마크 중복 검사.

  python3 check_duplicate_urls.py URL [URL ...] [이름 ...]
        저장 전: 이미 있는 주소인지 조회. http(s)로 시작하지 않는 인자는 이름(프로젝트·제목)으로 보고
        모든 .md에서 대소문자 구분 없이 찾는다.
  python3 check_duplicate_urls.py --diff [--base REV] [FILE ...]
        저장 후: 커밋 전 변경분이 중복을 만들었는지 검사 (REV 기본값 HEAD, FILE 생략 시 모든 .md)

"동일"은 문자열이 완전히 같은 주소.
"유사"는 같은 글·같은 저장소인데 표기만 다른 주소 — http/https, www·m. 호스트, 끝의 '/', 추적 파라미터,
  언어 접두어(/ko/, /ko-KR/ …), GitHub 대소문자, YouTube 주소 형태(watch·youtu.be·shorts·t=), arXiv 주소 형태(abs·html·pdf·버전).
"이름"은 주소는 다르지만 같은 것일 수 있는 항목 — 소유자만 다른 같은 이름의 GitHub 저장소, 이름 인자가 들어 있는 줄. 경고일 뿐이다.

종료 코드 1: 동일이 있을 때, 그리고 유사가 있을 때. 단 --diff에서는 같은 항목(같은 최상위 `* ` 블록) 안에
함께 적힌 유사 주소는 허용한다(원문과 다른 형태의 주소를 나란히 둔 경우).
"""
import glob
import re
import subprocess
import sys
from urllib.parse import parse_qs, parse_qsl, urlencode, urlsplit

SKIP = {"CLAUDE.md", "README.md", "SUMMARY.md"}
# 저장할 때 URL에서 떼는 추적 파라미터. /bookmark·/raindrop 문서는 이 목록을 기준으로 삼는다.
TRACKING = re.compile(
    r"^(utm_.*|fbclid|mibextid|trk|aem_.*|rdid|rcm|__cft__.*|__tn__|ref|refId|trackingId"
    r"|highlightedUpdateUrn|highlightedUpdateType|origin|gclid|msclkid|igshid|igsh)$"
)
LOCALE = re.compile(
    r"^/(?:ko|kr|en|ja|jp|zh|cn|tw|de|fr|es|it|pt|ru)(?:-[A-Za-z]{2,4})?(?=/)", re.IGNORECASE
)
ARXIV = re.compile(r"^/(?:abs|html|pdf)/(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?$")
NAME_HITS = 8


def urls_in(line):
    out, i = [], 0
    while True:
        j = line.find("](", i)
        if j < 0:
            return out
        k, depth = j + 2, 1
        while k < len(line) and depth > 0:
            c = line[k]
            if c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
            elif c in " \t\n":
                break
            k += 1
        url = line[j + 2 : k - 1] if depth == 0 else line[j + 2 : k]
        i = k
        if url.startswith(("http://", "https://")):
            out.append(url)


def normalize(url):
    p = urlsplit(url)
    host = p.netloc.lower()
    for prefix in ("www.", "m.", "mobile."):
        if host.startswith(prefix):
            host = host[len(prefix) :]
    path = p.path.rstrip("/")
    if host in ("youtube.com", "youtu.be", "music.youtube.com"):
        vid = None
        if host == "youtu.be":
            vid = path.lstrip("/")
        elif path == "/watch":
            vid = (parse_qs(p.query).get("v") or [None])[0]
        elif path.startswith(("/shorts/", "/embed/", "/live/")):
            vid = path.split("/")[2]
        if vid:
            return "youtube:" + vid
    if host == "arxiv.org":
        m = ARXIV.match(path)
        if m:
            return "arxiv:" + m.group(1)
    if host == "github.com":  # GitHub은 소유자·저장소 이름의 대소문자를 구분하지 않는다
        path = path.lower()
    else:
        path = LOCALE.sub("", path)
    query = urlencode([(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not TRACKING.match(k)])
    return host + path + ("?" + query if query else "")


def github_repo(url):
    """github.com/소유자/저장소 형태면 (소유자, 저장소)를 소문자로 돌려준다."""
    p = urlsplit(url)
    if p.netloc.lower() not in ("github.com", "www.github.com"):
        return None
    parts = [x for x in p.path.split("/") if x]
    if len(parts) < 2 or parts[0] in ("topics", "orgs", "sponsors", "marketplace", "features"):
        return None
    return parts[0].lower(), parts[1].lower()


def index():
    exact, similar, repos, lines = {}, {}, {}, []
    for name in sorted(glob.glob("*.md")):
        if name in SKIP:
            continue
        block = 0
        with open(name, encoding="utf-8", errors="replace") as f:
            for n, line in enumerate(f, 1):
                if line.startswith(("* ", "#")):
                    block = n
                lines.append((name, n, line.rstrip("\n")))
                for url in urls_in(line):
                    exact.setdefault(url, []).append((name, n, block))
                    similar.setdefault(normalize(url), []).append((name, n, url, block))
                    repo = github_repo(url)
                    if repo:
                        repos.setdefault(repo[1], []).append((name, n, url, repo[0]))
    return exact, similar, repos, lines


def added_urls(base, paths):
    diff = subprocess.run(
        ["git", "diff", "-U0", base, "--", *(paths or ["*.md"])], capture_output=True, text=True, check=True
    ).stdout
    found = []
    for line in diff.split("\n"):
        if line.startswith("+") and not line.startswith("+++"):
            for url in urls_in(line[1:]):
                if url not in found:
                    found.append(url)
    return found


def show(label, head, rows):
    print(f"{label}  {head}")
    for row in rows[:NAME_HITS]:
        print("        " + row)
    if len(rows) > NAME_HITS:
        print(f"        … 외 {len(rows) - NAME_HITS}건")


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    exact, similar, repos, lines = index()
    after_save = argv[0] == "--diff"
    names = []
    if after_save:
        rest, base = argv[1:], "HEAD"
        if rest[:1] == ["--base"]:
            base, rest = rest[1], rest[2:]
        targets = added_urls(base, rest)
    else:
        targets = [a for a in argv if a.startswith(("http://", "https://"))]
        names = [a for a in argv if not a.startswith(("http://", "https://"))]
    limit = 1 if after_save else 0  # 저장 후에는 방금 넣은 한 건은 정상
    dup = False
    for url in targets:
        same = exact.get(url, [])
        near = [(f, n, u, b) for f, n, u, b in similar.get(normalize(url), []) if u != url]
        if len(same) > limit:
            dup = True
            show("동일", url, [f"{f}:{n}" for f, n, _ in same])
        if near:
            own = {(f, b) for f, _, b in same}
            outside = [x for x in near if (x[0], x[3]) not in own] if after_save else near
            if outside:
                dup = True
                show("유사", url, [f"{f}:{n}  {u}" for f, n, u, _ in outside])
            else:
                show("유사(같은 항목 안, 허용)", url, [f"{f}:{n}  {u}" for f, n, u, _ in near])
        repo = github_repo(url)
        if repo:
            others = [(f, n, u) for f, n, u, owner in repos.get(repo[1], []) if owner != repo[0]]
            if others:
                show("이름", f"{url}  (소유자만 다른 같은 이름의 저장소 — 이전·포크인지 확인)", [f"{f}:{n}  {u}" for f, n, u in others])
    for name in names:
        key = name.lower()
        hits = [f"{f}:{n}  {text.strip()[:110]}" for f, n, text in lines if key in text.lower()]
        if hits:
            show("이름", f"{name}  (이 이름이 들어 있는 줄 — 같은 프로젝트·같은 글인지 확인)", hits)
        else:
            print(f"이름  {name}  없음")
    if after_save:
        print(f"추가된 주소 {len(targets)}개 검사, 동일·유사 중복 {'있음' if dup else '없음'}")
    elif not dup:
        print("동일·유사 주소 없음")
    return 1 if dup else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
