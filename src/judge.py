"""판정: 이번 회차 합산과 과거 지급 4분류 (확장 끄기 포함).

과거 분류 순서 (건마다, 그 건의 지급일 d 기준):
  묶기(all)로 그 달 합산 ≤ 200만        → 대상 아님 (목록에 안 올림)
  묶기(known ≤ d)로 합산 > 200만        → 통제 미비 의심  (회사가 알 수 있었는데 놓침)
  묶기(fact ≤ d)로 합산 > 200만         → 사후 판명      (관계는 있었지만 회사는 몰랐음)
  묶기(fact ≤ d 또는 모름)로 > 200만    → 시점 미확인    (있었는지 아직 모름)
  나머지                                → 당시 관계 없음
"""
from .common import A1_DATE, LIMIT, fmt_date
from .group import describe_pair, group, group_of, link_dates, link_establish

CLASSES = ["통제 미비 의심", "사후 판명", "시점 미확인", "당시 관계 없음"]
NEXT_STEP = {
    "통제 미비 의심": "내부감사",
    "사후 판명": "임원 사후 결재",
    "시점 미확인": "소명 대기",
    "당시 관계 없음": "참고 기록",
    "재검토 대상": "내부감사",
}
REASON = {
    "통제 미비 의심": "지급일에 이미 회사 기록에 있던 정보만으로도 관련자 합산이 200만 원을 넘었음",
    "사후 판명": "지급 당시 관계는 있었지만 회사 기록에는 지급 뒤에 들어왔음",
    "시점 미확인": "관계가 언제 시작됐는지 몰라, 지급 당시 관련자였는지 갈림",
    "당시 관계 없음": "지급 당시에는 관련자가 아니었음 (관계가 지급 뒤에 시작)",
    "재검토 대상": "지금 기준 관련자 합산이 200만 원을 넘은 전결 지급 (날짜 구분 없음)",
}


class Grouper:
    """(mode, 날짜)별 그룹 계산을 캐시한다."""

    def __init__(self, rows):
        self.rows = rows
        self.cache = {}

    def get(self, mode, dd=None):
        key = (mode, dd)
        if key not in self.cache:
            self.cache[key] = group(self.rows, mode, dd)
        return self.cache[key]


def month_sum(members, period, amount_by):
    return sum(amount_by.get((a, period), 0) for a in members)


def relation_dates(agency, members, links):
    """그 대리점이 그룹과 이어진 직접 연결 중 가장 이른 사실·인지 시점."""
    best_f, best_k, unknown = None, None, False
    for (a, b), items in links.items():
        if agency not in (a, b):
            continue
        other = b if a == agency else a
        if other not in members:
            continue
        f, k = link_dates(items)
        if f is None:
            unknown = True
        elif best_f is None or f < best_f:
            best_f = f
        if k is not None and (best_k is None or k < best_k):
            best_k = k
    if best_f is None and unknown:
        return None, best_k
    return best_f, best_k


BASIS_LABEL = {
    "A1": "가정 A1에만 기댐",
    "원본": "원본 날짜 포함",
    "회신": "회신으로 확인",
    "모의": "모의 입력 날짜",
}


def row_basis(r):
    """기록의 날짜가 어디서 왔나."""
    if "소명 회신" in r["source"] or "확인 회신" in r["source"]:
        return "회신"
    if r["fact_start"] == A1_DATE and r["label"] == "가정 A1":
        return "A1"
    if r["label"] == "모의":
        return "모의"
    return "원본"


def date_basis(agency, members, links):
    """그 건의 판정을 받친 일치들의 날짜 출처. 일치마다 날짜를 정한(늦은 쪽) 기록을 본다."""
    kinds = set()
    for (a, b), items in links.items():
        if agency not in (a, b) or (b if a == agency else a) not in members:
            continue
        # 그 판정 시점에 연결을 받치는 모든 일치(기간이 겹친 기록 쌍)를 본다. 쌍마다 날짜를 정한 늦은 쪽 기록의 출처
        for m in items.values():
            for sp in m["spans"]:
                ra, rb = sp["rows"]
                later = ra if (ra["fact_start"] or "9999") >= (rb["fact_start"] or "9999") else rb
                kinds.add(row_basis(later))
    if not kinds:
        return None
    if "회신" in kinds:
        return "회신"
    if kinds == {"A1"}:
        return "A1"
    if "모의" in kinds and "원본" not in kinds:
        return "모의"
    return "원본"


def known_claim(agency, members, links):
    """그 건을 받친 기록 중 '회사가 안 날'이 대리점 주장(회사 기록 미확인)인 것이 있으면 그 표시."""
    out = None
    for (a, b), items in links.items():
        if agency not in (a, b) or (b if a == agency else a) not in members:
            continue
        for m in items.values():
            for r in m["rows"]:
                kb = r.get("known_basis") or ""
                if "대리점 주장" in kb and (out is None or "잠정" in kb):
                    out = kb
    return out


def evidence_lines(members, links, dd=None):
    out = []
    for (a, b), items in sorted(links.items()):
        if a in members and b in members:
            out.append({"pair": [a, b], "items": describe_pair(items), "dates": list(link_dates(items))})
    return out


def classify_past(rows, candidates, amount_by, ext=True):
    """candidates: [{rb, agency, period, amount, pay_date, approver}] (지급 완료 · 전결)."""
    g = Grouper(rows)
    g_all, links_all, _ = g.get("all")
    out = []
    for c in candidates:
        members_all = group_of(g_all, c["agency"])
        if len(members_all) < 2:
            continue
        s_all = month_sum(members_all, c["period"], amount_by)
        if s_all <= LIMIT:
            out.append({**c, "cls": "대상 아님", "group_all": sorted(members_all), "sum_all": s_all})
            continue
        rel_f, rel_k = relation_dates(c["agency"], members_all, links_all)
        base = {**c, "group_all": sorted(members_all), "sum_all": s_all,
                "rel_fact": rel_f, "rel_known": rel_k,
                "known_claim": known_claim(c["agency"], members_all, links_all)}
        if not ext:
            out.append({**base, "cls": "재검토 대상", "next": NEXT_STEP["재검토 대상"], "reason": REASON["재검토 대상"],
                        "members": sorted(members_all), "sum": s_all,
                        "evidence": evidence_lines(members_all, links_all)})
            continue
        dd = c["pay_date"]
        result = None
        for mode, cls in (("known", "통제 미비 의심"), ("fact", "사후 판명"), ("maybe", "시점 미확인")):
            gm, lm, _ = g.get(mode, dd)
            mem = group_of(gm, c["agency"])
            s = month_sum(mem, c["period"], amount_by)
            if len(mem) >= 2 and s > LIMIT:
                result = {"cls": cls, "members": sorted(mem), "sum": s, "evidence": evidence_lines(mem, lm),
                          "basis": date_basis(c["agency"], mem, lm)}
                break
        if result is None:
            gm, lm, _ = g.get("fact", dd)
            mem = group_of(gm, c["agency"])
            result = {"cls": "당시 관계 없음", "members": sorted(mem), "sum": month_sum(mem, c["period"], amount_by),
                      "evidence": evidence_lines(members_all, links_all),
                      "basis": date_basis(c["agency"], members_all, links_all)}
        if result["cls"] not in ("사후 판명", "시점 미확인"):
            # 잠정은 '확인 안 된 회사가 안 날'이 분류를 가를 수 있을 때만. 통제 미비 의심(가장 엄함)이나
            # 당시 관계 없음(관계가 지급 뒤에 시작 → 회사가 언제 알았든 결과 같음)에는 붙이지 않는다
            base["known_claim"] = None
        result["next"] = NEXT_STEP[result["cls"]]
        result["reason"] = REASON[result["cls"]]
        out.append({**base, **result})
    return out


def source_line(item):
    """건마다 계산한 출처 한 줄 (지급일 이후 근거는 표시하지 않음)."""
    labels, srcs = set(), []
    for ev in item.get("evidence", []):
        for it in ev["items"]:
            for lab in it["labels"]:
                labels.add(lab)
            srcs.append(f"{it['item']}: {it['sources']}")
    return srcs, sorted(labels)


def date_line(item):
    return {
        "지급일": fmt_date(item["pay_date"]),
        "관계 시작": fmt_date(item.get("rel_fact")) if item.get("rel_fact") or item.get("rel_known") else "-",
        "회사가 안 날": fmt_date(item.get("rel_known")) if item.get("rel_known") else "-",
    }
