"""사건(events.json)을 처음부터 다시 돌려 지금 상태를 만든다.

- 사건은 순서대로 쌓기만 한다. 화면의 상태·이력은 모두 여기서 계산한다.
- 사건 하나를 반영할 때마다: 값 기록표 갱신 → 이번 회차 경로 재판정 → 과거 분류 재계산 → 바뀐 것은 이력·알림
- 시스템은 승인을 대신하지 않는다. 규칙 판정(합산 한도)만 상태를 바꾼다.
"""
import re

from .common import (CURRENT_CYCLE, LIMIT, NEXT_CYCLE, PAY_DATE, START_DATE, fmt_date, man,
                     next_business_day, won)
from .group import group, group_of, link_row_ids
from .judge import classify_past
from .ledger import Ledger
from .load import intake, raw

FINAL = {"반려", "지급 완료", "대사 완료"}
BANK_RESULTS = ("정상", "반려")   # 은행 회신 결과로 받는 값 (화면·서버 공통)
EXECUTED = {"은행 회신 대기", "지급 완료", "대사 완료", "대사 차이", "지급 반려", "수취계좌 확인 중"}
DECISION_WAIT = {"임원 결재 대기", "소명 대기", "회신 판독 대기", "회계 확인 대기"}

EVIDENCE_BY_ITEMS = {
    frozenset(["대표자", "주소"]): ["임대차계약서", "사업자등록증", "매장별 판매자료"],
    frozenset(["대표자", "계좌"]): ["계좌 명의 확인", "위탁정산 계약서"],
}


def normalize_extraction(ext):
    """회신 판독 결과를 '변경 목록' 형태로 맞춘다. (예전 한 건 형식도 받는다)"""
    ext = dict(ext or {})
    if "changes" not in ext:
        ext["changes"] = [{k: ext.get(k) for k in ("change", "agency", "item", "target_value", "new_value",
                                                   "fact_date", "known_date", "quote")}]
    for k, dflt in (("evidence", []), ("evidence_ok", False), ("missing", []), ("summary", ""), ("quote", "")):
        ext.setdefault(k, dflt)
    return ext


class Engine:
    def __init__(self, events):
        r = raw()
        self.ag = r["agencies"]
        self.events = events
        self.today = START_DATE
        self.ledger = Ledger()
        self.items = {}          # 6월분 건
        self.reqs = {}           # 결재 요청 (그룹 단위)
        self.soms = {}           # 소명 요청
        self.replies = {}        # 소명 회신
        self.batches = {}        # 지급 실행 묶음
        self.cycles = {CURRENT_CYCLE: "미접수"}
        self.released = {}       # 임원이 푼 연결: (대리점 쌍) → 해제 당시 근거 기록 id 묶음
        self.release_info = {}   # (대리점 쌍) → {날짜, 사유}
        self.kept = {}           # 임원 [그룹 유지] 기록: agency → signature
        self.past_dec = {}       # 과거 건 결정: rb → {...}
        self.audit_cards = {}    # 내부감사 결정: card key → {...}
        self.alerts = []         # (날짜, 탭, 문장)
        self.log = []            # 사람이 읽는 사건 기록
        self.past = []           # 지금 과거 분류 결과
        self.past_hist = {}      # rb → [(날짜, 분류)]
        self.ai_drafts = {}      # 상신서 AI 초안 (그룹 키 → 결과)
        self.unknowns = {}       # 확인 요청 (모르는 것 카드 id → 요청·회신 기록). 판정 규칙은 바꾸지 않는다
        self.past_rebates = [x for x in r["rebates"] if x["period"] != CURRENT_CYCLE]
        for e in events:
            self.apply(e)

    # ------------------------------------------------------------------ 도구
    def name(self, a):
        x = self.ag.get(a)
        return f"{a} {x['name']}" if x else a

    def alert(self, tab, text):
        self.alerts.append({"date": self.today, "tab": tab, "text": text})

    def hist(self, it, text):
        it["history"].append({"date": self.today, "text": text})

    def amount_by(self):
        """그룹 합산용 금액표 (반려 제외)."""
        out = {}
        for x in self.past_rebates:
            if x["status"] != "반려":
                out[(x["agency"], x["period"])] = x["amount"]
        for it in self.items.values():
            if it["status"] != "반려":
                out[(it["agency"], it["period"])] = it["amount"]
        return out

    def routing_groups(self):
        g, links, _ = group(self.ledger.rows, "routing", released=self.released)
        return g, links

    def group_key(self, members):
        return "+".join(sorted(members))

    # ------------------------------------------------------------------ 사건 반영
    def apply(self, e):
        t = e["type"]
        fn = getattr(self, "ev_" + t, None)
        if fn is None:
            raise ValueError(f"알 수 없는 사건 종류: {t}")
        fn(e)
        self.recompute(e)

    def ev_advance(self, e):
        before = self.today
        self.today = e.get("to") or next_business_day(self.today)
        self.log.append((self.today, "시스템", f"날짜 진행 {fmt_date(before)} → {fmt_date(self.today)}"))
        # 지급일이 지나면 결재 미완료 건은 다음 회차로 이월
        for it in self.items.values():
            pay = PAY_DATE[it["cycle"]]
            if self.today > pay and it["status"] not in FINAL and it["status"] not in EXECUTED and it["carry"] is None:
                if it["status"] in DECISION_WAIT or it["status"] in ("상신 필요", "전결 가능", "계좌 변경 확인 중"):
                    it["carry"] = "결재 미완료" if it["status"] != "계좌 변경 확인 중" else "계좌 확인 미완료"
                    it["cycle"] = NEXT_CYCLE.get(it["cycle"], it["cycle"])
                    self.hist(it, f"지급일 {fmt_date(pay)}까지 결정이 안 나 7월분 회차(8월 초 지급)로 이월")
                elif it["status"] == "지급 예정":
                    it["carry"] = "지급 미실행"
                    it["cycle"] = NEXT_CYCLE.get(it["cycle"], it["cycle"])
                    self.hist(it, "지급일에 지급 실행이 없어 다음 회차로 이월")
            if self.today > pay and it["status"] in ("지급 반려", "수취계좌 확인 중") and it["carry"] is None:
                it["carry"] = "지급 반려"
                self.hist(it, "지급 반려 후 재지급 전 → 재지급 대기 (재승인 없음)")
        for req in self.reqs.values():      # 조건 확인 기한이 지나면 승인이 풀려 임원에게 돌아간다
            c = req.get("cond")
            if req["status"] == "조건 확인 중" and c and self.today > c["due"]:
                c["status"] = "기한 지남"
                req["status"] = "임원 결재 대기"
                self.bump(req, "회계 조건 확인 기한 지남")
                req["history"].append({"date": self.today, "text": f"조건 확인 기한({fmt_date(c['due'])}) 지남 → 임원 재결정"})
                for it in self.req_items(req):
                    if it["status"] == "회계 확인 대기":
                        it["status"] = "임원 결재 대기"
                        self.hist(it, "회계 확인 기한이 지나 임원 재결정으로")
                self.alert("영업임원", f"{req['id']} 조건 확인 기한 지남 → 다시 결정")
        carried = [it for it in self.items.values() if it["carry"] and it["history"][-1]["date"] == self.today]
        if carried:
            self.alert("회계·자금", f"{len(carried)}건 이월: " + ", ".join(i["rb"] for i in carried))
            self.alert("영업임원", f"{len(carried)}건 다음 회차로 이월 (결재 카드는 계속 열려 있음)")

    def ev_intake(self, e):
        if self.cycles[CURRENT_CYCLE] != "미접수":
            raise ValueError("이미 접수했습니다")
        for row in intake():
            self.items[row["rebate_id"]] = {
                "rb": row["rebate_id"], "agency": row["agency_id"], "period": row["period_ym"],
                "amount": int(row["rebate_amount_krw"]), "perf": int(row["sales_performance_krw"]),
                "source_row": row["source_row"], "cycle": CURRENT_CYCLE,
                "status": "접수", "approved_by": None, "approved_date": None, "approval_note": None,
                "req": None, "history": [], "carry": None, "batch": None, "paid": [],
                "recon": None, "recon_memo": None, "reject_reason": None, "locked": False,
            }
            self.hist(self.items[row["rebate_id"]], "정산 요청 접수 (6월분)")
        self.cycles[CURRENT_CYCLE] = "진행 중"
        self.log.append((self.today, e.get("actor", "영업지원팀"), "6월분 정산 요청 40건 접수 → 관련자 검사"))

    def ev_approve_batch(self, e):
        if not any(self.items.get(rb, {}).get("status") == "전결 가능" for rb in e["rbs"]):
            raise ValueError("전결 가능한 건이 없습니다 (이미 처리된 요청)")
        n = 0
        for rb in e["rbs"]:
            it = self.items[rb]
            if it["status"] != "전결 가능":
                continue
            it["status"] = "지급 예정"
            it["approved_by"] = "전결"
            it["approved_date"] = self.today
            it["approval_note"] = "영업지원팀 전결 (단독 · 200만 원 이하)"
            it["payee_ok"] = self.ledger.current_value(it["agency"], "계좌")
            self.hist(it, "영업지원팀 전결 승인 → 🔒 지급 예정")
            n += 1
        self.log.append((self.today, "영업지원팀", f"전결 승인 {n}건"))
        self.alert("회계·자금", f"지급 예정 {n}건 추가 (전결)")

    def ev_reject_item(self, e):
        it = self.items[e["rb"]]
        if it["status"] != "전결 가능":
            raise ValueError(f"{it['rb']}은 지금 '{it['status']}'라 영업지원팀이 반려할 수 없습니다")
        it["status"] = "반려"
        it["reject_reason"] = e["reason"]
        self.hist(it, f"{e.get('actor', '영업지원팀')} 반려 (지급 안 함): {e['reason']}")
        self.log.append((self.today, e.get("actor", "영업지원팀"), f"{it['rb']} 반려: {e['reason']}"))

    def ev_submit(self, e):
        g, _ = self.routing_groups()
        rbs = [rb for rb in e["rbs"] if self.items[rb]["status"] == "상신 필요"]
        if not rbs:
            raise ValueError("상신할 건이 없습니다")
        members = group_of(g, self.items[rbs[0]]["agency"])
        key = self.group_key(members)
        # 같은 그룹에 열린 결재 요청이 있으면 거기에 더한다
        req = next((r for r in self.reqs.values() if r["key"] == key and r["status"] not in ("승인", "반려")), None)
        if req is None:
            rid = f"REQ-{len(self.reqs) + 1}"
            req = self.reqs[rid] = {
                "id": rid, "key": key, "agencies": sorted(members), "status": "임원 결재 대기",
                "submitted": self.today, "memo": e.get("memo", ""), "memo_source": e.get("memo_source", ""),
                "facts": e.get("facts"), "history": [], "soms": [], "sum_at_submit": None,
                "members_at_submit": sorted(members), "reject_reason": None,
            }
        req["history"].append({"date": self.today, "text": f"영업지원팀 상신 ({len(rbs)}건)"})
        if "versions" not in req:
            req["versions"] = [{"v": 1, "date": self.today, "why": "최초 상신"}]
        else:
            self.bump(req, f"추가 상신 ({len(rbs)}건)")
        for rb in rbs:
            it = self.items[rb]
            it["status"] = "임원 결재 대기"
            it["req"] = req["id"]
            self.hist(it, f"영업지원팀 → 영업임원 상신 ({req['id']})")
        amt = self.amount_by()
        req["sum_at_submit"] = sum(amt.get((a, CURRENT_CYCLE), 0) for a in members)
        self.log.append((self.today, "영업지원팀", f"{req['id']} 상신: {', '.join(rbs)}"))
        self.alert("영업임원", f"결재 요청 도착 ({self.group_label(members)})")

    def bump(self, req, why):
        """결재 문서가 임원에게 다시 올라올 때마다 수정본(v2, v3…)으로 남긴다: 무엇 때문에 다시 왔는지."""
        v = req.setdefault("versions", [{"v": 1, "date": req["submitted"], "why": "최초 상신"}])
        v.append({"v": len(v) + 1, "date": self.today, "why": why})

    def req_items(self, req):
        return [it for it in self.items.values() if it["req"] == req["id"]]

    def _open_req(self, rid):
        req = self.reqs[rid]
        if req["status"] != "임원 결재 대기":
            raise ValueError(f"{rid}는 지금 '{req['status']}' 상태라 결재할 수 없습니다 (이미 처리됐거나 회신 대기)")
        return req

    def ev_exec_approve(self, e):
        req = self._open_req(e["req"])
        s = max((it.get("group_sum", 0) for it in self.req_items(req)), default=0)
        for it in self.req_items(req):
            it["status"] = "지급 예정"
            it["approved_by"] = "임원"
            it["approved_date"] = self.today
            it["approval_note"] = f"영업임원 승인 (그룹 합산 {man(s)})"
            it["payee_ok"] = self.ledger.current_value(it["agency"], "계좌")
            self.hist(it, f"영업임원 승인 → 🔒 지급 예정 (그룹 합산 {won(s)}원)")
        req["status"] = "승인"
        req["decided"] = self.today
        req["opinion"] = e.get("opinion", "")
        req["history"].append({"date": self.today, "text": "영업임원 승인" + (f": {e['opinion']}" if e.get("opinion") else "")})
        self.log.append((self.today, "영업임원", f"{req['id']} 승인"))
        self.alert("회계·자금", f"지급 예정 추가 (임원 승인, {req['id']})")

    def ev_exec_conditional(self, e):
        """조건부 승인: 다른 부서(회계)의 확인을 조건으로 승인한다. 확인 전까지 이 건들만 '회계 확인 대기'로 멈춘다.
        확인되면 지급 예정, 확인하지 못하면 승인이 풀려 임원이 다시 결정한다."""
        req = self._open_req(e["req"])
        if not (e.get("condition") or "").strip():
            raise ValueError("조건이 없습니다")
        due = self.today
        for _ in range(int(e.get("due_days", 5))):
            due = next_business_day(due)
        req["cond"] = {"condition": e["condition"], "asked": self.today, "due": due, "status": "확인 대기", "note": None, "answered": None}
        req["status"] = "조건 확인 중"
        req["opinion"] = e.get("opinion", "")
        req["history"].append({"date": self.today, "text": f"영업임원 조건부 승인: {e['condition']} → 회계·자금 확인 대기 (기한 {fmt_date(due)})"})
        for it in self.req_items(req):
            it["status"] = "회계 확인 대기"
            self.hist(it, f"영업임원 조건부 승인 ({e['condition']}) → 회계·자금 확인 전까지 지급 대기")
        self.log.append((self.today, "영업임원", f"{req['id']} 조건부 승인: {e['condition']}"))
        self.alert("회계·자금", f"조건 확인 요청 ({req['id']}): {e['condition']}")

    def ev_cond_reply(self, e):
        req = self.reqs[e["req"]]
        if req["status"] != "조건 확인 중":
            raise ValueError(f"{req['id']}는 지금 '{req['status']}' 상태라 조건 확인을 받을 수 없습니다")
        if not (e.get("note") or "").strip():
            raise ValueError("확인 내용이 없습니다")
        c = req["cond"]
        c.update(note=e["note"], answered=self.today, who=e.get("actor", "회계·자금"))
        if e.get("ok"):
            c["status"] = "확인됨"
            s = max((it.get("group_sum", 0) for it in self.req_items(req)), default=0)
            for it in self.req_items(req):
                it["status"] = "지급 예정"
                it["approved_by"] = "임원"
                it["approved_date"] = self.today
                it["approval_note"] = f"영업임원 조건부 승인 · 회계 확인 (그룹 합산 {man(s)})"
                it["payee_ok"] = self.ledger.current_value(it["agency"], "계좌")
                self.hist(it, f"회계·자금 조건 확인: {e['note']} → 🔒 지급 예정 (그룹 합산 {won(s)}원)")
            req["status"] = "승인"
            req["decided"] = self.today
            req["history"].append({"date": self.today, "text": f"회계·자금 조건 확인됨: {e['note']} → 승인 확정"})
            self.log.append((self.today, "회계·자금", f"{req['id']} 조건 확인 → 지급 예정"))
        else:
            c["status"] = "확인 못 함"
            req["status"] = "임원 결재 대기"
            self.bump(req, f"회계가 조건을 확인하지 못함: {e['note']}")
            req["history"].append({"date": self.today, "text": f"회계·자금이 조건을 확인하지 못함: {e['note']} → 승인이 풀려 임원 재결정"})
            for it in self.req_items(req):
                it["status"] = "임원 결재 대기"
                self.hist(it, f"회계·자금이 조건을 확인하지 못함 ({e['note']}) → 임원 재결정")
            self.log.append((self.today, "회계·자금", f"{req['id']} 조건 확인 못 함 → 임원 재결정"))
            self.alert("영업임원", f"{req['id']} 조건 확인 못 함 → 다시 결정")

    def ev_exec_reject(self, e):
        req = self._open_req(e["req"])
        for it in self.req_items(req):
            it["status"] = "반려"
            it["reject_reason"] = e["reason"]
            self.hist(it, f"영업임원 반려 (지급 안 함, 끝): {e['reason']}")
        req["status"] = "반려"
        req["decided"] = self.today
        req["reject_reason"] = e["reason"]
        req["history"].append({"date": self.today, "text": f"영업임원 반려: {e['reason']}"})
        self.log.append((self.today, "영업임원", f"{req['id']} 반려: {e['reason']}"))
        self.alert("영업지원팀", f"{req['id']} 반려 → 마감 점검에 반영")

    def open_som_for(self, agencies):
        for s in self.soms.values():
            if s["status"] in ("소명 대기", "회신 판독 대기") and set(s["agencies"]) & set(agencies):
                return s
        return None

    def ev_request_explanation(self, e):
        """소명 요청. 임원 결재 카드(req) 또는 과거 지급 재검토(agencies)에서."""
        if e.get("req"):
            req = self._open_req(e["req"])
            agencies = req["agencies"]
        else:
            req = None
            agencies = e["agencies"]
        if self.open_som_for(agencies):
            raise ValueError("같은 그룹에 이미 열린 소명 요청이 있습니다")
        sid = f"SOM-{len(self.soms) + 1}"
        self.soms[sid] = {
            "id": sid, "agencies": sorted(agencies), "req": req["id"] if req else None,
            "from": "영업임원" if req else (e.get("from") or "영업지원팀"), "sent": self.today, "status": "소명 대기",
            "letter": e.get("letter", ""), "replies": [], "n": len([s for s in self.soms.values() if set(s["agencies"]) & set(agencies)]) + 1,
        }
        if req:
            req["status"] = "소명 대기"
            req["soms"].append(sid)
            req["history"].append({"date": self.today, "text": f"영업임원 소명 요청 ({sid}, 영업지원팀 명의로 대리점에 발송)"})
            for it in self.req_items(req):
                it["status"] = "소명 대기"
                self.hist(it, f"영업임원 소명 요청 ({sid})")
        self.log.append((self.today, e.get("actor", "영업임원"), f"{sid} 소명 요청 → {', '.join(agencies)}"))

    def ev_reply(self, e):
        som = self.soms[e["som"]]
        if som["status"] != "소명 대기":
            raise ValueError(f"{som['id']}는 지금 '{som['status']}' 상태라 회신을 받을 수 없습니다")
        rid = f"RP-{len(self.replies) + 1}"
        self.replies[rid] = {
            "id": rid, "som": som["id"], "date": self.today, "text": e["text"],
            "attachments": e.get("attachments", []), "extraction": e.get("extraction"),
            "ai": e.get("ai", {}), "decision": None, "final": None, "label": "모의",
        }
        som["replies"].append(rid)
        som["status"] = "회신 판독 대기"
        if som["req"]:
            req = self.reqs[som["req"]]
            req["status"] = "회신 판독 대기"
            req["history"].append({"date": self.today, "text": f"소명 회신 도착 [모의] ({rid}) → 영업지원팀 판독 확인"})
            for it in self.req_items(req):
                it["status"] = "회신 판독 대기"
        self.log.append((self.today, "대리점 [모의]", f"{som['id']} 회신 도착 ({rid})"))
        self.alert("영업지원팀", f"소명 회신 도착 ({rid}) → AI 판독 확인 후 반영 여부 결정")

    def ev_reply_decision(self, e):
        rp = self.replies[e["reply"]]
        som = self.soms[rp["som"]]
        if rp["decision"] is not None:
            raise ValueError(f"{rp['id']}는 이미 '{rp['decision']}'로 처리됐습니다")
        rp["decision"] = e["decision"]
        ext = e.get("extraction") or rp["extraction"] or {}
        rp["final"] = ext
        note = self.apply_extraction(ext, e["decision"], rp["id"], som["agencies"])
        rp["effect"] = note
        som["status"] = "회신 반영 완료"
        if som["req"]:
            req = self.reqs[som["req"]]
            if req["status"] not in ("승인", "반려"):
                req["status"] = "임원 결재 대기"
                req["history"].append({"date": self.today, "text": f"영업지원팀 회신 {e['decision']}: {note} → 임원 재결정"})
                self.bump(req, f"소명 회신 {e['decision']}")
                for it in self.req_items(req):
                    it["status"] = "임원 결재 대기"
                self.alert("영업임원", f"{req['id']} 소명 회신 정리 완료 → 재결정")
        self.log.append((self.today, "영업지원팀", f"{rp['id']} {e['decision']}: {note}"))

    def _prev_reply_note(self, r):
        """앞선 회신으로 채운 날짜를 다시 고치면 '번복'으로 보여 준다."""
        h = [x for x in r.get("start_hist", []) if "소명 회신" in x["source"]]
        if not h:
            return ""
        last = h[-1]
        rid = last["source"].split("소명 회신 ")[-1].split(" ")[0]
        rd = self.replies.get(rid, {}).get("date")
        return f"번복: {fmt_date(rd) if rd else ''} 회신({rid}) {fmt_date(last['to'])} → 이번 회신 "

    def _known_for(self, ch, row):
        """'회사가 안 날'과 그 근거 수준. 회신이 말한 날은 대리점 주장이고 회사 기록으로 확인되지 않았다.
        회사 책임을 줄이는 쪽(지금보다 늦추는 주장)은 '잠정'으로 표시한다."""
        claim = ch.get("known_date")
        if not claim:
            return self.today, "회사 기록 (회신 접수일)"
        claim = min(claim, self.today)
        cur = row["known"] if row else None
        if cur is not None and claim > cur:
            return claim, "대리점 주장 · 회사 기록 미확인 · 잠정 (회사 책임을 줄이는 쪽)"
        return claim, "대리점 주장 · 회사 기록 미확인"

    def plan_change(self, ch, ext, som_agencies=(), L=None):
        """회신 판독의 변경 한 건이 값 기록표의 '어느 기록'을 어떻게 바꿀지 미리 계산한다 (바꾸지 않음).
        여기서 정한 기록 id와 방법(op)을 반영 때 그대로 쓴다 → 미리보기 = 실제 반영."""
        kind = ch.get("change") or "없음"
        agency, item = ch.get("agency") or "", ch.get("item") or ""
        target = (ch.get("target_value") or "").strip()
        fact = ch.get("fact_date")
        L = L or self.ledger
        out = {"kind": kind, "ok": False, "op": None, "row_id": None, "rows": [], "text": "", "candidates": []}
        if agency and som_agencies and agency not in som_agencies:
            out["text"] = f"{agency}는 이 소명의 대상({', '.join(som_agencies)})이 아니라 반영하지 않음 → 회신이 맞는 소명에 들어왔는지 확인"
            return out
        pool = [agency] if agency else list(som_agencies)
        same = [r for r in L.rows if r["agency"] in pool and not r["corrected"]
                and (not item or r["item"] == item) and (not target or r["value"] == target)]

        def pick(row, op, text, **kw):
            out.update(ok=True, op=op, row_id=row["id"], rows=[row], text=text, **kw)
            return out

        if kind == "정정":
            cands = [r for r in same if r["kind"] != "입금"] if target else [L.current_row(agency, item)] if agency and item else []
            cands = [r for r in cands if r]
            if not ext.get("evidence_ok"):
                out["text"] = f"정정 주장 [주장]만 기록 (증빙 없음). {agency} {item} 기록은 그대로"
            elif len(cands) != 1:
                out["text"] = f"정정 대상 기록이 {len(cands)}개라 반영하지 않음 ({agency} {item} {target}) → [수정 후 반영]에서 대상 값을 고르세요"
            else:
                r = cands[0]
                period = f"{fmt_date(r['fact_start'])}~{fmt_date(r['fact_end']) if r['fact_end'] else '현재'}"
                new = ch.get("new_value")
                return pick(r, "correct", f"{agency} {item} '{r['value']}'({period}) 기록을 근거에서 뺌"
                            + (f", 그 기간 값은 '{new}'" if new else "") + " (다른 기간 기록은 그대로, 이력은 남김)")
            return out
        if kind == "변경" and ch.get("new_value") and target and ch["new_value"] != target or                 (kind == "변경" and ch.get("new_value") and not target):
            row = L.current_row(agency, item) if agency and item else None
            if row is None or not fact:
                out["text"] = "변경이지만 대리점·항목·날짜 중 빈 칸이 있어 반영하지 않음"
                return out
            if target and row["value"] != target:
                out["text"] = f"변경 대상 '{target}'이 지금 값('{row['value']}')과 달라 반영하지 않음 → [수정 후 반영]에서 확인"
                return out
            if row["value"] != ch["new_value"]:
                return pick(row, "change", f"{agency} {item} '{row['value']}'에 끝 날짜 {fmt_date(fact)}, 새 값 '{ch['new_value']}' {fmt_date(fact)}부터 (옛 기록 유지)")
        # 시작일을 정하거나 고치는 경우 (변경: 그 값이 언제부터였나 / 없음: 관계가 언제부터였나)
        if not fact:
            out["text"] = "회신에 날짜 없음 → 시점 미확인 유지"
            return out
        if kind == "변경" and not target and agency and item:
            same = [r for r in same if r["id"] == (L.current_row(agency, item) or {}).get("id")]
        if not target and kind == "없음":
            same = [r for r in same if r["fact_start"] is None]     # 대상 값이 없으면 날짜 빈 기록만
        out["candidates"] = [{"id": r["id"], "agency": r["agency"], "item": r["item"], "value": r["value"], "source": r["source"]} for r in same]
        empty = [r for r in same if r["fact_start"] is None]
        editable = [r for r in same if L.start_editable(r)]
        cands = empty or editable or same
        if not empty and not editable and len({(r["agency"], r["item"], r["value"]) for r in same}) == 1:
            cands = [min(same, key=lambda r: r["fact_start"])]   # 같은 값의 원본 기록 여럿 → 원본은 두고 회신 기록 하나만 더함
        if len(cands) != 1:
            out["text"] = ("대상 기록을 찾지 못해 반영하지 않음" if not cands
                           else f"대상 기록이 {len(cands)}개라 자동 반영하지 않음 → [수정 후 반영]에서 대상 값을 고르세요")
            return out
        r = cands[0]
        known, basis = self._known_for(ch, r)
        if L.start_editable(r):
            note = self._prev_reply_note(r)
            return pick(r, "set_start", f"{note}{r['agency']} {r['item']} '{r['value']}' ({r['source'].split(' · ')[0]}) "
                        f"관계 시작 {fmt_date(r['fact_start'])} → {fmt_date(fact)}"
                        + (f" · 회사가 안 날 {fmt_date(known)} [{basis}]" if kind == "변경" else ""),
                        known=known, basis=basis)
        return pick(r, "add_claim", f"{r['agency']} {r['item']} '{r['value']}'의 원본 날짜({fmt_date(r['fact_start'])}, {r['source'].split(' · ')[0]})는 그대로 두고, "
                    f"회신 근거 기록 '{fmt_date(fact)}부터'를 따로 더함 · 회사가 안 날 {fmt_date(known)} [{basis}]",
                    known=known, basis=basis)

    def preview_reply(self, rid):
        """미리보기: 값 기록표 '복사본'에 회신의 줄을 순서대로 적용하며 계획을 만든다 (실제 반영과 같은 순서·같은 계산)."""
        rp = self.replies[rid]
        som = self.soms[rp["som"]]
        plans, _ = self._run_changes(normalize_extraction(rp["final"] or rp["extraction"]), "반영", rid,
                                     som["agencies"], self.ledger.clone())
        return plans

    def _run_changes(self, ext, decision, rid, som_agencies, L):
        """회신의 줄을 순서대로: 계획 → (그 계획 그대로) 적용. L이 복사본이면 미리보기, 진짜면 반영."""
        src = f"소명 회신 {rid} [모의] [AI 추출 → 영업지원팀 확인]"
        plans, notes = [], []
        for ch in ext["changes"]:
            plan = self.plan_change(ch, ext, som_agencies, L)
            plans.append(plan)
            if decision == "반영 안 함":
                notes.append(("정정 주장 [주장] 기록만. " if plan["kind"] == "정정" else "") + "반영 안 함 (기록만)")
                continue
            if not plan["ok"]:
                notes.append(plan["text"])
                continue
            r, op = plan["rows"][0], plan["op"]
            if op == "correct":
                L.correct_row(r["id"], ch.get("new_value"), self.today, src)
            elif op == "change":
                known, basis = self._known_for(ch, r)
                L.change(r["agency"], r["item"], ch["new_value"], ch["fact_date"], known, src, known_basis=basis)
            elif op == "set_start":
                upd = ch.get("change") == "변경"
                L.set_start(r["id"], ch["fact_date"], src, known=plan["known"] if upd else None,
                            known_basis=plan["basis"] if upd else None)
            elif op == "add_claim":
                L.add_claim_row(r["agency"], r["item"], r["value"], ch["fact_date"], plan["known"], src, plan["basis"])
            notes.append(plan["text"])
        for row in L.rows:     # 대리점 주장으로 들어온 '회사가 안 날'은 언제 받은 주장인지 남김 (회사 기록 확인용)
            if "대리점 주장" in (row.get("known_basis") or "") and not row.get("claim_received"):
                row["claim_received"] = self.today
        return plans, " / ".join(notes) or "변경 없음"

    def apply_extraction(self, ext, decision, rid, som_agencies=()):
        """회신 판독 결과를 값 기록표에 반영. 미리보기와 똑같은 순서·계산(_run_changes)을 진짜 기록표에 실행한다."""
        _, note = self._run_changes(normalize_extraction(ext), decision, rid, som_agencies, self.ledger)
        return note

    def ev_deposit(self, e):
        if self.ledger.row(f"D:{e['deposit_id']}"):
            raise ValueError(f"입금 {e['deposit_id']}는 이미 들어왔습니다")
        self.ledger.add_deposit(e["deposit_id"], e["agency"], e["account"], self.today,
                                fact_start=e.get("fact_start"), label="모의")
        self.log.append((self.today, "은행 입금 [모의]", f"{e['deposit_id']} {e['agency']} 입금계좌 {e['account']} {won(e.get('amount', 0))}원"))

    def ev_master_change(self, e):
        a, item = e["agency"], e["item"]
        src = f"{e.get('kind', '변경')} 신고 {self.today} [모의]"
        if e.get("kind") == "정정":
            if e.get("evidence"):
                self.ledger.correct(a, item, e["value"], self.today, src)
                msg = f"{a} {item} 정정 (증빙 있음)"
            else:
                msg = f"{a} {item} 정정 주장 [주장] (증빙 없음, 마스터 그대로)"
        else:
            self.ledger.change(a, item, e["value"], e.get("fact_date") or self.today, self.today, src)
            msg = f"{a} {item} 변경 → {e['value']} ({fmt_date(e.get('fact_date') or self.today)}부터)"
        self.log.append((self.today, "대리점 신고 [모의]", msg + (f" · 사유: {e['reason']}" if e.get("reason") else "")))

    def ev_account_confirm(self, e):
        it = self.items[e["rb"]]
        if it["status"] != "계좌 변경 확인 중":
            raise ValueError("계좌 확인 대기 건이 아닙니다")
        it["status"] = "지급 예정"
        it["locked"] = False
        it["payee_ok"] = self.ledger.current_value(it["agency"], "계좌")
        it["payee_check"] = {"date": self.today, "evidence": e.get("evidence", "통장 사본"), "who": e.get("actor", "영업지원팀")}
        self.hist(it, f"계좌 확인 증빙 반영 ({e.get('evidence', '통장 사본')}, 확인 {e.get('actor', '영업지원팀')}) → 수취계좌 {it['payee_ok']} 확정 → 🔒 지급 예정")
        self.log.append((self.today, "영업지원팀", f"{it['rb']} 계좌 확인 반영"))

    def ev_known_confirm(self, e):
        """영업지원팀이 회사 접수 기록을 확인한 결과 (사람의 결정, 확인 내용은 [가정]).
        기록이 있으면 그 날을, 없으면 대리점 주장을 받은 날을 '회사가 안 날'로 확정한다."""
        r = self.ledger.row(e["row_id"])
        if r is None or "대리점 주장" not in (r.get("known_basis") or ""):
            raise ValueError("확인할 대리점 주장 날짜가 없습니다")
        old = r["known"]
        if e.get("found"):
            confirmed = e.get("confirmed_known_date")
            if not confirmed or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", confirmed):
                raise ValueError("회사 기록상 받은 날(YYYY-MM-DD)이 필요합니다")
            r["known"] = min(confirmed, self.today)
            r["known_basis"] = f"회사 기록 확인 ({e.get('actor', '영업지원팀')}, {fmt_date(self.today)}) [가정: 확인 내용]"
        else:
            r["known"] = r.get("claim_received") or self.today
            r["known_basis"] = f"회사 기록 없음 → 주장 받은 날로 확정 ({e.get('actor', '영업지원팀')}, {fmt_date(self.today)})"
        self.ledger.history.append((self.today, f"{r['agency']} {r['item']} '{r['value']}' 회사가 안 날 {fmt_date(old)} (대리점 주장) → {fmt_date(r['known'])} ({r['known_basis']})"))
        self.log.append((self.today, e.get("actor", "영업지원팀"), f"회사 접수 기록 확인: {r['agency']} {r['item']} → 회사가 안 날 {fmt_date(r['known'])}"))

    def ev_group_keep(self, e):
        self.kept[e["agency"]] = e.get("signature")
        self.log.append((self.today, "영업임원", f"{e['agency']} 그룹 유지: {e.get('reason', '')}"))

    def ev_group_release(self, e):
        """해제 = '이 두 대리점 사이, 지금 있는 근거로는 관련자로 보지 않는다'는 임원 결정.
        그 뒤 같은 쌍에 새 근거가 생기면 다시 묶이고 임원에게 다시 올라간다."""
        a = e["agency"]
        g, links, _ = group(self.ledger.rows, "routing", released=self.released)
        mem = group_of(g, a)
        pairs = [p for p in links if a in p and p[0] in mem and p[1] in mem]
        if not pairs:
            raise ValueError(f"{a}는 지금 묶인 연결이 없습니다")
        for p in pairs:
            self.released[p] = link_row_ids(links[p])
            self.release_info[p] = {"date": self.today, "reason": e["reason"], "evidence": e.get("evidence", "")}
        self.log.append((self.today, "영업임원", f"그룹 해제 {', '.join('–'.join(p) for p in pairs)} (앞으로만 적용, 지금 근거 기준): {e['reason']}"))

    def ev_post_approve(self, e):
        done = [rb for rb in e["rbs"] if self.past_dec.get(rb, {}).keys() & {"post", "to_audit", "reject"}]
        if done:
            raise ValueError(f"이미 처리된 사후 결재 건: {', '.join(done)}")
        for rb in e["rbs"]:
            self.past_dec.setdefault(rb, {})["post"] = {"date": self.today, "cls": e.get("cls_snapshot", {}).get(rb, "사후 판명")}
        self.log.append((self.today, "영업임원", f"사후 결재 {len(e['rbs'])}건"))

    def ev_post_reject(self, e):
        """사후 결재 거부: 권한자가 이 지급을 인정하지 않음. 이미 나간 돈의 환수 처리는 설계 단계라 상태만 남긴다."""
        done = [rb for rb in e["rbs"] if self.past_dec.get(rb, {}).keys() & {"post", "to_audit", "reject"}]
        if done:
            raise ValueError(f"이미 처리된 사후 결재 건: {', '.join(done)}")
        if not (e.get("reason") or "").strip():
            raise ValueError("사후 결재 거부 사유가 없습니다")
        for rb in e["rbs"]:
            self.past_dec.setdefault(rb, {})["reject"] = {"date": self.today, "reason": e["reason"],
                                                          "cls": e.get("cls_snapshot", {}).get(rb, "사후 판명")}
        self.log.append((self.today, "영업임원", f"사후 결재 거부 {len(e['rbs'])}건 → 환수 검토 대기: {e['reason']}"))
        self.alert("회계·자금", f"사후 결재 거부 {len(e['rbs'])}건: 환수 검토 대기 (환수 처리는 설계 단계)")

    def ev_to_audit(self, e):
        done = [rb for rb in e["rbs"] if self.past_dec.get(rb, {}).keys() & {"post", "to_audit", "reject"}]
        if done:
            raise ValueError(f"이미 처리된 사후 결재 건: {', '.join(done)}")
        key = f"임원:{len(self.audit_cards) + 1}"
        for rb in e["rbs"]:
            self.past_dec.setdefault(rb, {})["to_audit"] = {"date": self.today, "reason": e["reason"], "card": key}
        self.audit_cards[key] = {"key": key, "route": "임원 [내부감사로]", "rbs": e["rbs"], "status": "검토 대기",
                                 "from_reason": e["reason"], "created": self.today, "snapshot": {}}
        self.log.append((self.today, "영업임원", f"사후 판명 {len(e['rbs'])}건 내부감사로: {e['reason']}"))
        self.alert("내부감사", f"임원이 보낸 건 {len(e['rbs'])}건")

    def ev_audit_decide(self, e):
        key = e["card"]
        if self.audit_cards.get(key, {}).get("decision"):
            raise ValueError("이미 결정한 내부감사 카드입니다")
        card = self.audit_cards.get(key) or {"key": key, "route": "자동 (통제 미비 의심)", "created": self.today}
        card.update({"status": "감사 진행 중" if e["decision"] == "감사 착수" else "종결",
                     "decision": e["decision"], "reason": e["reason"], "decided": self.today,
                     "rbs": e["rbs"], "snapshot": e.get("cls_snapshot", {})})
        self.audit_cards[key] = card
        for rb in e["rbs"]:
            self.past_dec.setdefault(rb, {})["audit"] = {"date": self.today, "decision": e["decision"], "card": key, "cls": e.get("cls_snapshot", {}).get(rb)}
        self.log.append((self.today, "내부감사", f"{e['decision']} ({len(e['rbs'])}건): {e['reason']}"))
        self.alert("영업임원", f"과거 건 {e['decision']} ({len(e['rbs'])}건)")

    def ev_pay_execute(self, e):
        bid = f"PAY-{len(self.batches) + 1}"
        rbs = [rb for rb in e["rbs"] if self.items[rb]["status"] == "지급 예정" and self.today >= PAY_DATE[self.items[rb]["cycle"]]]
        if not rbs:
            raise ValueError("지급할 건이 없거나 지급일 전입니다")
        self.batches[bid] = {"id": bid, "date": self.today, "rbs": rbs, "status": "은행 회신 대기", "retry": e.get("retry", False), "actor": e.get("actor")}
        for rb in rbs:
            it = self.items[rb]
            it["status"] = "은행 회신 대기"
            it["batch"] = bid
            payee = self.ledger.current_value(it["agency"], "계좌")
            it["paid"].append({"batch": bid, "date": self.today, "amount": it["amount"], "account": payee})
            self.hist(it, f"{'재지급' if e.get('retry') else '지급 실행'} {bid} (수취계좌 {payee} [가정 A4])")
        self.log.append((self.today, "회계·자금", f"{bid} {'재지급' if e.get('retry') else '지급 실행'} {len(rbs)}건"))

    def ev_bank_reply(self, e):
        """은행 회신 [모의]. 회신에 없는 건은 '미수신'으로 그대로 둔다 (정상으로 간주하지 않음)."""
        b = self.batches[e["batch"]]
        res = e.get("results", {})
        wrong = {rb: r.get("result") for rb, r in res.items() if r.get("result") not in BANK_RESULTS}
        if wrong:      # 정해 둔 값(정상/반려)이 아니면 실패로 해석하지 않고 거절 → 상태 그대로
            raise ValueError(f"은행 결과는 {'/'.join(BANK_RESULTS)}만 받습니다. 받은 값: {wrong}")
        unknown = [rb for rb in res if rb not in b["rbs"]]
        if unknown:
            raise ValueError(f"{b['id']}에 없는 지급 건입니다: {', '.join(unknown)}")
        ok = bad = diff = late = 0
        for rb in b["rbs"]:
            it = self.items[rb]
            r = res.get(rb)
            if r is None:
                continue                      # 미수신: 은행 회신 대기 유지
            pay = next(p for p in it["paid"] if p["batch"] == b["id"])   # 이 지급 실행(PAY-n)의 기록에만 붙인다
            if it["batch"] != b["id"]:
                # 재지급이 이미 나간 뒤 이전 지급의 회신이 늦게 옴 → 지금 진행 중인 지급은 건드리지 않음
                prev = pay.get("bank") or {}
                last = pay["late"][-1]["result"] if pay.get("late") else prev.get("result")
                if last == r["result"]:
                    continue                  # 그 지급에 대해 가장 최근에 받은 회신과 같은 내용 → 중복, 무시
                pay.setdefault("late", []).append({"date": self.today, "result": r["result"], "reason": r.get("reason")})
                it["bank_recheck"] = {"open": True, "batch": b["id"], "first": prev.get("result"), "late": r["result"],
                                      "current": it["batch"], "date": self.today, "resolved": None}
                self.hist(it, f"이전 지급 {b['id']} 회신이 늦게 도착 ({r['result']}) · 앞선 회신({prev.get('result')})과 다름"
                          f" → 중복 지급 가능성, 은행 결과 재확인 필요 (미해결). 진행 중인 {it['batch']}는 자기 회신 대기")
                self.alert("회계·자금", f"{rb} 이전 지급 {b['id']} 회신 충돌 → 은행 결과 재확인 필요")
                late += 1
                continue
            if (it["status"] == "대사 차이" and (it.get("recon") or {}).get("result") == "정보 부족"
                    and pay.get("bank") and r["result"] == "정상"):
                # 정보 부족 건의 보완 회신: 첫 회신은 남기고, 빠졌던 값을 채워 다시 대사
                first = pay["bank"]
                amt = r.get("amount")
                sup = {"amount": int(amt) if amt not in (None, "") else first.get("amount"),
                       "account": r.get("account") or first.get("account")}
                if sup["amount"] == first.get("amount") and sup["account"] == first.get("account"):
                    continue                  # 새 값이 없는 재전송 → 중복
                pay.setdefault("supplements", []).append({"date": self.today, **sup})
                pay["bank"] = {**first, **sup, "first": first.get("first") or dict(first)}
                diffs = []
                if sup["amount"] is None:
                    diffs.append({"칸": "금액", "승인": won(it["amount"]), "은행": "회신에 없음"})
                elif sup["amount"] != it["amount"]:
                    diffs.append({"칸": "금액", "승인": won(it["amount"]), "은행": won(sup["amount"])})
                if sup["account"] is None:
                    diffs.append({"칸": "수취계좌", "승인": pay["account"], "은행": "회신에 없음"})
                elif sup["account"] != pay["account"]:
                    diffs.append({"칸": "수취계좌", "승인": pay["account"], "은행": sup["account"]})
                if diffs:
                    it["recon"].update(result="정보 부족" if any(d["은행"] == "회신에 없음" for d in diffs) else "차이", diffs=diffs)
                    self.hist(it, "은행 보완 회신 [모의] → 다시 대사: 차이 남음 (미해결)")
                    diff += 1
                else:
                    it["status"] = "대사 완료"
                    it["recon"].update(result="보완 회신으로 일치", diffs=[])
                    self.hist(it, "은행 보완 회신 [모의] → 금액·수취계좌 채워짐 → 다시 대사: 일치 → 대사 완료 (첫 회신은 기록으로 남김)")
                    ok += 1
                continue
            if it["status"] != "은행 회신 대기" or pay.get("bank"):
                continue                      # 이미 회신 받은 건: 다시 처리하지 않음
            amt = r.get("amount")
            pay["bank"] = {"result": r["result"], "amount": int(amt) if amt not in (None, "") else None,
                           "account": r.get("account") or None, "reason": r.get("reason")}
            if r["result"] == "정상":
                diffs = []
                if pay["bank"]["amount"] is None:
                    diffs.append({"칸": "금액", "승인": won(it["amount"]), "은행": "회신에 없음"})
                if pay["bank"]["account"] is None:
                    diffs.append({"칸": "수취계좌", "승인": pay["account"], "은행": "회신에 없음"})
                if diffs:
                    it["status"] = "대사 차이"
                    it["recon"] = {"result": "정보 부족", "diffs": diffs, "memos": [], "resolved": None}
                    self.hist(it, "은행 회신 [모의]에 금액·수취계좌가 빠짐 → 대사 정보 부족 (미해결)")
                    diff += 1
                    continue
                if pay["bank"]["amount"] != it["amount"]:
                    diffs.append({"칸": "금액", "승인": won(it["amount"]), "은행": won(pay["bank"]["amount"])})
                if pay["bank"]["account"] != pay["account"]:
                    diffs.append({"칸": "수취계좌", "승인": pay["account"], "은행": pay["bank"]["account"]})
                if diffs:
                    it["status"] = "대사 차이"
                    it["recon"] = {"result": "차이", "diffs": diffs, "memos": [], "resolved": None}
                    self.hist(it, "은행 회신 [모의] → 대사 차이 발견 (" + ", ".join(d["칸"] for d in diffs) + ") → 미해결")
                    diff += 1
                else:
                    it["status"] = "대사 완료"
                    it["recon"] = {"result": "일치", "diffs": [], "memos": [], "resolved": None}
                    self.hist(it, "은행 회신 정상 [모의] → 자동 대사: 승인 금액 = 지급 금액 = 은행 회신 → 대사 완료")
                    ok += 1
            else:
                it["status"] = "지급 반려"
                self.hist(it, f"은행 지급 반려 [모의]: {r.get('reason', '')}")
                bad += 1
        if ok + diff + bad + late == 0:
            raise ValueError(f"{b['id']}에 새로 처리할 회신이 없습니다 (이미 받은 회신이거나 빈 회신)")
        waiting = sum(1 for rb in b["rbs"] if self.items[rb]["status"] == "은행 회신 대기" and self.items[rb]["batch"] == b["id"])
        b["status"] = "회신 받음" if not waiting else f"일부 미수신 {waiting}건"
        self.log.append((self.today, "은행 [모의]", f"{b['id']} 회신: 정상 {ok} · 대사 차이 {diff} · 지급 반려 {bad} · 미수신 {waiting}"
                         + (f" · 이전 지급의 늦은 회신 {late}" if late else "")))
        if ok:
            self.alert("영업지원팀", f"대사 완료 {ok}건 → 마감 점검 반영")
        if diff:
            self.alert("회계·자금", f"대사 차이 {diff}건 → 원인 확인 후 해결 확정 필요")
        if bad:
            self.alert("회계·자금", f"지급 반려 {bad}건 → 수취계좌 확인 요청 필요")

    def ev_recon_memo(self, e):
        """대사 차이에 메모·확인 요청을 남긴다. 미해결은 그대로."""
        it = self.items[e["rb"]]
        if it["status"] != "대사 차이":
            raise ValueError("대사 차이 건이 아닙니다")
        it["recon"]["memos"].append({"date": self.today, "memo": e["memo"], "who": e.get("actor", "회계·자금")})
        it["recon_memo"] = e["memo"]
        self.hist(it, f"대사 차이 메모: {e['memo']} → 미해결 유지")

    def ev_recon_resolve(self, e):
        """해결 근거(수정 확인 / 예외 처리)를 넣고 사람이 확정해야 대사 완료."""
        it = self.items[e["rb"]]
        if it["status"] != "대사 차이":
            raise ValueError("대사 차이 건이 아닙니다")
        if not e.get("evidence"):
            raise ValueError("해결 근거가 필요합니다")
        # 직무 분리: 지급을 실행한 담당(회계 지급)은 같은 건의 대사 차이를 확정할 수 없다
        paid_by = (self.batches.get(it.get("batch")) or {}).get("actor")
        if paid_by == "회계 지급" and e.get("actor") == paid_by:
            raise ValueError("지급을 실행한 담당자는 같은 건의 대사를 확정할 수 없습니다 (직무 분리). 회계 대사 담당이 확정합니다")
        it["recon"]["resolved"] = {"date": self.today, "how": e.get("how", "수정 확인"), "evidence": e["evidence"],
                                   "who": e.get("actor", "회계·자금")}
        it["recon"]["result"] = "차이 해결"
        it["status"] = "대사 완료"
        self.hist(it, f"대사 차이 해결 확정 ({e.get('how', '수정 확인')}: {e['evidence']}) → 대사 완료")
        self.log.append((self.today, "회계·자금", f"{it['rb']} 대사 차이 해결 확정"))

    def ev_bank_recheck_resolve(self, e):
        """은행 결과 재확인: 담당자가 최종 결과·증빙을 기록해야 닫힌다."""
        it = self.items[e["rb"]]
        rc = it.get("bank_recheck")
        if not rc or not rc.get("open"):
            raise ValueError("미해결 은행 재확인 건이 아닙니다")
        if not e.get("outcome") or not e.get("evidence"):
            raise ValueError("최종 결과와 증빙이 필요합니다")
        rc.update(open=False, resolved={"date": self.today, "outcome": e["outcome"], "evidence": e["evidence"],
                                        "who": e.get("actor", "회계·자금")})
        self.hist(it, f"은행 결과 재확인 해결: {e['outcome']} (증빙: {e['evidence']}, 확인 {e.get('actor', '회계·자금')})")
        self.log.append((self.today, "회계·자금", f"{it['rb']} 은행 재확인 해결: {e['outcome']}"))

    def ev_payee_check_request(self, e):
        it = self.items[e["rb"]]
        if it["status"] != "지급 반려":
            raise ValueError("지급 반려 건이 아닙니다")
        it["status"] = "수취계좌 확인 중"
        self.hist(it, "회계 → 영업지원팀 → 대리점 수취계좌 확인 요청")
        self.log.append((self.today, "회계·자금", f"{it['rb']} 수취계좌 확인 요청"))

    def ev_payee_check_reply(self, e):
        it = self.items[e["rb"]]
        if it["status"] != "수취계좌 확인 중":
            raise ValueError("수취계좌 확인 중인 건이 아닙니다")
        self.ledger.change(it["agency"], "계좌", e["account"], self.today, self.today, f"수취계좌 확인 회신 {self.today} [모의]")
        it["status"] = "지급 예정"
        it["payee_ok"] = e["account"]
        self.hist(it, f"수취계좌 확인 회신 [모의] → 마스터 정산계좌 {e['account']} → 재검사 후 재지급 대기")
        self.log.append((self.today, "대리점 [모의]", f"{it['rb']} 수취계좌 확인 회신 {e['account']}"))

    def ev_close_cycle(self, e):
        open_items = [it for it in self.items.values() if it["cycle"] == CURRENT_CYCLE and it["status"] not in ("대사 완료", "반려")]
        if open_items:
            raise ValueError(f"진행 중인 건이 {len(open_items)}건 있어 마감할 수 없습니다")
        recheck = [it["rb"] for it in self.items.values() if (it.get("bank_recheck") or {}).get("open")]
        if recheck:
            raise ValueError(f"은행 결과 재확인 미해결 {len(recheck)}건({', '.join(recheck)})이 있어 마감할 수 없습니다")
        self.cycles[CURRENT_CYCLE] = "지급 마감"
        self.log.append((self.today, "영업지원팀", "6월 회차 마감 · 기록 보관"))

    # ---- 확인 요청: 모르는 것을 아는 사람에게 묻고, 답을 기록한다 (판정은 기존 사건이 바꾼다)
    def ev_unknown_request(self, e):
        u = self.unknowns.get(e["id"])
        if u and u["status"] == "요청 중":
            raise ValueError("이미 확인을 요청했습니다")
        due = self.today
        for _ in range(int(e.get("due_days", 5))):
            due = next_business_day(due)
        self.unknowns[e["id"]] = {"status": "요청 중", "requested": self.today, "by": e.get("actor", ""), "to": e.get("to", ""),
                                  "due": due, "history": (u or {}).get("history", []) + [{"date": self.today, "text": f"{e.get('actor', '')} 확인 요청 → {e.get('to', '')}"}]}
        self.log.append((self.today, e.get("actor", ""), f"확인 요청 {e['id']}: {e.get('title', '')} → {e.get('to', '')}"))

    def ev_unknown_answer(self, e):
        if not (e.get("answer") or "").strip():
            raise ValueError("확인 결과가 없습니다")
        u = self.unknowns.setdefault(e["id"], {"requested": None, "by": "", "to": e.get("actor", ""), "due": None, "history": []})
        u.update(status="회신", answer=e["answer"], result=e.get("result", ""), answered=self.today, answered_by=e.get("actor", ""),
                 label=e.get("label", ""))
        u["history"].append({"date": self.today, "text": f"{e.get('actor', '')} 확인 결과: {e['answer']}"})
        self.log.append((self.today, e.get("actor", ""), f"확인 결과 {e['id']}: {e['answer']}"))

    def ev_ai_draft(self, e):
        self.ai_drafts[e["key"]] = {"date": self.today, "text": e["text"], "source": e.get("source", "")}

    # ------------------------------------------------------------------ 재계산
    def group_label(self, members):
        # 대표자 이름으로 부르지 않음: 관련자는 대표자가 달라도(주소+계좌) 묶일 수 있다
        return f"관련자 그룹 {' · '.join(sorted(members))}"

    def recompute(self, e):
        if self.cycles[CURRENT_CYCLE] == "미접수":
            return
        g, _ = self.routing_groups()
        amt = self.amount_by()
        moved_out = []
        for it in self.items.values():
            members = group_of(g, it["agency"])
            s = sum(amt.get((a, it["period"]), 0) for a in members)
            over = len(members) >= 2 and s > LIMIT
            it["group"] = sorted(members)
            it["group_sum"] = s
            st = it["status"]
            if st == "접수":
                it["status"] = "상신 필요" if over else "전결 가능"
                self.hist(it, ("시스템 검사: 관련자 합산 " + won(s) + "원 > 200만 → 상신 필요 (전결 버튼 없음)") if over
                          else "시스템 검사: 단독 · 200만 원 이하 → 전결 가능")
            elif st in ("전결 가능", "상신 필요"):
                new = "상신 필요" if over else "전결 가능"
                if new != st:
                    it["status"] = new
                    self.hist(it, f"근거 변경됨: 그룹 합산 {won(s)}원 → {new}")
            elif st in ("지급 예정", "계좌 변경 확인 중") and it["approved_by"] == "전결" and over:
                it["status"] = "상신 필요"
                it["approved_by"] = None
                it["approval_note"] = None
                self.hist(it, f"전결 승인 → {fmt_date(self.today)} 한도 초과로 상신 전환 (그룹 합산 {won(s)}원)")
                moved_out.append(it["rb"])
            elif st in DECISION_WAIT and not over:
                req = self.reqs.get(it["req"])
                it["status"] = "전결 가능"
                it["req"] = None
                self.hist(it, f"근거 변경됨: 그룹 합산 {won(s)}원 ≤ 200만 → 결재 요청에서 빠지고 전결 가능으로")
                if req:
                    req["history"].append({"date": self.today, "text": f"{it['rb']} 결재 요청에서 빠짐 (합산 200만 이하)"})
        # 승인 후 수취계좌가 바뀌면 (어느 경로로 바뀌었든) 계좌 확인 전까지 지급 잠금
        for it in self.items.values():
            if it["status"] == "지급 예정" and it.get("payee_ok"):
                now = self.ledger.current_value(it["agency"], "계좌")
                if now != it["payee_ok"]:
                    it["status"] = "계좌 변경 확인 중"
                    it["locked"] = True
                    self.hist(it, f"승인 때 수취계좌 {it['payee_ok']} ≠ 지금 {now} [가정 A4: 수취계좌 = 정산계좌] → 계좌 확인 전까지 지급 잠금")
                    self.alert("회계·자금", f"{it['rb']} 계좌 변경 확인 중 (지급 실행에서 빠짐)")
                    self.alert("영업지원팀", f"{it['rb']} 계좌 확인 증빙 필요")
        if moved_out:
            self.alert("회계·자금", f"{len(moved_out)}건 지급 목록에서 빠짐 (한도 초과로 상신 전환): {', '.join(moved_out)}")
            self.alert("영업지원팀", f"{len(moved_out)}건 상신 필요로 되돌아옴: {', '.join(moved_out)}")
        self.recompute_past()

    def past_candidates(self):
        out = []
        for x in self.past_rebates:
            if x["pay_date"] and x["approver"] == "영업지원팀" and x["status"] == "승인":
                out.append({"rb": x["rb"], "agency": x["agency"], "period": x["period"], "amount": x["amount"],
                            "pay_date": x["pay_date"], "approver": x["approver"]})
        for it in self.items.values():   # 6월분 중 전결로 이미 지급된 건도 과거가 됨
            if it["approved_by"] == "전결" and it["status"] in ("지급 완료", "대사 완료"):
                out.append({"rb": it["rb"], "agency": it["agency"], "period": it["period"], "amount": it["amount"],
                            "pay_date": it["paid"][-1]["date"], "approver": "영업지원팀"})
        return out

    def recompute_past(self):
        res = classify_past(self.ledger.rows, self.past_candidates(), self.amount_by(), ext=True)
        changed = []
        for x in res:
            h = self.past_hist.setdefault(x["rb"], [])
            if not h or h[-1]["cls"] != x["cls"]:
                if h:
                    changed.append((x, h[-1]["cls"]))
                h.append({"date": self.today, "cls": x["cls"]})
        self.past = res
        for x, old in changed:
            dec = self.past_dec.get(x["rb"], {})
            if dec:
                self.alert("내부감사" if "audit" in dec else "영업임원",
                           f"처리 후 분류 변경: {x['rb']} {old} → {x['cls']}")
        if changed:
            self.alert("과거 지급 재검토", f"분류 변경 {len(changed)}건: " + ", ".join(f"{x['rb']} {o}→{x['cls']}" for x, o in changed))
