#!/bin/sh
AMEND=""
ALLOW_DUP=""
NO_LINT=""
FILENAMES=()
for arg in "$@"; do
  if [ "$arg" = "--amend" ]; then
    AMEND="--amend"
  elif [ "$arg" = "--allow-dup" ]; then
    ALLOW_DUP="1"
  elif [ "$arg" = "--no-lint" ]; then
    NO_LINT="1"
  else
    FILENAMES+=("$arg")
  fi
done
PYTHON3=$(which python3)

# 표준입력을 클립보드에 넣는다. 쓸 수 있는 클립보드가 없으면 실패(1)를 반환한다.
# 브라우저 터미널(orca, ttyd, jupyter)에서는 서버가 클립보드에 접근할 수 없어 항상 실패한다.
copy_to_clipboard() {
  if [ "$(uname -s)" = "Darwin" ]; then
    pbcopy
  elif [ -n "$WAYLAND_DISPLAY" ] && command -v wl-copy >/dev/null 2>&1; then
    wl-copy
  elif [ -n "$DISPLAY" ] && command -v xclip >/dev/null 2>&1; then
    xclip -selection clipboard >/dev/null 2>&1
  elif [ -n "$DISPLAY" ] && command -v xsel >/dev/null 2>&1; then
    xsel --clipboard --input
  else
    return 1
  fi
}

if [ ${#FILENAMES[@]} -eq 0 ]; then
  exit 1
fi

for FILENAME in "${FILENAMES[@]}"
do
  echo "$FILENAME"
done

# 이번 커밋에 추가되는 URL이 저장소에 이미 있으면(동일, 또는 표기만 다른 유사 주소) 멈춘다. 의도한 중복이면 --allow-dup.
if [ -z "$ALLOW_DUP" ]; then
  if [ -n "$AMEND" ]; then
    DUP_BASE="HEAD~1"
  else
    DUP_BASE="HEAD"
  fi
  if ! $PYTHON3 check_duplicate_urls.py --diff --base "$DUP_BASE" "${FILENAMES[@]}"; then
    echo "중복 URL이 있어 커밋을 멈춥니다. 그대로 커밋하려면 --allow-dup을 붙이세요."
    exit 1
  fi
fi

# 추가된 줄의 형식 검사(요약 길이, star 수, 자리표시자 제목, 추적 파라미터). 오류가 있으면 멈춘다. 건너뛰려면 --no-lint.
if [ -z "$NO_LINT" ]; then
  if [ -n "$AMEND" ]; then LINT_BASE="HEAD~1"; else LINT_BASE="HEAD"; fi
  if ! $PYTHON3 lint_added_bookmarks.py --base "$LINT_BASE" "${FILENAMES[@]}"; then
    echo "형식 오류가 있어 커밋을 멈춥니다. 그대로 커밋하려면 --no-lint를 붙이세요."
    exit 1
  fi
fi

# '@@' hunk 헤더도 함께 넘긴다 — subject 생성 시 hunk 단위로 북마크 그룹을 구분하기 위함.
# (replace_commit_message.py가 본문에서는 '@@' 라인을 무시하므로 본문 출력은 동일)
# 컨텍스트는 기본값(-U3)을 유지한다 — -U0은 한 북마크 그룹의 두 삽입 지점을
# 별개 hunk로 쪼개서 실측 일치율이 오히려 떨어졌다(399커밋 기준 312→309).
GREP_PATTERN='^@@\|^[+-][ ]\{0,\}[#\*]\{1,\}[ ]\{0,\}[^+]'
# HEAD 기준으로 비교해야 이미 git add된 변경도 포함된다(커밋을 취소하고 다시 실행하는 경우).
if [ -n "$AMEND" ]; then DIFF_BASE="HEAD~1"; else DIFF_BASE="HEAD"; fi
MESSAGE_FILE="$(git rev-parse --absolute-git-dir)/COMMIT_HELPER_MSG"
git diff "$DIFF_BASE" -- "${FILENAMES[@]}" | grep "$GREP_PATTERN" | $PYTHON3 replace_commit_message.py > "$MESSAGE_FILE"

git add "${FILENAMES[@]}"

if copy_to_clipboard < "$MESSAGE_FILE"; then
  echo "커밋 메시지를 클립보드에 넣었습니다."
  git commit $AMEND
else
  # 클립보드가 없으면 메시지를 채운 채로 편집기를 연다. 저장하지 않고 닫아도 커밋되므로 취소는 vim에서 :cq
  echo "메시지를 채워 편집기를 엽니다. 커밋하려면 :wq, 취소하려면 :cq"
  git commit $AMEND -e -F "$MESSAGE_FILE"
fi
