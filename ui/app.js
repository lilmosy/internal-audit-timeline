// 샘플코스메틱 장려금 controldeck 화면. 서버가 계산한 값(/api/view)을 그리기만 한다.
// 버튼 = 사건 하나 → POST /api/event → 서버가 다시 계산한 화면을 받는다.

const TABS = ["영업지원팀", "영업임원", "회계·자금", "내부감사", "과거 지급 재검토"];
const S = { v: null, tab: "영업지원팀", cycle: "2026-06", ext: true, open: {}, drafts: {}, fcls: "", fst: "" };

const $ = (s) => document.querySelector(s);
const esc = (x) => String(x ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const won = (n) => (n ?? 0).toLocaleString("ko-KR");

// ------------------------------------------------------------------ 서버
async function load() {
  const r = await fetch(`/api/view?ext=${S.ext ? 1 : 0}`);
  S.v = await r.json();
  render();
}
async function send(e) {
  document.body.classList.add("loading");
  if (["ai_draft", "reply"].includes(e.type)) busy(e.type === "ai_draft" ? "AI가 검토 의견 문장을 다듬는 중… (10~20초)" : "AI가 회신을 정해진 칸으로 판독하는 중… (10~20초)");
  try {
    const r = await fetch(`/api/event?ext=${S.ext ? 1 : 0}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(e) });
    const j = await r.json();
    if (!r.ok) { toast(j.detail || "처리할 수 없습니다"); return false; }
    S.v = j; render(); return true;
  } catch (err) { toast("서버 오류: " + err); return false; }
  finally { document.body.classList.remove("loading"); busy(null); }
}
async function reset() {
  if (!(await confirmBox("초기화", "사건 기록(state/events.json)을 비우고 7/1 아침으로 돌아갑니다. 원본 데이터는 그대로입니다."))) return;
  const r = await fetch(`/api/reset`, { method: "POST" });
  // 데이터뿐 아니라 화면 상태도 처음으로: 영업지원팀 탭 · 확장 켜짐 · 6월 회차 · 필터 전체
  Object.assign(S, { tab: "영업지원팀", ext: true, cycle: "2026-06", fcls: "", fst: "", open: {}, drafts: {} });
  S.v = await r.json(); render(); window.scrollTo(0, 0);
}
function busy(t) {
  let el = document.getElementById("busy");
  if (!t) { if (el) el.remove(); return; }
  if (!el) { el = document.createElement("div"); el.id = "busy"; el.className = "busy"; document.body.appendChild(el); }
  el.textContent = "⏳ " + t;
}
function toast(t) { const el = $("#toast"); el.textContent = t; el.classList.remove("hidden"); setTimeout(() => el.classList.add("hidden"), 3500); }

// ------------------------------------------------------------------ 모달
function modal(html, cls = "") { $("#modal-box").className = "modal-box " + cls; $("#modal-box").innerHTML = relabel(html); $("#modal").classList.remove("hidden"); }
function closeModal() { $("#modal").classList.add("hidden"); }
function ask(title, opts = {}) {
  return new Promise((res) => {
    const inner = `${opts.note ? `<p class="muted">${opts.note}</p>` : ""}
      ${(opts.fields || []).length ? fieldTable(opts.fields) : ""}
      ${(opts.chips || []).length ? `<div class="chips">${opts.chips.map((c, i) => `<button class="small chip" data-i="${i}">${esc(c)}</button>`).join("")}</div>` : ""}
      ${opts.doc ? `<label>본문</label>` : ""}<textarea id="ask-t" placeholder="${esc(opts.ph || "사유 (필수)")}">${esc(opts.value || "")}</textarea>`;
    const head = `<h3>${title.startsWith("[모의] ") ? lb("모의") + esc(title.slice(5)) : esc(title)}</h3>`;
    modal(`${opts.doc ? `<div class="doc paper"><div class="doc-top"><div><div class="doc-title">${esc(opts.doc)}</div><div class="doc-sub">${esc(title)}</div></div></div>${inner}</div>` : head + inner}
      <div class="row end" style="margin-top:10px"><button id="ask-c">취소</button><button class="primary" id="ask-o">${esc(opts.ok || "확인")}</button></div>`, opts.doc ? "paperbox" : "");
    const ta = $("#ask-t");
    autosize();
    document.querySelectorAll("#modal-box .chip").forEach((b) => { b.onclick = () => { const c = opts.chips[+b.dataset.i]; ta.value = ta.value.trim() ? ta.value.trim() + " / " + c : c; ta.dispatchEvent(new Event("input")); ta.focus(); }; });
    $("#ask-c").onclick = () => { closeModal(); res(null); };
    $("#ask-o").onclick = () => {
      const t = ta.value.trim();
      if (!t && opts.required !== false) { toast("내용을 적어 주세요 (필수)"); return; }
      closeModal(); res(t);
    };
  });
}
function confirmBox(title, note) {
  return new Promise((res) => {
    modal(`<h3>${esc(title)}</h3><p>${note}</p><div class="row end"><button id="cf-c">취소</button><button class="primary" id="cf-o">확인</button></div>`);
    $("#cf-c").onclick = () => { closeModal(); res(false); };
    $("#cf-o").onclick = () => { closeModal(); res(true); };
  });
}

// ------------------------------------------------------------------ 공통 조각
const CLS = (c) => `<span class="pill cls-${esc((c || "").slice(0, 2))}">${esc(c)}</span>`;
const pillSt = (s) => {
  const cls = ["대사 완료", "지급 완료"].includes(s) ? "ok" : ["반려", "지급 반려"].includes(s) ? "bad" : ["상신 필요", "임원 결재 대기", "소명 대기", "회신 판독 대기", "계좌 변경 확인 중", "회계 확인 대기", "조건 확인 중"].includes(s) ? "warn" : "st";
  return `<span class="pill ${cls}">${esc(s)}</span>`;
};
const tagFor = (lab) => lab.includes("가정") ? `<span class="tag assume">[${esc(lab)}]</span>` : lab.includes("모의") ? `<span class="tag mock">[모의]</span>` : "";
const histTxt = (s) => String(s || "").replace(/🔒\s?/g, "").replace(/\s?PAY-\d+/g, "").replace(/\s?\[가정\s?A?\d\]/g, "").replace(/\(수취계좌 /g, "(");
const hist = (h) => `<div class="hist">${(h || []).map((x) => `<div>${esc(x.date)} ${esc(histTxt(x.text))}</div>`).join("")}</div>`;
const BASIS_TXT = { A1: "가정1만으로 판정", 원본: "원본 기록으로도 확인", 회신: "회신으로 확인", 모의: "모의 입력으로 판정" };
const basisPill = (x) => x.basis ? `<span class="muted" style="font-size:12px">${esc(BASIS_TXT[x.basis] || x.basis_txt)}</span>` : "";
const basisLine = (bc) => (bc && bc.length) ? `<div class="muted" style="font-size:12px">근거 수준: ${bc.map((b) => `${esc(BASIS_TXT[b.basis] || b.label)} ${b.n}건`).join(" · ")}</div>` : "";
function toggle(key) { S.open[key] = !S.open[key]; render(); }
const isOpen = (k) => !!S.open[k];

function evidenceBox(ev, title = "근거 카드 (겹친 항목)") {
  if (!ev || !ev.length) return "";
  return `<details><summary>${title}</summary><div class="box">${ev.map((x) => `
    <div><b>${esc(x.pair)}</b> <span class="muted">연결 성립(${esc(x.together)}가 함께 같아진 때): 관계 시작 ${esc(x.fact)} · 회사가 안 날 ${esc(x.known)}</span></div>
    <table><tr><th>항목</th><th>같은 값</th><th>사실 시점</th><th>인지 시점</th><th>출처</th></tr>
    ${x.items.map((i) => `<tr><td>${esc(i.item)}</td><td>${esc(i.value)}</td><td>${esc(i.fact_txt)}</td><td>${esc(i.known_txt)}</td>
      <td class="muted">${srcLinks(i.sources)} ${i.labels.map(tagFor).join("")}</td></tr>`).join("")}</table>`).join("")}</div></details>`;
}

// 회신 원문을 문장으로 나누고, AI가 인용한 문장에 줄 번호를 붙여 표시한다.
// 인용이 원문과 글자 하나까지 같지 않아도 (AI가 줄여 쓴 경우) 단어가 절반 이상 겹치는 문장을 찾는다.
function splitSentences(text) {
  return (text || "").split(/(?<=[.!?。])\s+|\n+/).map((s) => s.trim()).filter(Boolean);
}
function quoteHits(sentences, quote) {
  const words = (s) => s.replace(/[()'"‘’“”.,·]/g, " ").split(/\s+/).filter((w) => w.length > 1);
  const q = new Set(words(quote || ""));
  if (!q.size) return [];
  const score = sentences.map((s) => { const w = words(s); return w.length ? w.filter((x) => q.has(x)).length / w.length : 0; });
  let hit = score.map((v, i) => (v >= 0.5 ? i : -1)).filter((i) => i >= 0);
  for (const piece of splitSentences(quote).map((p) => p.replace(/[.!?。]$/, ""))) {   // 인용 문장이 원문 문장 안에 그대로 있으면 그 문장
    const i = sentences.findIndex((s) => piece.length > 4 && s.includes(piece));
    if (i >= 0 && !hit.includes(i)) hit.push(i);
  }
  hit.sort((a, b) => a - b);
  if (!hit.length) { const best = Math.max(...score); if (best >= 0.3) hit = [score.indexOf(best)]; }
  return hit;
}
// 소명 회신 판독: 요약 → 항목별 쟁점 표 → (원문은 접어서). AI는 쟁점만 뽑고, 반영은 영업지원팀
function replyCard(rp, actions = "", opt = {}) {
  const x = rp.ext || {};
  const changes = rp.changes || [];
  const ai = rp.ai || {};
  const att = rp.attachments || [];
  const k = "rpo-" + rp.id;
  const conflict = changes.some((c) => (c.earlier || []).length || (c.plan && /^번복/.test(c.plan.text)));
  const DEC = { "반영": "기록에 반영", "수정 후 반영": "고쳐서 반영", "반영 안 함": "반영 안 함" };
  const dec = rp.decision ? `<span class="pill ${rp.decision === "반영 안 함" ? "bad" : "ok"}">영업지원팀 ${esc(DEC[rp.decision] || rp.decision)}</span>` : `<span class="pill warn">반영 여부 결정 대기</span>`;
  const from = (opt.agencies || []).map((a) => `${agName(a)} (${a})`).join(", ");
  const raw = isOpen(k) ? `<div class="mailraw">${fieldTable([["보낸 곳", esc(from || "대리점")], ["받는 곳", "샘플코스메틱 영업지원팀"], ["받은 날", esc(rp.date)], ["첨부", esc(att.join(", ") || "없음")]])}
      <div class="mailbody">${splitSentences(rp.text).map(esc).join("<br>")}</div></div>` : "";
  const KIND = { "변경": "그날부터 값이 바뀜 · 이전 기록은 남음", "정정": "원래 기록이 틀림 · 증빙이 있어야 근거에서 뺌", "없음": "기록 값은 그대로 · 날짜·사유만 확인" };
  const kv = (k, v) => `<div class="evrow"><span class="k">${k}</span><span>${v}</span></div>`;
  const rows = changes.map((c, i) => `<div class="fl">${changes.length > 1 ? `<div class="flh">${i + 1} / ${changes.length}</div>` : ""}
      ${kv("변경 · 정정", `<b>${esc(c.change)}</b>${c.change === "정정" && !x.evidence_ok ? ` ${lb("주장")}` : ""} <span class="muted">${esc(KIND[c.change] || "")}</span>`)}
      ${kv("대리점", `${esc(agName(c.agency))} ${esc(c.agency)}`)}
      ${kv("항목", esc(c.item || "-"))}
      ${kv(c.new_value && c.new_value !== c.target_value ? "바꿀 값" : "값", `${c.target_value ? `'${esc(c.target_value)}'` : "-"}${c.new_value && c.new_value !== c.target_value ? ` → '${esc(c.new_value)}'` : ""}`)}
      ${kv("관련자 사실 시점", esc(c.fact_txt))}
      ${kv("회사 인지 시점", `${esc(c.known_txt)}${/없음/.test(c.known_txt || "") ? "" : ` <span class="muted">(대리점 주장)</span>`}`)}
      ${kv("근거 문장", c.quote ? `<span class="q">“${esc(c.quote)}”</span>` : `<span class="muted">-</span>`)}
      ${(c.earlier || []).map((o) => kv("앞선 회신", `<span class="bad-t">${esc(o.date)} '${esc(o.change)}' · 관계 시작 ${esc(o.fact_txt)} 와 다름</span>`)).join("")}
      ${c.plan ? kv(c.plan.ok ? "반영하면" : "주의", esc(c.plan.text)) : ""}</div>`).join("");
  return `<div class="reply3">
    <div class="rhead">${lb("모의")}<b class="rt">${esc(rp.date)} 대리점 소명 회신</b><span class="muted">이메일 회신 · 첨부 ${att.length}개</span><span class="sp"></span>${dec}
      <a class="chev" onclick="toggle('${k}')">${isOpen(k) ? "회신 원문 접기" : "회신 원문"}</a></div>
    ${raw}
    <div class="aibox">
      <div class="aih">${ai.source === "claude" ? lb("AI 추출") : lb("모의") + `<span class="muted">AI 대체 응답</span>`}<b>회신 판독</b><span class="muted">회신 문장을 정해진 칸으로 읽음 · 기록은 바꾸지 않음</span></div>
      <div class="sum">${esc(x.summary || "")}</div>
      ${conflict ? `<div class="conflict">앞선 회신과 다른 내용이 있습니다. 자동으로 덮어쓰지 않습니다.</div>` : ""}
      ${rows || `<div class="fl muted">회신에서 바꿀 사실(값·날짜)을 찾지 못함</div>`}
      <div class="fl">
      <div class="evrow"><span class="k">첨부 증빙</span><span>${esc((x.evidence || []).join(", ") || "없음")}</span></div>
      <div class="evrow"><span class="k">증빙 충분</span><span>${x.evidence_ok ? "충분" : "<b>부족</b>"}</span></div>
      ${(x.missing || []).length ? `<div class="evrow"><span class="k">빠진 증빙</span><span>${x.missing.map(esc).join("<br>")}</span></div>` : ""}</div>
    </div>
    ${rp.effect ? `<div class="evrow res"><span class="k">반영 결과</span><span>${esc(rp.effect)}</span></div>` : ""}
    ${rp.decision && opt.next ? `<div class="nextline">${rp.decision === "반영 안 함" ? "반영 안 함 · 대리점 정보 기록 그대로" : "기록 반영 · 판정 다시 계산"} → ${esc(opt.next)}</div>` : ""}
    ${actions}
  </div>`;
}

// ------------------------------------------------------------------ 가정 (화면 번호. 설계 문서 A1~A9와 대응)
const ASSUME = [
  { n: 1, doc: "A1·A2", t: ["마스터 변경 이력이 없어, 출발점으로 1~5월에도 지금과 같은 값이었고 회사도 알 수 있었다고 보고 판정 (회사 책임을 가장 넓게).",
      "입금·신고·회신 등 새 정보가 오면 해당 항목을 바꾸고(이전 값은 이력으로) 다시 판정."],
    why: "원본 대리점 마스터(agencies.csv)는 지금 값 한 장뿐이고 변경 이력이 없음" },
  { n: 2, doc: "A3", t: ["관련자 판정의 계좌 비교에 마스터 정산계좌뿐 아니라 실제 입금에 쓴 계좌도 포함 (단, 입금계좌를 정산계좌로 보지는 않음)."],
    why: "회사 규정 (실제 입금계좌도 대조)" },
  { n: 3, doc: "A4", t: ["지급은 대리점 마스터에 등록된 정산계좌로 보냅니다."],
    why: "정산계좌는 대리점이 장려금을 받기로 회사에 공식 등록한 계좌이고, 원본 지급 파일(rebates.csv)에 지급계좌 칸이 없음" },
  { n: 4, doc: "A5", t: ["이전 지급이 매월 초 1회였으므로 6월분 지급일을 7/6(월)로 둠. 이월된 건은 다음 달 초 지급."],
    why: "원본 지급일 2/4 · 3/9 · 4/6 · 5/5 · 6/4" },
];
// 설계 문서 번호 → 화면 번호 (A6~A9는 화면 목록에서 뺌)
const A_MAP = { 1: "1", 2: "1", 3: "2", 4: "3", 5: "4" };
const relabel = (html) => html.replace(/가정\s?A([1-9])/g, (m, d) => A_MAP[d] ? `가정${A_MAP[d]}` : "가정")
  .replace(/회사가 안 날(['’]?)로/g, "회사 인지 시점$1으로").replace(/회사가 안 날/g, "회사 인지 시점")
  .replace(/관계 시작(?= ?(?:<b>|\d|-|→|원문|날짜|모름|\[|<\/))/g, "관련자 사실 시점");
const SOFT = ["주장", "가정", "모의", "합성", "AI"];
const lb = (k) => `<span class="lb ${SOFT.some((s) => k.startsWith(s)) ? "soft" : "fact"}">${esc(k)}</span>`;
const lbA = (n) => `<a class="lb soft" onclick="showAssumptions()" title="가정 전체 보기">가정${n}</a>`;
function showAssumptions() {
  modal(`<h3>가정 전체</h3><p class="muted">원본에 없어 정한 것. 과거 판정의 기준 시점은 지급일입니다 (원본에 승인일 없음).</p>
    <table><tr><th style="width:64px">번호</th><th>가정</th><th>이유</th></tr>
    ${ASSUME.map((a) => `<tr><td>${lb("가정" + a.n)}</td><td>${a.t.map(esc).join("<br>")}</td><td class="muted">${esc(a.why)}<br><small>설계 문서 ${esc(a.doc)}</small></td></tr>`).join("")}</table>
    <div class="row end"><button class="primary" onclick="closeModal()">닫기</button></div>`);
}

// ------------------------------------------------------------------ 머리 · 탭 · 정산 회차
function renderTop() {
  const v = S.v;
  $("#top").innerHTML = `<div class="in">
    <div class="brand"><span class="logo">S</span><span><b>SAMPLE GROUP</b><small>SAMPLE COSMETICS</small></span></div>
    <span class="sp"></span>
    <div class="when"><div class="d">오늘 ${esc(v.today_txt)}</div><div class="pd">${lbA(4)}6월분 지급일 ${esc(v.pay_date_txt)}</div></div>
    <button onclick="advance()" title="시연용: 시스템 날짜를 다음 영업일로">날짜 진행 ▶</button>
    <button class="mockbtn" onclick="mockInput()" title="회사가 요청하지 않았는데 들어오는 입금·신고를 시연용으로 대신 넣음">모의 입금·신고</button>
    <span class="demo">시연용 공용 화면 · 기록이 섞일 수 있으니 시작 전</span><button class="resetbtn" onclick="reset()">초기화</button></div>`;
  $("#hero").innerHTML = `<div class="in"><div class="eyebrow">관련 거래처와 판매장려금 지급</div>
    <div class="ht"><h1>장려금 처리실</h1><div class="subtitle">접수에서 지급까지 · 관계가 생긴 때와 회사가 안 때로 가르는 과거 지급 재검토</div></div></div>`;
  const pastOpen = isPastCycle();
  const tab = (t) => {
    const n = v.badges[t] || 0;
    const gray = t === "과거 지급 재검토";
    return `<button class="${S.tab === t && !pastOpen ? "on" : ""}" onclick="setTab('${t}')">${t}<span class="badge ${n ? (gray ? "gray" : "") : "zero"}" title="${gray ? "아직 처리 안 된 과거 지급 건수" : "이 부서가 할 일"}">${n}</span></button>`;
  };
  $("#tabs").innerHTML = `<div class="in">${TABS.slice(0, 4).map(tab).join("")}<span class="gap"></span>${tab("과거 지급 재검토")}</div>`;
  $("#side").innerHTML = `<div class="side-h">정산 회차</div>${v.support.cycles.map((c) => `
    <div class="cyc ${S.cycle === c.period ? "on" : ""}" onclick="openCycle('${c.period}')"><span>${esc(c.label)}</span><span class="sp"></span>
      <small>${c.review ? `<span class="rv">재검토 ${c.review}</span>` : esc(c.status)}</small></div>`).join("")}
    <div class="side-h sp2">원본 CSV</div>
    ${RAWS.map((r) => `<div class="srcf" onclick="openRawFile('${r.f}')" title="${esc(r.f)} · 읽기 전용"><span>${lb("원본")}${esc(r.t)} <em>${r.n}행</em></span><small>${esc(r.f.replace(".csv", ""))}</small></div>`).join("")}`;
  $("#notice").innerHTML = "";
  renderChange();
}
// 왼쪽 원본 데이터: 판단에 쓰는 원본 3개 (data/raw 사본, 원본 폴더는 건드리지 않음)
const RAWS = [{ f: "agencies.csv", t: "대리점 마스터", n: 50 }, { f: "rebates.csv", t: "판매장려금 지급", n: 240 }, { f: "collections.csv", t: "채권 회수 입금", n: 32 }];
async function openRawFile(name) {
  const r = await fetch(`/api/rawfile?name=${encodeURIComponent(name)}`);
  if (!r.ok) { toast("원본 파일을 열 수 없습니다"); return; }
  const x = await r.json();
  const body = (q) => x.rows.filter((row) => !q || row.join("|").includes(q)).map((row) => `<tr>${row.map((v) => `<td>${esc(v)}</td>`).join("")}</tr>`).join("");
  modal(`<h3>${lb("원본")}${esc(x.file)}</h3><p class="muted" style="margin-top:-4px">${esc(x.origin)} · ${x.rows.length}행 · 파이프(|) 구분 · 읽기 전용</p>
    <input id="rf-q" placeholder="찾기 (예: D-011, RB-00054, 412-27)">
    <div class="rawwrap"><table class="raw"><thead><tr>${x.header.map((h) => `<th>${esc(h)}</th>`).join("")}</tr></thead><tbody id="rf-b">${body("")}</tbody></table></div>
    <div class="row end" style="margin-top:10px"><button class="primary" onclick="closeModal()">닫기</button></div>`, "wide");
  $("#rf-q").oninput = (ev) => { $("#rf-b").innerHTML = body(ev.target.value.trim()); };
}
function isPastCycle() { const c = S.v.support.cycles.find((x) => x.period === S.cycle); return !!(c && c.readonly); }
function openCycle(p) { S.cycle = p; if (!isPastCycle() && S.tab !== "영업지원팀") S.tab = "영업지원팀"; render(); window.scrollTo(0, 0); }
// 정보가 바뀌는 사건(입금·신고·회신 반영·회사 기록 확인·그룹 해제) 때만 변경 카드
const INFO_EVENTS = ["deposit", "master_change", "reply_decision", "known_confirm", "group_release"];
function renderChange() {
  const c = S.v.change;
  const show = c && INFO_EVENTS.includes(c.type) && !(c.type === "reply_decision" && c.decision === "반영 안 함") && S.dismissed !== c.n && !isPastCycle();
  if (!show) { $("#change").innerHTML = ""; return; }
  const mock = ["deposit", "master_change"].includes(c.type);
  // 한 줄: 무엇이 들어와서 → 숫자가 어떻게 바뀌었나 (건별 줄·⚑ 상세는 [자세히])
  const short = c.lines.filter((l) => !/^RB-\d|^⚑|^REQ-|카드:/.test(l.text)).map((l) => l.text.replace(/^관련자 그룹 (새로 생김|바뀜|풀림): (관련자 그룹 )?/, "관련자 그룹 $1: ").replace(/^과거 지급 /, "과거 "));
  const open = isOpen("chg");
  $("#change").innerHTML = `<div class="chcard one"><div class="h">${mock ? lb("모의") : ""}<b>${esc(c.date)} ${esc(c.label.replace(" [모의]", ""))} 반영</b>
      <span class="arrow">→</span><span class="sum">${esc(short.join(" · "))}</span><span class="sp"></span>
      <a class="chev" onclick="toggle('chg')">${open ? "접기" : "자세히"}</a><a class="chev x" onclick="S.dismissed=${c.n};render()" title="닫기">✕</a></div>
    ${open ? `<div class="more">${c.detail ? `<div class="ln"><span class="muted">들어온 정보</span><span>${esc(c.detail)}</span></div>` : ""}
      ${c.effect ? `<div class="ln"><span class="muted">반영 결과</span><span>${esc(c.effect)}</span></div>` : ""}
      ${c.lines.map((l) => `<div class="ln"><span class="tabtag" ${l.tab ? `onclick="setTab('${l.tab}')"` : ""}>${esc(l.tab || "")}</span><span>${esc(l.text)}</span></div>`).join("")}</div>` : ""}</div>`;
}

// 출처 문구 → 원본 행 링크
function srcLinks(text) {
  return esc(text).replace(/(마스터 agencies \d+행|입금 DP-M?\d+|RB-\d{5})/g, (m) => `<a class="src" onclick="openSource('${m}')">${m}</a>`);
}
// 출처 문구를 파일별로 묶어 "[원본] 파일명 행…" 한 줄로
function srcFiles(text) {
  const t = text || "";
  const uniq = (a) => [...new Set(a)];
  const link = (ref, txt) => `<a onclick="openSource('${ref}')">${txt}</a>`;
  const master = uniq([...t.matchAll(/마스터 agencies (\d+)행/g)].map((m) => +m[1]));
  const dep = uniq([...t.matchAll(/입금 (DP-\d{5})/g)].map((m) => m[1]));
  const mock = uniq([...t.matchAll(/입금 (DP-M\d+)/g)].map((m) => m[1]));
  const rb = uniq([...t.matchAll(/RB-\d{5}/g)].map((m) => m[0]));
  const parts = [];
  if (master.length) parts.push(`${lb("원본")}agencies.csv ${master.map((n) => link(`마스터 agencies ${n}행`, `D-${String(n - 1).padStart(3, "0")}`)).join(" ")}`);
  if (dep.length) parts.push(`${lb("원본")}collections.csv ${dep.map((d) => link("입금 " + d, d)).join(" ")}`);
  if (rb.length) parts.push(`${lb("원본")}rebates.csv ${rb.map((r) => link(r, r)).join(" ")}`);
  if (mock.length) parts.push(`${lb("모의")}모의 입금 ${mock.map((d) => link("입금 " + d, d)).join(" ")}`);
  return `<span class="srcl">${parts.map((x) => `<span class="sline">${x}</span>`).join("")}</span>`;
}
async function openSource(ref) {
  const r = await fetch(`/api/source?ref=${encodeURIComponent(ref)}`);
  if (!r.ok) { toast("원본 행을 찾지 못했습니다"); return; }
  const x = await r.json();
  const mock = x.label === "모의";
  modal(`<h3>${lb(mock ? "모의" : "원본")}${esc(mock ? "모의 입력" : x.file.split("/").pop())}</h3>
    <p class="muted" style="margin-top:-4px">${esc(x.title)}</p>
    <table>${x.cols.map((c) => `<tr><th style="width:200px">${esc(c.k)}</th><td>${esc(c.v)}</td></tr>`).join("")}</table>
    <div class="row end"><button class="primary" onclick="closeModal()">닫기</button></div>`);
}
function setTab(t) { S.tab = t; S.cycle = "2026-06"; render(); window.scrollTo(0, 0); }
async function advance() { await send({ type: "advance" }); }

function render() {
  if (!S.v) return;
  renderTop();
  const m = $("#main");
  let h = "";
  if (isPastCycle()) h = renderPastCycle(S.v.support.cycles.find((c) => c.period === S.cycle));
  else if (S.tab === "영업지원팀") h = renderSupport();
  else if (S.tab === "영업임원") h = renderExec();
  else if (S.tab === "회계·자금") h = renderAcct();
  else if (S.tab === "내부감사") h = renderAudit();
  else if (S.tab === "과거 지급 재검토") h = renderPast();
  m.innerHTML = relabel(h);
  renderFoot();
  ["#notice", "#change", "#top"].forEach((s) => { $(s).innerHTML = relabel($(s).innerHTML); });
}

function renderFoot() {
  const v = S.v;
  const rec = v.n_events ? `<details class="rec"><summary>처리 이력 · ${v.log.length}건</summary>
    <table><tr><th>날짜</th><th>누가</th><th>무엇</th></tr>${v.log.map((l) => `<tr><td>${esc(l.date)}</td><td>${esc(l.who)}</td><td>${esc(l.text)}</td></tr>`).join("")}</table></details>` : "";
  $("#foot").innerHTML = relabel(`<div class="legend">
    <div class="row lg"><span class="k k2">자료</span>
      <span>${lb("원본")}원본 사실 (옆은 출처 파일)</span><span>${lb("계산")}시스템 계산</span><span>${lb("주장")}증빙 없이 대리점이 말한 것 (회사 기록 확인 전)</span>
      <span>${lbA("")}원본에 없어 정한 것 (누르면 전체)</span><span>${lb("모의")}시연용 합성 입력</span><span>${lb("AI 추출")}사람 확인 전 AI 값</span></div>
    <div class="row lg"><span class="k">구현</span>
      <span><span class="impl">실제 작동</span>표시 없음</span><span><span class="impl">모의 처리</span>회사 밖 회신·입금을 대신 넣음</span><span><span class="impl">설계 단계</span>화면에 없음 (설명서)</span></div>
    <div class="row"><span class="k"></span><a class="allas" onclick="showAssumptions()">가정 전체 보기 (원본에 없어 정한 것 4개)</a></div></div>${rec}`);
}

// ------------------------------------------------------------------ 영업지원팀
function renderSupport() {
  const sp = S.v.support;
  if (!sp.intake_done) return `${kpiRow()}<div class="card hl"><h3>정산 요청 도착</h3>
      <div style="font-size:16px;font-weight:600;margin:6px 0 2px">6월분 40건 · 45,179,885원</div>
      <div class="srcl">${lb("원본")}rebates.csv</div>
      <p class="muted" style="margin:12px 0">접수하면 관련자를 찾아 합산 한도를 검사합니다.</p>
      <button class="primary" onclick="send({type:'intake'})">접수하기</button></div>`;
  return renderSupportCurrent();
}

function kpiRow() {
  const k = S.v.support.kpi;
  const done = S.v.support.intake_done;
  const num = (n) => done ? `${n}<small>건</small>` : "–";
  return `<div class="kpis">
    <div class="kpi"><div class="k">6월 정산 요청</div><b>${done ? k.total : 40}<small>건</small></b><div class="s">${done ? esc(k.total_txt) : "45,179,885"}원</div></div>
    <div class="kpi"><div class="k">전결</div><b>${num(k.team.n)}</b><div class="s">월 200만 원 이하 · 영업지원팀 승인</div></div>
    <div class="kpi"><div class="k">임원 결재</div><b>${num(k.exec.n)}</b><div class="s">월 200만 원 초과 · 영업임원 승인</div></div>
    <span class="div"></span>
    <div class="kpi past" onclick="setTab('과거 지급 재검토')" title="과거 지급 재검토로"><div class="k">과거 재검토</div><b>${num(k.past.n)}</b>
      <div class="s">1~5월 전결 지급 · 오늘 기준 재계산</div>${done ? `<div class="s">${esc(k.past.sum_txt)}원</div>` : ""}</div>
  </div>`;
}

// 단계 막대: 묶음(관련자 그룹 · 전결 목록)마다 하나
// 지금 단계 칩 위에 담당 부서 꼬리표: 지금 보는 탭의 부서면 ● 초록, 다른 부서면 🔒 회색. 단계가 바뀌면 꼬리표도 따라감
function stepper(steps, stage, owner) {
  const m = /^([^(]+?)\s*(?:\((.+)\))?$/.exec(stage.owner || owner || "");
  const dept = m ? m[1] : "", wait = m ? m[2] : "";
  const mine = dept && dept === S.tab;
  const tag = dept ? `<span class="own ${mine ? "mine" : ""}" title="담당 부서">${mine ? "●" : "🔒"} ${esc(dept)}${wait ? `<small> · ${esc(wait)}</small>` : ""}</span>` : "";
  return `<div class="stepper">${steps.map((n, i) => {
    const cls = stage.end && i === stage.i ? "end" : i < stage.i ? "done" : i === stage.i ? "now" : "";
    const name = stage.end && i === stage.i ? stage.end : (i === stage.i && stage.label) ? stage.label : n;
    const chip = `<span class="s ${cls}">${esc(name)}</span>`;
    return `${i ? `<span class="ln ${i <= stage.i ? "done" : ""}"></span>` : ""}${cls === "now" || cls === "end" ? `<span class="stw">${chip}${cls === "now" ? tag : ""}</span>` : chip}`;
  }).join("")}</div>`;
}
// 지급 단계: 지급일 전에는 '지급 예정 (7/6)', 지급일이 되면 '지급'. 대사가 끝나면 '마감' 단계 (영업지원팀이 회차 마감)
function payStage(items, iPay) {
  const carry = items.some((x) => x.carry);
  if (S.v.acct.can_execute && !carry) return { i: iPay, label: "지급", owner: "회계·자금" };
  const when = carry ? "8월 초" : S.v.pay_date_txt;
  return { i: iPay, label: `지급 예정 · ${when}`, owner: `회계·자금 (${when} 지급일 대기)` };
}
function endStage(items, iEnd) {
  if (S.v.cycle_status === "지급 마감" && items.every((x) => !x.carry)) return { i: iEnd + 1 };
  return { i: iEnd, owner: "영업지원팀 (정산·소명 기록 보관)" };
}
// 담당 부서 (항상 부서 이름. 밖의 회신을 기다리면 괄호로)
function ownerOf(items) {
  const st = new Set(items.map((x) => x.status));
  const has = (...a) => a.some((s) => st.has(s));
  if (has("상신 필요", "회신 판독 대기", "계좌 변경 확인 중", "전결 가능")) return "영업지원팀";
  if (has("소명 대기")) return "영업지원팀 (대리점 회신 대기)";
  if (has("임원 결재 대기")) return "영업임원";
  if (has("지급 반려")) return "회계·자금 (은행 반려 · 계좌 확인)";
  if (has("수취계좌 확인 중")) return "회계·자금 (대리점 계좌 확인 대기)";
  if (has("은행 회신 대기")) return "회계·자금 (은행 회신 대기)";
  if (has("지급 예정", "지급 완료", "대사 차이")) return "회계·자금";
  return "";
}
const GSTEPS = ["접수", "검사", "상신", "임원 결재", "지급", "대사", "마감"];
function groupStage(items) {
  const st = new Set(items.map((x) => x.status));
  if ([...st].every((s) => s === "반려")) return { i: 3, end: "반려 (지급 안 함)" };
  if (st.has("상신 필요")) return { i: 2 };
  if (["임원 결재 대기", "소명 대기", "회신 판독 대기"].some((s) => st.has(s))) return { i: 3 };
  if ([...st].every((s) => ["대사 완료", "반려"].includes(s))) return endStage(items, 6);
  if (["은행 회신 대기", "지급 완료", "대사 차이"].some((s) => st.has(s))) return { i: 5 };
  if ([...st].every((s) => ["지급 예정", "반려"].includes(s))) return payStage(items, 4);
  return { i: 4 };
}
const TSTEPS = ["접수", "검사", "전결 승인", "지급", "대사", "마감"];
function teamStage(items) {
  const st = new Set(items.map((x) => x.status));
  if (st.has("전결 가능")) return { i: 2 };
  if ([...st].every((s) => ["대사 완료", "반려"].includes(s))) return endStage(items, 5);
  if (["은행 회신 대기", "지급 완료", "대사 차이"].some((s) => st.has(s))) return { i: 4 };
  if ([...st].every((s) => ["지급 예정", "반려"].includes(s))) return payStage(items, 3);
  return { i: 3 };
}
const stbar = (steps, stage, owner) => `<div class="stbar">${stepper(steps, stage, owner)}</div>`;
const ITEM_ORDER = ["대표자", "주소", "정산계좌", "입금계좌"];
function itemKind(i) { return i.item !== "계좌" ? i.item : (/입금/.test(i.sources) ? "입금계좌" : "정산계좌"); }
const ordered = (items) => [...items].sort((a, b) => ITEM_ORDER.indexOf(itemKind(a)) - ITEM_ORDER.indexOf(itemKind(b)));
const depIds = (txt) => [...new Set([...(txt || "").matchAll(/DP-M?\d+(?: \(\d{4}-(\d\d)-(\d\d)\))?/g)].map((m) => m[0]))];
const shortDep = (s) => s.replace(/ \(\d{4}-(\d\d)-(\d\d)\)/, (_, mm, dd) => ` ${+mm}/${+dd}`);
// 묶인 이유: 마스터만으로 2개 이상 일치한 쌍(기본 규칙) + 입금계좌 일치(가정2)를 따로
const entRow = (x, extra = "") => `<div class="ent"><span><span class="nm">${esc(x.agency)} ${esc(x.name)}</span><span class="id"><a onclick="openSource('${x.rb}')">${esc(x.rb)}</a></span></span>
  <span class="amt">${esc(x.amount_txt)}원</span><span class="stc">${pillSt(x.status)}${extra}</span></div>`;

// 이 대리점들이 든 과거 재검토 묶음
const pastGroupsFor = (ids) => (S.v.pastview.groups || []).filter((p) => p.members.some((m) => ids.includes(m)));
function pastTodo(pgs) {
  return { req: pgs.filter((p) => p.active.some((x) => x.can_request)), prov: pgs.flatMap((p) => p.provisional ? p.provisional.rows : []) };
}
// 과거 지급 줄 (그룹 카드 안): 평소 접힘, 영업지원팀이 할 일(시점 미확인 소명 · 회사 기록 확인)이 있으면 배지
function pastLine(key, ids, past) {
  if (!past.n) return "";
  const k = "gp-" + key;
  return `<div class="gsec">과거 지급</div><div class="rel"><span>1~5월 이미 지급 · ${esc(past.range)} ${past.n}건</span>
    <span class="its">${Object.entries(past.cls).map(([c, m]) => CLS(c) + " " + m).join(" ")} <a class="chev" onclick="toggle('${k}')">${isOpen(k) ? "접기" : "펼치기"}</a></span></div>`;
}
function pastBlock(key, ids, lone = false) {
  if (!isOpen("gp-" + key)) return "";
  const pgs = pastGroupsFor(ids), items = pgs.flatMap((p) => p.items), td = pastTodo(pgs);
  if (!items.length) return "";
  return `<div class="gpast"><div class="row"><b>과거 지급 · 1~5월 이미 지급된 건</b><span class="muted">결정은 영업임원(사후 판명) · 내부감사(통제 미비 의심)가 합니다. 영업지원팀은 소명과 기록 반영만.</span></div>
    <div class="ent-box">${pastTable(items)}</div>
    ${td.req.map((p) => `<div class="row end"><span class="muted">시점 미확인 ${p.active.filter((x) => x.can_request).length}건 · 관계가 언제 시작됐는지 몰라 분류가 갈림${lone ? "" : " · 상신서 참고에 적혀, 임원 소명 요청 때 관계 시작 시점을 같이 묻습니다"}</span>${lone ? `<button onclick="pastExplain('${p.key}')">소명 요청 (시점 미확인)</button>` : ""}</div>`).join("")}</div>`;
}
const closedStamp = () => { const l = [...S.v.log].reverse().find((x) => x.text.includes("회차 마감")); return `<span class="stamp">마감${l ? " " + esc(l.date) : ""}</span>`; };
const isClosed = (items) => S.v.cycle_status === "지급 마감" && items.every((x) => !x.carry);
function groupCard(g) {
  const ids = g.members.map((m) => m.id);
  const soms = S.v.support.soms.filter((s) => s.agencies.length === ids.length && ids.every((a) => s.agencies.includes(a)));
  const closed = isClosed(g.items);
  return `<div class="card gcard ${g.over ? "route-exec" : ""} ${closed ? "closed" : ""} ${justChanged(ids) ? "fresh" : ""}">
    <div class="ghead"><h3>관련자 그룹 ${esc(ids.join(" · "))}</h3>${justChanged(ids) ? `<span class="newmark">방금 바뀜</span>` : ""}${closed ? closedStamp() : ""}<span class="sp"></span><span class="amt">6월 ${g.items.length}건 · <b>${esc(g.sum_txt)}원</b></span></div>
    ${stbar(GSTEPS, groupStage(g.items), ownerOf(g.items))}
    <div class="gbody">
      <div class="ent-box">${g.items.map((x) => entRow(x)).join("")}</div>
      <div class="reason">
        <div class="gsec">관련자 판정</div>${relLines(g.evidence)}
        <div class="gsec">합산</div>
        <div class="rel"><span>${lb("계산")}6월 합산 <b>${esc(g.sum_txt)}원</b> ${g.over ? "&gt;" : "≤"} 2,000,000원</span><span class="need">${g.over ? "임원 결재 필요" : "전결 가능"}</span></div>
        ${pastLine(g.key, ids, g.past)}
      </div>
    </div>
    ${pastBlock(g.key, ids)}
    ${soms.map((s) => somBlock(s)).join("")}
    ${g.sang ? `<div class="gfoot row end"><span class="muted">상신서는 시스템이 계산값으로 작성합니다</span><button class="primary" onclick="openSang('${g.key}')">상신서 작성</button></div>` : ""}
  </div>`;
}
function sangBlock(key) {
  const g = S.v.support.sang.find((x) => x.key === key);
  if (!g) return "";
  // 검토 의견은 시스템 양식(계산값)이 기본. AI는 [AI 다듬기]를 눌렀을 때만 문장을 다듬는 보조 기능
  const d = S.drafts[g.key] || (g.draft ? { text: g.draft.text, source: g.draft.source } : { text: g.facts.template, source: "시스템 양식" });
  return `${memoDoc(g.facts, g.evidence, d.text, { editable: true, key: g.key, source: d.source, sign: { draft: "작성 중" } })}
    <div class="row end" style="margin-top:12px">
      <button onclick="closeModal()">닫기</button>
      <button onclick="draft('${g.key}')">AI 다듬기 (선택)</button>
      <button class="primary" onclick="submitGroup('${g.key}')">상신</button></div>`;
}
// 상신서는 [상신서 작성]을 누르면 문서로 뜸
function openSang(key) { S.sangOpen = key; modal(sangBlock(key), "paperbox"); autosize(); }
// 마지막 정보 변경(입금·신고·회신 반영)에 이 그룹 대리점이 나오면 '방금 바뀜'
function justChanged(ids) {
  const c = S.v.change;
  if (!c || !INFO_EVENTS.includes(c.type) || S.dismissed === c.n) return false;
  const txt = c.lines.map((l) => l.text).join(" ") + " " + (c.detail || "");
  return c.lines.some((l) => /관련자 그룹/.test(l.text)) && ids.some((a) => txt.includes(a));
}
function teamCard() {
  const sp = S.v.support;
  const inGroup = new Set(sp.groups.flatMap((g) => g.members.map((m) => m.id)));
  const items = sp.all.filter((x) => !x.req && x.status !== "상신 필요" && !inGroup.has(x.agency));
  if (!items.length) return "";
  const stg = teamStage(items), closed = isClosed(items);
  return `<div class="sect"><div class="sect-h"><h2>전결 ${items.length}건</h2><span class="muted">대리점별 월 200만 원 이하 · 영업지원팀 승인</span>${closed ? closedStamp() : ""}</div>
    <div class="card route-team ${closed ? "closed" : ""}">${stbar(TSTEPS, stg, ownerOf(items))}
      <div class="whyl"><div>${lb("계산")}관련자 없음 · 대리점별 월 200만 원 이하</div><div>${lb("원본")}rebates.csv</div></div>
      <div class="ent-box ents">${items.map((x) => entRow(x, x.status === "전결 가능" ? ` <button class="small danger" onclick="rejectItem('${x.rb}')">반려</button>` : x.carry ? ` <span class="pill warn">이월</span>` : "")).join("")}</div>
      ${sp.jeon.length ? `<div class="row end cfoot"><button class="primary" onclick="approveBatch()">${sp.jeon.length}건 전결 승인</button></div>` : ""}
    </div></div>`;
}
function groupSection() {
  const gs = S.v.support.groups;
  if (!gs.length) return "";
  const n = gs.reduce((s, g) => s + g.items.length, 0);
  const over = gs.every((g) => g.over);
  return `<div class="sect"><div class="sect-h"><h2>${over ? "임원 결재" : "관련자 그룹"} ${n}건</h2><span class="muted">${over ? "관련자 그룹 합산 월 200만 원 초과 · 영업임원 승인" : "관련자 합산으로 결재 경로를 정함"} · ${gs.length}개 그룹</span></div>
    ${[...gs].sort((a, b) => justChanged(b.members.map((m) => m.id)) - justChanged(a.members.map((m) => m.id))).map(groupCard).join("")}</div>`;
}

function renderPastCycle(c) {
  const open = c.rows.filter((x) => x.review).length, done = c.rows.filter((x) => x.review_cls && !x.review).length;
  return `<div class="card"><h3>${esc(c.label)} 정산 회차 <span class="sub">지급 마감 · 읽기 전용 (끝난 기록, 다시 승인하지 않음)</span></h3>
    <p class="muted">${open ? `재검토 처리 대기 ${open}건 · 과거 지급 재검토에서 처리합니다.` : done ? `재검토 ${done}건 모두 처리됨.` : "관련자 기준 재검토 대상 없음"}
      <span class="srcl" style="margin-left:6px">${lb("원본")}rebates.csv</span></p>
    <table><tr><th>장려금</th><th>대리점</th><th class="num">금액</th><th>상태</th><th>승인자</th><th>지급일</th><th>재검토</th></tr>
    ${c.rows.map((x) => `<tr><td><a class="src" onclick="openSource('${x.rb}')">${esc(x.rb)}</a></td><td>${esc(x.agency)} ${esc(x.name)}</td><td class="num">${esc(x.amount_txt)}</td><td>${esc(x.status)}</td>
      <td>${esc(x.approver)}</td><td>${esc(x.pay_date)}</td><td>${x.review_cls ? `${CLS(x.review_cls)} <span class="muted" style="font-size:12px">${esc(x.review_status)}</span>` : ""}</td></tr>`).join("")}</table></div>`;
}

function closeBar() {
  const c = S.v.support.close;
  return `<div class="statusbar"><span class="k">6월 회차 마감</span>
    <span>대사 완료 <b>${c["대사 완료"]}</b></span><span>반려 <b>${c["반려"]}</b></span><span>이월 <b>${c["이월"]}</b></span><span>진행 중 <b>${c["진행 중"]}</b></span>
    ${c.recheck ? `<span class="pill bad">은행 재확인 미해결 ${c.recheck}</span>` : ""}<span class="sp"></span>
    ${S.v.cycle_status === "지급 마감" ? `<span class="pill ok">마감 완료</span>` : `<button class="small ${c.can_close ? "primary" : ""}" ${c.can_close ? "" : "disabled"} onclick="closeCycle()">6월 정산 마감 · 기록 보관</button>`}</div>`;
}
function renderSupportCurrent() {
  const sp = S.v.support;
  let h = kpiRow() + closeBar() + groupSection() + teamCard();
  // 이번 회차 그룹 카드에 없는 과거 지급 일 (6월분이 없는 그룹의 시점 미확인 소명 등)
  const keys = new Set(sp.groups.map((g) => g.members.map((m) => m.id).join()));
  const inCard = new Set(sp.groups.flatMap((g) => g.members.map((m) => m.id)));
  const other = sp.soms.filter((s) => !keys.has(s.agencies.join()));
  const lonePast = (S.v.pastview.groups || []).filter((p) => !p.members.some((m) => inCard.has(m)) && (p.active.some((x) => x.can_request) || p.provisional));
  if (other.length || lonePast.length) h += `<div class="sect"><div class="sect-h"><span class="gtype">과거 지급</span><h2>소명 · 기록 확인</h2></div>
    ${lonePast.map((p) => { S.open["gp-" + p.key] = true; return `<div class="card gcard"><div class="ghead"><h3>관련자 그룹 ${esc(p.members.join(" · "))}</h3></div>${pastBlock(p.key, p.members, true)}</div>`; }).join("")}
    ${other.map((s) => `<div class="card"><h3>${esc(s.agencies.join(" · "))}</h3>${somBlock(s)}</div>`).join("")}</div>`;
  for (const x of sp.locked) {
    h += `<div class="card bad"><h3>${esc(x.agency)} ${esc(x.name)} · 계좌 변경 확인 중 <span class="sub">${esc(x.amount_txt)}원</span></h3>
      ${hist(x.history.slice(-2))}<p class="muted">옛 계좌나 확인 안 된 새 계좌로는 보내지 않습니다. 지급일까지 확인이 안 되면 이월.</p>
      <div class="row end"><button class="primary" onclick="accountConfirm('${x.rb}')">계좌 확인 증빙 반영</button></div></div>`;
  }
  h += `<details><summary>6월분 ${sp.all.length}건 전체 진행 현황</summary><table><tr><th>대리점</th><th class="num">금액</th><th>상태</th><th>차례</th><th>이월</th></tr>
    ${sp.all.map((x) => `<tr class="click" onclick="toggle('it-${x.rb}')"><td>${esc(x.agency)} ${esc(x.name)} <span class="muted" style="font-size:11px">${esc(x.rb)}</span></td><td class="num">${esc(x.amount_txt)}</td>
      <td>${pillSt(x.status)}</td><td class="muted">${esc(x.turn)}</td><td>${x.carry ? `<span class="pill warn">${esc(x.carry)}</span>` : ""}</td></tr>
      ${isOpen("it-" + x.rb) ? `<tr class="sub"><td colspan="5">${hist(x.history)}</td></tr>` : ""}`).join("")}</table></details>`;
  return h;
}

async function approveBatch() {
  const rbs = S.v.support.jeon.map((x) => x.rb);
  if (await confirmBox(`${rbs.length}건 전결 승인`, `영업지원팀 전결로 ${rbs.length}건을 승인합니다. 승인한 건은 회계·자금으로 넘어가 지급일(${esc(S.v.pay_date_txt)})에 지급됩니다.`)) send({ type: "approve_batch", rbs });
}
async function rejectItem(rb) { const t = await ask(`${rb} 반려 (지급 안 함, 끝)`, { chips: ["정산 요청 금액 오류", "중복 청구", "계약 해지·거래 중지 대리점", "실적 증빙 미제출"] }); if (t) send({ type: "reject_item", rb, reason: t }); }
async function draft(key) {
  const el = document.getElementById("memo-" + key);
  const base = el ? el.value : "";
  delete S.drafts[key];
  closeModal();
  const ok = await send({ type: "ai_draft", key, base });
  if (ok !== false) openSang(key);
}
async function submitGroup(key) {
  const g = S.v.support.sang.find((x) => x.key === key);
  const el = document.getElementById("memo-" + key);
  const memo = el ? el.value : "";
  closeModal();
  const d = S.drafts[key] || g.draft || {};
  const ok = await send({ type: "submit", rbs: g.rbs, memo, memo_source: (d.source || "") + (S.drafts[key] ? " · 영업지원팀 수정" : ""), facts: g.facts });
  if (ok) { delete S.drafts[key]; toast("영업임원에게 상신했습니다"); }
}
async function decide(id, decision) { await send({ type: "reply_decision", reply: id, decision }); }
async function editDecide(id) {
  const rp = S.v.support.soms.flatMap((s) => s.replies).find((r) => r.id === id);
  const ext = JSON.parse(JSON.stringify(rp.raw_extraction || { changes: [] }));
  if (!ext.changes.length) ext.changes.push({ change: "없음", agency: "", item: "", target_value: "", new_value: "", fact_date: null, known_date: null, quote: "" });
  const opts = rp.candidates.map((c) => `<option value="${esc(c.value)}">${esc(c.agency)} ${esc(c.item)} · ${esc(c.value)} (시작 ${esc(c.fact)})</option>`).join("");
  const form = (c, k) => `<div class="box"><b>${k + 1}번 사실</b>
    <div class="grid2">
      <div><label>사실 변화</label><select data-k="${k}" data-f="change">${["변경", "정정", "없음"].map((v) => `<option ${c.change === v ? "selected" : ""}>${v}</option>`).join("")}</select></div>
      <div><label>대리점</label><input data-k="${k}" data-f="agency" value="${esc(c.agency || "")}"></div>
      <div><label>항목</label><select data-k="${k}" data-f="item">${["", "대표자", "주소", "계좌"].map((v) => `<option ${c.item === v ? "selected" : ""}>${v}</option>`).join("")}</select></div>
      <div><label>대상 기록 값 (어느 계좌·주소인지)</label><input data-k="${k}" data-f="target_value" list="cand-list" value="${esc(c.target_value || "")}"></div>
      <div><label>새 값 (변경·정정일 때)</label><input data-k="${k}" data-f="new_value" value="${esc(c.new_value || "")}"></div>
      <div><label>관계 시작 (YYYY-MM-DD, 모르면 비움)</label><input data-k="${k}" data-f="fact_date" value="${esc(c.fact_date || "")}"></div>
      <div><label>회사에 알린 날</label><input data-k="${k}" data-f="known_date" value="${esc(c.known_date || "")}"></div>
    </div></div>`;
  modal(`<h3>${esc(id)} 수정 후 반영</h3><p class="muted">AI가 뽑은 값을 고친 뒤 반영합니다. 회신이 가리킨 기록 하나만 바뀝니다. 날짜를 모르면 비워 두세요 (시점 미확인 유지).</p>
    <datalist id="cand-list">${opts}</datalist>
    ${ext.changes.map(form).join("")}
    <label>증빙</label><select id="e-ok"><option value="1" ${ext.evidence_ok ? "selected" : ""}>충분</option><option value="0" ${ext.evidence_ok ? "" : "selected"}>부족</option></select>
    <div class="row end" style="margin-top:12px"><button onclick="closeModal()">취소</button><button class="primary" id="e-go">수정 후 반영</button></div>`);
  $("#e-go").onclick = () => {
    document.querySelectorAll("#modal-box [data-k]").forEach((el) => {
      const v = el.value.trim();
      ext.changes[+el.dataset.k][el.dataset.f] = (el.dataset.f.endsWith("_date") && !v) ? null : v;
    });
    ext.evidence_ok = $("#e-ok").value === "1";
    closeModal(); send({ type: "reply_decision", reply: id, decision: "수정 후 반영", extraction: ext });
  };
}
async function accountConfirm(rb) { const t = await ask(`${rb} 계좌 확인 증빙`, { ph: "예: 통장 사본, 계좌 명의 확인서", value: "통장 사본 (명의 일치)" }); if (t) send({ type: "account_confirm", rb, evidence: t }); }
async function closeCycle() { if (await confirmBox("6월 정산 마감 · 기록 보관", "회계·자금 대사가 끝나고 반려·이월까지 정리되었습니다. 6월분 정산·소명 기록을 보관하고 마감합니다. 이월된 건은 7월분 회차에서 계속 처리합니다.")) send({ type: "close_cycle" }); }

function replyInput(somId) {
  const s = S.v.support.soms.find((x) => x.id === somId);
  const p = s.preset || { text: "", attachments: [] };
  const has = (p.attachments || []).length > 0;
  modal(`<h3>${lb("모의")}대리점 소명 회신 (이메일)</h3>
    <p class="muted">회신 양식의 사유·경위는 대리점이 쓴 자유 문장입니다. 넣으면 AI가 정해진 칸(변경·정정 · 항목 · 사실 시점 · 인지 시점 · 증빙)으로 읽고, 반영 여부는 영업지원팀이 정합니다.</p>
    ${fieldTable([["보낸 곳", esc(s.agencies.map((a) => `${agName(a)} (${a})`).join(", "))], ["받는 곳", "샘플코스메틱 영업지원팀"], ["관련 요청", `${esc(s.sent)} ${esc(s.from)} 소명 요청`]])}
    ${demoBar()}
    <label>사유·경위 (회신 본문)</label><textarea id="rp-t" class="auto" data-demo="${esc(p.text)}" placeholder="${esc(p.text)}"></textarea>
    <label>첨부 증빙</label>
    <div class="row"><label class="rb"><input type="radio" name="att" value="1" ${has ? "checked" : ""}> 첨부 있음</label><label class="rb"><input type="radio" name="att" value="0" ${has ? "" : "checked"}> 첨부 없음</label></div>
    <input id="rp-a" data-demo="${esc((p.attachments || []).join(", "))}" placeholder="${esc((p.attachments || []).join(", ") || "첨부 파일 이름 (쉼표로 여러 개, 가상 파일)")}" ${has ? "" : "disabled"}>
    <div class="row end" style="margin-top:12px"><button onclick="closeModal()">취소</button><button class="primary" id="rp-go">회신 넣기</button></div>`);
  autosize(); demoFill();
  document.querySelectorAll('input[name="att"]').forEach((r) => (r.onchange = () => { $("#rp-a").disabled = r.value === "0" && r.checked; }));
  $("#rp-go").onclick = async () => {
    const text = $("#rp-t").value.trim();
    if (!text) { toast("회신 본문을 넣어 주세요 (빈 칸에서 Tab = 시연 값)"); return; }
    const on = document.querySelector('input[name="att"]:checked').value === "1";
    const attachments = on ? $("#rp-a").value.split(",").map((x) => x.trim()).filter(Boolean) : [];
    closeModal();
    await send({ type: "reply", som: somId, text, attachments });
  };
}
// 시연 값: 칸은 비워 두고 회색 예시로 보여 줌. 빈 칸에서 Tab 또는 [시연 값 채우기]로 채움
const demoBar = () => `<div class="demobar"><span class="muted">회색 글씨는 미리 준비한 시연 값입니다 · 빈 칸에서 Tab을 누르면 들어갑니다 (고칠 수 있음)</span><button class="small mockbtn" id="demo-fill" type="button">시연 값 채우기</button></div>`;
function demoFill() {
  const els = [...document.querySelectorAll("#modal-box [data-demo]")];
  const fill = (el) => { if (!el.value && el.dataset.demo && !el.disabled) { el.value = el.dataset.demo; el.dispatchEvent(new Event("input")); } };
  els.forEach((el) => el.addEventListener("keydown", (ev) => { if (ev.key === "Tab" && !el.value && el.dataset.demo) { ev.preventDefault(); fill(el); } }));
  const b = $("#demo-fill"); if (b) b.onclick = () => els.forEach(fill);
}

// ------------------------------------------------------------------ 영업임원
function renderExec() {
  const ex = S.v.exec;
  const waiting = ex.open.filter((r) => r.status === "임원 결재 대기").length;
  let h = `<div class="kpis ${ex.weak.length ? "four" : "three"}"><div class="kpi"><div class="k">결재 요청</div><b>${waiting}<small>건</small></b><div class="s">이번 회차 · 관련자 합산 초과</div></div>
    <div class="kpi"><div class="k">사후 결재</div><b>${ex.post.length}<small>건</small></b><div class="s">과거 지급 · 사후 판명</div></div>
    <div class="kpi"><div class="k">처리 완료</div><b>${ex.done.length + ex.post_done.length}<small>건</small></b><div class="s">승인 · 반려 · 사후 처리</div></div>
    ${ex.weak.length ? `<div class="kpi"><div class="k">그룹 판단 요청</div><b>${ex.weak.length}<small>건</small></b><div class="s">연결이 약해진 그룹</div></div>` : ""}</div>`;
  for (const w of ex.weak) {
    h += `<div class="card bad"><h3>그룹 판단 요청 · ${esc(w.agency)} <span class="sub">${esc(w.label)}</span></h3>
      ${w.reasons.map((r) => `<div>· ${esc(r)}</div>`).join("")}
      <p class="muted">정하기 전까지는 그룹으로 봅니다. ${esc(w.if_release)}</p>
      <div class="row end"><button onclick="groupKeep('${w.agency}','${w.signature}')">그룹 유지</button>
      <button class="danger" onclick="groupRelease('${w.agency}')">그룹 해제 (사유·증빙)</button></div></div>`;
  }
  h += `<div class="sect"><div class="sect-h"><span class="gtype">이번 회차</span><h2>결재</h2></div>
    ${ex.open.length ? ex.open.map((r) => reqCard(r)).join("") : `<p class="muted">지금 결재할 건이 없습니다.</p>`}</div>`;
  if (ex.done.length) h += `<div class="sect"><div class="sect-h"><span class="gtype">이번 회차 · 처리 완료</span></div>${ex.done.map((r) => reqCard(r, true)).join("")}</div>`;
  if (ex.post.length || ex.post_done.length) {
    const gname = (xs) => [...new Set(xs.flatMap((x) => x.group_all || x.members || []))].sort().join(" · ");
    h += `<div class="pastsec"><div class="sect-h"><span class="gtype past">과거 지급</span><h2>1~5월 이미 지급된 건</h2><span class="muted">돈은 이미 나갔습니다 · 이번 회차 결재와 따로 결정</span></div>
      ${ex.post.length ? `<div class="card gcard"><div class="ghead"><span class="pasttag">과거</span><h3>${esc(gname(ex.post))}</h3>${CLS("사후 판명")}<span class="sp"></span><span class="amt">사후 결재 ${ex.post.length}건 · <b>${esc(ex.post_sum_txt)}원</b></span></div>
        <div class="gin">${postDoc(ex.post)}<div class="ent-box">${pastTable(ex.post)}</div></div>
        <div class="row end"><button onclick="postExplain()">소명 요청 (대리점 쪽 정황)</button><button onclick="toAudit()">내부감사로 (회사 쪽 정황)</button>
          <button class="danger" onclick="postReject()">사후 결재 거부</button><button class="primary" onclick="postApprove()">${ex.post.length}건 사후 결재</button></div></div>` : ""}
      ${ex.post_done.length ? `<div class="card gcard"><div class="ghead"><span class="pasttag">과거</span><h3>사후 처리 완료 ${ex.post_done.length}건</h3></div><div class="gin"><div class="ent-box">${pastTable(ex.post_done)}</div></div></div>` : ""}</div>`;
  }
  return h;
}

const reqWho = (st) => ({ "임원 결재 대기": "영업임원", "소명 대기": "대리점 회신 대기", "회신 판독 대기": "영업지원팀 (회신 반영)", "승인": "회계·자금", "반려": "없음 (끝)" }[st] || "");
const reqIds = (r) => (r.members || []).map((m) => m.id || m);
function reqCard(r, done) {
  const st = r.status, ids = reqIds(r);
  const nSom = S.v.support.soms.filter((s) => s.req === r.id).length;
  let act = "";
  if (st === "임원 결재 대기") act = `<div class="row end"><button class="danger" onclick="execReject('${r.id}')">반려</button>
      <button onclick="execExplain('${r.id}')">${nSom ? "추가 소명 요청" : "소명 요청"}</button><button onclick="execConditional('${r.id}')">조건부 승인</button><button class="primary" onclick="execApprove('${r.id}')">승인</button></div>`;
  else if (st === "조건 확인 중") act = `<p class="muted">회계·자금이 조건을 확인하는 중입니다. 확인되면 지급 예정으로 넘어가고, 확인하지 못하면 다시 결재 요청으로 올라옵니다.</p>`;
  else if (st === "소명 대기") act = `<p class="muted">대리점 회신 대기 · 회신은 영업지원팀이 받아 반영하고, 반영하면 다시 결재 요청으로 올라옵니다.</p>`;
  else if (st === "회신 판독 대기") act = `<p class="muted">영업지원팀이 회신을 확인해 반영하면 다시 결재 요청으로 올라옵니다.</p>`;
  const payLine = done ? "" : r.carry ? `<div class="info">${lbA(4)}지급일을 넘겨 7월분 회차(8월 초 지급)로 이월됨</div>`
    : `<div class="info">${lbA(4)}지금 승인하면 ${esc(S.v.pay_date_txt)} 지급 · 소명 회신이 늦어 ${esc(S.v.pay_date_txt)}을 넘기면 8월 초로 이월</div>`;
  const auditLine = r.audit_line ? `<div class="info">참고 · 같은 그룹 ${esc(r.audit_line)} · 내부감사 기록이며 이번 회차 결재와 별개</div>` : "";
  const doneBanner = done ? `<div class="banner ${st === "승인" ? "okb" : "badb"}">${st === "승인" ? `승인 완료 · ${esc(S.v.pay_date_txt)} 지급 예정 (회계·자금)` : `반려 · 지급 안 함${r.reject_reason ? ` · 사유: ${esc(r.reject_reason)}` : ""}`}</div>` : "";
  return `<div class="card gcard route-exec">
    <div class="ghead"><h3>관련자 그룹 ${esc(ids.join(" · "))}</h3>${pillSt(st)}${r.carry ? `<span class="pill warn">이월</span>` : ""}<span class="sp"></span><span class="amt">6월 ${r.items.length}건 · <b>${esc(r.sum_now_txt)}원</b></span></div>
    ${stbar(GSTEPS, groupStage(r.items), ownerOf(r.items))}
    ${doneBanner}${payLine}${auditLine}${typeof condLine === "function" ? condLine(r) : ""}
    ${r.changed ? `<div class="box changed"><b>상신 뒤 근거가 바뀜</b> ${r.added.length ? `추가 ${esc(r.added.join(", "))}` : ""} ${r.removed.length ? `제외 ${esc(r.removed.join(", "))}` : ""} · 합산 ${esc(r.sum_submit_txt)} → ${esc(r.sum_now_txt)}원</div>` : ""}
    <div class="gbody">
      <div class="ent-box">${r.items.map((x) => entRow(x)).join("")}</div>
      <div class="reason"><div class="gsec">관련자 판정</div>${relLines(r.evidence)}
        <div class="gsec">합산</div><div class="rel"><span>${lb("계산")}6월 합산 <b>${esc(r.sum_now_txt)}원</b> &gt; 2,000,000원</span><span class="need">임원 결재 필요</span></div>
        ${typeof arBlock === "function" ? arBlock(ids) : ""}</div>
    </div>
    <details ${done ? "" : "open"}><summary>상신서 (${esc(r.submitted)} 영업지원팀)</summary>${memoDoc(r.facts, r.evidence, r.memo, { source: r.memo_source, sign: { draft: r.submitted, approve: st === "승인" ? "승인" : st === "반려" ? "반려" : "" } })}</details>
    ${r.replies.length ? `<details ${done ? "" : "open"}><summary>대리점 소명 회신 ${r.replies.length}건</summary>${r.replies.map((rp) => replyCard(rp, "", { agencies: ids })).join("")}</details>` : ""}
    ${act}</div>`;
}

async function execApprove(id) {
  const r = S.v.exec.open.find((x) => x.id === id);
  if (await confirmBox(`승인 · ${reqIds(r).join(" · ")}`, `6월분 ${r.items.length}건 ${esc(r.sum_now_txt)}원을 승인합니다. 회계·자금으로 넘어가 ${r.carry ? "8월 초" : esc(S.v.pay_date_txt)}에 지급됩니다.`)) send({ type: "exec_approve", req: id, opinion: "" });
}
async function execReject(id) {
  const r = S.v.exec.open.find((x) => x.id === id);
  const t = await ask(`반려 · ${reqIds(r).join(" · ")}`, { note: "반려하면 이 건은 지급하지 않고 끝납니다. 내부감사로 가지 않습니다.", fields: [["대상", `6월분 ${r.items.length}건 · ${esc(r.sum_now_txt)}원`]],
    chips: ["공유 주소·계좌의 정당한 사유 증빙 없음", "소명 기한 내 미회신", "회신 내용이 회사 기록과 맞지 않음"] });
  if (t) send({ type: "exec_reject", req: id, reason: t });
}
async function execExplain(id) {
  const r = S.v.exec.open.find((x) => x.id === id);
  const n = S.v.support.soms.filter((s) => s.req === r.id).length;
  const t = await ask(`${n || r.letter_parts.followup ? "추가 " : ""}소명 요청서 · ${reqIds(r).join(" · ")}`, { note: r.letter_parts.followup ? "앞선 회신 판독(빠진 증빙·날짜)에 따라 시스템이 채운 양식입니다. 본문은 고쳐서 보낼 수 있습니다." : "결재 근거(겹친 항목)에 따라 시스템이 채운 양식입니다. 본문은 고쳐서 보낼 수 있습니다.",
    fields: letterFields(r.letter_parts, `6월분 ${r.items.length}건 · ${esc(r.sum_now_txt)}원`), value: r.letter, ok: "보내기", doc: "소명 요청서" });
  if (t) send({ type: "request_explanation", req: id, letter: t });
}
async function postApprove() { const rbs = S.v.exec.post.map((x) => x.rb); if (await confirmBox(`${rbs.length}건 사후 결재`, "과거 지급 건에 권한자 결재를 사후에 남깁니다. 돈은 움직이지 않습니다.")) send({ type: "post_approve", rbs }); }
async function postExplain() {
  const post = S.v.exec.post;
  const groups = [...new Map(post.map((x) => [(x.group_all || x.members).join("+"), x.group_all || x.members])).values()];
  const g = (S.v.pastview.groups || []).find((p) => p.key === groups[0].join("+")) || {};
  const t = await ask("소명 요청서 · 사후 판명 건", { note: "회신이 기록과 맞지 않거나 근거가 부족할 때 대리점에 다시 확인합니다.",
    fields: g.letter_parts ? letterFields(g.letter_parts, `과거 지급 ${post.length}건 · ${esc(S.v.exec.post_sum_txt)}원`) : [],
    value: "회신하신 관계 시작일과 회사에 알린 날의 증빙(신고서 접수 확인, 계약서 등)을 보내 주십시오.\n\n샘플코스메틱 영업지원팀 드림", ok: "보내기", doc: "소명 요청서" });
  if (!t) return;
  for (const ag of groups) await send({ type: "request_explanation", agencies: ag, letter: t, from: "영업임원", actor: "영업임원", actor_set: true });
}
async function postReject() {
  const rbs = S.v.exec.post.map((x) => x.rb);
  const t = await ask(`${rbs.length}건 사후 결재 거부`, { note: "이 지급을 권한자로서 인정하지 않습니다. 상태는 '사후 결재 거부 · 환수 검토 대기'가 되고 회계·자금에 알립니다. 환수 처리는 설계 단계입니다.",
    chips: ["관계·공유 계좌의 정당한 사유 증빙 없음", "소명 기한 내 미회신", "회신 내용이 회사 기록과 맞지 않음"], ok: "거부" });
  if (t) send({ type: "post_reject", rbs, reason: t });
}
async function toAudit() { const rbs = S.v.exec.post.map((x) => x.rb); const t = await ask(`${rbs.length}건 내부감사로`, { note: "회사가 더 일찍 알 수 있었던 정황(신고 접수 후 반영 지연 등)이 있어 사후 결재하지 않고 내부감사에 맡깁니다.", ph: "회사 쪽 정황 (필수)", chips: ["신고 접수 후 마스터 반영 지연", "담당자가 관계를 알고 있었다는 정황"] }); if (t) send({ type: "to_audit", rbs, reason: t }); }
async function groupKeep(a, sig) { const t = await ask(`${a} 그룹 유지`, { ph: "사유 (선택)", required: false }); if (t !== null) send({ type: "group_keep", agency: a, signature: sig, reason: t }); }
async function groupRelease(a) {
  const t = await ask(`${a} 그룹 해제`, { note: "해제는 앞으로의 회차에만 적용됩니다. 이미 임원이 승인한 건은 되돌리지 않습니다. 사유와 증빙을 적어 주세요." });
  if (t) send({ type: "group_release", agency: a, reason: t, evidence: t });
}

// 사후 결재 요청서: 대상·금액·분류·근거 날짜가 전부 계산값이라 시스템이 채움 (AI 안 씀)
const cleanD = (s) => String(s || "").replace(/\s*\[가정 A1\]/, "");
function postDoc(items) {
  if (!items.length) return "";
  const byM = {}; items.forEach((x) => (byM[x.period] = byM[x.period] || []).push(x));
  const sum = items.reduce((s, x) => s + x.amount, 0);
  const dates = [...new Set(items.map((x) => `관계 시작 ${cleanD((x.dates || {})["관계 시작"])} · 회사가 안 날 ${cleanD((x.dates || {})["회사가 안 날"])}`))];
  return `<div class="doc"><div class="doc-h">사후 결재 요청서 · 이미 지급된 판매장려금 <span class="muted" style="font-weight:400">${lb("계산")}시스템 작성</span></div>
    <div class="doc-row"><span class="k">요청 사항</span><span>1~5월 영업지원팀 전결로 지급된 장려금 ${items.length}건 <b>${won(sum)}원</b>에 대한 영업임원 사후 결재</span></div>
    <div class="doc-row"><span class="k">대상</span><span><table class="mini">${Object.keys(byM).sort().map((m) => { const xs = byM[m];
      return `<tr><td>${esc(mlabel(m))}</td><td>${esc(xs.map((x) => x.agency).join(" · "))}</td><td class="num">${won(xs.reduce((s, x) => s + x.amount, 0))}원</td><td class="muted">그때 그룹 합산 ${esc(xs[0].sum_txt)}원</td></tr>`; }).join("")}</table></span></div>
    <div class="doc-row"><span class="k">사유</span><span>지급 당시 관련자 합산이 월 200만 원을 넘어 영업임원 결재 대상이었으나, 회사가 관계를 안 날이 지급일보다 늦어 전결로 처리됨 (사후 판명)</span></div>
    <div class="doc-row"><span class="k">근거 날짜</span><span>${dates.map(esc).join("<br>")}</span></div>
    <div class="doc-row"><span class="k">처리</span><span>지급된 돈은 움직이지 않습니다. 권한자 결재를 사후에 남기고, 확인이 더 필요하면 소명 또는 내부감사로 보냅니다.</span></div></div>`;
}

// ------------------------------------------------------------------ 과거 건 표 (임원·내부감사·재검토 공용): 월별 한 줄 → 누르면 건별 시간선
const mlabel = (p) => { const m = /^\d{4}-(\d\d)$/.exec(p || ""); return m ? `${+m[1]}월분` : /월$/.test(p || "") ? p + "분" : (p || ""); };
function pastTable(items) {
  const byM = {};
  items.forEach((x) => (byM[x.period] = byM[x.period] || []).push(x));
  return `<div class="months">${Object.keys(byM).sort().map((per) => {
    const xs = byM[per], key = "pm-" + xs.map((x) => x.rb).join("");
    const cls = {}; xs.forEach((x) => (cls[x.cls] = (cls[x.cls] || 0) + 1));
    const st = [...new Set(xs.map((x) => x.status))].join(" / ");
    return `<div class="mrow ${isOpen(key) ? "open" : ""}" onclick="toggle('${key}')"><b>${esc(mlabel(per))}</b>
        <span>그때 그룹 합산 ${esc(xs[0].sum_txt)}원 &gt; 200만 · 전결 ${xs.length}건</span>
        <span>${Object.entries(cls).map(([k, n]) => CLS(k) + " " + n).join(" ")}</span><span class="muted">→ ${esc(st)}</span><span class="chev">${isOpen(key) ? "접기" : "펼치기"}</span></div>
      ${isOpen(key) ? `<div class="tls">${xs.map(timeline).join("")}</div>` : ""}`;
  }).join("")}</div>`;
}
function timeline(x) {
  const d0 = x.dates || {}, d = {};
  for (const k in d0) d[k] = String(d0[k] || "").replace(/\s*\[가정 A1\]/, "");
  const prov = x.known_claim && x.known_claim.includes("잠정") ? ` ${lb("주장")}대리점 · 잠정` : "";
  return `<div class="tl"><span class="who">${esc(x.agency)} ${esc(x.name)} · ${esc(x.amount_txt)}원 <a onclick="openSource('${x.rb}')">${esc(x.rb)}</a></span>
    <span class="line">${x.basis === "A1" ? lbA(1) : ""}지급 <b>${esc(d["지급일"])}</b> <span class="sep">|</span> 관계 시작 <b>${esc(d["관계 시작"])}</b> <span class="sep">|</span> 회사가 안 날 <b>${esc(d["회사가 안 날"])}</b>${prov} <span class="arrow">→</span> ${CLS(x.cls)}
      ${x.flag ? `<span class="flag" title="분류 변경">⚑ ${esc(x.flag_date)}</span>` : ""}${x.changed_after ? ` <span class="pill bad">처리 후 분류 변경</span>` : ""}</span></div>`;
}

// ------------------------------------------------------------------ 회계·자금
function renderAcct() {
  const a = S.v.acct, c = a.counts;
  const cnt = (st) => a.rows.filter((x) => x.status === st).length;
  const rej = cnt("지급 반려") + cnt("수취계좌 확인 중"), diff = c["대사 차이"];
  const recheck = a.rows.filter((x) => x.bank_recheck && x.bank_recheck.open).length;
  // 넘어온 건이 모두 이월분이면 다음 지급일은 8월 초
  const ACCT_ST = ["지급 예정", "계좌 변경 확인 중", "은행 회신 대기", "지급 완료", "대사 차이", "대사 완료", "지급 반려", "수취계좌 확인 중"];
  const carryOk = a.carry.filter((x) => ACCT_ST.includes(x.status)), carryWait = a.carry.filter((x) => !ACCT_ST.includes(x.status));
  const allCarry = a.ready.length && a.ready.every((rb) => a.carry.some((x) => x.rb === rb));
  const kd = allCarry ? "8월 초" : S.v.pay_date_txt + "(월)";
  const nWait = a.waiting.length + carryWait.length;
  let h = `<div class="kpis six">
    <div class="kpi"><div class="k">지급 대기</div><b>${a.can_execute ? 0 : a.ready.length}<small>건</small></b><div class="s">지급일 ${esc(kd)} 전${nWait ? ` · 결재 중 ${nWait}건 별도` : ""}</div></div>
    <div class="kpi"><div class="k">지급 가능</div><b>${a.can_execute ? a.ready.length : 0}<small>건</small></b><div class="s">${a.can_execute ? "지금 지급 실행" : "지급일에 열림"}</div></div>
    <div class="kpi"><div class="k">은행 회신 대기</div><b>${c["은행 회신 대기"]}<small>건</small></b><div class="s">지급 실행 뒤 결과 대기</div></div>
    <div class="kpi"><div class="k">확인 필요</div><b>${rej + diff + recheck}<small>건</small></b><div class="s">은행 반려 ${rej} · 대사 차이 ${diff}${recheck ? ` · 재확인 ${recheck}` : ""}</div></div>
    <div class="kpi"><div class="k">대사 완료</div><b>${c["대사 완료"]}<small>건</small></b><div class="s">장부 = 은행 내역</div></div>
    <div class="kpi"><div class="k">이월</div><b>${a.carry.length}<small>건</small></b><div class="s">8월 초 지급${carryWait.length ? ` · 결재 중 ${carryWait.length}` : ""}</div></div></div>
    <div class="row paybar"><button class="primary" ${a.can_execute ? "" : "disabled"} onclick="payExec()">지급 실행 ${a.ready.length}건 · ${esc(a.ready_sum_txt)}원</button>
      ${!a.can_execute && a.ready.length ? `<span class="opens">${esc(kd)}부터 지급 실행</span>` : ""}
      ${a.batches.filter((b) => b.waiting).map((b) => `<button class="mockbtn" onclick="bankReply('${b.id}')">은행 결과 넣기 · ${b.waiting}건</button>`).join("")}</div>
    <div class="muted rules">${lb("모의")}은행 결과를 넣으면 승인 금액·계좌와 자동으로 대사합니다.</div>
    ${S.v.cycle_status === "지급 마감" ? `<div class="nextline">6월분 지급·대사 끝 · 영업지원팀 정산 마감 · 기록 보관 완료 ${closedStamp()}</div>`
      : S.v.support.close.can_close ? `<div class="nextline">6월분 대사 완료 → 영업지원팀 정산 마감 · 기록 보관 대기</div>` : ""}`;
  // 이월된 건은 이월 구역에만 (위 목록과 겹치지 않게). 묶음: 관련자 그룹은 한 테두리, 단독은 한 줄씩
  const row = (x) => `<div class="ent click" onclick="toggle('a-${x.rb}')"><span><span class="nm">${esc(x.agency)} ${esc(x.name)}</span><span class="id">${esc(x.payee)}</span></span>
      <span class="amt">${esc(x.amount_txt)}원</span><span class="stc">${pillSt(x.status)}${x.recon && x.recon.result !== "일치" ? ` <span class="pill bad">대사 ${esc(x.recon.result)}</span>` : ""}${x.bank_recheck && x.bank_recheck.open ? ` <span class="pill bad">은행 재확인</span>` : ""}
      <span onclick="event.stopPropagation()">${acctAction(x)}</span></span></div>
    ${isOpen("a-" + x.rb) ? `<div class="detail">${acctDetail(x)}</div>` : ""}`;
  const blocks = (rows, title) => {
    const groups = {}, singles = [];
    for (const x of rows) { if ((x.group || []).length >= 2) (groups[x.group.join("+")] = groups[x.group.join("+")] || []).push(x); else singles.push(x); }
    let o = "";
    if (Object.keys(groups).length) o += `<div class="sect-h"><h2>임원 승인 건 ${Object.values(groups).flat().length}건${title}</h2><span class="muted">관련자 그룹 합산 200만 원 초과</span></div>
      ${Object.entries(groups).map(([k, xs]) => `<div class="card gcard route-exec ${isClosed(xs) ? "closed" : ""}"><div class="ghead"><h3>관련자 그룹 ${esc(k.split("+").join(" · "))}</h3>${isClosed(xs) ? closedStamp() : ""}<span class="sp"></span><span class="amt">6월 ${xs.length}건 · <b>${xs.reduce((t, x) => t + (x.amount || 0), 0).toLocaleString("ko-KR")}원</b></span></div>${stbar(GSTEPS, groupStage(xs), ownerOf(xs))}<div class="gin"><div class="ent-box">${xs.map(row).join("")}</div></div></div>`).join("")}`;
    if (singles.length) o += `<div class="sect-h"><h2>전결 승인 건 ${singles.length}건${title}</h2><span class="muted">대리점별 200만 원 이하</span>${isClosed(singles) ? closedStamp() : ""}</div><div class="card route-team ${isClosed(singles) ? "closed" : ""}">${stbar(TSTEPS, teamStage(singles), ownerOf(singles))}<div class="ent-box ents">${singles.map(row).join("")}</div></div>`;
    return o;
  };
  const carried = (x) => x.carry && !["반려", "대사 완료"].includes(x.status);
  const now = a.rows.filter((x) => !carried(x));
  if (now.length) h += blocks(now, "");
  else if (!a.carry.length) h += `<p class="muted">아직 승인되어 넘어온 건이 없습니다.</p>`;
  if (carryOk.length) h += `<div class="sect carrysec"><div class="sect-h"><span class="gtype">이월</span><h2>7월분 회차로 이월 ${carryOk.length}건</h2><span class="muted">지급일까지 지급이 끝나지 않아 8월 초 지급</span></div>
    ${blocks(carryOk, " · 이월")}</div>`;
  const wl = a.waiting.concat(carryWait);
  if (wl.length) h += `<details><summary>결재가 안 나 지급 목록에 없는 건 ${wl.length}건</summary>${wl.map((x) => `<div class="ent"><span class="nm">${esc(x.agency)} ${esc(x.name)}</span><span class="amt">${esc(x.amount_txt)}원</span><span class="stc">${pillSt(x.status)}${x.carry ? ` <span class="pill warn">이월</span>` : ""}</span></div>`).join("")}</details>`;
  return h;
}
function acctDetail(x) {
  return `<div class="muted" style="font-size:12px">${esc(x.approval_note || "")}</div>${hist(x.history)}
    ${x.recon && x.recon.diffs.length ? `<table><tr><th>칸</th><th>승인</th><th>은행</th></tr>${x.recon.diffs.map((d) => `<tr><td>${esc(d["칸"])}</td><td>${esc(d["승인"])}</td><td>${esc(d["은행"])}</td></tr>`).join("")}</table>` : ""}
    ${x.paid && x.paid.length ? `<table><tr><th>지급일</th><th>수취계좌</th><th>은행 회신</th><th>늦게 온 회신</th></tr>${x.paid.map((p) => `<tr><td>${esc(p.date)}</td><td>${esc(p.account)}</td>
      <td>${p.bank ? esc(p.bank.result) + (p.bank.amount != null ? " · " + won(p.bank.amount) : "") + (p.bank.reason ? " · " + esc(p.bank.reason) : "") : "미수신"}</td>
      <td>${(p.late || []).map((l) => `${esc(l.date)} ${esc(l.result)}`).join(", ") || "-"}</td></tr>`).join("")}</table>` : ""}`;
}
function acctAction(x) {
  if (x.bank_recheck && x.bank_recheck.open) return `<button class="small primary" onclick="recheckResolve('${x.rb}')">재확인 결과 등록</button>`;
  if (x.status === "지급 반려") return `<button class="small" onclick="payeeRequest('${x.rb}')" title="은행이 반려 → 대리점에 계좌 확인">수취계좌 확인 요청</button>`;
  if (x.status === "수취계좌 확인 중") return `<button class="small mockbtn" onclick="payeeReply('${x.rb}')">대리점 확인 회신 넣기</button>`;
  if (x.status === "지급 예정" && x.paid.length) return `<button class="small primary" onclick="send({type:'pay_execute',rbs:['${x.rb}'],retry:true})" title="대리점이 확인한 계좌로 다시 지급">재지급</button>`;
  if (x.status === "대사 차이") return (x.recon && x.recon.result === "정보 부족" ? `<button class="small mockbtn" onclick="bankSupplement('${x.rb}')">은행 보완 회신</button> ` : "")
    + `<button class="small" onclick="reconMemo('${x.rb}')">메모</button> <button class="small primary" onclick="reconResolve('${x.rb}')">해결 확정</button>`;
  return "";
}
async function payeeRequest(rb) {
  const x = S.v.acct.rows.find((r) => r.rb === rb);
  const p = x.paid[x.paid.length - 1] || {};
  const t = await ask("수취계좌 확인 요청", { note: "은행이 지급을 반려했습니다. 대리점에 현재 쓰는 정산계좌와 명의를 확인합니다. 확인되면 재지급합니다.",
    fields: [["받는 곳", `${esc(x.name)} (${esc(x.agency)})`], ["대상 장려금", `6월분 · ${esc(x.amount_txt)}원`], ["등록된 정산계좌", esc(x.payee)], ["은행 반려 사유", esc((p.bank || {}).reason || "계좌 오류")]],
    value: "6월분 판매장려금 지급이 은행에서 반려되었습니다. 현재 사용하시는 정산계좌와 예금주를 확인해 회신 부탁드립니다.\n\n샘플코스메틱 회계·자금팀 드림", ok: "보내기" });
  if (t) send({ type: "payee_check_request", rb, letter: t });
}
async function payExec() { const a = S.v.acct; if (await confirmBox(`지급 실행 ${a.ready.length}건`, `${a.ready_sum_txt}원을 은행에 지급 요청합니다. 은행 회신 [모의]을 받으면 자동 대사합니다.`)) send({ type: "pay_execute", rbs: a.ready }); }
function bankReply(bid) {
  const b = S.v.acct.batches.find((x) => x.id === bid);
  const rows = b.rows.filter((x) => x.waiting);
  const ag = (rb) => (S.v.acct.rows.find((r) => r.rb === rb) || {});
  modal(`<h3>${lb("모의")}은행 지급 결과 넣기</h3>
    <p class="muted">거래 은행에서 온 지급 결과를 시연용으로 대신 넣습니다.<br>기본값은 승인 금액·계좌 그대로 정상입니다. 반려로 바꾸면 사유를 적고, 미수신으로 두면 그 건은 회신 대기로 남습니다.</p>
    ${fieldTable([["보낸 곳", "거래 은행"], ["받는 곳", "샘플코스메틱 회계·자금"], ["지급일", esc(b.date)], ["대상", `${rows.length}건 · ${esc(b.total_txt)}원`]])}
    <div class="ents" style="max-height:360px"><table><tr><th>대리점</th><th class="num">금액</th><th>수취계좌</th><th>결과</th><th>반려 사유</th></tr>${rows.map((x) => `<tr><td>${esc(ag(x.rb).agency || "")} ${esc(ag(x.rb).name || "")}</td>
      <td><input data-rb="${x.rb}" class="bka" value="${x.amount}" style="width:110px"></td>
      <td><input data-rb="${x.rb}" class="bkc" value="${esc(x.payee)}" style="width:180px"></td>
      <td><select data-rb="${x.rb}" class="bk"><option>정상</option><option>반려</option><option>미수신</option></select></td>
      <td><input data-rb="${x.rb}" class="bkr" placeholder="예: 계좌 오류"></td></tr>`).join("")}</table></div>
    <div class="row end" style="margin-top:10px"><button onclick="closeModal()">취소</button><button class="primary" id="bk-go">회신 넣기</button></div>`);
  $("#bk-go").onclick = () => {
    const results = {};
    document.querySelectorAll(".bk").forEach((sel) => {
      const rb = sel.dataset.rb, q = (c) => document.querySelector(`.${c}[data-rb="${rb}"]`).value;
      if (sel.value === "미수신") return;
      const amt = parseInt(q("bka"), 10);
      results[rb] = sel.value === "정상" ? { result: "정상", amount: Number.isNaN(amt) ? null : amt, account: q("bkc") } : { result: "반려", reason: q("bkr") || "계좌 오류" };
    });
    closeModal(); send({ type: "bank_reply", batch: bid, results });
  };
}
async function payeeReply(rb) {
  const x = S.v.acct.rows.find((r) => r.rb === rb);
  const t = await ask("[모의] 대리점 수취계좌 확인 회신 넣기", { note: "대리점이 확인해 준 계좌를 시연용으로 대신 넣습니다. 이 계좌로 재지급합니다.",
    fields: [["보낸 곳", `${esc(x.name)} (${esc(x.agency)})`], ["받는 곳", "샘플코스메틱 회계·자금"], ["관련", `수취계좌 확인 요청 · 6월분 ${esc(x.amount_txt)}원`], ["등록된 정산계좌", esc(x.payee)]],
    value: (S.v.presets.payee_check_reply || {}).account || "", ph: "확인된 계좌 (예: 라온 110-00-000000)", ok: "회신 넣기" });
  if (t) send({ type: "payee_check_reply", rb, account: t });
}
function bankSupplement(rb) {
  const x = S.v.acct.rows.find((r) => r.rb === rb);
  const p = x.paid[x.paid.length - 1];
  modal(`<h3>${lb("모의")}은행 보완 회신 넣기</h3><p class="muted">첫 회신에 빠진 금액·수취계좌를 은행이 보완해 보낸 것을 넣습니다. 첫 회신은 기록으로 남고, 보완값으로 다시 대사합니다.</p>
    ${fieldTable([["보낸 곳", "거래 은행"], ["받는 곳", "샘플코스메틱 회계·자금"], ["관련", `${esc(x.agency)} ${esc(x.name)} · ${esc(x.amount_txt)}원 지급 결과`]])}
    <label>은행 지급액</label><input id="bs-a" value="${x.amount}"><label>은행 수취계좌</label><input id="bs-c" value="${esc(p.account)}">
    <div class="row end" style="margin-top:12px"><button onclick="closeModal()">취소</button><button class="primary" id="bs-go">보완 회신 넣기</button></div>`);
  $("#bs-go").onclick = () => { const a = parseInt($("#bs-a").value, 10); closeModal(); send({ type: "bank_reply", batch: p.batch, results: { [rb]: { result: "정상", amount: Number.isNaN(a) ? null : a, account: $("#bs-c").value.trim() } } }); };
}
function recheckResolve(rb) {
  modal(`<h3>${esc(rb)} 은행 결과 재확인</h3><p class="muted">이전 지급의 회신이 앞선 회신과 달라 중복 지급 여부를 확인해야 합니다. 은행 확인 결과와 증빙을 남기면 해결됩니다. 미해결이면 회차를 마감할 수 없습니다.</p>
    <label>최종 결과</label><select id="rc-o"><option>이전 지급은 실제 미지급 (중복 없음)</option><option>중복 지급 확인 → 환수 요청</option></select>
    <label>증빙</label><input id="rc-e" placeholder="예: 은행 거래 확인서 (PAY-1 미출금)">
    <div class="row end" style="margin-top:12px"><button onclick="closeModal()">취소</button><button class="primary" id="rc-go">결과 등록</button></div>`);
  $("#rc-go").onclick = () => { const ev = $("#rc-e").value.trim(); if (!ev) { toast("증빙을 적어 주세요"); return; } closeModal(); send({ type: "bank_recheck_resolve", rb, outcome: $("#rc-o").value, evidence: ev }); };
}
async function reconMemo(rb) { const t = await ask(`${rb} 대사 차이 메모·확인 요청`, { note: "메모를 남겨도 미해결로 유지됩니다." }); if (t) send({ type: "recon_memo", rb, memo: t }); }
async function reconResolve(rb) {
  const t = await ask(`${rb} 대사 차이 해결 확정`, { note: "은행에 원인을 확인하고 한 조치와 근거를 남겨야 대사 완료가 됩니다.", ph: "조치 · 근거 (필수)",
    chips: ["차액 추가 지급", "초과분 환수 요청", "수수료 처리", "은행 정정 회신 확인"] });
  if (t) send({ type: "recon_resolve", rb, how: "수정 확인", evidence: t });
}

// ------------------------------------------------------------------ 내부감사
function renderAudit() {
  const au = S.v.audit;
  const act = au.cards.filter((x) => x.status === "검토 대기");
  const done = au.cards.filter((x) => x.status !== "검토 대기");
  const n = (cs) => cs.reduce((s, c) => s + c.n, 0);
  const fin = au.cards.filter((x) => x.status === "종결"), inv = au.cards.filter((x) => x.status === "감사 진행 중");
  let h = `<div class="kpis three"><div class="kpi"><div class="k">검토할 건</div><b>${n(act)}<small>건</small></b><span class="s">${(() => { const t = act.map((c) => c.timeline || []).find((t) => t.length > 1); return t ? `${t[0].date} ${t[0].n}건 → ${t[t.length - 1].date} ${t[t.length - 1].n}건` : `카드 ${act.length}장`; })()}</span></div>
    <div class="kpi"><div class="k">종결 (통제 보완)</div><b>${n(fin)}<small>건</small></b><span class="s">카드 ${fin.length}장</span></div>
    <div class="kpi"><div class="k">감사 착수</div><b>${n(inv)}<small>건</small></b><span class="s">카드 ${inv.length}장</span></div></div>
    <p class="muted intro">들어오는 건: ① 과거 재검토의 통제 미비 의심 (자동) ② 영업임원이 넘긴 사후 판명 (회사 쪽 정황). 부정 판정·지급 중단·환수는 하지 않습니다.</p>`;
  if (!au.cards.length) h += `<p class="muted">검토할 건이 없습니다.</p>`;
  for (const cd of act) h += auditCard(cd);
  if (done.length) h += `<div class="sect-h" style="margin-top:18px"><span class="gtype">처리 완료</span></div>${done.map((cd) => auditCard(cd, true)).join("")}`;
  return h;
}
function auditCard(cd, done) {
  const st = cd.status === "감사 진행 중" ? "감사 착수" : cd.status === "검토 대기" ? "검토할 건" : cd.status;
  return `<div class="card gcard"><div class="ghead"><span class="pasttag">과거</span><h3>${esc(cd.label.replace(/^관련자 그룹 /, ""))}</h3>${pillSt(st)}<span class="sp"></span><span class="amt">${cd.n}건 · <b>${esc(cd.sum_txt)}원</b></span>
      ${done ? "" : `<button class="primary" onclick="auditDecide('${cd.key}','종결')">종결 (통제 보완)</button>${typeof auditStartButton === "function" ? auditStartButton(cd) : `<button onclick="auditDecide('${cd.key}','감사 착수')">감사 착수</button>`}`}</div>
    <div style="padding:0 20px 14px">
    ${cd.from_reason ? `<div class="info">영업임원이 넘긴 사유: ${esc(cd.from_reason)}</div>` : ""}
    ${(cd.timeline || []).length > 1 ? `<div class="box changed cnttl">${cd.timeline.map((t) => `<div class="tlr"><span class="d">${esc(t.date)}</span><span>${esc(t.why)}</span><span>통제 미비 의심 <b>${t.n}건</b></span>${t.moved.length ? `<span class="muted">${t.moved.map(esc).join(" · ")}</span>` : "<span></span>"}</div>`).join("")}</div>`
      : cd.evidence_changed.length ? `<div class="box changed"><b>근거 변경됨</b> ${cd.first_seen ? `처음 ${cd.first_seen}건 → 지금 ${cd.n}건` : ""}${cd.evidence_changed.map((x) => `<div>${esc(x.rb)}: ${esc(x.hist)}</div>`).join("")}</div>` : ""}
    ${cd.changed_after.length ? `<div class="box changed"><b>처리 후 분류 변경 ${cd.changed_after.length}건</b> (결정은 그대로)${cd.changed_after.map((x) => `<div>${esc(x.rb)}: ${esc(x.from)} → ${esc(x.to)}</div>`).join("")}</div>` : ""}
    <div class="ent-box">${pastTable(cd.items)}</div>
    ${done ? `<div class="banner ${cd.decision === "종결" ? "okb" : "badb"}">${esc(cd.decision === "종결" ? "종결 (통제 보완)" : cd.decision)} · ${esc(cd.decided)}<div class="memo" style="font-weight:400;margin-top:4px">${esc(cd.reason)}</div></div>` : ""}
  </div></div>`;
}
async function auditDecide(key, decision) {
  const cd = S.v.audit.cards.find((x) => x.key === key);
  const t = decision === "종결"
    ? await ask(`종결 (통제 보완) · ${cd.n}건`, { note: "원인 · 조치 · 담당 부서 · 완료 확인일을 남깁니다. 조치 이행 추적은 설계 단계입니다.",
        value: "원인: 관련자를 합산하는 절차가 없고 마스터 변경 이력을 관리하지 않음\n조치: 관련자 합산 검사를 도입하고 규정으로 명문화. 마스터 변경 이력을 남기고, 과거 건은 임원 사후 결재로 보완\n담당 부서: 영업지원팀\n완료 확인일: " })
    : await ask(`감사 착수 · ${cd.n}건`, { note: "사람 쪽 정황이 있어 조사가 필요하다고 판단합니다. 조사·환수 이후는 설계 단계입니다.", ph: "정황 · 근거 (필수)",
        chips: ["담당자가 관계를 알고도 전결 처리한 정황", "공유 주소·계좌의 정당한 사유 없음", "소명 회신이 기록과 반복해서 맞지 않음"] });
  if (t) send({ type: "audit_decide", card: key, decision, reason: t, rbs: cd.items.map((x) => x.rb) });
}

// ------------------------------------------------------------------ 과거 지급 재검토
function renderPast() {
  const p = S.v.pastview;
  const NEXT = { "통제 미비 의심": "내부감사", "사후 판명": "영업임원 사후 결재", "시점 미확인": "영업지원팀 소명", "당시 관계 없음": "참고 기록", "재검토 대상": "내부감사" };
  const classes = p.ext ? ["통제 미비 의심", "사후 판명", "시점 미확인", "당시 관계 없음"] : ["재검토 대상"];
  let h = `<div class="row" style="margin-bottom:10px"><span class="muted">1~5월 이미 지급된 건을 지급일마다 "관계가 있었나 / 회사가 알 수 있었나"로 4분류해 담당 부서로 보냅니다. 이 탭은 현황판이고, 처리는 담당 부서 탭에서 합니다.</span><span style="flex:1"></span>
    <label class="row" style="gap:4px"><input type="checkbox" ${S.ext ? "" : "checked"} onchange="setExt(!this.checked)"> 확장 끄기</label></div>
    <div class="kpis four">${classes.map((k) => `<div class="kpi ${S.fcls === k ? "sel" : ""}" style="cursor:pointer" onclick="S.fcls=S.fcls==='${k}'?'':'${k}';render()" title="눌러서 이 분류만 보기">
      <div class="k">${CLS(k)}</div><b>${p.counts[k] || 0}<small>건</small></b><div class="s">→ ${NEXT[k]}</div></div>`).join("")}</div>
`;
  if (!p.ext) h += `<div class="banner">확장 꺼짐 · 보기 전용. 날짜를 보지 않으면 모든 건이 "재검토 대상" 하나로 내부감사에 쌓입니다. 누가 무엇을 볼지 나뉘지 않고, 회신이 와도 결과가 바뀌지 않습니다.</div>`;
  for (const g of p.groups) {
    let items = g.items;
    if (S.fcls) items = items.filter((x) => x.cls === S.fcls);
    const post = g.items.filter((x) => x.cls === "사후 판명");
    const req = g.active.filter((x) => x.can_request).length;
    h += `<div class="card gcard"><div class="ghead"><span class="pasttag">과거</span><h3>${esc(g.members.join(" · "))}</h3><span class="sp"></span><span class="amt">${Object.entries(g.counts).map(([k, n]) => `${k} ${n}`).join(" · ")} · <b>${esc(g.sum_txt)}원</b></span></div>
      <div class="gin">
      ${p.ext ? basisLine(g.basis_counts) : ""}
      ${p.ext && req ? `<div class="info">시점 미확인 ${req}건 · 영업지원팀 그룹 카드의 과거 지급 줄에서 소명 요청</div>` : ""}
      ${p.ext && g.provisional ? `<div class="info">잠정 ${g.provisional.items}건 · 회사가 안 날이 대리점 주장뿐 → 영업지원팀이 회신 아래에서 회사 기록 확인 후 확정
          ${g.provisional.rows.map((r) => `<div class="muted">${esc(r.agency)} ${esc(r.item)} '${esc(r.value)}' · ${lb("주장")}대리점 ${esc(r.known_txt)} (${esc(r.received)} 받음)</div>`).join("")}</div>` : ""}
      ${items.length ? `<div class="ent-box">${pastTable(items)}</div>` : `<p class="muted">조건에 맞는 건 없음</p>`}
      ${post.length && p.ext && (!S.fcls || S.fcls === "사후 판명") ? `<details><summary>사후 결재 요청서 (시스템 작성 · 영업임원 탭에 올라감)</summary>${postDoc(post)}</details>` : ""}
      ${g.not_target.length ? `<div class="muted" style="font-size:12px">(${esc(g.not_target.join("·"))} 대상 아님: 지금 연결을 다 넣어도 그 달 합산 200만 원 이하)</div>` : ""}</div></div>`;
  }
  if (!p.groups.length) h += `<p class="muted">아직 재검토할 과거 지급이 없습니다. (6월분을 접수하면 관련자 그룹을 찾는 순간 과거 지급도 같이 돌아봅니다.)</p>`;
  h += `<details><summary>값 기록표 변경 이력 · 대리점 정보가 언제부터 그 값이었고(사실 시점) 회사가 언제 알았는지(인지 시점) · 원본 + 7/1 이후 사건</summary>
    <div class="box">${S.v.ledger_changes.map((x) => `<div>${esc(x.date)} ${esc(x.text)}</div>`).join("") || "변경 없음 (원본 그대로)"}</div></details>`;
  return h;
}
function knownConfirm(rowId, claimed) {
  modal(`<h3>회사 접수 기록 확인</h3><p class="muted">신고 접수대장 등 회사 기록을 직접 찾아본 결과를 넣습니다. 기록에 있으면 그날을, 없으면 대리점 주장을 받은 날을 '회사가 안 날'로 확정하고 과거 분류를 다시 계산합니다. 회사 내부 기록은 원본에 없어 [가정]으로 표시됩니다.</p>
    <label>결과</label><select id="kc-f"><option value="1">회사 기록에 있음</option><option value="0">회사 기록에 없음 (대리점 주장을 받은 날로 확정)</option></select>
    <label>회사 기록상 받은 날 (YYYY-MM-DD)</label><input id="kc-d" value="${esc(claimed)}">
    <div class="row end" style="margin-top:12px"><button onclick="closeModal()">취소</button><button class="primary" id="kc-go">확인 결과 반영</button></div>`);
  $("#kc-go").onclick = () => { const found = $("#kc-f").value === "1"; closeModal(); send({ type: "known_confirm", row_id: rowId, found, confirmed_known_date: $("#kc-d").value.trim() }); };
}
async function setExt(on) { S.ext = on; await load(); }
async function pastExplain(key) {
  const g = S.v.pastview.groups.find((x) => x.key === key);
  const t = await ask(`${g.letter_parts && g.letter_parts.followup ? "추가 " : ""}소명 요청서 · 과거 지급 (시점 미확인)`, { note: "관계가 언제 시작됐는지 몰라 분류가 갈리는 건입니다. 대리점에 시작 시점을 확인합니다.",
    fields: g.letter_parts ? letterFields(g.letter_parts, "", "영업지원팀") : [], value: g.letter || "", ok: "보내기", doc: "소명 요청서" });
  if (t) send({ type: "request_explanation", agencies: key.split("+"), letter: t });
}

// ------------------------------------------------------------------ 모의 입력 (화면 위)
function mockInput() {
  const p = S.v.presets, d = p.deposit || {}, mc = p.master_change || {};
  const g = (id, v) => `id="${id}" data-demo="${esc(v ?? "")}" placeholder="${esc(v ?? "")}"`;
  modal(`<h3>${lb("모의")}모의 입금·신고 · 요청 없이 들어오는 외부 정보</h3>
    <p class="muted">양식이 정해진 정보라 칸 그대로 반영합니다 (AI 판독 없음).<br>
      새 입금 = 입금 내역 한 줄 · 대리점 정보 신고 = 대표자·주소·정산계좌의 변경/정정. 자유 문장인 소명 회신은 소명 요청 아래에서 넣고 AI가 읽습니다.</p>
    <div class="row"><button id="mk-1" class="primary">새 입금</button><button id="mk-2">대리점 정보 신고</button></div>
    <div id="mk-body"></div>`);
  const need = (ids) => ids.every((i) => $("#" + i).value.trim()) || (toast("빈 칸이 있습니다 (빈 칸에서 Tab = 시연 값)"), false);
  const dep = () => {
    $("#mk-body").innerHTML = `${fieldTable([["보낸 곳", "대리점 (입금자)"], ["받는 곳", "샘플코스메틱 회계·자금 · 입금 내역"], ["관련", `채권 회수 입금 · 원본 입금 기록과 같은 칸으로 새 행이 들어감<br>${lb("원본")}collections.csv`]])}
      ${demoBar()}
      <div class="grid2"><div><label>입금 번호</label><input ${g("d-id", d.deposit_id)}></div><div><label>대리점</label><input ${g("d-ag", d.agency)}></div>
      <div><label>입금에 쓴 계좌</label><input ${g("d-ac", d.account)}></div><div><label>금액</label><input ${g("d-am", d.amount)}></div></div>
      <p class="muted" style="font-size:12px">${lbA(2)}입금에 쓴 계좌도 관련자 판정에 대조합니다.</p>
      <div class="row end"><button onclick="closeModal()">취소</button><button class="primary" id="d-go">입금 넣기 (오늘 ${esc(S.v.today_txt)})</button></div>`;
    demoFill();
    $("#d-go").onclick = () => { if (!need(["d-id", "d-ag", "d-ac", "d-am"])) return; closeModal(); send({ type: "deposit", deposit_id: $("#d-id").value.trim(), agency: $("#d-ag").value.trim(), account: $("#d-ac").value.trim(), amount: parseInt($("#d-am").value, 10) || 0 }); };
  };
  const mch = () => {
    $("#mk-body").innerHTML = `${fieldTable([["보낸 곳", "대리점"], ["받는 곳", "샘플코스메틱 영업지원팀 · 대리점 마스터 관리"], ["관련", "대리점 정보 신고서 · 관련자 판정에 쓰는 세 항목(대표자 · 주소 · 정산계좌) × 변경/정정"]])}
      ${demoBar()}
      <div class="grid2"><div><label>대리점</label><input ${g("m-ag", mc.agency)}></div>
      <div><label>항목</label><select id="m-it">${[["계좌", "정산계좌"], ["주소", "주소"], ["대표자", "대표자"]].map(([v, t]) => `<option value="${v}" ${mc.item === v ? "selected" : ""}>${t}</option>`).join("")}</select></div>
      <div><label>새 값</label><input ${g("m-v", mc.value)}></div>
      <div><label>신고 종류</label><select id="m-k"><option value="변경">변경 (그날부터 바뀜)</option><option value="정정">정정 (원래 기록이 틀림)</option></select></div>
      <div><label>언제부터 (변경일)</label><input id="m-f" value="${esc(S.v.today)}"></div>
      <div><label>증빙 첨부 (정정일 때)</label><select id="m-e"><option value="1">있음</option><option value="0">없음</option></select></div></div>
      <label>신고 사유</label><input ${g("m-r", mc.reason || "")}>
      <p class="muted" style="font-size:12px">변경은 옛 기록을 남깁니다 (계좌만 바꿔 합산을 피할 수 없음). 정정은 증빙이 있을 때만 옛 기록을 근거에서 뺍니다.</p>
      <div class="row end"><button onclick="closeModal()">취소</button><button class="primary" id="m-go">신고 넣기</button></div>`;
    demoFill();
    $("#m-go").onclick = () => { if (!need(["m-ag", "m-v"])) return; closeModal(); send({ type: "master_change", agency: $("#m-ag").value.trim(), item: $("#m-it").value, value: $("#m-v").value.trim(), kind: $("#m-k").value, fact_date: $("#m-f").value.trim(), evidence: $("#m-e").value === "1", reason: $("#m-r").value }); };
  };
  $("#mk-1").onclick = () => { $("#mk-1").classList.add("primary"); $("#mk-2").classList.remove("primary"); dep(); };
  $("#mk-2").onclick = () => { $("#mk-2").classList.add("primary"); $("#mk-1").classList.remove("primary"); mch(); };
  dep();
}

// 관련자 판정: 쌍마다 일치 항목 (대표자 · 주소 · 정산계좌 · 입금계좌 순). 입금계좌가 들어간 쌍만 [가정2]
// 관련자 판정: 원칙(대표자·주소·정산계좌 중 2개 이상) 쌍을 먼저, 입금계좌 일치는 맨 아래 한 줄에 [가정2]
function relLines(evidence) {
  const strong = [], depAg = new Set(), weak = [];
  for (const x of evidence) {
    const its = ordered(x.items);
    const master = its.filter((i) => itemKind(i) !== "입금계좌");
    const dep = its.some((i) => itemKind(i) === "입금계좌");
    const [a, b] = x.pair.split(" – ");
    if (master.length >= 2) strong.push({ x, master });
    else if (dep) weak.push({ x, its });
    if (dep) { depAg.add(a); depAg.add(b); }
  }
  strong.sort((p, q) => (q.master.some((i) => itemKind(i) === "정산계좌") ? 1 : 0) - (p.master.some((i) => itemKind(i) === "정산계좌") ? 1 : 0));
  let h = strong.map(({ x, master }) => `<div class="rel"><span class="pair">${esc(x.pair.replace(" – ", " ↔ "))}</span><span class="its">${master.map((i) => esc(itemKind(i))).join(" · ")}</span></div>`).join("");
  // 원칙 쌍만으로 모두 이어지면(전이 연결) 입금계좌는 한 줄로, 아니면(문여울처럼 입금으로만 묶임) 쌍을 그대로
  const par = {}; const f = (a) => (par[a] && par[a] !== a ? (par[a] = f(par[a])) : a);
  const all = [...new Set(evidence.flatMap((x) => x.pair.split(" – ")))];
  all.forEach((m) => (par[m] = m));
  strong.forEach(({ x }) => { const [a, b] = x.pair.split(" – "); par[f(a)] = f(b); });
  const connected = all.length > 0 && new Set(all.map(f)).size === 1;
  const itTxt = (its) => its.map((i) => itemKind(i) === "입금계좌" ? `${lbA(2)}입금계좌` : esc(itemKind(i))).join(" · ");
  if (weak.length && !connected) h += weak.map(({ x, its }) => `<div class="rel"><span class="pair">${esc(x.pair.replace(" – ", " ↔ "))}</span><span class="its">${itTxt(its)}</span></div>`).join("");
  else if (depAg.size) h += `<div class="rel"><span class="pair">${esc([...depAg].sort().join(" · "))}</span><span class="its">${lbA(2)}입금계좌</span></div>`;
  return h + `<div class="srcl">${srcFiles(evidence.flatMap((x) => x.items.map((i) => i.sources)).join(" / "))}</div>`;
}
const agName = (id) => { const x = (S.v.support.all || []).find((r) => r.agency === id); return x ? x.name : ""; };

// 소명 진행 (그룹 카드 안): 요청 → 회신 도착 → 영업지원팀 반영 → 임원 결정
function somBlock(s) {
  const last = s.replies[s.replies.length - 1];
  const n = S.v.support.soms.filter((x) => x.agencies.join() === s.agencies.join() && x.id <= s.id).length;
  const title = `${n > 1 ? "추가 " : ""}${esc(s.sent)} ${esc(s.from)} 소명 요청`;
  const pgs = pastGroupsFor(s.agencies);
  const who = s.from === "영업임원" ? "요청 영업임원 (결재권자) · 발송·회신 반영 영업지원팀 (대리점 창구)" : "요청·발송·회신 반영 영업지원팀 (대리점 창구)";
  const next = s.req ? "영업임원 결재로 (추가 소명 · 승인 · 반려)" : "과거 분류만 다시 계산";
  const lk = "som-" + s.id;
  let body = "";
  if (s.status === "소명 대기") body = `<div class="row"><span class="muted">대리점 회신 대기</span><button class="mockbtn small" onclick="replyInput('${s.id}')">대리점 회신 넣기</button></div>`;
  else {
    body = s.replies.map((r, i) => {
      const act = (s.status === "회신 판독 대기" && r === last) ? `<div class="decide"><span class="muted">어느 쪽이든 ${s.req ? "결과는 영업임원 결재로 돌아갑니다" : "과거 분류를 다시 계산합니다"}. 반영 안 함이면 기록은 그대로 두고, 빠진 증빙은 추가 소명 요청서에 들어갑니다.</span>
        <span class="sp"></span><button class="danger" onclick="decide('${r.id}','반영 안 함')">반영 안 함</button>
        <button onclick="editDecide('${r.id}')">고쳐서 반영</button>
        <button class="primary" onclick="decide('${r.id}','반영')">기록에 반영</button></div>` : "";
      return replyCard(r, act, { agencies: s.agencies, next });
    }).join("");
    // 반영 뒤: 회신의 회사 인지 시점이 대리점 주장뿐이라 분류가 잠정이면, 같은 자리에서 회사 기록과 대조해 확정
    const prov = s.status === "회신 판독 대기" ? [] : pastTodo(pgs).prov;
    if (prov.length) body += `<div class="kcheck"><div><b>회사 접수 기록 확인</b> <span class="muted">회신의 '회사 인지 시점'은 대리점 주장뿐이고, 그 날짜로 과거 분류가 갈립니다(잠정). 신고 접수대장 등 회사 기록과 대조해 확정합니다.</span></div>
      ${prov.map((r) => `<div class="row">${esc(r.agency)} ${esc(r.item)} '${esc(r.value)}' · ${lb("주장")}대리점 ${esc(r.known_txt)} (${esc(r.received)} 받음)<span class="sp" style="flex:1"></span><button class="small primary" onclick="knownConfirm('${r.row_id}','${r.known}')">회사 기록 확인</button></div>`).join("")}</div>`;
  }
  return `<div class="som"><div class="som-h"><b>${title}</b><span class="muted who">${who}</span><span class="sp"></span>
      <a class="chev" onclick="toggle('${lk}')">${isOpen(lk) ? "소명 요청서 접기" : "보낸 소명 요청서"}</a></div>
    ${isOpen(lk) ? `<div class="box memo">${esc(s.letter)}</div>` : ""}${body}</div>`;
}

// 검토 의견 출처 표시: 시스템 양식(계산) / AI 다듬기 / AI 실패 → 양식 그대로
function memoLabel(src) {
  if (src.includes("AI 다듬기 · ")) return lb("AI 초안") + "AI가 문장만 다듬음 · 영업지원팀 문장 수정 가능";
  if (src.includes("실패")) return lb("계산") + "AI 다듬기 실패 → 시스템 양식 그대로";
  if (src.includes("대체")) return lb("모의") + "AI 대체 문장";
  return lb("계산") + "시스템 작성 (규칙·계산값 기준) · 영업지원팀 문장 수정 가능";
}
// 상신서: 양식(요청 사항 · 대상 · 관련자 판정 · 참고)과 검토 의견 모두 시스템이 채우고, 사람이 고침 (AI는 다듬기 버튼만)
function memoDoc(f, evidence, opinion, opts = {}) {
  if (!f) return "";
  const n = f.june.length;
  const pastN = Object.values(f.past || {}).reduce((a, b) => a + b, 0);
  const op = opts.editable
    ? `<textarea id="memo-${opts.key}" style="min-height:120px" oninput="S.drafts['${opts.key}']={text:this.value,source:'${esc(opts.source || "")}'}">${esc(opinion || "")}</textarea>`
    : `<div class="memo">${esc(opinion || "")}</div>`;
  const sg = opts.sign || {};
  const sign = `<table class="sign"><tr><th>기안</th><th>결재</th></tr><tr><td>영업지원팀</td><td>영업임원</td></tr>
    <tr class="d"><td>${esc(sg.draft || "")}</td><td>${esc(sg.approve || "")}</td></tr></table>`;
  return `<div class="doc paper"><div class="doc-top"><div><div class="doc-title">상신서</div></div>${sign}</div>
    <div class="doc-row"><span class="k">요청 사항</span><span class="req">6월분 판매장려금 ${n}건 ${won(f.june_sum)}원의 지급 승인을 요청합니다. (관련자 합산이 거래처별 월 200만 원 초과)</span></div>
    <div class="doc-row"><span class="k">대상</span><span><table class="mini">${f.june.map((x) => `<tr><td>${esc(agName(x.agency))} (${esc(x.agency)})</td><td class="num">${esc(x.amount_txt)}원</td></tr>`).join("")}
      <tr><td><b>합산</b></td><td class="num"><b>${won(f.june_sum)}원</b></td></tr></table></span></div>
    <div class="doc-row"><span class="k">관련자 판정</span><span>${relLines(evidence || [])}</span></div>
    <div class="doc-row"><span class="k">검토 의견</span><span>${opts.source ? `<div style="margin-bottom:6px">${memoLabel(opts.source)}</div>` : ""}${op}</span></div>
    ${pastN ? `<div class="doc-row"><span class="k">참고</span><span>같은 그룹 1~5월 지급 ${pastN}건은 과거 지급 재검토에서 따로 처리합니다.${(f.past || {})["시점 미확인"] ? `<br><b>시점 미확인 ${f.past["시점 미확인"]}건</b> · 관계가 언제 시작됐는지 기록에 없음. 소명 요청 시 관계 시작 시점 확인 필요` : ""}</span></div>` : ""}
    <div class="muted" style="font-size:12px;margin-top:6px">금액·합산은 시스템 계산값입니다.</div></div>`;
}

// 양식 칸: [[이름, html], ...] → 표
const fieldTable = (rows) => `<table class="fields">${rows.filter((r) => r && r[1] !== "" && r[1] != null).map(([k, v]) => `<tr><th>${esc(k)}</th><td>${v}</td></tr>`).join("")}</table>`;
function autosize() { document.querySelectorAll("#modal-box textarea").forEach((ta) => { const fit = () => { ta.style.height = "auto"; ta.style.height = Math.min(Math.max(ta.scrollHeight + 4, 120), 460) + "px"; }; ta.addEventListener("input", fit); fit(); }); }

// 소명 요청 양식: 받는 곳 · 대상 · 확인할 사항 · 제출 자료 · 지급 영향 (시스템이 채움) + 공문 본문 (고칠 수 있음)
function letterFields(lp, target, from = "영업임원") {
  const first = `${lp.check.map(esc).join("<br>")}<div class="muted" style="font-size:12px">제출 자료: ${lp.docs.map(esc).join(" · ")}</div>`;
  return [["요청 · 발송", from === "영업임원" ? "요청 영업임원 (결재권자) · 발송·회신 반영 영업지원팀 (대리점 창구)" : "요청·발송·회신 반영 영업지원팀 (대리점 창구)"],
    ["받는 곳", lp.to.map((t) => `${esc(t.name)} (${esc(t.id)}) · 대표 ${esc(t.rep)}`).join("<br>")],
    target ? ["대상 장려금", target] : null,
    ...(lp.followup ? [
      ["앞선 회신", esc(lp.prev)],
      ["이번에 더 확인할 사항", `${lb("계산")}${lp.more.map(esc).join("<br>")}<div class="muted" style="font-size:12px">앞선 회신 판독의 빠진 증빙·날짜에서 가져옴</div>`],
      ["처음 요청한 사항", `<details class="inline"><summary>펼치기</summary>${first}</details>`]] : [
      ["확인할 사항", lp.check.map(esc).join("<br>")],
      ["제출 자료", lp.docs.map(esc).join(" · ")]]),
    ["회신 방법", "붙임 회신 양식(대리점 · 사유·경위 · 첨부 증빙)을 채워 이메일로 회신"],
    ["지급 영향", `${lbA(4)}${esc(S.v.pay_date_txt)}까지 결정이 안 나면 8월 초 지급으로 이월`]];
}

$("#modal").addEventListener("click", (ev) => { if (ev.target.id === "modal") closeModal(); });
load();
