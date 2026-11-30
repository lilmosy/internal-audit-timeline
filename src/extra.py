"""보여 주는 층. 엔진의 판정은 건드리지 않고, 엔진이 이미 아는 것을 화면용으로 꺼낸다.

- home: 첫 화면 한 장에 쓰는 숫자 (원본에서 바로 계산)
"""
from .common import CURRENT_CYCLE, LIMIT, business_days_between, fmt_date, won
from .group import group, simultaneous
from .load import RAW, raw, read_csv


def home(eng):
    r = raw()
    june = [x for x in r["rebates"] if x["period"] == CURRENT_CYCLE]
    g, links, _ = group(eng.ledger.rows, "routing", released=eng.released)
    amt = {x["agency"]: x["amount"] for x in june}
    groups = []
    for mem in sorted({m for m in g.values() if len(m) >= 2}, key=lambda m: sorted(m)):
        s = sum(amt.get(a, 0) for a in mem)
        items = sorted({name for p, its in links.items() if p[0] in mem and p[1] in mem for name in its})
        groups.append({"members": [{"id": a, "name": r["agencies"][a]["name"]} for a in sorted(mem)],
                       "items": items, "sum": s, "sum_txt": won(s), "over": s > LIMIT})
    return {
        "agencies": len(r["agencies"]), "eligible": sum(1 for a in r["agencies"].values() if a["eligible"]),
        "june_n": len(june), "june_sum_txt": won(sum(x["amount"] for x in june)),
        "limit_txt": won(LIMIT), "groups": groups,
    }


# ---------------------------------------------------------------- 확인 요청 (모르는 것 카드)
# kind  : 사실 / 규칙 / 사정      → 누가 답할 수 있는지를 정한다
# grade : 표시만 / 조건부 멈춤 / 판단 변경
#   표시만      = 답이 어떻게 와도 지금 누구의 결정도 안 바뀐다 → 꼬리표만
#   조건부 멈춤 = 틀리면 되돌리기 어렵다 → blocks 에 적힌 것만 잠근다
#   판단 변경   = 다시 계산하면 된다 → now(임시값)로 진행하고 잠정 표시
# who   : 답을 아는 사람. 역할 키(sales·fin·master)면 그 사람 작업함에 뜬다.
#         ext = 회사 안이지만 이 화면에 없는 부서(운영진·영업) → 시연 메뉴에서 [모의]로 답한다
#         flow = 이미 있는 흐름(대리점 소명, 은행 회신)으로 답이 온다
UNKNOWNS = [
    {"id": "U1", "assume": 1, "title": "대리점 정보(대표자·주소·계좌)가 언제 바뀌었나", "kind": "사실", "grade": "판단 변경",
     "who": "master", "who_txt": "거래처 정보 관리",
     "now": "1~5월에도 지금 값이었다고 보고 과거 지급을 분류 → 분류는 잠정",
     "if": "이력이 다르면 과거 15건이 사후 판명·당시 관계 없음으로 바뀔 수 있음", "blocks": "",
     "late": "기한이 지나면 잠정 분류 그대로 두고, 환수 검토는 시작하지 않음"},
    {"id": "U2", "assume": None, "title": "회사가 그 관계를 언제 알았나 (회사 접수 기록)", "kind": "사실", "grade": "조건부 멈춤",
     "who": "sales", "who_txt": "영업지원 (접수 메일·변경 신고서)",
     "now": "회사 기록에 있던 정보는 회사가 안 것으로 봄. 대리점이 말한 날짜는 주장·잠정",
     "if": "지급일 전에 알았으면 통제 미비 의심(내부감사), 뒤면 사후 판명(임원 사후 결재)", "blocks": "내부감사의 [감사 착수]",
     "late": "기한이 지나면 '확인 불가'로 기록하고 내부감사가 직접 판단"},
    {"id": "U3", "assume": None, "title": "1~5월 승인 때 신청서에 관련자 합산액이 적혀 있었나", "kind": "사실", "grade": "조건부 멈춤",
     "who": "sales", "who_txt": "영업지원 (결재 기록)",
     "now": "모름. 원인을 사람 실수로도 시스템 공백으로도 단정하지 않음",
     "if": "적혀 있었는데 전결했으면 사람 쪽 정황, 없었으면 시스템 공백", "blocks": "내부감사의 [감사 착수]",
     "late": "기한이 지나면 '확인 불가'로 기록하고 종결(통제 보완)만 가능"},
    {"id": "U4", "assume": None, "title": "1~5월 장려금의 승인일", "kind": "사실", "grade": "판단 변경",
     "who": "sales", "who_txt": "영업지원 (결재 기록)",
     "now": "지급일을 승인일로 봄 (원본에 승인일 칸 없음)", "if": "승인일이 더 이르면 '그때 알 수 있었나'의 기준일이 앞당겨짐", "blocks": "",
     "late": "지급일 기준 유지"},
    {"id": "U5", "assume": None, "title": "장려금 근거 실적이 대리점 수주와 맞지 않음 (240건 중 135건은 그달 수주 0)", "kind": "규칙", "grade": "표시만",
     "who": "ext", "who_txt": "영업 (장려금 산정 기준)",
     "now": "원본 장려금 금액을 그대로 인정. 건별로 막지 않음 (막으면 6월 21건 보류 = 일괄 중단)",
     "if": "전 대리점 공통이라 기준 차이일 가능성이 큼. 회사 전체 질문 1건으로 물음", "blocks": "", "late": "표시만 유지"},
    {"id": "U6", "assume": None, "title": "미수금이 큰 거래처에 장려금을 지급해도 되나 (상계·지급 제한 규정)", "kind": "규칙", "grade": "조건부 멈춤",
     "who": "fin", "who_txt": "회계·자금",
     "now": "규정 없음. 관련자 그룹 건은 임원이 조건부 승인하면 회계 확인 뒤 지급, 나머지 대리점은 위험 표시만",
     "if": "회계가 회수 계획을 확인하지 못하면 승인이 풀리고 임원이 다시 결정", "blocks": "조건부 승인된 그룹 건의 지급",
     "late": "기한이 지나면 임원에게 돌아가 다시 결정"},
    {"id": "U7", "assume": None, "title": "관련 대리점들이 같은 계좌·주소를 쓰는 사유", "kind": "사정", "grade": "판단 변경",
     "who": "flow", "who_txt": "대리점 (소명 요청으로 물음)",
     "now": "관련자로 보고 합산", "if": "증빙 있는 정정이 오면 그룹이 풀리고 결재 경로가 바뀜", "blocks": "", "late": "무응답이면 관련자 판정 유지"},
    {"id": "U8", "assume": 2, "title": "입금에 쓴 계좌도 '계좌 일치'로 세나", "kind": "규칙", "grade": "판단 변경",
     "who": "ext", "who_txt": "운영진 (규정)",
     "now": "센다. 단 입금계좌를 지급계좌로 단정하지 않음", "if": "세지 않으면 입금 기록으로만 묶인 연결이 풀림", "blocks": "", "late": "지금 기준 유지"},
    {"id": "U9", "assume": 3, "title": "장려금이 실제로 어느 계좌로 나가나 (수취계좌)", "kind": "사실", "grade": "표시만",
     "who": "fin", "who_txt": "회계·자금 (은행)",
     "now": "대리점 마스터의 정산계좌로 지급한다고 보고 대사함 (원본 지급 파일에 지급계좌 칸 없음)",
     "if": "지급 결정은 바뀌지 않음. 대사 기준만 바뀜", "blocks": "", "late": "표시만 유지"},
    {"id": "U10", "assume": None, "title": "은행 처리 결과 (실제 입금 성공 여부)", "kind": "사실", "grade": "조건부 멈춤",
     "who": "flow", "who_txt": "은행 (회신으로 옴)",
     "now": "회신이 올 때까지 '은행 회신 대기'. 정상으로 간주하지 않음", "if": "금액·계좌가 다르면 대사 차이", "blocks": "대사 완료",
     "late": "미수신은 대기 유지, 회차 마감 불가"},
    {"id": "U11", "assume": 4, "title": "지급일 규칙", "kind": "규칙", "grade": "판단 변경",
     "who": "fin", "who_txt": "회계·자금",
     "now": "6월분 지급일 7/6(월), 이월되면 8월 초 (원본 지급일 2/4·3/9·4/6·5/5·6/4에서 추정)", "if": "지급일이 다르면 이월 여부가 바뀜", "blocks": "",
     "late": "지금 기준 유지"},
    {"id": "U12", "assume": None, "title": "임원 결재 기준 금액 (업무 안내는 200만 원, 승인 규정 문서에는 금액 없음)", "kind": "규칙", "grade": "판단 변경",
     "who": "ext", "who_txt": "운영진 (규정)",
     "now": "거래처별 월 200만 원", "if": "150만 원·250만 원이면 결재 대상이 달라짐 → 가정 영향에서 미리 봄", "blocks": "", "late": "200만 원 유지"},
    {"id": "U13", "assume": None, "title": "소명 회신 기한", "kind": "규칙", "grade": "판단 변경",
     "who": "ext", "who_txt": "운영진 (규정)",
     "now": "지급일 전까지. 늦으면 다음 지급일로 이월", "if": "기한이 정해지면 무응답 확정 시점이 생김", "blocks": "", "late": "지금 기준 유지"},
]


def unknowns(eng):
    out = []
    for u in UNKNOWNS:
        st = eng.unknowns.get(u["id"], {})
        late = bool(st.get("due") and st.get("status") == "요청 중" and eng.today > st["due"])
        out.append({**u, "status": st.get("status", "미확인"), "requested": fmt_date(st["requested"]) if st.get("requested") else None,
                    "due": fmt_date(st["due"]) if st.get("due") else None,
                    "due_left": business_days_between(eng.today, st["due"]) if st.get("due") and not late else None,
                    "overdue": late, "answer": st.get("answer"), "result": st.get("result"), "answered": fmt_date(st["answered"]) if st.get("answered") else None,
                    "answered_by": st.get("answered_by"), "label": st.get("label", ""), "by": st.get("by"),
                    "history": [{"date": fmt_date(h["date"]), "text": h["text"]} for h in st.get("history", [])]})
    return out


# ---------------------------------------------------------------- 미수금 (회계의 걱정)
# 원본 receivables.csv 를 그대로 읽는다. 규칙으로 쓰지 않는다: 관련자 그룹 건은 임원의 조건부 승인 근거,
# 나머지 대리점은 '확인할 위험' 표시만 (연체로 막으면 40곳 중 34곳이 걸려 일괄 중단이 된다).
def ar_by_agency():
    out = {}
    for i, r in enumerate(read_csv(RAW / "receivables.csv")):
        a = r["agency_id"]
        if a == "NONE":
            continue
        bal, days = int(r["outstanding_krw"]), int(r["aging_days"])
        if bal <= 0:
            continue
        x = out.setdefault(a, {"balance": 0, "over90_n": 0, "over90_sum": 0, "max_days": 0, "rows": []})
        x["balance"] += bal
        x["max_days"] = max(x["max_days"], days)
        if days > 90:
            x["over90_n"] += 1
            x["over90_sum"] += bal
        x["rows"].append({"id": r["ar_id"], "balance": bal, "balance_txt": won(bal), "days": days, "row": i + 2})
    for x in out.values():
        x.update(balance_txt=won(x["balance"]), over90_sum_txt=won(x["over90_sum"]))
    return out


def conds(eng, ar):
    """조건부 승인된 결재 요청: 회계가 볼 근거(대리점별 미수금)와 기한."""
    out = []
    for req in eng.reqs.values():
        c = req.get("cond")
        if not c:
            continue
        mem = req["agencies"]
        its = eng.req_items(req)
        out.append({"req": req["id"], "members": [{"id": a, "name": eng.ag[a]["name"], **{k: ar.get(a, {}).get(k, 0) for k in ("balance", "over90_n", "over90_sum")},
                                                   "balance_txt": won(ar.get(a, {}).get("balance", 0)), "over90_sum_txt": won(ar.get(a, {}).get("over90_sum", 0)),
                                                   "rows": ar.get(a, {}).get("rows", [])} for a in mem],
                    "rbs": [it["rb"] for it in its], "sum_txt": won(sum(it["amount"] for it in its)),
                    "condition": c["condition"], "asked": fmt_date(c["asked"]), "due": fmt_date(c["due"]),
                    "due_left": business_days_between(eng.today, c["due"]) if eng.today <= c["due"] else None,
                    "status": c["status"], "note": c.get("note"), "answered": fmt_date(c["answered"]) if c.get("answered") else None,
                    "open": req["status"] == "조건 확인 중"})
    return out


# ---------------------------------------------------------------- 가정 영향: 기준을 흔들어도 결론이 버티나
def _union(pairs):
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in pairs:
        parent[find(a)] = find(b)
    mem = {}
    for x in list(parent):
        mem.setdefault(find(x), set()).add(x)
    return {x: frozenset(s) for s in mem.values() for x in s}


def sensitivity(eng):
    """판단 변경 카드의 임시값을 바꿔 보면 결과가 어떻게 달라지는지 미리 계산한다 (실제 판정은 바꾸지 않음).
    6월 = 임원 결재로 가야 하는 건, 과거 = 한도를 넘는데 영업지원 전결로 나간 건."""
    r = raw()
    rows = eng.ledger.rows
    g0, _, m0 = group(rows, "routing", released=eng.released)
    g_nodep, _, _ = group([x for x in rows if x["kind"] != "입금"], "routing", released=eng.released)
    g3 = _union([p for p, v in m0.items() if len(v) >= 3 and simultaneous(v)])
    amt = {(x["agency"], x["period"]): x["amount"] for x in r["rebates"] if x["status"] != "반려"}
    june = [x for x in r["rebates"] if x["period"] == CURRENT_CYCLE]
    past = [x for x in r["rebates"] if x["period"] != CURRENT_CYCLE and x["pay_date"] and x["approver"] == "영업지원팀" and x["status"] == "승인"]

    def run(g, limit):
        def over(x):
            mem = g.get(x["agency"], frozenset([x["agency"]]))
            return len(mem) >= 2 and sum(amt.get((a, x["period"]), 0) for a in mem) > limit
        j, p = [x for x in june if over(x)], [x for x in past if over(x)]
        groups = sorted({" · ".join(sorted(g[x["agency"]])) for x in j + p})
        return {"june_n": len(j), "june_sum": sum(x["amount"] for x in j), "past_n": len(p), "past_sum": sum(x["amount"] for x in p),
                "groups": groups, "june_rbs": {x["rb"] for x in j}, "past_rbs": {x["rb"] for x in p}}

    base = run(g0, LIMIT)
    variants = [
        ("현재 기준", "월 한도 2,000,000원 · 일치 2개 이상 · 입금계좌 포함", "", base),
        ("한도 150만 원", "한도 규정이 더 엄격하다면", "U12", run(g0, 1_500_000)),
        ("한도 250만 원", "한도 규정이 더 느슨하다면", "U12", run(g0, 2_500_000)),
        ("일치 3개 이상", "관련자 정의를 더 좁게 본다면", "", run(g3, LIMIT)),
        ("입금계좌 제외", "등록된 정산계좌만 계좌 일치로 본다면", "U8", run(g_nodep, LIMIT)),
    ]
    out = []
    for name, desc, unk, v in variants:
        out.append({"name": name, "desc": desc, "unknown": unk,
                    "june_n": v["june_n"], "june_sum_txt": won(v["june_sum"]), "past_n": v["past_n"], "past_sum_txt": won(v["past_sum"]),
                    "groups": v["groups"],
                    "june_add": len(v["june_rbs"] - base["june_rbs"]), "june_drop": len(base["june_rbs"] - v["june_rbs"]),
                    "past_add": len(v["past_rbs"] - base["past_rbs"]), "past_drop": len(base["past_rbs"] - v["past_rbs"]),
                    "same": v["june_rbs"] == base["june_rbs"] and v["past_rbs"] == base["past_rbs"]})
    return out


def agencies(eng, ar):
    """대리점 50곳 전체: 왜 나머지는 단독인지 직접 확인할 수 있게."""
    r = raw()
    g, _, _ = group(eng.ledger.rows, "routing", released=eng.released)
    june = {x["agency"]: x for x in r["rebates"] if x["period"] == CURRENT_CYCLE}
    items = {it["agency"]: it for it in eng.items.values()}
    out = []
    for a, x in r["agencies"].items():
        mem = sorted(g.get(a, frozenset([a])))
        it, j = items.get(a), june.get(a)
        out.append({"id": a, "name": x["name"], "rep": x["rep"], "address": x["address"], "account": x["account"],
                    "eligible": x["eligible"], "group": mem if len(mem) > 1 else [],
                    "rb": (it or {}).get("rb") or (j or {}).get("rb"), "amount_txt": won(j["amount"]) if j else "",
                    "status": it["status"] if it else ("접수 전" if j else "요청 없음"),
                    "over90": ar.get(a, {}).get("over90_n", 0), "row": x["row"]})
    return out


# ---------------------------------------------------------------- 원본 무결성
def integrity():
    """data/raw 의 파일이 복사 당시 원본 폴더에서 계산해 둔 SHA-256 과 같은지."""
    import hashlib
    import json
    want = json.loads((RAW / "해시.json").read_text(encoding="utf-8"))
    rows = []
    for name, w in want.items():
        got = hashlib.sha256((RAW / name).read_bytes()).hexdigest()
        rows.append({"file": name, "origin": w["origin"], "ok": got == w["sha256"], "sha": got[:12]})
    return {"ok": all(r["ok"] for r in rows), "files": rows}


_INTEGRITY = None


def attach(out, eng, events):
    global _INTEGRITY
    if _INTEGRITY is None:
        _INTEGRITY = integrity()
    out["integrity"] = _INTEGRITY
    out["recheck"] = {"n_events": len(events),
                      "moved": sum(1 for it in eng.items.values() if any("상신 전환" in h["text"] for h in it["history"])),
                      "locked": sum(1 for it in eng.items.values() if any("지급 잠금" in h["text"] for h in it["history"]))}
    ar = ar_by_agency()
    out["ar"] = {a: {k: v for k, v in x.items() if k != "rows"} for a, x in ar.items()}
    out["ar_rows"] = {a: x["rows"] for a, x in ar.items()}
    out["conds"] = conds(eng, ar)
    out["sensitivity"] = sensitivity(eng)
    out["agencies"] = agencies(eng, ar)
    out["home"] = home(eng)
    out["unknowns"] = unknowns(eng)
