"""묶기(조건): 값 기록표 → 일치 → 연결(일치 2개 이상) → 그룹(전이 연결).

조건 (기준일 dd):
  all      모든 줄 (끝난 줄 포함, 정정 줄 제외). "지금 같거나, 같았던 기록이 있음"
  routing  all + 정정으로 빠진 줄도 임원이 그룹을 풀기 전까지는 셈 (묶는 건 자동, 푸는 건 임원)
  valid    지금 유효한 줄만 (끝 없음, 정정 아님). 연결 약화 감지용
  known    인지 ≤ dd 이고 dd에 유효 (회사가 알던 것)
  fact     사실 시작 ≤ dd 이고 dd에 유효 (실제로 있던 것)
  maybe    사실 시작 ≤ dd 또는 모름, dd에 유효 (있었을 수도 있는 것)
"""
from itertools import combinations

from .common import A1_DATE


def row_ok(row, mode, dd=None):
    if mode == "routing":
        return True
    if row["corrected"]:
        return False
    if mode == "all":
        return True
    if mode == "valid":
        return row["fact_end"] is None
    alive = row["fact_end"] is None or row["fact_end"] > dd
    if mode == "known":
        # 지급일에 회사 기록상 관련자였나 = 기록이 들어와 있었고(known) 그 값이 이미 유효했다(fact_start).
        # 시작일 모름(None)은 [모의] 입금 기록뿐이다. 입금일(=known)에 이미 그 계좌를 썼으므로
        # known ≤ 지급일이면 지급일에도 회사 기록상 일치였다 → 포함. (마스터 변경은 날짜가 없으면 신고일로 둔다)
        return row["known"] <= dd and (row["fact_start"] is None or row["fact_start"] <= dd) and alive
    if mode == "fact":
        return row["fact_start"] is not None and row["fact_start"] <= dd and alive
    if mode == "maybe":
        return (row["fact_start"] is None or row["fact_start"] <= dd) and alive
    raise ValueError(mode)


def _later(a, b):
    """두 날짜 중 늦은 것. None(모름)은 가장 늦은 것으로."""
    if a is None or b is None:
        return None
    return max(a, b)


def _sort_key(x):
    return "9999-99-99" if x is None else x


LOW, HIGH = "0000-00-00", "9999-99-99"


def _span(row):
    """기록이 유효한 기간 [시작, 끝). 시작을 모르면 '겹칠 수 있음'으로 보고 가장 이른 날로 둔다 (묶는 쪽으로 보수적)."""
    return (row["fact_start"] or LOW, row["fact_end"] or HIGH)


def _overlap(s1, s2):
    lo, hi = max(s1[0], s2[0]), min(s1[1], s2[1])
    return (lo, hi) if lo < hi else None


def matches(rows, mode, dd=None):
    """(a, b) → {항목: {fact, known, rows, value, spans}} . a < b.
    두 기록의 기간이 겹칠 때만 일치로 센다 (같은 시기에 같은 값이었어야 함)."""
    buckets = {}
    for row in rows:
        if not row_ok(row, mode, dd):
            continue
        buckets.setdefault((row["item"], row["value"]), []).append(row)
    out = {}
    for (item, value), rs in buckets.items():
        by_agency = {}
        for r in rs:
            by_agency.setdefault(r["agency"], []).append(r)
        for a, b in combinations(sorted(by_agency), 2):
            best, spans, ids = None, [], set()
            for ra in by_agency[a]:
                for rb in by_agency[b]:
                    sp = _overlap(_span(ra), _span(rb))
                    if sp is None:
                        continue
                    spans.append({"lo": sp[0], "hi": sp[1], "known": max(ra["known"], rb["known"]), "rows": [ra, rb]})
                    ids |= {ra["id"], rb["id"]}
                    cand = {"fact": _later(ra["fact_start"], rb["fact_start"]),
                            "known": max(ra["known"], rb["known"]),
                            "rows": [ra, rb], "value": value}
                    if best is None or (_sort_key(cand["fact"]), cand["known"]) < (_sort_key(best["fact"]), best["known"]):
                        best = cand
            if best is None:
                continue
            best["spans"], best["ids"] = spans, ids
            cur = out.setdefault((a, b), {}).get(item)
            if cur is None:
                out[(a, b)][item] = best
            else:   # 같은 항목에 값이 여러 개(예: 계좌 둘)로 겹치면 가장 이른 일치를 대표로, 기간·근거는 합친다
                keep = best if (_sort_key(best["fact"]), best["known"]) < (_sort_key(cur["fact"]), cur["known"]) else cur
                keep["spans"], keep["ids"] = cur["spans"] + spans, cur["ids"] | ids
                out[(a, b)][item] = keep
    return out


def simultaneous(items):
    """일치 두 개가 같은 시기에 함께 성립했는가 (연결 조건)."""
    its = list(items.values())
    for i in range(len(its)):
        for j in range(i + 1, len(its)):
            for s in its[i]["spans"]:
                for t in its[j]["spans"]:
                    if _overlap((s["lo"], s["hi"]), (t["lo"], t["hi"])):
                        return True
    return False


def link_establish(items):
    """연결이 실제로 성립한 때: 두 일치(항목)가 '함께' 성립한 첫날과, 그 연결을 성립시킨 기록들.
    (항목별 첫 일치일에서 고르지 않는다: 주소는 1월, 계좌는 2월에 같았어도 함께 같은 건 3월이면 3월)"""
    best = None
    names = list(items)
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            for s in items[names[i]]["spans"]:
                for t in items[names[j]]["spans"]:
                    if not _overlap((s["lo"], s["hi"]), (t["lo"], t["hi"])):
                        continue
                    rows = s["rows"] + t["rows"]
                    starts = [r["fact_start"] for r in rows]
                    fact = None if any(x is None for x in starts) else max(starts)
                    cand = {"fact": fact, "known": max(s["known"], t["known"]), "rows": rows, "items": [names[i], names[j]]}
                    if best is None or (_sort_key(cand["fact"]), cand["known"]) < (_sort_key(best["fact"]), best["known"]):
                        best = cand
    return best


def link_dates(items):
    """연결이 성립한 날 (관계 시작, 회사가 안 날) = 두 일치가 함께 성립한 첫날 기준."""
    est = link_establish(items)
    return (est["fact"], est["known"]) if est else (None, None)


def link_row_ids(items):
    """연결을 받치는 모든 근거 기록 (해제 판단의 기준)."""
    return frozenset(i for m in items.values() for i in m["ids"])


def group(rows, mode, dd=None, released=None):
    """returns (agency → frozenset 그룹, links {(a,b): items})"""
    m = matches(rows, mode, dd)
    links = {pair: items for pair, items in m.items() if len(items) >= 2 and simultaneous(items)}
    if released:
        # 해제는 "두 대리점 사이 + 해제 당시의 근거"에 대한 결정. 그 뒤 새 근거가 생기면 다시 묶인다.
        links = {p: v for p, v in links.items() if not (p in released and link_row_ids(v) <= released[p])}
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in links:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb
    members = {}
    for x in list(parent):
        members.setdefault(find(x), set()).add(x)
    out = {}
    for s in members.values():
        fs = frozenset(s)
        for x in s:
            out[x] = fs
    return out, links, m


def group_of(groups, agency):
    return groups.get(agency, frozenset([agency]))


def describe_pair(items):
    """사람이 읽는 일치 설명."""
    parts = []
    for item, mm in sorted(items.items()):
        srcs = " / ".join(sorted({r["source"] for r in mm["rows"]}))
        parts.append({"item": item, "value": mm["value"], "fact": mm["fact"], "known": mm["known"], "sources": srcs,
                      "labels": sorted({r["label"] for r in mm["rows"]})})
    return parts


__all__ = ["group", "group_of", "matches", "link_dates", "describe_pair", "row_ok", "link_row_ids", "simultaneous", "A1_DATE"]
