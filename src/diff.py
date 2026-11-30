"""사건 하나 전후의 상태를 비교해 "방금 바뀐 것"을 만든다. 그리고 지금 업무가 어느 단계인지 계산한다."""
from collections import Counter

from .common import fmt_date

STEPS = ["접수·검사", "전결·상신", "임원 결재·소명", "지급·대사", "정보 변경", "다시 판단"]
EVENT_STEP = {
    "intake": 0, "approve_batch": 1, "reject_item": 1, "submit": 1, "ai_draft": 1,
    "exec_approve": 2, "exec_reject": 2, "request_explanation": 2, "reply": 2, "group_keep": 2, "group_release": 2,
    "reply_decision": 4, "known_confirm": 4, "deposit": 4, "master_change": 4, "account_confirm": 4,
    "pay_execute": 3, "bank_reply": 3, "recon_memo": 3, "recon_resolve": 3, "bank_recheck_resolve": 3, "payee_check_request": 3, "payee_check_reply": 3, "close_cycle": 3,
    "post_approve": 5, "post_reject": 5, "to_audit": 5, "audit_decide": 5,
}
EVENT_LABEL = {
    "intake": "6월분 정산 요청 접수", "approve_batch": "전결 승인", "reject_item": "반려", "submit": "영업임원에게 상신",
    "ai_draft": "상신서 AI 초안", "exec_approve": "영업임원 승인", "exec_reject": "영업임원 반려",
    "request_explanation": "소명 요청", "reply": "소명 회신 도착 [모의]", "reply_decision": "회신 반영 결정", "known_confirm": "회사 접수 기록 확인",
    "deposit": "새 입금 [모의]", "master_change": "대리점 정보 신고 [모의]", "account_confirm": "계좌 확인 반영",
    "group_keep": "그룹 유지", "group_release": "그룹 해제", "post_approve": "사후 결재", "post_reject": "사후 결재 거부", "to_audit": "내부감사로",
    "audit_decide": "내부감사 결정", "pay_execute": "지급 실행", "bank_reply": "은행 회신 [모의]", "recon_memo": "대사 메모", "recon_resolve": "대사 차이 해결 확정", "bank_recheck_resolve": "은행 결과 재확인 해결",
    "payee_check_request": "수취계좌 확인 요청", "payee_check_reply": "수취계좌 확인 회신 [모의]",
    "close_cycle": "6월 회차 마감", "advance": "날짜 진행",
}


def snapshot(eng):
    g, _ = eng.routing_groups()
    groups = {frozenset(m) for m in g.values() if len(m) >= 2}
    return {
        "items": {rb: (it["status"], it["carry"]) for rb, it in eng.items.items()},
        "groups": groups,
        "past": {x["rb"]: x["cls"] for x in eng.past if x["cls"] != "대상 아님"},
        "reqs": {r["id"]: r["status"] for r in eng.reqs.values()},
        "audit": {k: c["status"] for k, c in eng.audit_cards.items()},
        "today": eng.today,
    }


def _count_line(title, before, after):
    keys = [k for k in dict.fromkeys(list(before) + list(after)) if before.get(k, 0) != after.get(k, 0)]
    return [f"{title} {k} {before.get(k, 0)} → {after.get(k, 0)}" for k in keys]


def changes(prev, cur, eng):
    """prev, cur = snapshot. 원인(그룹) → 이번 회차 건 → 회계 → 과거 분류 → 결재·감시 순서로."""
    grp, items, acct, past, rest = [], [], [], [], []
    # 관련자 그룹
    for gnew in cur["groups"] - prev["groups"]:
        old = next((o for o in prev["groups"] if o & gnew), None)
        grp.append({"tab": "영업지원팀", "text": f"관련자 그룹 {'바뀜' if old else '새로 생김'}: {eng.group_label(gnew)}"
                    + (f" (전: {' · '.join(sorted(old))})" if old else "")})
    for gold in prev["groups"] - cur["groups"]:
        if not any(gold & n for n in cur["groups"]):
            grp.append({"tab": "영업지원팀", "text": f"관련자 그룹 풀림: {' · '.join(sorted(gold))}"})
    # 이번 회차 건
    b = Counter(s for s, _ in prev["items"].values())
    a = Counter(s for s, _ in cur["items"].values())
    moved = [rb for rb in cur["items"] if prev["items"].get(rb, (None,))[0] not in (None, cur["items"][rb][0])]
    if 0 < len(moved) <= 6:
        for rb in moved:
            it = eng.items[rb]
            items.append({"tab": "영업지원팀", "text": f"{rb} {it['agency']}: {prev['items'][rb][0]} → {it['status']}"})
    for line in _count_line("6월분", {k: v for k, v in b.items() if k != "지급 예정"}, {k: v for k, v in a.items() if k != "지급 예정"}):
        items.append({"tab": "영업지원팀", "text": line})
    pay_b, pay_a = b.get("지급 예정", 0), a.get("지급 예정", 0)
    if pay_b != pay_a:
        acct.append({"tab": "회계·자금", "text": f"지급 예정 {pay_b} → {pay_a}건"})
    carried = [rb for rb in cur["items"] if cur["items"][rb][1] and not prev["items"].get(rb, (None, None))[1]]
    if carried:
        acct.append({"tab": "회계·자금", "text": f"이월 {len(carried)}건: {', '.join(carried)} (7월분 회차 · 8월 초 지급)"})
    # 과거 분류
    pb, pa = Counter(prev["past"].values()), Counter(cur["past"].values())
    for line in _count_line("과거 지급", pb, pa):
        past.append({"tab": "과거 지급 재검토", "text": line})
    mv = [(rb, prev["past"].get(rb), cls) for rb, cls in cur["past"].items() if prev["past"].get(rb) not in (None, cls)]
    mv += [(rb, cls, "목록에서 빠짐") for rb, cls in prev["past"].items() if rb not in cur["past"]]
    for (o, n), k in Counter((o, n) for _, o, n in mv).items():
        rbs = [rb for rb, oo, nn in mv if oo == o and nn == n]
        past.append({"tab": "과거 지급 재검토", "text": f"⚑ {o} → {n} {k}건 ({', '.join(rbs[:6])}{' 외' if len(rbs) > 6 else ''})"})
    # 결재 요청, 내부감사
    for rid, st in cur["reqs"].items():
        if prev["reqs"].get(rid) != st:
            rest.append({"tab": "영업임원", "text": f"{rid}: {prev['reqs'].get(rid) or '새 결재 요청'} → {st}"})
    for k, st in cur["audit"].items():
        if prev["audit"].get(k) != st:
            rest.append({"tab": "내부감사", "text": f"{k.split(':')[0]} 카드: {prev['audit'].get(k) or '검토 대기'} → {st}"})
    return grp + items + acct + past + rest


def last_change(events, Engine):
    """마지막 사건 하나로 무엇이 바뀌었나. 날짜 진행만 있었으면 그 직전 사건까지 묶지 않고 그대로 보여준다."""
    if not events:
        return None
    e = events[-1]
    prev_eng, cur_eng = Engine(events[:-1]), Engine(events)
    lines = changes(snapshot(prev_eng), snapshot(cur_eng), cur_eng)
    if e["type"] == "advance":
        lines.insert(0, {"tab": "", "text": f"날짜 {fmt_date(prev_eng.today)} → {fmt_date(cur_eng.today)}"})
    extra = ""
    if e["type"] == "reply_decision":
        rp = cur_eng.replies.get(e["reply"])
        extra = rp.get("effect", "") if rp else ""
    detail = ""
    if e["type"] == "deposit":
        detail = f"{e.get('agency')}가 {e.get('account')} 계좌로 입금 ({e.get('deposit_id')})"
    elif e["type"] == "master_change":
        detail = f"{e.get('agency')} {e.get('item')} {e.get('kind')}: {e.get('value')}"
    elif e["type"] == "reply_decision":
        detail = f"{e.get('reply')} 회신 → {e.get('decision')}"
    return {"date": fmt_date(e.get("event_date") or cur_eng.today), "label": EVENT_LABEL.get(e["type"], e["type"]),
            "who": e.get("actor", ""), "lines": lines, "effect": extra, "n": len(events),
            "type": e["type"], "decision": e.get("decision"), "detail": detail}


def steps(eng, events):
    """단계 막대: 단계마다 끝남/진행 중/아직, 그리고 마지막 사건이 속한 단계."""
    items = list(eng.items.values())
    st = Counter(it["status"] for it in items)
    state = ["아직"] * len(STEPS)
    if items:
        state[0] = "끝남"
        state[1] = "진행 중" if st.get("전결 가능") or st.get("상신 필요") else "끝남"
        open_req = any(r["status"] not in ("승인", "반려") for r in eng.reqs.values())
        state[2] = "진행 중" if open_req else ("끝남" if eng.reqs else "아직")
        paying = sum(st.get(k, 0) for k in ("지급 예정", "은행 회신 대기", "지급 완료", "지급 반려", "수취계좌 확인 중", "계좌 변경 확인 중"))
        done = st.get("대사 완료", 0) + st.get("반려", 0)
        state[3] = "끝남" if done == len(items) else ("진행 중" if paying or done else "아직")
        facts = [e for e in events if e["type"] in ("deposit", "master_change") or
                 (e["type"] == "reply_decision" and e.get("decision") != "반영 안 함")]
        state[4] = "있음" if facts else "없음"
        todo_past = any(x["cls"] in ("통제 미비 의심", "사후 판명", "시점 미확인") and not eng.past_dec.get(x["rb"]) for x in eng.past)
        state[5] = "진행 중" if todo_past else ("끝남" if eng.past else "아직")
    cur = None
    for e in reversed(events):
        if e["type"] in EVENT_STEP:
            cur = EVENT_STEP[e["type"]]
            break
    return [{"name": n, "state": state[i], "now": i == cur} for i, n in enumerate(STEPS)]


# ------------------------------------------------------------------ 현재 판단 · 이유 · 다음 행동, 그룹 요약

def next_actions(eng, members=None):
    """지금 누가 무엇을 해야 하나 (우선순위 순). members를 주면 그 그룹 일만."""
    from .common import PAY_DATE
    inm = (lambda a: True) if members is None else (lambda a: a in members)
    its = [it for it in eng.items.values() if inm(it["agency"])]
    acts = []
    if not eng.items:
        return [{"who": "영업지원팀", "text": "6월분 정산 요청 접수"}]
    sang = [it for it in its if it["status"] == "상신 필요"]
    if sang:
        acts.append({"who": "영업지원팀", "text": f"상신 필요 {len(sang)}건: 상신서 확인 후 영업임원에게 상신"})
    for s in eng.soms.values():
        if s["status"] == "회신 판독 대기" and (members is None or set(s["agencies"]) & members):
            acts.append({"who": "영업지원팀", "text": f"{s['id']} 회신 판독 확인 → 반영 여부 결정"})
    jeon = [it for it in its if it["status"] == "전결 가능"]
    if jeon:
        acts.append({"who": "영업지원팀", "text": f"전결 가능 {len(jeon)}건 전결 승인"})
    for r in eng.reqs.values():
        if r["status"] == "임원 결재 대기" and (members is None or set(r["agencies"]) & members):
            acts.append({"who": "영업임원", "text": f"{r['id']} 결재: 승인 / 소명 요청 / 반려"})
    lock = [it for it in its if it["status"] == "계좌 변경 확인 중"]
    if lock:
        acts.append({"who": "영업지원팀", "text": f"계좌 변경 {len(lock)}건: 계좌 확인 증빙 반영"})
    past = [x for x in eng.past if members is None or x["agency"] in members]
    post = [x for x in past if x["cls"] == "사후 판명" and not eng.past_dec.get(x["rb"])]
    if post:
        acts.append({"who": "영업임원", "text": f"사후 판명 {len(post)}건 사후 결재 또는 내부감사로"})
    prov = [x for x in past if x.get("known_claim") and "잠정" in x["known_claim"]]
    if prov:
        acts.append({"who": "영업지원팀", "text": f"잠정 분류 {len(prov)}건: 회사 접수 기록 확인 후 확정"})
    unk = [x for x in past if x["cls"] == "시점 미확인" and not eng.open_som_for(x["group_all"])]
    if unk:
        acts.append({"who": "영업지원팀", "text": f"시점 미확인 {len(unk)}건 소명 요청"})
    ready = [it for it in its if it["status"] == "지급 예정"]
    if ready and any(eng.today >= PAY_DATE[it["cycle"]] for it in ready):
        acts.append({"who": "회계·자금", "text": f"지급 실행 {len(ready)}건"})
    if any(it["status"] == "은행 회신 대기" for it in its):
        acts.append({"who": "은행 [모의]", "text": "지급 결과 회신 대기"})
    diff = [it for it in its if it["status"] == "대사 차이"]
    if diff:
        acts.append({"who": "회계·자금", "text": f"대사 차이 {len(diff)}건 원인 확인 후 해결 확정"})
    rck = [it for it in its if (it.get("bank_recheck") or {}).get("open")]
    if rck:
        acts.append({"who": "회계·자금", "text": f"은행 결과 재확인 {len(rck)}건: 중복 지급 여부 확인 후 결과 등록 (미해결이면 마감 불가)"})
    bad = [it for it in its if it["status"] == "지급 반려"]
    if bad:
        acts.append({"who": "회계·자금", "text": f"지급 반려 {len(bad)}건 수취계좌 확인 요청"})
    if members is None and eng.cycles.get("2026-06") == "진행 중" and not rck and eng.items and all(
            it["status"] in ("대사 완료", "반려") for it in eng.items.values() if it["cycle"] == "2026-06"):
        acts.append({"who": "영업지원팀", "text": "6월 회차 마감 (대사 완료·반려로 모두 정리됨)"})
    tm = [x for x in past if x["cls"] == "통제 미비 의심" and "audit" not in eng.past_dec.get(x["rb"], {})]
    if tm:
        acts.append({"who": "내부감사", "text": f"통제 미비 의심 {len(tm)}건 감사 착수 또는 종결"})
    for s in eng.soms.values():
        if s["status"] == "소명 대기" and (members is None or set(s["agencies"]) & members):
            acts.append({"who": "대리점 [모의]", "text": f"{s['id']} 소명 회신 대기"})
    if ready and not any(eng.today >= PAY_DATE[it["cycle"]] for it in ready):
        acts.append({"who": "회계·자금", "text": f"지급일 {fmt_date(PAY_DATE[ready[0]['cycle']])}에 지급 실행 ({len(ready)}건 대기)"})
    return acts or [{"who": "", "text": "지금 할 일 없음"}]


def _focus_members(eng, events):
    """마지막 사건이 걸린 관련자 그룹 (없으면 그 전 사건들에서 찾음)."""
    g, _ = eng.routing_groups()
    for e in reversed(events):
        ags = []
        if e.get("rbs"):
            ags = [eng.items[rb]["agency"] for rb in e["rbs"] if rb in eng.items]
        elif e.get("rb") in eng.items:
            ags = [eng.items[e["rb"]]["agency"]]
        elif e.get("req") in eng.reqs:
            ags = eng.reqs[e["req"]]["agencies"]
        elif e.get("som") in eng.soms:
            ags = eng.soms[e["som"]]["agencies"]
        elif e.get("reply") in eng.replies:
            ags = eng.soms[eng.replies[e["reply"]]["som"]]["agencies"]
        elif e.get("agencies"):
            ags = e["agencies"]
        elif e.get("agency"):
            ags = [e["agency"]]
        elif e.get("card"):
            ags = e["card"].split(":")[-1].split("+")
        elif e["type"] == "intake":
            ags = [a for a, m in g.items() if len(m) >= 2][:1]
        for a in ags:
            m = g.get(a)
            if m and len(m) >= 2:
                return m
            past = next((x["group_all"] for x in eng.past if x["agency"] == a and len(x["group_all"]) >= 2), None)
            if past:
                return frozenset(past)
    return None


def _n(e):
    return len(e.get("rbs") or [])


def _req_n(eng, e):
    r = eng.reqs.get(e.get("req"))
    return r, ([it for it in eng.items.values() if it["req"] == r["id"]] if r else [])


def _won(n):
    return f"{n:,}"


EVENT_JUDGE = {
    "approve_batch": lambda eng, e, label, g: (
        f"{_n(e)}건을 영업지원팀 전결로 승인했습니다 → 🔒 지급 예정 (회계·자금으로 넘어감)",
        "단독 · 거래처별 200만 원 이하 · 관련자 없음 → 영업지원팀 권한"),
    "submit": lambda eng, e, label, g: (
        f"{label} {_n(e)}건을 영업임원에게 상신했습니다",
        f"관련자 그룹 합산 {_won(g)}원 > 200만 원 → 영업지원팀 전결 불가, 영업임원 결재 대상"),
    "exec_approve": lambda eng, e, label, g: (
        f"영업임원이 {e['req']} {len(_req_n(eng, e)[1])}건을 승인했습니다 → 🔒 지급 예정",
        f"{label} 합산 {_won(g)}원 · 상신서와 근거 카드를 보고 권한자가 결재"),
    "exec_reject": lambda eng, e, label, g: (
        f"영업임원이 {e['req']} {len(_req_n(eng, e)[1])}건을 반려했습니다 → 지급 안 함 (끝)",
        f"반려 사유: {e.get('reason', '')}"),
    "request_explanation": lambda eng, e, label, g: (
        f"{label}에 소명을 요청했습니다 → 대리점 회신 대기",
        "관계가 언제부터였는지와 같은 주소·계좌를 쓰는 사유를 확인하기 위해 (요청서는 영업지원팀 명의)"),
    "post_approve": lambda eng, e, label, g: (
        f"사후 판명 {_n(e)}건을 사후 결재했습니다 (돈은 그대로, 권한자 결재를 사후에 남김)",
        "지급 당시 관계는 있었지만 회사 기록에는 지급 뒤에 들어온 건"),
    "post_reject": lambda eng, e, label, g: (
        f"사후 판명 {_n(e)}건의 사후 결재를 거부했습니다 → 환수 검토 대기 (환수 처리는 설계 단계)",
        f"사유: {e.get('reason', '')}"),
    "to_audit": lambda eng, e, label, g: (f"{_n(e)}건을 내부감사로 넘겼습니다", f"사유: {e.get('reason', '')}"),
    "audit_decide": lambda eng, e, label, g: (
        f"내부감사 결정: {label} {_n(e)}건 → {e['decision']}",
        f"사유: {e.get('reason', '')} · 돈은 움직이지 않고, 다음 달 지급을 자동으로 막지 않음"),
    "pay_execute": lambda eng, e, label, g: (
        f"{_n(e)}건 {'재지급' if e.get('retry') else '지급'}을 실행했습니다 → 은행 회신 대기",
        "지급일 도래 · 승인된 건만 · 수취계좌 = 마스터 정산계좌 [가정 A4]"),
    "bank_reply": lambda eng, e, label, g: (
        eng.log[-1][2],
        "승인 금액 = 지급 금액 = 은행 회신 (금액·수취계좌)이면 자동 대사, 다르거나 빠지면 대사 차이(미해결)"),
    "close_cycle": lambda eng, e, label, g: (
        "6월 회차를 마감하고 기록을 보관했습니다",
        "6월분 40건이 모두 대사 완료 또는 반려로 정리됨 (이월 건은 7월분 회차로)"),
}


def focus(eng, events, change):
    """맨 위 세 줄(현재 판단 · 이유 · 다음 행동)과 사건이 걸린 그룹 요약."""
    from .common import LIMIT, won
    if not events:
        return {"judge": "6월분 정산 요청이 도착했습니다 (40건 · 45,179,885원)",
                "reason": "접수하면 50곳 전체의 관련자 그룹을 찾아 같은 달 합산 한도(거래처별 월 200만 원)를 검사합니다",
                "next": next_actions(eng)[0], "group": None}
    e = events[-1]
    lines = [l["text"] for l in change["lines"]] if change else []
    moved = [l for l in lines if "→ 상신 필요" in l]
    carried = [l for l in lines if l.startswith("이월")]
    pastmv = [l for l in lines if l.startswith("⚑")]
    mem = _focus_members(eng, events)
    gsum = sum(eng.amount_by().get((a, "2026-06"), 0) for a in mem) if mem else 0
    label = eng.group_label(mem) if mem else ""
    t = e["type"]
    if t == "intake":
        jeon = sum(1 for it in eng.items.values() if it["status"] == "전결 가능")
        sang = sum(1 for it in eng.items.values() if it["status"] == "상신 필요")
        judge = f"{jeon}건은 팀 전결 가능, {sang}건은 관련자 합산으로 임원 결재 대상입니다"
        reason = f"{label} 6월 합산 {won(gsum)}원 > 200만 원 (한 곳씩은 모두 200만 원 이하)" if mem else "관련자 그룹 없음"
    elif moved:
        judge = f"{len(moved)}건은 팀 전결 한도를 넘어 지급 준비에서 빠졌습니다"
        reason = f"{change['label']} 근거로 {label} 합산이 {won(gsum)}원이 됐습니다"
    elif carried:
        judge = carried[0]
        reason = "지급일까지 결재가 끝나지 않아 회계 지급 계획이 다음 회차로 넘어갔습니다"
    elif pastmv:
        judge = "과거 지급 분류가 바뀌었습니다: " + pastmv[0].lstrip("⚑ ")
        reason = change.get("effect") or change["label"]
    elif t in EVENT_JUDGE:
        judge, reason = EVENT_JUDGE[t](eng, e, label, gsum)
    elif t == "reply":
        rp = eng.replies[list(eng.replies)[-1]]
        chs = (rp["extraction"] or {}).get("changes", [])
        judge = f"소명 회신이 도착해 AI가 {len(chs)}줄로 판독했습니다 → 반영 전 영업지원팀 확인"
        reason = " / ".join(
            f"{c.get('change')} · {c.get('agency')} {c.get('item') or ''} 관계 시작 {fmt_date(c['fact_date']) if c.get('fact_date') else '원문에 없음'}"
            for c in chs) or "바꿀 사실(값·날짜)이 없는 회신"
    elif t == "reply_decision":
        judge = f"회신을 '{e['decision']}' 했습니다"
        reason = change.get("effect") or ""
    elif eng.log:
        judge = eng.log[-1][2]
        reason = f"{change['label']} ({change['who']})" if change.get("who") else change["label"]
    else:
        judge, reason = change["label"], ""
    group = None
    if mem:
        its = [it for it in eng.items.values() if it["agency"] in mem]
        st = Counter(it["status"] for it in its)
        past = [x for x in eng.past if x["agency"] in mem and x["cls"] != "대상 아님"]
        pc = Counter(x["cls"] for x in past)
        prov = sum(1 for x in past if x.get("known_claim") and "잠정" in x["known_claim"])
        acts = next_actions(eng, set(mem))
        group = {
            "label": label,
            "this": f"{len(its)}건 · {won(sum(it['amount'] for it in its))}원 · " + ", ".join(f"{k} {v}" for k, v in st.items())
                    + (f" · 합산 {won(gsum)}원 {'> 200만 → 임원 결재' if gsum > LIMIT else '≤ 200만'}" if its else ""),
            "acct": "; ".join(x for x in [
                        next((f"회계 {l['text']}" for l in (change or {}).get("lines", []) if l["tab"] == "회계·자금"), ""),
                        ", ".join(f"{k} {v}" for k, v in st.items() if k in ("지급 예정", "계좌 변경 확인 중", "은행 회신 대기", "대사 차이", "대사 완료"))
                        or ("이 그룹 건은 결재 전이라 지급 목록에 없음" if its else ""),
                        (f"이월 {sum(1 for it in its if it['carry'] and it['status'] not in ('반려', '대사 완료'))}건 → 7월분 회차(8월 초 지급)"
                         if any(it["carry"] and it["status"] not in ("반려", "대사 완료") for it in its) else "")] if x) or "-",
            "past": (", ".join(f"{k} {v}" for k, v in pc.items()) + (f" (잠정 {prov})" if prov else "")) or "없음",
            "owner": acts[0]["who"], "next": acts[0]["text"], "then": [a["who"] + ": " + a["text"] for a in acts[1:3]],
        }
    return {"judge": judge, "reason": reason, "next": next_actions(eng)[0], "group": group}
