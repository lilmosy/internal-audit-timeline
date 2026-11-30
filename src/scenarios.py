"""눌러서 재현하는 시나리오. 시나리오 목록 = 테스트 목록 = 시연 목록.

- 사건을 엔진에 그대로 쌓는다 (AI 호출 없음: 소명 회신은 data/mock/presets.json 의 대체 응답).
- 유리한 경우만 만들지 않는다: 회계가 확인하지 못함, 기한 지남, 임원 반려, 대사 차이도 넣는다.
- check 는 실행 뒤 상태가 기대와 맞는지 확인한다 (화면의 '통과' 표시와 tests/test_updated.py 가 같이 쓴다).
"""
from collections import Counter

from .load import mock_presets
from .workflow import Engine

PSH = ["RB-00054", "RB-00120", "RB-00180"]       # 관련자 그룹 D-011·D-024·D-037 의 6월분
PJH = ["RB-00168", "RB-00198"]                   # D-034·D-041 (입금이 들어오면 묶임)
COND = "회계가 미수금 회수 계획을 확인한 뒤 지급"


class Run:
    def __init__(self):
        self.ev = []
        self.eng = Engine([])

    def add(self, **e):
        self.ev.append(e)
        self.eng = Engine(self.ev)
        return self.eng

    def base(self):
        """7/1 접수 → 단독 37건 전결 → 관련자 그룹 3건 상신"""
        eng = self.add(type="intake")
        self.add(type="approve_batch", rbs=[rb for rb, it in eng.items.items() if it["status"] == "전결 가능"])
        return self.add(type="submit", rbs=PSH, memo="관련자 3곳 합산 3,739,064원으로 한도 초과. 결재 요청드립니다.")

    def to_payday(self):
        while self.eng.today < "2026-07-06":
            self.add(type="advance")

    def pay_all_ok(self, wrong=None):
        eng = self.eng
        rbs = [rb for rb, it in eng.items.items() if it["status"] == "지급 예정"]
        eng = self.add(type="pay_execute", rbs=rbs)
        res = {rb: {"result": "정상", "amount": eng.items[rb]["amount"], "account": eng.items[rb]["paid"][-1]["account"]} for rb in rbs}
        if wrong:
            res[wrong]["amount"] -= 50_000
        return self.add(type="bank_reply", batch=eng.items[rbs[0]]["batch"], results=res)


def st(eng):
    return Counter(it["status"] for it in eng.items.values())


def s_normal(r):
    r.add(type="intake")
    r.add(type="approve_batch", rbs=[rb for rb, it in r.eng.items.items() if it["status"] == "전결 가능"])
    r.to_payday()
    r.pay_all_ok()


def s_group_approve(r):
    r.base()
    r.add(type="exec_approve", req="REQ-1")
    r.to_payday()
    r.pay_all_ok()


def s_deposit_flip(r):
    r.base()
    r.add(type="exec_approve", req="REQ-1")
    r.add(type="advance")
    d = mock_presets()["deposit"]
    r.add(type="deposit", deposit_id=d["deposit_id"], agency=d["agency"], account=d["account"], amount=d["amount"])


def s_explain_reply(r):
    s_deposit_flip(r)
    r.add(type="submit", rbs=PJH, memo="입금 기록으로 묶인 2곳 합산 2,361,955원. 결재 요청드립니다.")
    r.add(type="request_explanation", req="REQ-2", letter="같은 계좌로 입금한 사유와 시작 시점을 알려 주세요.")
    r.add(type="advance")
    rep = mock_presets()["replies"]["D-034+D-041"][0]
    r.add(type="reply", som="SOM-1", text=rep["text"], extraction=rep["fallback_extraction"])
    r.add(type="reply_decision", reply="RP-1", decision="반영")


def s_cond_ok(r):
    r.base()
    r.add(type="exec_conditional", req="REQ-1", condition=COND)
    r.add(type="advance")
    r.add(type="cond_reply", req="REQ-1", ok=True, note="회수 계획 확인: 7월 중 분할 입금 약정")


def s_cond_fail(r):
    r.base()
    r.add(type="exec_conditional", req="REQ-1", condition=COND)
    r.add(type="advance")
    r.add(type="cond_reply", req="REQ-1", ok=False, note="회수 계획 없음, 대리점 연락 안 됨")


def s_cond_late(r):
    r.base()
    r.add(type="exec_conditional", req="REQ-1", condition=COND)
    for _ in range(6):
        r.add(type="advance")


def s_exec_reject(r):
    r.base()
    r.add(type="exec_reject", req="REQ-1", reason="공유 주소·계좌의 정당한 사유 증빙 없음")


def s_recon_diff(r):
    r.add(type="intake")
    r.add(type="approve_batch", rbs=[rb for rb, it in r.eng.items.items() if it["status"] == "전결 가능"])
    r.to_payday()
    r.pay_all_ok(wrong="RB-00012")


def s_unknown(r):
    r.base()
    r.add(type="unknown_request", id="U1", to="거래처 정보 관리", title="대리점 정보가 언제 바뀌었나", actor="영업지원")
    r.add(type="unknown_request", id="U2", to="영업지원", title="회사가 그 관계를 언제 알았나", actor="내부감사")
    r.add(type="advance")
    r.add(type="unknown_answer", id="U2", answer="회사 접수 기록 없음", actor="영업지원")


def s_bank_return(r):
    r.add(type="intake")
    r.add(type="approve_batch", rbs=[rb for rb, it in r.eng.items.items() if it["status"] == "전결 가능"])
    r.to_payday()
    eng = r.eng
    rbs = [rb for rb, it in eng.items.items() if it["status"] == "지급 예정"]
    eng = r.add(type="pay_execute", rbs=rbs, actor="회계 지급")
    res = {rb: {"result": "정상", "amount": eng.items[rb]["amount"], "account": eng.items[rb]["paid"][-1]["account"]} for rb in rbs}
    res["RB-00012"] = {"result": "반려", "reason": "수취계좌 불일치"}
    r.add(type="bank_reply", batch="PAY-1", results=res)
    r.add(type="payee_check_request", rb="RB-00012")
    r.add(type="payee_check_reply", rb="RB-00012", account="마루 542-93-000111")
    eng = r.add(type="pay_execute", rbs=["RB-00012"], retry=True, actor="회계 지급")
    r.add(type="bank_reply", batch="PAY-2", results={"RB-00012": {"result": "정상", "amount": eng.items["RB-00012"]["amount"], "account": "마루 542-93-000111"}})


def s_sod(r):
    r.add(type="intake")
    r.add(type="approve_batch", rbs=[rb for rb, it in r.eng.items.items() if it["status"] == "전결 가능"])
    r.to_payday()
    eng = r.eng
    rbs = [rb for rb, it in eng.items.items() if it["status"] == "지급 예정"]
    eng = r.add(type="pay_execute", rbs=rbs, actor="회계 지급")
    res = {rb: {"result": "정상", "amount": eng.items[rb]["amount"], "account": eng.items[rb]["paid"][-1]["account"]} for rb in rbs}
    res["RB-00012"]["amount"] -= 50_000
    r.add(type="bank_reply", batch="PAY-1", results=res)
    r.add(type="recon_resolve", rb="RB-00012", how="차액 추가 이체", evidence="은행 거래 내역 BK-0706-00012, 차액 50,000원 7/7 이체", actor="회계 대사")


def _sod_blocked(e):
    """같은 상황에서 지급 담당이 대사를 확정하려 하면 막히는가."""
    ev = [x for x in e.events if x["type"] != "recon_resolve"]
    try:
        Engine(ev + [{"type": "recon_resolve", "rb": "RB-00012", "evidence": "x", "actor": "회계 지급"}])
        return False
    except ValueError:
        return True


def s_post_approve(r):
    s_explain_reply(r)
    rbs = [x["rb"] for x in r.eng.past if x["cls"] == "사후 판명"]
    r.add(type="post_approve", rbs=rbs, cls_snapshot={rb: "사후 판명" for rb in rbs})


def s_audit_close(r):
    r.base()
    rbs = [x["rb"] for x in r.eng.past if x["cls"] == "통제 미비 의심"]
    r.add(type="audit_decide", card="자동:D-011+D-024+D-037", decision="종결", rbs=rbs,
          reason="원인: 관련자를 합산하는 절차가 없었음 / 조치: 합산 검사 도입, 과거 건은 임원 사후 결재로 보완", cls_snapshot={rb: "통제 미비 의심" for rb in rbs})


def s_doc_version(r):
    s_cond_fail(r)
    r.add(type="exec_approve", req="REQ-1", opinion="회수 계획은 없으나 6월분은 지급, 7월분부터 조건 재검토")


SCENARIOS = [
    {"key": "normal", "kind": "정상", "title": "정상 전결", "build": s_normal, "open": ["fin", "pay"],
     "expect": "관련자가 없는 37건은 영업지원이 전결하고, 지급일에 지급해 은행 회신과 자동으로 대사한다.",
     "check": lambda e: (st(e)["대사 완료"] == 37, f"대사 완료 {st(e)['대사 완료']}건 (기대 37)")},
    {"key": "group", "kind": "정상", "title": "관련자 합산 → 임원 승인", "build": s_group_approve, "open": ["exec", "approve"],
     "expect": "이름이 다른 3곳의 6월 합산이 3,739,064원이라 임원 결재로 가고, 승인되면 40건 모두 지급·대사된다.",
     "check": lambda e: (st(e)["대사 완료"] == 40 and e.items["RB-00054"]["group_sum"] == 3_739_064, f"대사 완료 {st(e)['대사 완료']}건 · 그룹 합산 {e.items['RB-00054']['group_sum']:,}원")},
    {"key": "deposit", "kind": "조건 변경", "title": "새 입금 하나로 결과가 뒤집힘", "build": s_deposit_flip, "open": ["sales", "cycle"],
     "expect": "전결로 승인된 2건이, 같은 계좌 입금이 들어오자 관련자로 묶여(합산 2,361,955원) 지급 목록에서 빠지고 상신 필요로 돌아온다.",
     "check": lambda e: (all(e.items[rb]["status"] == "상신 필요" for rb in PJH) and st(e)["지급 예정"] == 38, f"상신 필요로 돌아온 건 {sum(1 for rb in PJH if e.items[rb]['status'] == '상신 필요')}건 · 지급 예정 {st(e)['지급 예정']}건 (기대 2 · 38)")},
    {"key": "explain", "kind": "조건 변경", "title": "소명 요청 → 회신 판독 → 반영", "build": s_explain_reply, "open": ["exec", "approve"],
     "expect": "임원이 소명을 요청하고, 대리점 회신을 읽어 반영하면 관계 시작 시점이 채워지고 결재 요청이 임원에게 다시 올라온다.",
     "check": lambda e: (e.reqs["REQ-2"]["status"] == "임원 결재 대기" and e.replies["RP-1"]["decision"] == "반영", f"REQ-2 상태 {e.reqs['REQ-2']['status']} · 회신 {e.replies['RP-1']['decision']}")},
    {"key": "cond_ok", "kind": "조건 변경", "title": "조건부 승인 → 회계 확인됨", "build": s_cond_ok, "open": ["fin", "pay"],
     "expect": "그룹 미수금 6,925만 원 때문에 임원이 회계 확인을 조건으로 승인한다. 회계가 확인하면 지급 예정이 된다.",
     "check": lambda e: (all(e.items[rb]["status"] == "지급 예정" for rb in PSH) and e.reqs["REQ-1"]["cond"]["status"] == "확인됨", f"그룹 3건 {e.items['RB-00054']['status']} · 조건 {e.reqs['REQ-1']['cond']['status']}")},
    {"key": "cond_fail", "kind": "정보 부족·거절", "title": "조건부 승인 → 회계가 확인하지 못함", "build": s_cond_fail, "open": ["exec", "inbox"],
     "expect": "회계가 회수 계획을 확인하지 못하면 승인이 풀리고, 임원 작업함에 재결정으로 돌아온다. 나머지 37건은 그대로 간다.",
     "check": lambda e: (all(e.items[rb]["status"] == "임원 결재 대기" for rb in PSH) and st(e)["지급 예정"] == 37, f"그룹 3건 {e.items['RB-00054']['status']} · 지급 예정 {st(e)['지급 예정']}건")},
    {"key": "cond_late", "kind": "정보 부족·거절", "title": "조건 확인 기한 지남 (무응답)", "build": s_cond_late, "open": ["exec", "inbox"],
     "expect": "회계 확인이 기한(5영업일)을 넘기면 자동으로 임원에게 돌아간다. 지급일도 지나 다음 회차로 이월된다.",
     "check": lambda e: (e.reqs["REQ-1"]["cond"]["status"] == "기한 지남" and e.reqs["REQ-1"]["status"] == "임원 결재 대기", f"조건 {e.reqs['REQ-1']['cond']['status']} · 요청 {e.reqs['REQ-1']['status']}")},
    {"key": "reject", "kind": "정보 부족·거절", "title": "임원 반려 (승인 거절)", "build": s_exec_reject, "open": ["sales", "cycle"],
     "expect": "임원이 반려하면 그룹 3건은 지급하지 않고 끝난다. 부정 판정이 아니라 이번 지급을 하지 않는 결정이다.",
     "check": lambda e: (all(e.items[rb]["status"] == "반려" for rb in PSH), f"그룹 3건 {e.items['RB-00054']['status']}")},
    {"key": "recon", "kind": "정보 부족·거절", "title": "대사 차이 (은행 금액이 다름)", "build": s_recon_diff, "open": ["fin", "pay"],
     "expect": "은행 회신 금액이 승인 금액보다 50,000원 적으면 자동 대사에서 걸려 대사 완료로 넘어가지 않는다.",
     "check": lambda e: (e.items["RB-00012"]["status"] == "대사 차이" and st(e)["대사 완료"] == 36, f"RB-00012 {e.items['RB-00012']['status']} · 대사 완료 {st(e)['대사 완료']}건")},
    {"key": "unknown", "kind": "정보 부족·거절", "title": "모르는 것을 묻고 답을 받음", "build": s_unknown, "open": ["audit", "audit"],
     "expect": "변경 이력과 회사 인지 기록을 아는 사람에게 묻는다. 답이 오기 전에는 감사 착수가 잠기고 분류는 잠정이다.",
     "check": lambda e: (e.unknowns["U1"]["status"] == "요청 중" and e.unknowns["U2"]["status"] == "회신", f"U1 {e.unknowns['U1']['status']} · U2 {e.unknowns['U2']['status']}")},
    {"key": "bank_return", "kind": "정보 부족·거절", "title": "은행 반송 → 수취계좌 확인 → 재지급", "build": s_bank_return, "open": ["fin", "pay"],
     "expect": "은행이 1건을 반송하면 재승인 없이 수취계좌만 확인해 다시 지급한다. 나머지 36건은 그대로 대사 완료.",
     "check": lambda e: (st(e)["대사 완료"] == 37 and len(e.items["RB-00012"]["paid"]) == 2, f"대사 완료 {st(e)['대사 완료']}건 · RB-00012 지급 {len(e.items['RB-00012']['paid'])}회")},
    {"key": "sod", "kind": "정보 부족·거절", "title": "직무 분리: 지급한 사람은 대사를 확정할 수 없음", "build": s_sod, "open": ["recon", "pay"],
     "expect": "지급 담당이 실행한 건의 대사 차이는 대사 담당만 확정할 수 있다. 지급 담당이 확정하려 하면 시스템이 막는다.",
     "check": lambda e: (_sod_blocked(e) and e.items["RB-00012"]["status"] == "대사 완료", f"지급 담당의 확정 시도 {'막힘' if _sod_blocked(e) else '통과됨'} · 대사 담당 확정 뒤 {e.items['RB-00012']['status']}")},
    {"key": "post", "kind": "조건 변경", "title": "과거 지급 사후 결재", "build": s_post_approve, "open": ["exec", "approve"],
     "expect": "회신으로 관계 시점이 확인된 과거 지급 6건은 '사후 판명'이 되어, 임원이 뒤늦게 결재한다. 이미 나간 돈은 멈출 수 없으니 사후 조치로 간다.",
     "check": lambda e: (sum(1 for d in e.past_dec.values() if "post" in d) == 6, f"사후 결재 {sum(1 for d in e.past_dec.values() if 'post' in d)}건 (기대 6)")},
    {"key": "audit", "kind": "조건 변경", "title": "내부감사 종결 (통제 보완)", "build": s_audit_close, "open": ["audit", "audit"],
     "expect": "회사가 알 수 있었는데 전결로 나간 15건을 내부감사가 원인과 조치를 남기고 종결한다. 부정 판정도 환수도 아니다.",
     "check": lambda e: (e.audit_cards["자동:D-011+D-024+D-037"]["status"] == "종결", f"카드 상태 {e.audit_cards['자동:D-011+D-024+D-037']['status']}")},
    {"key": "version", "kind": "조건 변경", "title": "결재 문서 수정본 (v1 → v2)", "build": s_doc_version, "open": ["exec", "approve"],
     "expect": "회계가 조건을 확인하지 못해 돌아온 결재 문서는 v2가 된다. 왜 다시 왔는지가 문서에 남고, 임원이 v2에 다시 결정한다.",
     "check": lambda e: (len(e.reqs["REQ-1"]["versions"]) == 2 and e.reqs["REQ-1"]["status"] == "승인", f"문서 v{len(e.reqs['REQ-1']['versions'])} · {e.reqs['REQ-1']['status']}")},
]
BY_KEY = {s["key"]: s for s in SCENARIOS}


def build(key):
    r = Run()
    BY_KEY[key]["build"](r)
    return r.ev


def check(key, events=None):
    s = BY_KEY[key]
    eng = Engine(events if events is not None else build(key))
    ok, text = s["check"](eng)
    return {"key": key, "ok": bool(ok), "text": text}


def listing():
    return [{k: s[k] for k in ("key", "kind", "title", "expect", "open")} for s in SCENARIOS]
