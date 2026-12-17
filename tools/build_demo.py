"""브라우저 데모(docs/) 만들기: python tools/build_demo.py

화면 파일은 ui/ 그대로 쓰고, 파이썬 엔진과 데이터는 app.zip 하나로 묶는다.
브라우저에서는 Pyodide 가 같은 엔진을 돌리고, boot.js 가 /api/* 요청을 엔진 호출로 바꾼다. 서버와 API 키가 필요 없다.
"""
import shutil
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DOCS = BASE / "docs"
KEEP = {"boot.js"}

(DOCS / "static").mkdir(parents=True, exist_ok=True)
for f in (BASE / "ui").iterdir():
    if f.suffix in (".js", ".css") and f.stem != "shell":      # 데모는 부서 탭 화면만 쓴다
        shutil.copy(f, DOCS / "static" / f.name)

with zipfile.ZipFile(DOCS / "app.zip", "w", zipfile.ZIP_DEFLATED) as z:
    files = list((BASE / "src").glob("*.py")) + [p for p in (BASE / "data").rglob("*") if p.is_file()] + list((BASE / "prompts").glob("*.md"))
    for f in sorted(files):
        info = zipfile.ZipInfo(str(f.relative_to(BASE)), date_time=(2026, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        z.writestr(info, f.read_bytes())

html = (BASE / "ui" / "index.html").read_text(encoding="utf-8").replace("/static/", "static/")
html = html.replace('<script src="static/app.js">', '<script src="boot.js"></script>\n<script src="static/app.js">')
html = html.replace('<link rel="stylesheet" href="static/shell.css">\n', "").replace('<script src="static/shell.js"></script>\n', "")
html = html.replace("불러오는 중…", "처음 여는 중입니다. 판정 엔진을 브라우저로 불러옵니다 (10초 안팎).")
(DOCS / "index.html").write_text(html, encoding="utf-8")
(DOCS / ".nojekyll").write_text("")
print("docs/ 준비됨", (DOCS / "app.zip").stat().st_size // 1024, "KB")
