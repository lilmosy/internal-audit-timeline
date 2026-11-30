// 정적 데모: 파이썬 엔진(src/)을 Pyodide 로 브라우저 안에서 돌리고, 화면이 보내는 /api/* 요청을 엔진 호출로 바꾼다.
// 외부로 나가는 요청은 Pyodide 를 받는 것뿐이고, 입력한 내용은 이 탭 안에만 남는다.
(() => {
  const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.26.4/full/";
  const KEY = "audit-demo-events";
  const real = window.fetch.bind(window);
  let engine;

  async function boot() {
    await new Promise((ok, fail) => {
      const s = document.createElement("script");
      s.src = PYODIDE + "pyodide.js"; s.onload = ok; s.onerror = () => fail(new Error("Pyodide 를 받지 못했습니다"));
      document.head.append(s);
    });
    const py = await loadPyodide({ indexURL: PYODIDE });
    py.unpackArchive(await (await real("app.zip")).arrayBuffer(), "zip", { extractDir: "/app" });
    py.runPython(`
import sys, json
sys.path.insert(0, "/app")
from src import api, scenarios
_events = []

def _call(method, path, query, body, saved):
    global _events
    if saved:
        _events = json.loads(saved)
    q, b = json.loads(query), json.loads(body or "{}")
    ext = q.get("ext", "1") != "0"
    code = 200
    try:
        if path == "/api/view": out = api.view(_events, ext=ext)
        elif path == "/api/events": out = _events
        elif path == "/api/event":
            _events = api.accept(_events, b); out = api.view(_events, ext=ext)
        elif path == "/api/reset":
            _events = []; out = api.view(_events)
        elif path == "/api/rawfile": out = api.rawfile(q.get("name", ""))
        elif path == "/api/source": out = api.source(q.get("ref", ""), _events)
        elif path == "/api/scenarios": out = scenarios.listing()
        elif path == "/api/scenarios/check": out = [scenarios.check(s["key"]) for s in scenarios.SCENARIOS]
        elif path == "/api/scenario":
            if b.get("key") not in scenarios.BY_KEY: raise api.NotFound("모르는 시나리오입니다")
            _events = scenarios.build(b["key"]); out = api.view(_events); out["scenario_result"] = scenarios.check(b["key"], _events)
        else: raise api.NotFound("없는 주소입니다")
    except api.Rejected as ex: code, out = 400, {"detail": str(ex)}
    except api.NotFound as ex: code, out = 404, {"detail": str(ex)}
    return json.dumps([code, out, _events], ensure_ascii=False)
`);
    const call = py.globals.get("_call");
    let saved = null;
    try { saved = sessionStorage.getItem(KEY); } catch { /* 저장을 막은 브라우저 */ }
    return (method, url, body) => {
      const [code, out, events] = JSON.parse(call(method, url.pathname, JSON.stringify(Object.fromEntries(url.searchParams)), body || "", saved || ""));
      saved = null;
      try { sessionStorage.setItem(KEY, JSON.stringify(events)); } catch { /* 저장을 막은 브라우저 */ }
      return new Response(JSON.stringify(out), { status: code, headers: { "Content-Type": "application/json" } });
    };
  }

  window.fetch = async (input, init = {}) => {
    const path = input instanceof Request ? input.url : String(input);
    if (!path.startsWith("/api/")) return real(input, init);
    try {
      engine ??= boot();
      return (await engine)(init.method || "GET", new URL(path, "http://demo"), init.body);
    } catch (e) {
      document.getElementById("main").innerHTML = '<p class="muted pad">데모를 열지 못했습니다. 인터넷 연결을 확인하고 새로 고쳐 주세요.</p>';
      throw e;
    }
  };
})();
