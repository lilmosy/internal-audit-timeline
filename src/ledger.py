"""값 기록표: "어느 대리점의 어느 항목이 무슨 값이었나" 한 줄씩.

칸: 대리점 · 항목(대표자/주소/계좌) · 값 · 사실 시작 · 사실 끝 · 인지 시점 · 출처 · 레이블 · 정정 여부
- 원본 마스터: 사실 = 인지 = 1월 이전 [가정 A1]
- 원본 입금: 입금에 쓴 계좌를 계좌 값으로 [가정 A3], 사실 = 인지 = 입금일
- 7/1 이후 사건: 줄 추가 / 날짜 채우기 / 끝 날짜 붙이기 / 정정이면 근거에서 제외
"""
import copy

from .common import A1_DATE, ITEMS
from .load import raw

FIELD = {"대표자": "rep", "주소": "address", "계좌": "account"}


class Ledger:
    def __init__(self):
        self.rows = []
        r = raw()
        for a in r["agencies"].values():
            for item in ITEMS:
                self.rows.append({
                    "id": f"M:{a['id']}:{item}", "agency": a["id"], "item": item,
                    "value": a[FIELD[item]], "fact_start": A1_DATE, "fact_end": None,
                    "known": A1_DATE, "source": f"마스터 agencies {a['row']}행",
                    "label": "가정 A1", "corrected": False, "kind": "마스터",
                    "known_basis": "가정 A1", "start_hist": [],
                })
        for dp in r["deposits"]:
            self.rows.append({
                "id": f"D:{dp['id']}", "agency": dp["agency"], "item": "계좌",
                "value": dp["account"], "fact_start": dp["date"], "fact_end": None,
                "known": dp["date"], "source": f"입금 {dp['id']} ({dp['date']})",
                "label": "원본", "corrected": False, "kind": "입금",
                "known_basis": "회사 기록", "start_hist": [],
            })
        self.history = []   # (날짜, 문장)

    def clone(self):
        return copy.deepcopy(self)

    # --- 조회 ---
    def current_row(self, agency, item):
        """지금 유효한(끝 없음, 정정 안 됨) 마스터성 줄. 입금 줄은 제외."""
        for row in reversed(self.rows):
            if (row["agency"] == agency and row["item"] == item and row["kind"] != "입금"
                    and row["fact_end"] is None and not row["corrected"]):
                return row
        return None

    def current_value(self, agency, item):
        row = self.current_row(agency, item)
        return row["value"] if row else None

    # --- 사건 반영 ---
    def add_deposit(self, dep_id, agency, account, known, fact_start=None, label="모의"):
        self.rows.append({
            "id": f"D:{dep_id}", "agency": agency, "item": "계좌", "value": account,
            "fact_start": fact_start, "fact_end": None, "known": known,
            "source": f"입금 {dep_id} ({known}) [{label}]", "label": label,
            "corrected": False, "kind": "입금", "known_basis": "회사 기록 [모의]", "start_hist": [],
        })
        self.history.append((known, f"{agency} 입금 {dep_id}: 계좌 {account} (사실 시점 {'모름' if fact_start is None else fact_start})"))

    @staticmethod
    def start_editable(r):
        """시작일을 고쳐도 되는 기록: 날짜가 비었거나, 가정 A1이거나, 앞선 회신으로 채운 날짜.
        원본에 찍힌 날짜(입금일 등)는 덮어쓰지 않는다 → 회신 근거 기록을 따로 더한다."""
        return r["fact_start"] is None or r["label"] == "가정 A1" or "소명 회신" in r["source"]

    def set_start(self, row_id, fact_date, source, known=None, known_basis=None, who="영업지원팀"):
        """기록 하나의 시작일을 정하거나 고친다. 이전 값·근거·확인자를 이력으로 남긴다."""
        r = self.row(row_id)
        old = r["fact_start"]
        r["start_hist"].append({"from": old, "to": fact_date, "source": source, "who": who})
        r["fact_start"] = fact_date
        if known is not None:
            r["known"], r["known_basis"] = known, known_basis
        if r["label"] == "가정 A1":
            r["label"] = "모의"
        r["source"] = r["source"].split(" · 시작일")[0] + f" · 시작일 {fact_date} ({source})"
        self.history.append((None, f"{r['agency']} {r['item']} '{r['value']}' 시작일 {old or '모름'} → {fact_date} ({source}, 확인 {who})"))

    def add_claim_row(self, agency, item, value, fact_date, known, source, known_basis):
        """원본 날짜가 있는 기록은 그대로 두고, 회신이 말한 더 이른/다른 시작일을 별도 기록으로 더한다."""
        self.rows.append({
            "id": f"R:{agency}:{item}:{len(self.rows)}", "agency": agency, "item": item, "value": value,
            "fact_start": fact_date, "fact_end": None, "known": known, "source": source, "label": "모의",
            "corrected": False, "kind": "회신", "known_basis": known_basis, "start_hist": [],
        })
        self.history.append((known, f"{agency} {item} '{value}' {fact_date}부터 (회신 근거 기록 추가, 원본 기록은 그대로 · {source})"))

    def change(self, agency, item, value, fact_date, known, source, label="모의", known_basis="회사 기록 [모의]"):
        """변경: 그때는 맞았고 이제부터 달라짐. 옛 줄은 남기고 끝 날짜만 붙인다."""
        cur = self.current_row(agency, item)
        if cur is not None and cur["value"] == value:
            self.set_start(cur["id"], fact_date, source, known=known, known_basis=known_basis)
            return "시작일"
        if cur is not None:
            cur["fact_end"] = fact_date
        self.rows.append({
            "id": f"C:{agency}:{item}:{len(self.rows)}", "agency": agency, "item": item,
            "value": value, "fact_start": fact_date, "fact_end": None, "known": known,
            "source": source, "label": label, "corrected": False, "kind": "변경",
            "known_basis": known_basis, "start_hist": [],
        })
        self.history.append((known, f"{agency} {item} 변경 → '{value}' ({fact_date}부터, {source})"))
        return "변경"

    def correct_row(self, row_id, value, known, source, label="모의"):
        """정정(증빙 있을 때만): 그 기록 하나를 근거에서 뺀다. 고친 값은 그 기록의 기간에만 넣는다 (현재 기록은 그대로)."""
        r = self.row(row_id)
        r["corrected"] = True
        r["corrected_on"] = known
        if value:
            self.rows.append({
                "id": f"X:{r['agency']}:{r['item']}:{len(self.rows)}", "agency": r["agency"], "item": r["item"],
                "value": value, "fact_start": r["fact_start"], "fact_end": r["fact_end"], "known": known,
                "source": source, "label": label, "corrected": False, "kind": "정정",
                "known_basis": "회사 기록 [모의]", "start_hist": [],
            })
        period = f"{r['fact_start'] or '모름'}~{r['fact_end'] or '현재'}"
        self.history.append((known, f"{r['agency']} {r['item']} '{r['value']}'({period}) 정정 → '{value or '(값 없음)'}' ({source})"))

    def correct(self, agency, item, value, known, source, label="모의"):
        cur = self.current_row(agency, item)
        if cur is not None:
            self.correct_row(cur["id"], value, known, source, label)

    def row(self, row_id):
        return next((r for r in self.rows if r["id"] == row_id), None)

    def set_fact_start(self, row_id, fact_date, source):
        self.set_start(row_id, fact_date, source)

    def fill_fact_start(self, agency, item, fact_date, source):
        """사실 시점이 비어 있던 줄을 채운다 (예: 문여울 대납 '1월부터')."""
        n = 0
        for row in self.rows:
            if row["agency"] == agency and (item is None or row["item"] == item) and row["fact_start"] is None:
                row["fact_start"] = fact_date
                row["source"] += f" · 시작일 {fact_date} ({source})"
                n += 1
        if n:
            self.history.append((None, f"{agency} {item or ''} 사실 시점 {fact_date}로 채움 ({source})"))
        return n
