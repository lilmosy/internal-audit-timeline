"""화면에 보낼 값을 만들고 사건을 받는 곳. 웹 서버(server.py)와 브라우저 데모(docs/)가 같이 쓴다."""
import re
from datetime import datetime
from pathlib import Path

from . import ai, extra
from .diff import focus, last_change, steps
from .load import mock_presets
from .view import View
from .workflow import Engine

RAW = Path(__file__).resolve().parent.parent / "data" / "raw"
RAW_FILES = ("agencies.csv", "collections.csv", "rebates.csv")


class NotFound(Exception):
    pass


class Rejected(Exception):
    pass


def view(events, ext=True):
    eng = Engine(events)
    out = View(eng, ext=ext, ai_status=ai.status(), presets=mock_presets()).build()
    out["steps"] = steps(eng, events)
    out["change"] = last_change(events, Engine)
    out["focus"] = focus(eng, events, out["change"])
    extra.attach(out, eng, events)
    return out


def raw_row(fname, pick):
    lines = (RAW / fname).read_text(encoding="utf-8").splitlines()
    header = lines[0].split("|")
    for n, line in enumerate(lines[1:], start=2):
        vals = line.split("|")
        if pick(n, vals):
            return {"title": f"{fname} {n}행", "file": f"data/raw/{fname}", "origin": f"data/raw/{fname}", "row": n,
                    "label": "원본", "cols": [{"k": k, "v": v} for k, v in zip(header, vals)]}
    return None


def rawfile(name):
    """왼쪽 '원본 데이터': 원본 파일 하나를 읽기 전용으로 통째로 보여 준다."""
    if name not in RAW_FILES:
        raise NotFound("모르는 파일입니다")
    lines = (RAW / name).read_text(encoding="utf-8").splitlines()
    return {"file": name, "origin": f"data/raw/{name}", "header": lines[0].split("|"), "rows": [x.split("|") for x in lines[1:] if x]}


def source(ref, events):
    """출처 문구(예: '마스터 agencies 12행', 'DP-00013', 'RB-00054', 'DP-M001')를 원본 행으로 보여 준다."""
    m = re.search(r"agencies (\d+)행", ref)
    if m:
        return raw_row("agencies.csv", lambda n, v: n == int(m.group(1)))
    m = re.search(r"DP-M\d+", ref)
    if m:
        ev = next((e for e in events if e.get("type") == "deposit" and e.get("deposit_id") == m.group(0)), None)
        if ev:
            return {"title": f"{m.group(0)} 새 입금", "file": "사건 기록", "origin": "모의 입력 (시연용, 원본 아님)",
                    "label": "모의", "cols": [{"k": k, "v": str(ev.get(k, ""))} for k in ("deposit_id", "agency", "account", "amount", "date")]}
    m = re.search(r"DP-\d{5}", ref)
    if m:
        return raw_row("collections.csv", lambda n, v: v[0] == m.group(0))
    m = re.search(r"RB-\d{5}", ref)
    if m:
        return raw_row("rebates.csv", lambda n, v: v[0] == m.group(0))
    raise NotFound("원본 행을 찾지 못했습니다")


ACTOR = {
    "intake": "영업지원팀", "approve_batch": "영업지원팀", "reject_item": "영업지원팀", "submit": "영업지원팀",
    "ai_draft": "영업지원팀", "reply_decision": "영업지원팀", "known_confirm": "영업지원팀", "account_confirm": "영업지원팀", "close_cycle": "영업지원팀",
    "exec_approve": "영업임원", "exec_conditional": "영업임원", "cond_reply": "회계·자금", "exec_reject": "영업임원", "group_keep": "영업임원", "group_release": "영업임원",
    "post_approve": "영업임원", "post_reject": "영업임원", "to_audit": "영업임원", "audit_decide": "내부감사",
    "pay_execute": "회계·자금", "payee_check_request": "회계·자금", "recon_memo": "회계·자금", "recon_resolve": "회계·자금", "bank_recheck_resolve": "회계·자금",
    "reply": "대리점 [모의]", "deposit": "은행 입금 [모의]", "master_change": "대리점 신고 [모의]",
    "bank_reply": "은행 [모의]", "payee_check_reply": "대리점 [모의]", "advance": "시연 장치",
}


def enrich(events, e):
    """AI 호출처럼 한 번만 해야 하는 일은 여기서 하고, 결과를 사건에 담아 저장한다."""
    eng = Engine(events)
    e.setdefault("actor", ACTOR.get(e["type"], ""))
    e["event_date"] = eng.today     # 이 사건을 처리한 날 (화면 입력값과 이름이 겹치지 않게 따로 둔다)
    e["recorded_at"] = datetime.now().isoformat(timespec="seconds")
    if e["type"] in ("deposit", "master_change", "reply", "bank_reply", "payee_check_reply"):
        e["label"] = "모의"
    if e["type"] == "request_explanation" and not e.get("actor_set"):
        e["actor"] = "영업임원" if e.get("req") else "영업지원팀"
    if e["type"] == "reply" and not e.get("extraction"):
        som = eng.soms[e["som"]]
        v = View(eng, presets=mock_presets())
        key = "+".join(sorted(som["agencies"]))
        presets = mock_presets().get("replies", {}).get(key, [])
        n_prev = len([s for s in eng.soms.values() if "+".join(sorted(s["agencies"])) == key and s["id"] < som["id"]])
        fb = None
        if presets and e["text"].strip() == presets[min(n_prev, len(presets) - 1)]["text"].strip():
            fb = presets[min(n_prev, len(presets) - 1)]["fallback_extraction"]
        context = "겹친 항목:\n" + "\n".join(
            f"- {x['pair']}: " + ", ".join(f"{i['item']}={i['value']}" for i in x["items"])
            for x in v.evidence(set(som["agencies"]), v.links_route)
        ) + f"\n요청서:\n{som['letter']}\n오늘: {eng.today}"
        ext, meta = ai.read_reply(e["text"], context, fb)
        e["extraction"], e["ai"] = ext, meta
    if e["type"] == "ai_draft":
        v = View(eng, presets=mock_presets())
        mem = e["key"].split("+")
        facts = v.submit_facts(mem)
        base = (e.get("base") or "").strip() or facts["template"]     # 지금 화면의 문장(고친 것 포함)을 다듬는다
        text, meta = ai.draft_memo(facts["text"], base)
        e["text"], e["source"] = text, ("AI 다듬기 · Claude " + meta.get("model", "")) if meta["source"] == "claude" else "AI 다듬기 실패 → 양식 그대로"
        e["ai"] = meta
    if e["type"] in ("post_approve", "post_reject", "audit_decide"):
        e["cls_snapshot"] = {x["rb"]: x["cls"] for x in eng.past if x["rb"] in e.get("rbs", [])}
    return e


def accept(events, e):
    """사건 하나를 받아 검사하고, 받아들인 사건 목록을 새로 돌려준다."""
    if "type" not in e:
        raise Rejected("type 없음")
    e = enrich(events, e)
    try:
        Engine(events + [e])
    except (ValueError, KeyError) as ex:
        raise Rejected(f"처리할 수 없습니다: {ex}") from ex
    return events + [e]
