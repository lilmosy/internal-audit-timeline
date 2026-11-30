"""Engine 상태 → 화면용 JSON. 화면(ui/app.js)은 이 값을 그리기만 한다."""
from collections import Counter

from .common import (CURRENT_CYCLE, LIMIT, PAY_DATE, business_days_between, fmt_date, man, won)
from .group import describe_pair, group, group_of, link_dates, link_establish, link_row_ids
from .judge import BASIS_LABEL, REASON, classify_past, date_line, source_line
from .workflow import normalize_extraction
from .load import raw

PERIOD_LABEL = {f"2026-0{m}": f"{m}월" for m in range(1, 8)}


def kdate(d):
    """2026-07-06 → 7월 6일(월)"""
    from datetime import date
    x = date.fromisoformat(d)
    return f"{x.month}월 {x.day}일({'월화수목금토일'[x.weekday()]})"


def plabel(p):
    return PERIOD_LABEL.get(p, p)


def basis_counts(items):
    """판정을 받친 날짜의 출처별 건수 (가정 A1에만 / 원본 날짜 포함 / 회신으로 확인)."""
    c = Counter(i.get("basis") for i in items if i.get("basis"))
    order = ["A1", "원본", "회신", "모의"]
    return [{"basis": k, "label": BASIS_LABEL[k], "n": c[k]} for k in order if c.get(k)]


class View:
    def __init__(self, eng, ext=True, ai_status=None, presets=None):
        self.e = eng
        self.ext = ext
        self.ai_status = ai_status or {}
        self.presets = presets or {}
        self.r = raw()
        self.g_route, self.links_route = eng.routing_groups()
        self.g_all, self.links_all, self.m_all = group(eng.ledger.rows, "all")
        self.past = eng.past if ext else classify_past(eng.ledger.rows, eng.past_candidates(), eng.amount_by(), ext=False)

    # ---------------------------------------------------------------- 공통
    def ag(self, a):
        x = self.e.ag[a]
        return {"id": a, "name": x["name"], "rep": x["rep"]}

    def glabel(self, members):
        return self.e.group_label(members)

    def gkey(self, members):
        return "+".join(sorted(members))

    def evidence(self, members, links):
        out = []
        for (a, b), items in sorted(links.items()):
            if a in members and b in members:
                f, k = link_dates(items)
                est = link_establish(items)
                out.append({"pair": f"{a} – {b}", "together": "·".join(est["items"]) if est else "", "items": [
                    {**it, "fact_txt": fmt_date(it["fact"]), "known_txt": fmt_date(it["known"])} for it in describe_pair(items)
                ], "fact": fmt_date(f), "known": fmt_date(k)})
        return out

    def not_related(self, members=None):
        """일치가 1개뿐이라 관련자로 보지 않은 쌍 (대표자 같음 등)."""
        out = []
        for (a, b), items in sorted(self.m_all.items()):
            if len(items) == 1 and (members is None or a in members or b in members):
                it = list(items)[0]
                if it == "대표자":
                    out.append(f"{a} – {b}: {it}만 같음 ({list(items.values())[0]['value']}) → 관련자 아님")
        return out

    def item_row(self, it):
        a = self.e.ag[it["agency"]]
        return {
            "rb": it["rb"], "agency": it["agency"], "name": a["name"], "rep": a["rep"], "amount": it["amount"],
            "amount_txt": won(it["amount"]), "status": it["status"], "cycle": it["cycle"], "carry": it["carry"],
            "approved_by": it["approved_by"], "approval_note": it["approval_note"], "group": it.get("group", []),
            "group_sum": it.get("group_sum", 0), "group_sum_txt": won(it.get("group_sum", 0)),
            "history": [{"date": fmt_date(h["date"]), "text": h["text"]} for h in it["history"]],
            "req": it["req"], "reject_reason": it["reject_reason"], "paid": it["paid"], "recon": it["recon"],
            "recon_memo": it["recon_memo"], "locked": it["locked"], "source_row": it["source_row"],
            "bank_recheck": it.get("bank_recheck") or None,
            "payee": self.e.ledger.current_value(it["agency"], "계좌"),
        }

    def turn(self, st):
        return {
            "전결 가능": "영업지원팀 차례", "상신 필요": "영업지원팀 차례", "임원 결재 대기": "영업임원 차례",
            "소명 대기": "대리점 회신 대기", "회신 판독 대기": "영업지원팀 차례", "지급 예정": "회계·자금 차례",
            "회계 확인 대기": "회계·자금 차례",
            "계좌 변경 확인 중": "영업지원팀 차례", "은행 회신 대기": "은행 회신 대기", "지급 완료": "회계·자금 차례",
            "대사 완료": "끝", "반려": "끝", "지급 반려": "회계·자금 차례", "수취계좌 확인 중": "대리점 회신 대기",
        }.get(st, "")

    # ---------------------------------------------------------------- 탭
    def build(self):
        e = self.e
        out = {
            "today": e.today, "today_txt": self.today_txt(), "ai": self.ai_status,
            "cycle_status": e.cycles[CURRENT_CYCLE], "pay_date": PAY_DATE[CURRENT_CYCLE],
            "pay_date_txt": fmt_date(PAY_DATE[CURRENT_CYCLE]),
            "d_minus": business_days_between(e.today, PAY_DATE[CURRENT_CYCLE]) if e.today <= PAY_DATE[CURRENT_CYCLE] else None,
            "ext": self.ext, "alerts": [{**a, "date": fmt_date(a["date"])} for a in e.alerts[-40:]],
            "log": [{"date": fmt_date(d), "who": w, "text": t} for d, w, t in e.log],
            "ledger_changes": [{"date": fmt_date(d) if d else "", "text": t} for d, t in e.ledger.history],
            "presets": self.presets, "n_events": len(e.events),
        }
        out["support"] = self.support()
        out["exec"] = self.execu()
        out["acct"] = self.acct()
        out["audit"] = self.audit()
        out["pastview"] = self.pastview()
        out["badges"] = {
            "영업지원팀": out["support"]["todo"], "영업임원": out["exec"]["todo"], "회계·자금": out["acct"]["todo"],
            # 내부감사: 검토할 카드에 든 건수 · 과거 지급 재검토: 아직 처리 안 된 건수 (보관함이라 화면에서 회색 배지)
            "내부감사": out["audit"]["todo_items"], "과거 지급 재검토": out["pastview"]["open_items"],
        }
        return out

    def today_txt(self):
        from datetime import date
        x = date.fromisoformat(self.e.today)
        return f"{x.year}-{x.month:02d}-{x.day:02d}({'월화수목금토일'[x.weekday()]})"

    # ---------------- 영업지원팀
    def support(self):
        e = self.e
        items = list(e.items.values())
        jeon = [self.item_row(it) for it in items if it["status"] == "전결 가능"]
        sang_groups = {}
        for it in items:
            if it["status"] == "상신 필요":
                mem = group_of(self.g_route, it["agency"])
                sang_groups.setdefault(self.gkey(mem), {"members": sorted(mem), "items": []})["items"].append(self.item_row(it))
        sang = []
        for key, gdat in sang_groups.items():
            mem = gdat["members"]
            facts = self.submit_facts(mem)
            sang.append({"key": key, "label": self.glabel(mem), "members": [self.ag(a) for a in mem],
                         "items": gdat["items"], "sum": facts["june_sum"], "sum_txt": won(facts["june_sum"]),
                         "evidence": self.evidence(set(mem), self.links_route), "facts": facts,
                         "draft": e.ai_drafts.get(key), "rbs": [x["rb"] for x in gdat["items"]]})
        soms = []
        for s in e.soms.values():
            reps = [self.reply_view(e.replies[r]) for r in s["replies"]]
            key = self.gkey(s["agencies"])
            presets = self.presets.get("replies", {}).get(key, [])
            n_prev = len([x for x in e.soms.values() if self.gkey(x["agencies"]) == key and x["id"] < s["id"]])
            preset = presets[min(n_prev, len(presets) - 1)] if presets else None
            soms.append({**{k: s[k] for k in ("id", "agencies", "req", "from", "status", "letter")},
                         "sent": fmt_date(s["sent"]), "label": self.glabel(s["agencies"]), "replies": reps,
                         "preset": preset})
        locked = [self.item_row(it) for it in items if it["status"] == "계좌 변경 확인 중"]
        c = Counter(it["status"] for it in items if it["cycle"] == CURRENT_CYCLE or it["carry"])
        carry = Counter(it["carry"] for it in items if it["carry"] and it["status"] not in ("반려", "대사 완료"))
        open_n = sum(1 for it in items if it["cycle"] == CURRENT_CYCLE and it["status"] not in ("대사 완료", "반려"))
        close = {"대사 완료": c.get("대사 완료", 0), "반려": sum(1 for it in items if it["status"] == "반려"),
                 "이월": sum(carry.values()), "이월_결재 미완료": carry.get("결재 미완료", 0),
                 "이월_지급 반려": carry.get("지급 반려", 0), "진행 중": open_n,
                 "recheck": sum(1 for it in items if (it.get("bank_recheck") or {}).get("open")),
                 "can_close": bool(items) and open_n == 0 and e.cycles[CURRENT_CYCLE] == "진행 중"
                 and not any((it.get("bank_recheck") or {}).get("open") for it in items)}
        todo = len(jeon) + sum(len(g["items"]) for g in sang) + sum(1 for s in soms if s["status"] == "회신 판독 대기") + len(locked)
        return {
            "kpi": self.kpi(items), "groups": self.group_cards(items, {g["key"] for g in sang}),
            "intake_done": bool(items), "jeon": jeon, "jeon_sum": sum(x["amount"] for x in jeon),
            "jeon_sum_txt": won(sum(x["amount"] for x in jeon)), "sang": sang, "soms": soms, "locked": locked,
            "all": [{**self.item_row(it), "turn": self.turn(it["status"])} for it in items],
            "close": close, "cycles": self.cycle_list(), "not_related": self.not_related(),
            "todo": todo, "total": sum(it["amount"] for it in items), "total_txt": won(sum(it["amount"] for it in items)),
        }

    def kpi(self, items):
        """맨 위 숫자 칸 네 개. 결재 경로(전결 / 임원 결재)로 나눠, 단계가 바뀌어도 칸의 뜻이 그대로다."""
        to_exec = [it for it in items if it["req"] or it["status"] == "상신 필요"]
        to_team = [it for it in items if not (it["req"] or it["status"] == "상신 필요")]
        past = [x for x in self.past if x["cls"] != "대상 아님"]

        def part(its):
            st = Counter(it["status"] for it in its)
            return {"n": len(its), "sum_txt": won(sum(it["amount"] for it in its)),
                    "status": [{"k": k, "n": v} for k, v in st.most_common(3)]}
        return {"total": len(items), "total_txt": won(sum(it["amount"] for it in items)),
                "team": part(to_team), "exec": part(to_exec),
                "past": {"n": len(past), "sum_txt": won(sum(x["amount"] for x in past)), "man": man(sum(x["amount"] for x in past))}}

    def group_cards(self, items, sang_keys):
        """이번 회차에 걸린 관련자 그룹마다 카드 하나: 누가 · 왜 묶였나 · 합산 · 과거 지급 · 지금 담당."""
        from .diff import next_actions
        keys = {}
        for it in items:
            mem = group_of(self.g_route, it["agency"])
            if len(mem) >= 2:
                keys.setdefault(self.gkey(mem), sorted(mem))
        out = []
        for key, mem in sorted(keys.items()):
            its = [self.item_row(it) for it in items if it["agency"] in mem]
            june = self.e.amount_by()
            june_sum = sum(june.get((a, CURRENT_CYCLE), 0) for a in mem)
            past = [x for x in self.past if x["agency"] in mem and x["cls"] != "대상 아님"]
            months = sorted({x["period"] for x in past})
            # 지금 담당은 이번 회차 건 기준. 과거 지급 일(내부감사·사후 결재·소명)은 과거 줄에 따로
            acts = next_actions(self.e, set(mem))
            is_past = lambda a: any(k in a["text"] for k in ("통제 미비 의심", "사후 판명", "시점 미확인", "잠정 분류"))
            act = next((a for a in acts if not is_past(a)), {"who": "", "text": "이번 회차 할 일 없음"})
            past_act = next((a for a in acts if is_past(a)), None)
            out.append({
                "key": key, "label": self.glabel(mem), "members": [self.ag(a) for a in mem],
                "items": its, "sum": june_sum, "sum_txt": won(june_sum), "over": june_sum > LIMIT,
                "evidence": self.evidence(set(mem), self.links_route),
                "past": {"n": len(past), "sum_txt": won(sum(x["amount"] for x in past)),
                         "range": (f"{plabel(months[0])}~{plabel(months[-1])}" if len(months) > 1 else plabel(months[0])) if months else "",
                         "cls": dict(Counter(x["cls"] for x in past)), "act": past_act},
                "owner": act["who"], "next": act["text"], "sang": key in sang_keys,
                "req": next((it["req"] for it in its if it["req"]), None),
            })
        return out

    def cycle_list(self):
        e = self.e
        out = []
        # 재검토 숫자는 아직 처리 안 된 건만 (처리되면 줄고, 다 끝나면 사라짐). 행에는 처리 결과를 남긴다
        st = {x["rb"]: (x["cls"], self.past_status(x)) for x in self.past if x["cls"] not in ("대상 아님",)}
        def is_open(rb):
            cls = st[rb][0]
            dec = self.e.past_dec.get(rb, {})
            return cls in ("통제 미비 의심", "사후 판명", "시점 미확인", "재검토 대상") and not (dec.keys() & {"post", "to_audit", "reject", "audit"})
        review_rbs = {rb for rb in st if is_open(rb)}
        for m in range(1, 6):
            p = f"2026-0{m}"
            rows = [x for x in self.r["rebates"] if x["period"] == p]
            out.append({"period": p, "label": f"{m}월", "status": "지급 마감", "readonly": True,
                        "n": len(rows), "review": sum(1 for x in rows if x["rb"] in review_rbs),
                        "rows": [{"rb": x["rb"], "agency": x["agency"], "name": e.ag[x["agency"]]["name"],
                                  "amount_txt": won(x["amount"]), "status": x["status"], "approver": x["approver"],
                                  "pay_date": x["pay_date"] or "NONE", "review": x["rb"] in review_rbs,
                                  "review_cls": st.get(x["rb"], (None, None))[0], "review_status": st.get(x["rb"], (None, None))[1]} for x in rows]})
        out.append({"period": CURRENT_CYCLE, "label": "6월", "status": e.cycles[CURRENT_CYCLE], "readonly": False,
                    "n": len(e.items)})
        if any(it["carry"] for it in e.items.values()):
            out.append({"period": "2026-07", "label": "7월분", "status": "6월분 이월 포함", "readonly": False,
                        "n": sum(1 for it in e.items.values() if it["carry"])})
        return out

    def submit_facts(self, members):
        """상신서 사실표 (시스템 계산, 잠김)."""
        e = self.e
        amt = e.amount_by()
        june = [(a, amt.get((a, CURRENT_CYCLE), 0)) for a in members]
        june_sum = sum(v for _, v in june)
        months = []
        for m in range(1, 6):
            p = f"2026-0{m}"
            rows = [x for x in self.r["rebates"] if x["period"] == p and x["agency"] in members and x["status"] != "반려"]
            s = sum(x["amount"] for x in rows)
            months.append({"period": plabel(p), "sum": s, "sum_txt": won(s), "over": s > LIMIT,
                           "approvers": sorted({x["approver"] for x in rows})})
        past_c = Counter(x["cls"] for x in e.past if x["agency"] in members and x["cls"] != "대상 아님")
        ev = self.evidence(set(members), self.links_route)
        nm = lambda a: f"{e.ag[a]['name']}({a})"
        order = ["대표자", "주소", "정산계좌", "입금계좌"]
        def kind(i):
            return i["item"] if i["item"] != "계좌" else ("입금계좌" if "입금" in i["sources"] else "정산계좌")
        for x in ev:
            x["items"] = sorted(x["items"], key=lambda i: order.index(kind(i)))
        lines = [f"대상: {', '.join(nm(a) for a in members)} 6월분 장려금 {len(june)}건"]
        for x in ev:
            a, b = x["pair"].split(" – ")
            lines.append(f"- {nm(a)}와 {nm(b)}: " + ", ".join(f"{kind(i)}({i['value']})" for i in x["items"]) + " 일치")
        lines.append("6월분: " + ", ".join(f"{nm(a)} {won(v)}원" for a, v in june) + f" → 합산 {won(june_sum)}원, 거래처별 월 200만 원 전결 한도 초과")
        lines.append(f"지급 예정일 {fmt_date(PAY_DATE[CURRENT_CYCLE])}, 오늘 {fmt_date(e.today)}. 그때까지 결정이 없으면 다음 지급(8월 초)으로 넘어감")
        lines.append(f"(참고만, 의견에 쓰지 말 것) 같은 그룹 1~5월 지급 {sum(past_c.values())}건은 과거 지급 재검토로 따로 처리 중")
        template = self.memo_template(members, ev, kind, june_sum)
        return {"june": [{"agency": a, "amount_txt": won(v)} for a, v in june], "june_sum": june_sum,
                "months": months, "past": dict(past_c), "text": "\n".join(lines), "fallback": template, "template": template,
                "letter": self.letter(members), "letter_parts": self.letter_parts(members)}

    def memo_template(self, members, ev, kind, june_sum):
        """상신서 검토 의견 (코드 양식). 재료는 모두 계산값: 쌍별 일치 항목 · 합산 · 지급일 · 소명 진행.
        AI는 [AI 다듬기]를 눌렀을 때만 이 문장을 공문 문장으로 다듬는다."""
        e = self.e
        nm = lambda a: f"{e.ag[a]['name']}({a})"
        # 모든 쌍에 공통인 항목은 한 번만, 나머지는 쌍별로. 입금계좌는 [가정2] 정황이라 끝에 따로
        kinds = []
        for x in ev:
            a, b = x["pair"].split(" – ")
            kinds.append(((a, b), [k for k in dict.fromkeys(kind(i) for i in x["items"]) if k != "입금계좌"],
                          any(kind(i) == "입금계좌" for i in x["items"])))
        common = [k for k in (kinds[0][1] if kinds else []) if all(k in ks for _, ks, _ in kinds)]
        parts = [f"{a}–{b} {'·'.join(k for k in ks if k not in common)}" for (a, b), ks, _ in kinds if any(k not in common for k in ks)]
        dep = any(d for _, _, d in kinds)
        phrase = ", ".join(([f"{'·'.join(common)}가 같고"] if common else []) +
                           ([f"{', '.join(parts)}가 {'같으며' if dep else '같아'}"] if parts else []) +
                           (["입금계좌 기록도 겹쳐"] if dep else []))
        names = ", ".join(nm(a) for a in members)
        out = (f"{names}은(는) {phrase} 관련자로 보고 합산하였습니다. "
               f"6월분 합산 {won(june_sum)}원이 거래처별 월 200만 원 전결 한도를 넘어 영업임원 결재를 요청드립니다.\n")
        prev = self.prev_reply(members)
        carried = any(it["carry"] for it in e.items.values() if it["agency"] in members)
        if prev and prev["applied"]:
            out += f"{prev['date_k']} 받은 소명 회신을 반영해 판정을 다시 계산하였습니다. "
        elif prev:
            out += f"{prev['date_k']} 받은 소명 회신은 증빙이 없어 기록에 반영하지 않았습니다. "
        if prev and prev["more"]:
            out += f"아직 확인되지 않은 사항은 {', '.join(prev['more'])}입니다. "
        elif not prev:
            out += "다만 같은 주소·계좌를 함께 쓰는 정당한 사유는 아직 확인되지 않았습니다. 사유 확인이 필요하시면 소명 요청 후 결정하실 수 있으며, "
        if carried:
            out += "지급 예정일을 넘겨 다음 지급(8월 초)으로 이월되었습니다."
        else:
            out += f"지급 예정일 {kdate(PAY_DATE[CURRENT_CYCLE])}까지 결정되지 않으면 8월 초 지급으로 넘어갑니다."
        return out

    def prev_reply(self, members):
        """이 그룹에 온 소명 회신 중 처리(반영/반영 안 함)가 끝난 마지막 것 → 추가 소명 요청서·상신서 재료."""
        e = self.e
        reps = [e.replies[r] for s in e.soms.values() if set(s["agencies"]) & set(members)
                for r in s["replies"] if e.replies[r]["decision"] is not None]
        if not reps:
            return None
        rp = max(reps, key=lambda r: int(r["id"].split("-")[1]))
        ext = normalize_extraction(rp["final"] or rp["extraction"])
        applied = rp["decision"] != "반영 안 함"
        more = list(dict.fromkeys(ext.get("missing") or []))
        for ch in ext["changes"]:
            if ch.get("change") in ("변경", "정정") and not ch.get("fact_date") and not any("언제부터" in m for m in more):
                more.append(f"{ch.get('agency', '')} {ch.get('item', '')}가 언제부터인지".strip())
        claims = []
        for ch in ext["changes"]:
            who = e.ag[ch["agency"]]["name"] if ch.get("agency") in e.ag else ch.get("agency", "")
            if ch.get("change") == "정정":
                claims.append(f"{who}의 {ch.get('item', '')}가 잘못 등록되었다")
            elif ch.get("change") == "변경":
                claims.append(f"{who}의 {ch.get('item', '')}가 {kdate(ch['fact_date']) + '부터 ' if ch.get('fact_date') else ''}바뀌었다")
        if applied:
            result = "기록에 반영함"
        elif not ext.get("evidence_ok"):
            result = "증빙이 없어 반영하지 않음"
        else:
            result = "반영하지 않음"
        return {"id": rp["id"], "date": fmt_date(rp["date"]), "date_k": kdate(rp["date"]), "applied": applied,
                "summary": ext.get("summary") or "", "claims": claims, "result": result, "more": more,
                "line": f"{fmt_date(rp['date'])} 회신: “{ext.get('summary') or '(요약 없음)'}” → {result}"}

    def letter_parts(self, members):
        """소명 요청 양식 칸 (코드로 채움): 받는 곳 · 확인할 사항 · 제출 자료."""
        e = self.e
        nm = lambda a: f"{e.ag[a]['name']}({a})"
        order = ["대표자", "주소", "정산계좌", "입금계좌"]
        kind = lambda i: i["item"] if i["item"] != "계좌" else ("입금계좌" if "입금" in i["sources"] else "정산계좌")
        check, docs = [], []
        for x in self.evidence(set(members), self.links_route):
            a, b = x["pair"].split(" – ")
            ks = sorted({kind(i) for i in x["items"]}, key=order.index)
            check.append(f"{nm(a)}·{nm(b)}: {'·'.join(ks)}이(가) 같음")
            if "주소" in ks:
                docs += ["임대차계약서", "사업자등록증", "매장별 판매자료"]
            if "정산계좌" in ks:
                docs += ["계좌 명의 확인서", "위탁정산 계약서"]
            if "입금계좌" in ks:
                docs += ["대납 확인서 (다른 대리점 계좌로 입금한 사유)"]
        prev = self.prev_reply(members)
        return {"to": [{"id": a, "name": e.ag[a]["name"], "rep": e.ag[a]["rep"]} for a in sorted(members)],
                "check": check, "docs": list(dict.fromkeys(docs)),
                "prev": prev["line"] if prev else None, "more": prev["more"] if prev else [],
                "followup": bool(prev)}

    def letter(self, members):
        """소명 요청 공문 본문 (코드 템플릿, 수정 가능)."""
        p = self.letter_parts(members)
        to = ", ".join(f"{t['name']}({t['id']})" for t in p["to"])
        prev = self.prev_reply(members)
        if prev:
            # 추가 소명: 앞선 회신이 무엇을 말했고, 왜 기록을 그대로 두었는지(또는 무엇이 남았는지) → 더 받을 자료
            said = f"{' / '.join(prev['claims'])}고 하셨" if prev["claims"] else "회신을 주셨"
            if prev["applied"]:
                opening = f"{prev['date_k']} 보내 주신 회신에서 {said}습니다. 회신 내용은 기록에 반영하였으나, 아래 사항이 아직 확인되지 않았습니다."
            else:
                opening = f"{prev['date_k']} 보내 주신 회신에서 {said}으나, 이를 확인할 자료가 함께 오지 않아 기록을 그대로 두었습니다."
            more = prev["more"] or ["앞선 회신 내용을 확인할 수 있는 자료"]
            return (f"{to} 귀중\n\n"
                    f"샘플코스메틱 영업지원팀입니다. {opening} 확인을 위해 아래 자료를 추가로 요청드립니다.\n\n"
                    "[추가 제출 자료]\n" + "\n".join(f"- {m}" for m in more) + "\n\n"
                    f"이번 6월분 장려금은 {kdate(PAY_DATE[CURRENT_CYCLE])} 지급 예정입니다. 그 전에 회신해 주시면 일정대로 지급 여부를 검토하겠습니다. "
                    "회신이 늦어지면 다음 지급일(8월 초)로 넘어갈 수 있습니다.\n\n샘플코스메틱 영업지원팀 드림")
        return (f"{to} 귀중\n\n"
                "샘플코스메틱 영업지원팀입니다. 6월분 판매장려금 정산을 검토하는 과정에서 아래 대리점들의 등록 정보가 일부 같은 것으로 확인되었습니다. "
                "회사 규정상 등록 정보가 겹치는 대리점은 장려금 한도를 합산해 적용하므로, 관계 확인을 위해 아래 사항을 요청드립니다.\n\n"
                "[확인할 사항]\n" + "\n".join(f"- {c}" for c in p["check"]) + "\n"
                "- 위 정보를 함께 쓰게 된 사유와, 그 관계가 언제부터 시작되었는지\n"
                "- 등록 정보가 잘못된 경우: 정정 신청서와 실제 정보, 그 정보가 언제부터인지\n\n"
                "[제출 자료]\n" + "\n".join(f"- {d}" for d in p["docs"]) + "\n\n"
                f"이번 6월분 장려금은 {kdate(PAY_DATE[CURRENT_CYCLE])} 지급 예정입니다. 그 전에 회신해 주시면 일정대로 지급 여부를 검토하겠습니다. "
                "회신이 늦어지면 이번 장려금은 다음 지급일(8월 초)로 넘어갈 수 있습니다.\n\n샘플코스메틱 영업지원팀 드림")

    def reply_view(self, rp):
        ext = normalize_extraction(rp["final"] or rp["extraction"])
        plans = self.e.preview_reply(rp["id"]) if rp["decision"] is None else []
        changes = []
        for k, ch in enumerate(ext["changes"]):
            changes.append({**ch, "fact_txt": fmt_date(ch.get("fact_date")) if ch.get("fact_date") else "원문에 없음",
                            "known_txt": fmt_date(ch.get("known_date")) if ch.get("known_date") else "원문에 없음",
                            "plan": plans[k] if k < len(plans) else None,
                            "earlier": self.earlier_claims(rp, ch)})
        return {"id": rp["id"], "date": fmt_date(rp["date"]), "text": rp["text"], "attachments": rp["attachments"],
                "ext": {k: ext[k] for k in ("evidence", "evidence_ok", "missing", "summary")}, "changes": changes,
                "raw_extraction": ext, "ai": rp["ai"], "decision": rp["decision"], "effect": rp.get("effect"),
                "candidates": self.candidate_rows(rp)}

    def earlier_claims(self, rp, ch):
        """같은 대리점·같은 항목을 앞선 회신이 다르게 말했으면 나란히 보여 준다 (자동으로 덮어쓰지 않음)."""
        out = []
        n = int(rp["id"].split("-")[1])
        for old in self.e.replies.values():
            if int(old["id"].split("-")[1]) >= n:
                continue
            for oc in normalize_extraction(old["final"] or old["extraction"])["changes"]:
                if oc.get("agency") != ch.get("agency") or oc.get("item") != ch.get("item"):
                    continue
                if (oc.get("change"), oc.get("fact_date")) == (ch.get("change"), ch.get("fact_date")):
                    continue
                out.append({"rid": old["id"], "date": fmt_date(old["date"]), "change": oc.get("change"),
                            "fact_txt": fmt_date(oc["fact_date"]) if oc.get("fact_date") else "날짜 없음",
                            "decision": old["decision"] or "판독 대기"})
        return out

    def candidate_rows(self, rp):
        """[수정 후 반영]에서 고를 수 있는 기록: 소명 대상 대리점들의 계좌·주소·대표자 기록."""
        som = self.e.soms[rp["som"]]
        out = []
        for r in self.e.ledger.rows:
            if r["agency"] in som["agencies"] and not r["corrected"]:
                out.append({"agency": r["agency"], "item": r["item"], "value": r["value"],
                            "fact": fmt_date(r["fact_start"]), "source": r["source"]})
        return out

    # ---------------- 영업임원
    def execu(self):
        e = self.e
        reqs = []
        for req in e.reqs.values():
            its = [self.item_row(it) for it in e.req_items(req)] or \
                  [self.item_row(it) for it in e.items.values() if it["req"] == req["id"]]
            mem_now = sorted(group_of(self.g_route, req["agencies"][0]))
            s_now = sum(e.amount_by().get((a, CURRENT_CYCLE), 0) for a in mem_now)
            closed = req["status"] in ("승인", "반려")
            if closed:   # 끝난 결재는 결정 당시 기준으로 보여 준다 (반려 금액은 합산에서 빠지므로)
                mem_now, s_now = req["members_at_submit"], req["sum_at_submit"] or 0
            changed = (not closed) and (mem_now != req["members_at_submit"] or (req["sum_at_submit"] is not None and s_now != req["sum_at_submit"]))
            soms = [e.soms[s] for s in req["soms"]]
            replies = [self.reply_view(e.replies[r]) for s in soms for r in s["replies"]]
            past_here = [x for x in e.past if x["agency"] in mem_now and x["cls"] != "대상 아님"]
            pc = Counter(x["cls"] for x in past_here)
            audit_state = self.audit_state_for(mem_now)
            carry = any(it["carry"] for it in its) and req["status"] not in ("승인", "반려")
            pay = PAY_DATE["2026-07"] if carry else PAY_DATE[CURRENT_CYCLE]
            dm = business_days_between(e.today, pay) if e.today <= pay else None
            reqs.append({
                "id": req["id"], "status": req["status"], "label": self.glabel(mem_now), "members": [self.ag(a) for a in mem_now],
                "items": its, "sum_now": s_now, "sum_now_txt": won(s_now), "sum_submit_txt": won(req["sum_at_submit"] or 0),
                "changed": changed, "added": sorted(set(mem_now) - set(req["members_at_submit"])),
                "removed": sorted(set(req["members_at_submit"]) - set(mem_now)),
                "memo": req["memo"], "memo_source": req["memo_source"], "facts": req.get("facts"),
                "submitted": fmt_date(req["submitted"]), "history": [{"date": fmt_date(h["date"]), "text": h["text"]} for h in req["history"]],
                "evidence": self.evidence(set(mem_now), self.links_route), "replies": replies,
                "som_open": next((s["id"] for s in soms if s["status"] in ("소명 대기", "회신 판독 대기")), None),
                "pay_line": (f"{fmt_date(pay)}까지 D-{dm} [가정] · 지금 승인하면 {fmt_date(pay)} 지급 · "
                             f"소명을 받으면 {'7월분' if not carry else '그다음'} 회차({'8월 초' if not carry else '9월 초'} 지급)에 포함 가능") if dm is not None else
                            f"지급일 {fmt_date(pay)} 지남 → 이월",
                "carry": carry, "past_line": (f"이 소명 회신으로 과거 {pc['시점 미확인']}건의 관계 시점도 함께 확인됩니다" if pc.get("시점 미확인") else None),
                "audit_line": audit_state, "letter": self.letter(mem_now), "letter_parts": self.letter_parts(mem_now), "reject_reason": req["reject_reason"],
                "past_counts": dict(pc),
                "versions": [{**x, "date": fmt_date(x["date"])} for x in req.get("versions", [])],
                "cond": ({**req["cond"], "asked": fmt_date(req["cond"]["asked"]), "due": fmt_date(req["cond"]["due"]),
                          "answered": fmt_date(req["cond"]["answered"]) if req["cond"].get("answered") else None} if req.get("cond") else None),
            })
        open_reqs = [r for r in reqs if r["status"] not in ("승인", "반려")]
        done_reqs = [r for r in reqs if r["status"] in ("승인", "반려")]
        post = []
        for x in self.past:
            if x["cls"] == "사후 판명":
                dec = e.past_dec.get(x["rb"], {})
                if "post" in dec or "to_audit" in dec or "audit" in dec or "reject" in dec:
                    continue
                post.append(self.past_item(x))
        post_done = [self.past_item(x) for x in self.past if any(k in e.past_dec.get(x["rb"], {}) for k in ("post", "to_audit", "reject"))]
        tm = [x for x in e.past if x["cls"] == "통제 미비 의심"]
        weak = self.weak_links()
        return {"open": open_reqs, "done": done_reqs, "post": post, "post_done": post_done,
                "post_sum_txt": won(sum(x["amount"] for x in post)),
                "reference": {"통제 미비 의심": len(tm), "audit": [self.card_brief(c) for c in self.audit()["cards"]]},
                "weak": weak,
                "todo": sum(1 for r in open_reqs if r["status"] == "임원 결재 대기") + len(post) + len(weak)}

    def audit_state_for(self, members):
        for c in self.audit()["cards"]:
            if set(c["members"]) & set(members):
                if c["status"] == "검토 대기":
                    return f"과거 건 {c['n']}건 내부감사 검토 중"
                return f"과거 건 {c['status']} ({c.get('decision', '')})"
        return None

    def card_brief(self, c):
        return {"label": c["label"], "status": c["status"], "n": c["n"]}

    def weak_links(self):
        """정정·변경으로 연결이 약해진 대리점 → 임원 그룹 판단 요청 (풀기 전까지는 그룹)."""
        e = self.e
        g_valid, _, _ = group(e.ledger.rows, "valid", released=e.released)
        out = []
        sig = f"{len(e.ledger.rows)}:{sum(r['corrected'] for r in e.ledger.rows)}:{sum(r['fact_end'] is not None for r in e.ledger.rows)}"
        for a, mem in self.g_route.items():
            if len(mem) < 2:
                continue
            if len(group_of(g_valid, a) & mem) >= 2:
                continue
            if e.kept.get(a) == sig:
                continue
            reasons = []
            for row in e.ledger.rows:
                if row["agency"] == a and row["fact_end"]:
                    reasons.append(f"{a} {row['item']} {fmt_date(row['fact_end'])} 변경 → 지금은 지난 기록({row['value']})으로만 연결")
                if row["agency"] == a and row["corrected"]:
                    reasons.append(f"{a} {row['item']} 정정 → 그 근거({row['value']})는 제외됨")
            others = sorted(mem - {a})
            amt = e.amount_by()
            alone = amt.get((a, CURRENT_CYCLE), 0)
            rest = sum(amt.get((x, CURRENT_CYCLE), 0) for x in others)
            out.append({"agency": a, "label": self.glabel(mem), "reasons": reasons or ["지금 유효한 정보로는 연결이 약해짐"],
                        "signature": sig,
                        "if_release": f"해제하면 {a} 단독 {man(alone)} → {'전결' if alone <= LIMIT else '상신'}, "
                                      f"나머지 {'+'.join(others)} {man(rest)} → {'상신 유지' if rest > LIMIT else '전결'} (앞으로만 적용)"})
        # 해제했던 쌍에 새 근거가 생겨 다시 묶인 경우 → 임원에게 다시 판단 요청
        for p, ids in e.released.items():
            if p not in self.links_route:
                continue
            new_ids = link_row_ids(self.links_route[p]) - ids
            new_rows = [e.ledger.row(i) for i in new_ids]
            info = e.release_info.get(p, {})
            mem = group_of(self.g_route, p[0])
            out.append({"agency": p[1], "label": self.glabel(mem), "signature": sig,
                        "reasons": [f"{fmt_date(info.get('date'))} 해제한 {p[0]}–{p[1]} 사이에 새 근거가 생겨 다시 묶임"]
                                   + sorted({f"새 근거: {r['agency']} {r['item']} {r['value']} ({r['source']})" for r in new_rows}),
                        "if_release": "다시 해제하면 이 새 근거까지 보고 판단한 것으로 기록됩니다 (앞으로만 적용)"})
        return out

    # ---------------- 회계·자금
    def acct(self):
        e = self.e
        show = ("지급 예정", "계좌 변경 확인 중", "은행 회신 대기", "지급 완료", "대사 차이", "대사 완료", "지급 반려", "수취계좌 확인 중")
        rows = [self.item_row(it) for it in e.items.values() if it["status"] in show]
        c = Counter(r["status"] for r in rows)
        ready = [r["rb"] for r in rows if r["status"] == "지급 예정"]
        can = bool(ready) and all(e.today >= PAY_DATE[e.items[rb]["cycle"]] for rb in ready)
        batches = [{"id": b["id"], "date": fmt_date(b["date"]), "rbs": b["rbs"], "status": b["status"], "retry": b["retry"],
                    "total_txt": won(sum(e.items[rb]["amount"] for rb in b["rbs"]))} for b in e.batches.values()]
        carry = [self.item_row(it) for it in e.items.values() if it["carry"] and it["status"] not in ("반려", "대사 완료")]
        waiting = [self.item_row(it) for it in e.items.values()
                   if it["status"] in ("전결 가능", "상신 필요", "임원 결재 대기", "소명 대기", "회신 판독 대기", "회계 확인 대기") and not it["carry"]]
        for b in batches:
            b["rows"] = [{"rb": rb, "amount": e.items[rb]["amount"], "payee": (e.items[rb]["paid"][-1]["account"] if e.items[rb]["paid"] else ""),
                          "waiting": e.items[rb]["status"] == "은행 회신 대기" and e.items[rb]["batch"] == b["id"]} for rb in b["rbs"]]
            b["waiting"] = sum(1 for x in b["rows"] if x["waiting"])
        return {"rows": rows, "counts": {k: c.get(k, 0) for k in ("지급 예정", "은행 회신 대기", "대사 차이", "대사 완료")},
                "ready": ready, "ready_sum_txt": won(sum(e.items[rb]["amount"] for rb in ready)), "can_execute": can,
                "batches": batches, "carry": carry, "waiting": waiting,
                "todo": (len(ready) if can else 0) + sum(1 for b in batches if b["waiting"])
                + c.get("지급 반려", 0) + c.get("대사 차이", 0)
                + sum(1 for r in rows if (r.get("bank_recheck") or {}).get("open"))}

    # ---------------- 내부감사
    def audit(self):
        e = self.e
        # 그룹마다: 이미 결정한 카드(자동:G, 자동:G#2 …)는 그대로 두고,
        # 결정 뒤 새로 통제 미비 의심이 된 건은 다음 번호 카드로 다시 '검토할 건'에 올린다.
        groups = {}
        for x in e.past:
            if x["cls"] == "통제 미비 의심":
                base = "자동:" + self.gkey(x["group_all"])
                groups.setdefault(base, {"members": x["group_all"], "items": []})["items"].append(x)
        for key in e.audit_cards:
            if key.startswith("자동:"):
                base = key.split("#")[0]
                groups.setdefault(base, {"members": base[3:].split("+"), "items": []})
        cards = []
        for base, g in groups.items():
            decided = [k for k in e.audit_cards if k == base or k.startswith(base + "#")]
            for k in decided:
                cards.append({"key": k, "members": g["members"], "items": g["items"],
                              "route": "자동 (통제 미비 의심)" if k == base else "자동 · 결정 뒤 새로 올라온 건"})
            pending = [x for x in g["items"] if "audit" not in e.past_dec.get(x["rb"], {})]
            if not decided:
                cards.append({"key": base, "members": g["members"], "items": pending, "route": "자동 (통제 미비 의심)"})
            elif pending:
                cards.append({"key": f"{base}#{len(decided) + 1}", "members": g["members"], "items": pending,
                              "route": "자동 · 결정 뒤 새로 올라온 건", "follow": True})
        out = []
        past_by_rb = {x["rb"]: x for x in e.past}
        for c in cards:
            key = c["key"]
            dec = e.audit_cards.get(key)
            items = c["items"]
            if dec:
                rbs = dec["rbs"]
                items = [past_by_rb[rb] for rb in rbs if rb in past_by_rb]
                changed = [{"rb": rb, "from": dec["snapshot"].get(rb), "to": past_by_rb[rb]["cls"]}
                           for rb in rbs if rb in past_by_rb and dec["snapshot"].get(rb) and dec["snapshot"][rb] != past_by_rb[rb]["cls"]]
            else:
                changed = []
            # 결정 전: 이 카드에 있다가 회신 등으로 분류가 바뀐 건 (예: 15건 → 13건). 뒤따른 카드는 자기 건만 본다
            left = [] if c.get("follow") else [
                x for x in e.past if self.gkey(x["group_all"]) == self.gkey(c["members"])
                and x["cls"] != "통제 미비 의심"
                and any(h["cls"] == "통제 미비 의심" for h in e.past_hist.get(x["rb"], []))]
            hist_changes = left + [x for x in items if len(e.past_hist.get(x["rb"], [])) > 1]
            out.append({
                "key": key, "route": c["route"], "members": c["members"], "label": self.glabel(c["members"]),
                "n": len([x for x in items if x["cls"] == "통제 미비 의심"]) if not dec else len(items),
                "sum_txt": won(sum(x["amount"] for x in items if x["cls"] == "통제 미비 의심" or dec)),
                "items": [self.past_item(x) for x in sorted(items, key=lambda x: (x["period"], x["agency"]))], "status": dec["status"] if dec else "검토 대기",
                "decision": dec.get("decision") if dec else None, "reason": dec.get("reason") if dec else None,
                "decided": fmt_date(dec["decided"]) if dec and dec.get("decided") else None,
                "changed_after": changed,
                "evidence_changed": [{"rb": x["rb"], "hist": self.hist_txt(x["rb"])} for x in hist_changes] if not dec else [],
                "first_seen": len(c["items"]) + len(left) if not dec and not c.get("follow") else None,
                "timeline": self.count_timeline([x["rb"] for x in items] + [x["rb"] for x in left]) if not dec and hist_changes else [],
                "replies": self.replies_for(c["members"]), "this_cycle": self.cycle_line(c["members"]),
                "basis_counts": basis_counts([self.past_item(x) for x in items]),
            })
        for key, dec in e.audit_cards.items():
            if key.startswith("임원:"):
                items = [past_by_rb[rb] for rb in dec["rbs"] if rb in past_by_rb]
                mem = sorted({a for x in items for a in x["group_all"]})
                out.append({"key": key, "route": "임원 [내부감사로]", "members": mem, "label": self.glabel(mem) if mem else key,
                            "n": len(items), "sum_txt": won(sum(x["amount"] for x in items)),
                            "items": [self.past_item(x) for x in items], "status": dec["status"],
                            "decision": dec.get("decision"), "reason": dec.get("reason"), "from_reason": dec.get("from_reason"),
                            "decided": fmt_date(dec["decided"]) if dec.get("decided") else None, "changed_after": [],
                            "evidence_changed": [], "first_seen": None,
                            "replies": self.replies_for(mem), "this_cycle": self.cycle_line(mem)})
        c = Counter(x["status"] for x in out)
        return {"cards": out, "counts": {"검토 대기": c.get("검토 대기", 0), "감사 진행 중": c.get("감사 진행 중", 0), "종결": c.get("종결", 0)},
                "todo": c.get("검토 대기", 0), "todo_items": sum(x["n"] for x in out if x["status"] == "검토 대기")}

    def first_seen(self, items):
        n0 = sum(1 for x in items)
        return n0

    def replies_for(self, members):
        e = self.e
        out = []
        for s in e.soms.values():
            if set(s["agencies"]) & set(members):
                out += [self.reply_view(e.replies[r]) for r in s["replies"]]
        return out

    def cycle_line(self, members):
        e = self.e
        its = [it for it in e.items.values() if it["agency"] in members]
        if not its:
            return "이번 회차 해당 건 없음"
        st = Counter(it["status"] for it in its)
        req = next((e.reqs[it["req"]] for it in its if it["req"]), None)
        txt = ", ".join(f"{k} {v}건" for k, v in st.items())
        if req and req["status"] == "반려":
            txt = f"6월분 임원 반려 ({fmt_date(req['decided'])}) · " + txt
        elif req and req["status"] == "승인":
            txt = f"6월분 임원 승인 ({fmt_date(req['decided'])}) · " + txt
        return txt

    # ---------------- 과거 지급 재검토
    def count_timeline(self, rbs):
        """카드의 통제 미비 의심 건수가 날짜별로 어떻게 바뀌었나 (예: 7/1 15건 → 7/7 13건, 사유 포함)."""
        e = self.e
        hs = {rb: e.past_hist.get(rb, []) for rb in rbs}
        dates = sorted({h["date"] for v in hs.values() for h in v})
        why = {"intake": "접수", "reply_decision": "소명 회신 반영", "master_change": "대리점 신고 반영", "deposit": "새 입금 반영",
               "known_confirm": "회사 기록 확인", "account_confirm": "계좌 확인"}
        out, prev = [], None
        for d in dates:
            n = 0
            moved = []
            for rb, v in hs.items():
                cur = [h for h in v if h["date"] <= d]
                if cur and cur[-1]["cls"] == "통제 미비 의심":
                    n += 1
                elif cur and len(cur) > 1 and cur[-1]["date"] == d:
                    moved.append(f"{rb} → {cur[-1]['cls']}")
            if n == prev:
                continue
            reasons = []
            for ev in e.events:
                w = why.get(ev.get("type"))
                if w and ev.get("event_date") == d and w not in reasons:
                    reasons.append(w)
            out.append({"date": fmt_date(d), "n": n, "why": " · ".join(reasons) or ("접수" if prev is None else "새 정보 반영"), "moved": moved})
            prev = n
        return out

    def hist_txt(self, rb):
        h = self.e.past_hist.get(rb, [])
        return " → ".join(f"{fmt_date(x['date'])} {x['cls']}" for x in h)

    def past_status(self, x):
        e = self.e
        dec = e.past_dec.get(x["rb"], {})
        cls = x["cls"]
        if cls == "재검토 대상":
            return "내부감사 (확장 꺼짐 · 보기 전용)"
        if "audit" in dec:
            s = f"내부감사 {dec['audit']['decision']}"
        elif "to_audit" in dec:
            card = e.audit_cards.get(dec["to_audit"]["card"], {})
            s = f"임원 → 내부감사 ({card.get('status', '검토 대기')})"
        elif "reject" in dec:
            s = "사후 결재 거부 · 환수 검토 대기 (환수 처리는 설계 단계)"
        elif "post" in dec:
            s = "사후 결재 완료"
        elif cls == "통제 미비 의심":
            s = "내부감사 검토 대기"
        elif cls == "사후 판명":
            s = "임원 사후 결재 대기"
        elif cls == "시점 미확인":
            som = e.open_som_for(x["group_all"])
            s = (f"영업지원팀 · 소명 대기 ({fmt_date(som['sent'])} {som['from']} 소명 요청에 포함)" if som else "영업지원팀 · 소명 요청 필요")
        else:
            s = "참고 기록 (할 일 없음)"
        if x.get("known_claim") and "잠정" in x["known_claim"] and not dec:
            s += " · 잠정 (회사가 안 날이 대리점 주장뿐 → 영업지원팀 회사 기록 확인)"
        return s

    def past_item(self, x):
        e = self.e
        dec = e.past_dec.get(x["rb"], {})
        snap = None
        for k in ("audit", "post", "reject"):
            if k in dec and dec[k].get("cls"):
                snap = dec[k]["cls"]
        h = e.past_hist.get(x["rb"], [])
        srcs, labels = source_line(x)
        return {
            "rb": x["rb"], "agency": x["agency"], "name": e.ag[x["agency"]]["name"], "period": plabel(x["period"]),
            "amount": x["amount"], "amount_txt": won(x["amount"]), "cls": x["cls"], "next": x.get("next"),
            "status": self.past_status(x), "reason": x.get("reason"), "dates": date_line(x),
            "sum_txt": won(x.get("sum", 0)), "sum_all_txt": won(x.get("sum_all", 0)), "over_txt": won(max(x.get("sum", 0) - LIMIT, 0)),
            "members": x.get("members", []), "sources": srcs, "labels": labels, "approver": x["approver"],
            "pay_date": fmt_date(x["pay_date"]), "hist": self.hist_txt(x["rb"]),
            "flag": len(h) > 1, "flag_date": fmt_date(h[-1]["date"]) if len(h) > 1 else None,
            "done": bool(dec), "changed_after": bool(snap and snap != x["cls"]),
            "can_request": x["cls"] == "시점 미확인" and not e.open_som_for(x["group_all"]) and not dec,
            "group_all": x["group_all"], "known_claim": x.get("known_claim"), "basis": x.get("basis"), "basis_txt": BASIS_LABEL.get(x.get("basis"), ""),
        }

    def pastview(self):
        groups = {}
        for x in self.past:
            key = self.gkey(x["group_all"])
            g = groups.setdefault(key, {"key": key, "label": self.glabel(x["group_all"]), "members": x["group_all"],
                                        "items": [], "not_target": []})
            if x["cls"] == "대상 아님":
                g["not_target"].append(plabel(x["period"]))
            else:
                g["items"].append(self.past_item(x))
        out = []
        for g in groups.values():
            g["not_target"] = sorted(set(g["not_target"]))
            g["letter"] = self.letter(g["members"])
            g["letter_parts"] = self.letter_parts(g["members"])
            act = [i for i in g["items"] if not i["done"]]
            done = [i for i in g["items"] if i["done"]]
            g["counts"] = dict(Counter(i["cls"] for i in g["items"]))
            g["basis_counts"] = basis_counts(g["items"])
            prov = [i for i in g["items"] if i.get("known_claim") and "잠정" in i["known_claim"]]
            g["provisional"] = {"items": len(prov), "classes": dict(Counter(i["cls"] for i in prov)), "rows": [
                {"row_id": r["id"], "agency": r["agency"], "item": r["item"], "value": r["value"], "known": r["known"],
                 "known_txt": fmt_date(r["known"]), "received": fmt_date(r.get("claim_received"))}
                for r in self.e.ledger.rows if r["agency"] in g["members"] and "대리점 주장" in (r.get("known_basis") or "")]} if prov else None
            g["active"] = sorted(act, key=lambda i: (i["period"], i["agency"]))
            g["done_items"] = sorted(done, key=lambda i: (i["period"], i["agency"]))
            g["sum_txt"] = won(sum(i["amount"] for i in g["items"]))
            out.append(g)
        allc = Counter(i["cls"] for g in out for i in g["items"])
        return {"groups": out, "counts": dict(allc), "total": sum(allc.values()),
                "total_sum_txt": won(sum(i["amount"] for g in out for i in g["items"])),
                "todo": sum(1 for g in out for i in g["items"] if i["can_request"]), "ext": self.ext,
                "open_items": sum(1 for g in out for i in g["items"] if not i["done"]
                                  and i["cls"] in ("통제 미비 의심", "사후 판명", "시점 미확인", "재검토 대상")),
                "reasons": REASON}
