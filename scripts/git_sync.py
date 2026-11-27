"""매일 실행 끝에 코드 변경분만 커밋·푸시한다 (공개 저장소용).

- 올리는 대상은 .gitignore가 허용한 파일뿐이다(scripts/, README.md, run_daily.*, config/local.example.json 등).
- 커밋 전에 바뀐 내용에서 개인정보 패턴(이름·전화번호·이메일·시트 이름 등)을 찾으면
  커밋하지 않고 경고만 남긴다. 패턴 목록은 config/local.json 의 "private_patterns" 에 둔다(깃 제외).
- 원격(origin)이 없으면 커밋까지만 한다.
"""
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE_PATTERNS = [r"01[016789]-?\d{3,4}-?\d{4}", r"[\w.+-]+@(naver|gmail|daum|kakao)\.\w+",
                 "-----BEGIN " + "PRIVATE KEY"]  # 문자열을 나눠 이 파일 자체가 걸리지 않게 함


def git(*args, check=True):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8", check=check).stdout


def main():
    if not (ROOT / ".git").exists():
        print("[git_sync] 저장소 아님 — 건너뜀")
        return
    git("add", "-A")
    if not git("diff", "--cached", "--name-only").strip():
        print("[git_sync] 변경 없음")
        return
    cfg_path = ROOT / "config" / "local.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
    patterns = BASE_PATTERNS + [re.escape(p) for p in cfg.get("private_patterns", [])]
    added = "\n".join(l[1:] for l in git("diff", "--cached", "-U0").splitlines()
                      if l.startswith("+") and not l.startswith("+++"))
    hits = sorted({m.group(0) for p in patterns for m in re.finditer(p, added)})
    if hits:
        git("reset", "-q")
        print(f"[git_sync] 개인정보로 보이는 내용 발견 — 커밋 중단: {hits}")
        sys.exit(1)
    git("commit", "-q", "-m", f"daily: {date.today().isoformat()} 코드 변경 반영")
    if git("remote", check=False).strip():
        r = subprocess.run(["git", "push", "-q"], cwd=ROOT, capture_output=True, text=True)
        print("[git_sync] push", "완료" if r.returncode == 0 else f"실패: {r.stderr.strip()}")
    else:
        print("[git_sync] 커밋 완료(원격 없음)")


if __name__ == "__main__":
    main()
