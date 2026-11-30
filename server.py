"""샘플코스메틱 장려금 controldeck 서버.

실행: python server.py  →  http://localhost:8000
API
  GET  /api/view?ext=1        지금 상태 (ext=0 이면 과거 재검토를 확장 끈 결과로 보여줌, 보기 전용)
  POST /api/event             사건 하나 넣기 (버튼·모의 입력·날짜 진행)
  POST /api/reset             초기화 (내 사건 기록 비우기 → 7/1 아침)

방문자마다 사건 기록을 따로 둔다: 처음 들어오면 브라우저에 무작위 번호(쿠키 cd_sid)를 주고,
state/sessions/<번호>.json 에 그 사람의 사건만 쌓는다. 그래서 여러 사람이 동시에 써도 서로의 상태가 섞이지 않고,
[초기화]는 자기 기록만 비운다.
"""
import json
import os
import re
import secrets
import threading
from pathlib import Path

import uvicorn
from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from src import api, scenarios

BASE = Path(__file__).resolve().parent
STATE = os.environ.get("CD_STATE") or None   # 파일 하나를 모두가 같이 쓰게 하려면 경로를 넣는다 (테스트·캡처용)
SESSIONS = BASE / "state" / "sessions"
MAX_SESSIONS = 500                # 기록 파일이 이보다 많아지면 가장 오래된 것부터 지운다
SID_COOKIE = "cd_sid"
SID_RE = re.compile(r"^[0-9a-f]{32}$")
_locks = {}
_locks_guard = threading.Lock()

app = FastAPI(title="샘플코스메틱 장려금 controldeck")
app.mount("/static", StaticFiles(directory=BASE / "ui"), name="static")


@app.middleware("http")
async def visitor(request: Request, call_next):
    """방문자 번호가 없거나 모양이 틀리면 새로 만들어 쿠키로 준다."""
    sid = request.cookies.get(SID_COOKIE, "")
    new = not SID_RE.match(sid)
    if new:
        sid = secrets.token_hex(16)
    request.state.sid = sid
    resp = await call_next(request)
    if new:
        resp.set_cookie(SID_COOKIE, sid, max_age=60 * 60 * 24 * 30, httponly=True, samesite="lax")
    return resp


def lock_for(sid):
    with _locks_guard:
        return _locks.setdefault(sid, threading.Lock())


def state_file(sid):
    return Path(STATE) if STATE is not None else SESSIONS / f"{sid}.json"


def load_events(sid):
    f = state_file(sid)
    if not f.exists():
        return []
    txt = f.read_text(encoding="utf-8").strip()
    return json.loads(txt) if txt else []


def prune_sessions():
    files = sorted(SESSIONS.glob("*.json"), key=lambda f: f.stat().st_mtime)
    for f in files[:max(0, len(files) - MAX_SESSIONS)]:
        f.unlink(missing_ok=True)


def save_events(sid, events):
    f = state_file(sid)
    first = not f.exists()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(events, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, f)
    if first and STATE is None:
        prune_sessions()


@app.exception_handler(api.NotFound)
def _not_found(_, ex):
    return JSONResponse({"detail": str(ex)}, status_code=404)


@app.exception_handler(api.Rejected)
def _rejected(_, ex):
    return JSONResponse({"detail": str(ex)}, status_code=400)


@app.get("/api/rawfile")
def rawfile(name: str):
    return api.rawfile(name)


@app.get("/api/source")
def source(ref: str, request: Request):
    return api.source(ref, load_events(request.state.sid))


@app.get("/")
def index():
    """화면 파일이 바뀌면 브라우저가 예전 CSS·JS를 캐시에서 쓰지 않도록 버전 번호를 붙인다."""
    html = (BASE / "ui" / "index.html").read_text(encoding="utf-8")
    for name in ("app.js", "style.css", "shell.js", "shell.css"):
        ver = int((BASE / "ui" / name).stat().st_mtime)
        html = html.replace(f"/static/{name}", f"/static/{name}?v={ver}")
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})


@app.get("/healthz")
def healthz():
    return "ok"


@app.get("/api/view")
def get_view(request: Request, ext: int = 1):
    sid = request.state.sid
    with lock_for(sid):
        return api.view(load_events(sid), ext=bool(ext))


@app.get("/api/events")
def get_events(request: Request):
    return load_events(request.state.sid)


@app.post("/api/reset")
def reset(request: Request):
    sid = request.state.sid
    with lock_for(sid):
        save_events(sid, [])
        return api.view([])


@app.get("/api/scenarios")
def scenario_list():
    return scenarios.listing()


@app.post("/api/scenario")
def scenario_run(request: Request, body: dict = Body(...)):
    """시나리오 하나를 내 기록에 다시 깐다 (초기화 뒤 사건을 순서대로 쌓음). 결과가 기대와 맞는지도 같이 돌려준다."""
    key = body.get("key")
    if key not in scenarios.BY_KEY:
        raise HTTPException(404, "모르는 시나리오입니다")
    sid = request.state.sid
    with lock_for(sid):
        events = scenarios.build(key)
        save_events(sid, events)
        out = api.view(events)
        out["scenario_result"] = scenarios.check(key, events)
        return out


@app.get("/api/scenarios/check")
def scenario_check_all():
    """전체 검증: 모든 시나리오를 처음부터 돌려 기대 결과와 맞는지 본다 (내 기록은 건드리지 않음)."""
    return [scenarios.check(s["key"]) for s in scenarios.SCENARIOS]


@app.post("/api/event")
def post_event(request: Request, e: dict = Body(...), ext: int = 1):
    sid = request.state.sid
    with lock_for(sid):
        events = api.accept(load_events(sid), e)
        save_events(sid, events)
        return api.view(events, ext=bool(ext))


if __name__ == "__main__":
    uvicorn.run(app, host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", 8000)))
