// 보여 주는 층 (updated_version). 엔진과 부서별 본문(app.js)은 그대로 두고, 화면의 틀만 세 겹으로 나눈다.
//   1) 설명: 첫 화면 한 장          — 처음 보는 사람
//   2) 일:   역할별 작업함과 메뉴    — 매일 쓰는 사람
//   3) 조종: 시연과 재현            — 시연하는 사람 (날짜 진행·모의 입력·초기화는 여기에만)
// 주소(#/...)로 화면을 가리킨다: #/ 첫 화면, #/r/<역할>/<메뉴>

const ROLES = {
  sales: { title: "영업지원", tab: "영업지원팀", does: "정산 요청 접수, 200만 원 이하 전결, 임원 결재 상신, 소명 회신 확인",
    menus: [["inbox", "작업함"], ["cycle", "정산 회차"], ["past", "과거 지급 재검토"]] },
  exec: { title: "영업임원", tab: "영업임원", does: "200만 원 초과 건 결재(승인, 소명 요청, 반려), 과거 지급 사후 결재",
    menus: [["inbox", "작업함"], ["approve", "결재"], ["past", "과거 지급 재검토"]] },
  fin: { title: "회계 지급", tab: "회계·자금", does: "조건 확인, 지급 실행, 은행 반송 처리 (대사 확정은 못 함)",
    menus: [["inbox", "작업함"], ["pay", "지급과 대사"]] },
  recon: { title: "회계 대사", tab: "회계·자금", does: "은행 회신과 대사, 대사 차이의 원인 기록과 확정 (지급은 못 함)",
    menus: [["inbox", "작업함"], ["pay", "지급과 대사"]] },
  audit: { title: "내부감사", tab: "내부감사", does: "회사가 알 수 있었는데 놓친 과거 지급 검토 (종결 또는 감사 착수)",
    menus: [["inbox", "작업함"], ["audit", "과거 지급 검토"], ["past", "과거 지급 재검토"]] },
  master: { title: "거래처 정보 관리", tab: "", does: "대리점 정보(대표자·주소·계좌) 변경과 정정 접수, 변경 이력 확인",
    menus: [["inbox", "작업함"], ["mchange", "정보 변경 접수"]] },
  demo: { title: "시연 운영자", tab: "", does: "날짜 진행, 회사 밖에서 오는 모의 입력, 초기화", menus: [["demo", "시연과 재현"]] },
};
// 기록 메뉴 (모든 역할 공통): 모르는 것을 누가 아는지와 함께 관리한다
const COMMON = [["agencies", "대리점과 그룹"], ["ask", "확인 요청"], ["sens", "가정 영향"], ["hist", "처리 이력"]];
const menusOf = (k) => [...ROLES[k].menus, ...COMMON];
const TAB_HOME = { "영업지원팀": ["sales", "cycle"], "영업임원": ["exec", "approve"], "회계·자금": ["fin", "pay"], "내부감사": ["audit", "audit"] };
Object.assign(S, { page: "home", role: "sales", menu: "inbox" });

// ------------------------------------------------------------------ 주소 ↔ 화면
function readHash() {
  const m = /^#\/r\/(\w+)(?:\/(\w+))?/.exec(location.hash);
  if (m && ROLES[m[1]]) {
    S.page = "work"; S.role = m[1];
    S.menu = menusOf(m[1]).some((x) => x[0] === m[2]) ? m[2] : ROLES[m[1]].menus[0][0];
  } else S.page = "home";
}
function go(role, menu) { location.hash = role ? `#/r/${role}/${menu || ROLES[role].menus[0][0]}` : "#/"; }
window.addEventListener("hashchange", () => { readHash(); S.cycle = "2026-06"; render(); window.scrollTo(0, 0); });
readHash();

// 예전 화면의 탭 이동을 역할 이동으로 바꾼다 (본문 안의 링크들이 그대로 쓴다)
function setTab(t) {
  if (t === "과거 지급 재검토") return go(ROLES[S.role].menus.some((x) => x[0] === "past") ? S.role : "sales", "past");
  const h = TAB_HOME[t]; if (h) go(h[0], h[1]);
}
function openCycle(p) { S.cycle = p; if (S.role !== "sales" || S.menu !== "cycle") { go("sales", "cycle"); S.cycle = p; } render(); window.scrollTo(0, 0); }
async function reset() {
  if (!(await confirmBox("초기화", "사건 기록을 비우고 7/1 아침으로 돌아갑니다. 원본 데이터는 그대로입니다."))) return;
  const r = await fetch(`/api/reset`, { method: "POST" });
  Object.assign(S, { ext: true, cycle: "2026-06", fcls: "", fst: "", open: {}, drafts: {} });
  S.v = await r.json(); render(); window.scrollTo(0, 0);
}

// ------------------------------------------------------------------ 틀
function render() {
  if (!S.v) return;
  document.body.classList.toggle("home", S.page === "home");
  if (S.page === "home") {
    $("#top").innerHTML = `<div class="in"><div class="brand"><span class="logo">S</span><span><b>SAMPLE GROUP</b><small>SAMPLE COSMETICS</small></span></div></div>`;
    $("#side").innerHTML = ""; $("#notice").innerHTML = ""; $("#change").innerHTML = ""; $("#foot").innerHTML = "";
    $("#main").innerHTML = relabel(renderHome());
    return;
  }
  const role = ROLES[S.role], v = S.v;
  BASIS_TXT.A1 = unkOf("U1").status === "회신" ? "가정1만으로 판정 (변경 이력 확인됨)" : "잠정 · 변경 이력 미확인";
  S.tab = S.menu === "past" ? "과거 지급 재검토" : role.tab;
  $("#top").innerHTML = `<div class="in">
    <div class="brand" onclick="go()" style="cursor:pointer" title="첫 화면"><span class="logo">S</span><span><b>장려금 처리실</b><small>SAMPLE COSMETICS</small></span></div>
    <span class="sp"></span>
    <div class="when"><div class="d">업무 기준일 ${esc(v.today_txt)}</div><div class="pd">6월분 지급일 ${esc(v.pay_date_txt)}</div></div>
    <span class="who">${esc(role.title)}</span><button onclick="go()">역할 바꾸기</button></div>`;
  const badge = (menu) => {
    const n = menu === "inbox" ? inboxRows(S.role).length : menu === "past" ? (v.badges["과거 지급 재검토"] || 0)
      : menu === "ask" ? v.unknowns.filter((u) => u.status === "미확인").length : 0;
    return n ? `<span class="badge ${menu === "inbox" ? "" : "gray"}" title="${menu === "ask" ? "아직 묻지 않은 것" : ""}">${n}</span>` : "";
  };
  $("#side").innerHTML = `<div class="side-h">${esc(role.title)}</div>
    ${role.menus.map(([k, t]) => `<div class="mn ${S.menu === k ? "on" : ""}" onclick="go('${S.role}','${k}')"><span>${esc(t)}</span><span class="sp"></span>${badge(k)}</div>`).join("")}
    <div class="side-h sp2">기록</div>
    ${COMMON.map(([k, t]) => `<div class="mn ${S.menu === k ? "on" : ""}" onclick="go('${S.role}','${k}')"><span>${esc(t)}</span><span class="sp"></span>${badge(k)}</div>`).join("")}
    <div class="side-h sp2">원본 CSV</div>
    ${RAWS.map((r) => `<div class="srcf" onclick="openRawFile('${r.f}')" title="${esc(r.f)} · 읽기 전용"><span>${lb("원본")}${esc(r.t)} <em>${r.n}행</em></span><small>${esc(r.f.replace(".csv", ""))}</small></div>`).join("")}
    <div class="integ ${v.integrity.ok ? "ok" : "bad"}" onclick="showIntegrity()">${v.integrity.ok ? "원본과 일치 ✓" : "원본과 다름"}<small>SHA-256 ${v.integrity.files.length}개 파일</small></div>`;
  $("#notice").innerHTML = "";
  if (["inbox", "demo", "ask", "mchange", "hist", "sens", "agencies"].includes(S.menu)) $("#change").innerHTML = ""; else renderChange();
  let h = "";
  if (S.menu === "inbox") h = renderInbox();
  else if (S.menu === "demo") h = renderDemo();
  else if (S.menu === "cycle") h = cycleChips() + (isPastCycle() ? renderPastCycle(v.support.cycles.find((c) => c.period === S.cycle)) : renderSupport() + riskCard());
  else if (S.menu === "approve") h = renderExec();
  else if (S.menu === "pay") h = sodStrip() + recheckStrip() + condCards() + openNote("U9") + renderAcct();
  else if (S.menu === "sens") h = renderSens();
  else if (S.menu === "agencies") h = renderAgencies();
  else if (S.menu === "hist") h = renderHistory();
  else if (S.menu === "audit") h = openNote("U1") + openNote("U2") + renderAudit();
  else if (S.menu === "past") h = openNote("U1") + renderPast();
  else if (S.menu === "ask") h = renderUnknowns();
  else if (S.menu === "mchange") h = renderMasterChange();
  $("#main").innerHTML = relabel(h);
  renderFoot();
  ["#change", "#top"].forEach((s) => { $(s).innerHTML = relabel($(s).innerHTML); });
}
function cycleChips() {
  return `<div class="cycs">${S.v.support.cycles.map((c) => `<button class="${S.cycle === c.period ? "on" : ""}" onclick="S.cycle='${c.period}';render()">${esc(c.label)}
    <small>${c.review ? `재검토 ${c.review}` : esc(c.status)}</small></button>`).join("")}</div>`;
}
function renderFoot() {
  $("#foot").innerHTML = relabel(`<div class="legend">
    <div class="row lg"><span class="k k2">자료</span>
      <span>${lb("원본")}원본 사실</span><span>${lb("계산")}시스템 계산</span><span>${lb("주장")}증빙 없이 대리점이 말한 것</span>
      <span>${lbA("")}원본에 없어 정한 것</span><span>${lb("모의")}시연용 합성 입력</span><span>${lb("AI 추출")}사람 확인 전 AI 값</span></div></div>`);
}

// ------------------------------------------------------------------ 1) 설명: 첫 화면 한 장
function renderHome() {
  const h = S.v.home, g = h.groups.find((x) => x.over) || h.groups[0];
  const num = (n, t, l) => `<div class="hn"><b>${n}</b><span>${t} ${lb(l)}</span></div>`;
  const steps = [
    ["접수와 관련자 검사", "6월 정산 요청 40건을 받고, 대리점 50곳에서 대표자·주소·계좌가 2개 이상 겹치는 곳을 묶는다"],
    ["전결 또는 임원 결재", "묶인 대리점은 월 합산으로 본다. 200만 원 이하는 영업지원 전결, 넘으면 영업임원 결재"],
    ["소명과 회신 판독", "임원이 소명을 요청하면 대리점 회신을 AI가 읽고, 영업지원이 확인해 반영한다"],
    ["지급 직전 재확인, 지급과 대사", "지급 버튼을 누르기 직전까지 한도와 수취계좌를 다시 판정한다. 은행 회신과 금액·계좌를 자동으로 대조한다"],
    ["정보가 바뀌면 다시 판정", "입금·신고·회신으로 정보가 바뀔 때마다 이번 회차와 과거 지급을 다시 본다"],
    ["과거 지급 재검토", "이미 나간 돈은 회사가 그때 알 수 있었는지로 나눠 내부감사, 사후 결재, 소명으로 보낸다"],
  ];
  return `<div class="home">
    <div class="eyebrow">판매장려금 지급과 내부감사</div>
    <h1>이름이 다른 대리점도, 관련된 곳이면 합쳐서 한도를 봅니다.</h1>
    <p class="lead">대리점 하나씩 보면 모두 200만 원 아래라 영업지원 전결로 나갑니다. 관련된 곳을 묶어 합산하면 결재 경로가 달라집니다.</p>
    <div class="hnums">
      ${num(h.agencies + "곳", `대리점 (장려금 대상 ${h.eligible}곳)`, "원본")}
      ${num(h.june_n + "건", "6월 지급 요청", "원본")}
      ${num(h.june_sum_txt + "원", "6월 요청 합계", "계산")}
      ${num(h.limit_txt + "원", "거래처별 월 전결 한도", "원본")}
    </div>
    ${g ? `<h2>대표 사례</h2><div class="hflow">
      <div><small>이름이 다른 대리점 ${g.members.length}곳</small><b>${g.members.map((m) => esc(m.id + " " + m.name)).join(", ")}</b></div>
      <div><small>겹치는 정보 ${lb("원본")}</small><b>${g.items.map(esc).join(", ")}</b></div>
      <div><small>6월 합산 ${lb("계산")}</small><b>${g.sum_txt}원</b><span>한도 ${h.limit_txt}원 초과</span></div>
      <div class="end"><small>승인권자</small><b>영업임원 결재</b><span>근거 확인 후 결정</span></div></div>` : ""}
    <h2>업무 흐름</h2>
    <div class="hsteps">${steps.map(([t, d], i) => `<div><i>${i + 1}</i><b>${t}</b><span>${d}</span></div>`).join("")}</div>
    <h2>역할을 골라 들어가기</h2>
    <p class="muted" style="margin:-4px 0 10px">시연용 화면이라 로그인 없이 역할을 고릅니다. 역할마다 자기 작업함과 메뉴만 보입니다.</p>
    <div class="hroles">${Object.entries(ROLES).map(([k, r]) => `<a class="${k === "demo" ? "demo" : ""}" onclick="go('${k}')"><b>${esc(r.title)}</b><span>${esc(r.does)}</span>${k !== "demo" && inboxRows(k).length ? `<em>할 일 ${inboxRows(k).length}</em>` : ""}</a>`).join("")}</div>
    <h2>표시 구분</h2>
    <div class="hlegend">
      <span>${lb("원본")}원본 파일의 사실</span><span>${lb("계산")}원본으로 계산한 값</span><span>${lb("주장")}대리점이 말한 것 (확인 전)</span>
      <span>${lb("가정")}원본에 없어 정한 것</span><span>${lb("모의")}시연용 합성 입력</span><span>${lb("AI 추출")}사람 확인 전 AI 값</span>
    </div>
    <p class="muted" style="font-size:12px">결정은 언제나 사람이 합니다. 시스템은 부정을 판정하지 않고 지급을 일괄 중단하지 않습니다.
      <a class="integ-in ${S.v.integrity.ok ? "ok" : "bad"}" onclick="showIntegrity()">원본 데이터 ${S.v.integrity.ok ? "변경 없음 (해시 일치) ✓" : "변경됨"}</a></p>
  </div>`;
}

// ------------------------------------------------------------------ 2) 일: 작업함
// 한 줄 = 내가 지금 할 일 하나. 엔진이 이미 계산해 둔 상태에서 뽑는다.
function dueTxt() {
  const v = S.v;
  if (v.cycle_status === "지급 마감") return "";
  return v.d_minus === null ? `<span class="due late">지급일 ${esc(v.pay_date_txt)} 지남 · 8월 초로 이월</span>` : `<span class="due">${v.d_minus === 0 ? "오늘 지급일" : "D-" + v.d_minus} · ${esc(v.pay_date_txt)}</span>`;
}
function inboxRows(role) {
  const v = S.v, rows = [], add = (kind, text, menu, due = true) => rows.push({ kind, text, menu, due });
  if (role === "sales") {
    const s = v.support;
    if (!s.intake_done) add("접수", "6월 정산 요청 40건 접수하기", "cycle", false);
    if (s.jeon.length) add("전결", `전결 가능 ${s.jeon.length}건 · ${s.jeon_sum_txt}원`, "cycle");
    s.sang.forEach((g) => add("상신", `${g.label} · 6월 합산 ${g.sum_txt}원 → 임원 결재 상신`, "cycle"));
    s.soms.filter((x) => x.status === "회신 판독 대기").forEach((x) => add("회신 확인", `${x.label} 소명 회신 도착 · AI 판독 확인 후 반영 여부 결정`, "cycle"));
    s.locked.forEach((x) => add("계좌 확인", `${x.rb} ${x.name} 수취계좌 변경 · 증빙 확인`, "cycle"));
    if (s.close.can_close) add("마감", "6월 회차 마감 · 기록 보관", "cycle", false);
  } else if (role === "exec") {
    v.exec.open.filter((r) => r.status === "임원 결재 대기").forEach((r) => add(r.cond && r.cond.status !== "확인 대기" ? "재결정" : "결재",
      `${r.label} · 합산 ${r.sum_now_txt}원${r.cond && r.cond.status !== "확인 대기" ? ` · 회계 조건 ${r.cond.status}` : ""}`, "approve"));
    if (v.exec.post.length) add("사후 결재", `과거 지급 ${v.exec.post.length}건 · ${v.exec.post_sum_txt}원 (사후 판명)`, "approve", false);
  } else if (role === "recon") {
    const a = v.acct;
    a.rows.filter((x) => x.status === "대사 차이").forEach((x) => add("대사 확정", `${x.rb} ${x.name} · 대사 차이 원인 확인 후 확정`, "pay", false));
    a.rows.filter((x) => x.bank_recheck && x.bank_recheck.open).forEach((x) => add("재확인", `${x.rb} 은행 결과 재확인`, "pay", false));
  } else if (role === "fin") {
    const a = v.acct;
    v.conds.filter((c) => c.open).forEach((c) => rows.push({ kind: "조건 확인", text: `임원 조건부 승인 ${c.sum_txt}원 · ${c.condition}`, menu: "pay",
      dueHtml: `<span class="due">${c.due_left === null ? "기한 지남" : "D-" + c.due_left} · ${esc(c.due)}</span>` }));
    if (a.can_execute) add("지급", `지급 실행 ${a.ready.length}건 · ${a.ready_sum_txt}원`, "pay");
    a.rows.filter((x) => x.status === "지급 반려").forEach((x) => add("지급 반려", `${x.rb} ${x.name} · 수취계좌 확인 요청`, "pay", false));
  } else if (role === "audit") {
    v.audit.cards.filter((c) => c.status === "검토 대기").forEach((c) => add("검토", `${c.label} · 과거 지급 ${c.n}건 ${c.sum_txt}원 (통제 미비 의심)`, "audit", false));
  }
  v.unknowns.filter((u) => u.who === role && u.status === "요청 중").forEach((u) =>
    rows.push({ kind: "확인 요청", text: `${u.title} (${u.by || ""} 요청)`, menu: "ask", due: false, dueHtml: unkDue(u) }));
  return rows;
}
// 내 차례가 아닌 건: 누구 차례인지별로 센다
function othersRows(role) {
  const mine = ROLES[role].tab, cnt = {};
  (S.v.support.all || []).forEach((x) => {
    if (!x.turn || x.turn === "끝" || x.turn.startsWith(mine)) return;
    cnt[x.turn] = (cnt[x.turn] || 0) + 1;
  });
  return Object.entries(cnt);
}
function renderInbox() {
  const role = ROLES[S.role], rows = inboxRows(S.role), others = othersRows(S.role);
  return `<div class="pagehead"><h2>작업함</h2><p class="muted">${esc(role.title)} · ${esc(role.does)}</p></div>
    <div class="card inbox"><div class="h"><b>내가 처리할 일 ${rows.length}건</b></div>
      ${rows.length ? `<table><tr><th style="width:92px">종류</th><th>할 일</th><th style="width:210px">기한</th><th style="width:70px"></th></tr>
        ${rows.map((r) => `<tr><td><span class="kind">${esc(r.kind)}</span></td><td>${esc(r.text)}</td><td>${r.dueHtml || (r.due ? dueTxt() : "")}</td>
          <td class="r"><button class="primary small" onclick="go('${S.role}','${r.menu}')">열기</button></td></tr>`).join("")}</table>`
      : `<p class="muted pad">지금 내 차례인 일이 없습니다.</p>`}</div>
    <div class="card inbox"><div class="h"><b>다른 담당자 처리 대기</b><span class="muted"> · 6월분 요청 중 내 차례가 아닌 건</span></div>
      ${others.length ? `<table>${others.map(([t, n]) => `<tr><td>${esc(t)}</td><td class="r" style="width:80px">${n}건</td></tr>`).join("")}</table>` : `<p class="muted pad">없습니다.</p>`}</div>`;
}

// ------------------------------------------------------------------ 3) 조종: 시연과 재현
function renderDemo() {
  const v = S.v;
  return `<div class="pagehead"><h2>시연과 재현</h2><p class="muted">시연을 조종하는 버튼은 여기에만 있습니다. 일하는 화면에는 없습니다.</p></div>
    ${scenarioBlock()}
    <div class="pagehead" style="margin-top:22px"><h2 style="font-size:18px">직접 조종</h2></div>
    <div class="card demo"><div class="h"><b>업무 기준일</b> ${lbA(4)}</div>
      <p>오늘 <b>${esc(v.today_txt)}</b> · 6월분 지급일 ${esc(v.pay_date_txt)}</p>
      <div class="row"><button class="primary" onclick="advance()">다음 영업일로 ▶</button><span class="muted">지급일이 지나면 결정이 안 난 건은 다음 회차로 이월됩니다.</span></div></div>
    <div class="card demo"><div class="h"><b>회사 밖에서 오는 정보</b> ${lb("모의")}</div>
      <p class="muted">요청하지 않았는데 들어오는 입금과 대리점 정보 신고입니다. 소명 회신과 은행 회신은 요청한 화면(정산 회차, 지급과 대사)에서 넣습니다.</p>
      <div class="row"><button class="mockbtn" onclick="mockInput()">모의 입금·신고 넣기</button></div></div>
    <div class="card demo"><div class="h"><b>화면에 없는 부서의 회신</b> ${lb("모의")}</div>
      <p class="muted">운영진·영업처럼 이 화면에 역할이 없는 부서에 보낸 확인 요청은 여기서 대신 답합니다.</p>
      ${v.unknowns.filter((u) => u.who === "ext" && u.status === "요청 중").map((u) => `<div class="row" style="margin-bottom:6px"><span>${esc(u.title)} <span class="muted">→ ${esc(u.who_txt)}</span></span><span style="flex:1"></span><button class="mockbtn small" onclick="answerUnknown('${u.id}')">모의 회신 넣기</button></div>`).join("") || `<p class="muted">지금 기다리는 요청이 없습니다.</p>`}</div>
    <div class="card demo"><div class="h"><b>처음으로</b></div>
      <p class="muted">사건 기록을 비우고 7/1 아침으로 돌아갑니다. 방문자마다 기록이 따로라 다른 사람 화면에는 영향이 없습니다.</p>
      <div class="row"><button class="resetbtn" onclick="reset()">초기화</button></div></div>
    <div class="card demo"><div class="h"><b>역할 화면으로 가기</b></div>
      <div class="row">${Object.entries(ROLES).filter(([k]) => k !== "demo").map(([k, r]) => `<button onclick="go('${k}')">${esc(r.title)}${inboxRows(k).length ? ` <span class="badge">${inboxRows(k).length}</span>` : ""}</button>`).join("")}</div></div>`;
}

// ------------------------------------------------------------------ 확인 요청: 모르는 것 → 누가 아나 → 그 사람의 할 일
// 가정은 "답이 올 때까지 쓰는 임시값"으로만 남는다. 닫힌 문장("이렇게 봅니다") 대신 열린 문장으로 보여 준다.
const GRADE_CLS = { "표시만": "g0", "조건부 멈춤": "g1", "판단 변경": "g2" };
const gradePill = (g) => `<span class="grade ${GRADE_CLS[g] || ""}">${esc(g)}</span>`;
const unkOf = (id) => S.v.unknowns.find((u) => u.id === id);
function unkDue(u) {
  if (u.status !== "요청 중") return "";
  return u.overdue ? `<span class="due late">기한 ${esc(u.due)} 지남</span>` : `<span class="due">D-${u.due_left} · ${esc(u.due)}</span>`;
}
function unkStatus(u) {
  if (u.status === "회신") return `<span class="st ok">확인됨</span><div class="ans">${u.label ? lb(u.label) : ""}${esc(u.answer)}<small> · ${esc(u.answered_by || "")} ${esc(u.answered || "")}</small></div>${typeof unkEffect === "function" && unkEffect(u) ? `<div class="eff">→ ${esc(unkEffect(u))}</div>` : ""}`;
  if (u.status === "요청 중") return `<span class="st ask">요청 중</span> ${unkDue(u)}${u.overdue ? `<div class="ans late">${esc(u.late)}</div>` : ""}`;
  return `<span class="st un">미확인</span>`;
}
function unkAction(u) {
  const mine = u.who === S.role, demoExt = u.who === "ext" && S.role === "demo";
  if (u.who === "flow") return `<span class="muted" style="font-size:12px">${esc(u.who_txt.replace(/\s*\(.*/, ""))} 회신으로 답이 옴</span>`;
  if (u.status === "회신") return `<button class="small" onclick="answerUnknown('${u.id}')">다시 기록</button>`;
  if (mine || demoExt) return `<button class="primary small" onclick="answerUnknown('${u.id}')">${demoExt ? "모의 회신 넣기" : "확인 결과 입력"}</button>`;
  if (u.status === "요청 중") return "";
  return `<button class="small" onclick="requestUnknown('${u.id}')">확인 요청</button>`;
}
function renderUnknowns() {
  const us = S.v.unknowns, mine = us.filter((u) => u.who === S.role && u.status === "요청 중");
  const cnt = (f) => us.filter(f).length;
  return `<div class="pagehead"><h2>확인 요청</h2><p class="muted">원본만으로는 알 수 없는 사실과 규칙입니다. 가정으로 덮지 않고, 아는 사람에게 묻습니다. 답이 올 때까지는 "지금 처리"대로 진행합니다.</p></div>
    <div class="unums">
      <div><b>${mine.length}</b><span>내가 답할 것</span></div>
      <div><b>${cnt((u) => u.status === "요청 중")}</b><span>회신 기다리는 중</span></div>
      <div><b>${cnt((u) => u.status === "미확인")}</b><span>아직 묻지 않은 것</span></div>
      <div><b>${cnt((u) => u.status === "회신")}</b><span>확인된 것</span></div>
    </div>
    <div class="card inbox unk"><table>
      <tr><th>모르는 것</th><th style="width:52px">종류</th><th style="width:96px">영향</th><th style="width:150px">아는 사람</th><th style="width:30%">지금 처리 (답이 오기 전)</th><th style="width:170px">상태</th><th style="width:110px"></th></tr>
      ${us.map((u) => `<tr class="${u.who === S.role && u.status === "요청 중" ? "mine" : ""}">
        <td><b>${esc(u.title)}</b><div class="uid">${esc(u.id)}${u.assume ? ` · 예전 표시 가정${u.assume}` : ""}</div></td>
        <td>${esc(u.kind)}</td>
        <td>${gradePill(u.grade)}${u.blocks ? `<div class="blk">잠금: ${esc(u.blocks)}</div>` : ""}</td>
        <td>${esc(u.who_txt)}</td>
        <td>${esc(u.now)}<div class="iff">답이 다르면: ${esc(u.if)}</div></td>
        <td>${unkStatus(u)}</td>
        <td class="r">${unkAction(u)}</td></tr>`).join("")}
    </table></div>
    <div class="gradehelp">
      <span>${gradePill("표시만")} 답이 어떻게 와도 지금 누구의 결정도 안 바뀜 → 꼬리표만</span>
      <span>${gradePill("조건부 멈춤")} 틀리면 되돌리기 어려움 → 적힌 것만 잠금</span>
      <span>${gradePill("판단 변경")} 다시 계산하면 됨 → 임시값으로 진행, 결과는 잠정</span>
    </div>`;
}
// 열린 문장: "모른다 · 지금은 이렇게 처리 · 아는 사람 · 물어보기"
function openNote(id) {
  const u = unkOf(id); if (!u) return "";
  const act = u.status === "회신" ? "" : u.status === "요청 중" ? "" : (u.who !== "flow" && u.who !== S.role ? `<button class="small" onclick="requestUnknown('${u.id}')">확인 요청</button>` : "");
  return `<div class="opennote ${u.status === "회신" ? "done" : ""}">
    <span class="st ${u.status === "회신" ? "ok" : u.status === "요청 중" ? "ask" : "un"}">${u.status === "회신" ? "확인됨" : u.status === "요청 중" ? "요청 중" : "미확인"}</span>
    <div class="tx"><b>${esc(u.title)}</b>
      ${u.status === "회신" ? `<div>${u.label ? lb(u.label) : ""}확인 결과: ${esc(u.answer)} <span class="muted">(${esc(u.answered_by || "")} ${esc(u.answered || "")})</span></div>`
      : `<div>지금은: ${esc(u.now)}</div><div class="muted">아는 사람: ${esc(u.who_txt)} · 영향 ${gradePill(u.grade)}${u.blocks ? ` 잠금: ${esc(u.blocks)}` : ""} ${unkDue(u)}</div>`}</div>
    <span class="sp"></span>${act}<a class="more" onclick="go('${S.role}','ask')">확인 요청 목록</a></div>`;
}
function showAssumptions() { closeModal(); go(S.page === "work" ? S.role : "sales", "ask"); }
async function requestUnknown(id) {
  const u = unkOf(id);
  if (!(await confirmBox(`확인 요청: ${u.who_txt}`, `${esc(u.title)}<br><span class="muted">기한 5영업일. ${esc(u.late)}</span>`))) return;
  await send({ type: "unknown_request", id, to: u.who_txt, title: u.title, actor: ROLES[S.role].title });
}
const ANSWER_CHIPS = {
  U1: ["변경 이력 없음: 1~5월에도 지금 값과 같았음", "변경 이력 있음: 정보 변경 접수에 입력함"],
  U2: ["회사 접수 기록 있음 (지급일 전)", "회사 접수 기록 없음", "확인 불가"],
  U3: ["합산액이 적혀 있었음", "합산액이 없었음", "확인 불가"],
  U6: ["회수 계획 확인: 지급 가능", "회수 계획 없음: 지급 보류 필요", "규정 없음: 건별로 임원이 결정"],
};
async function answerUnknown(id) {
  const u = unkOf(id), ext = u.who === "ext";
  const t = await ask(`${ext ? "[모의] " : ""}확인 결과: ${u.title}`, { note: `아는 사람: ${esc(u.who_txt)}${ext ? " · 이 화면에 없는 부서라 시연용으로 대신 넣습니다" : ""}<br>지금 처리: ${esc(u.now)}`,
    chips: ANSWER_CHIPS[id] || [], ph: "확인한 내용과 근거 (필수)" });
  if (t === null) return;
  await send({ type: "unknown_answer", id, answer: t, actor: ext ? u.who_txt.replace(/\s*\(.*/, "") : ROLES[S.role].title, label: ext ? "모의" : "" });
}
// 거래처 정보 관리: 정보 변경·정정을 한 사람의 업무로
function renderMasterChange() {
  const u = unkOf("U1");
  return `<div class="pagehead"><h2>정보 변경 접수</h2><p class="muted">대리점의 대표자·주소·정산계좌 변경과 정정을 받아 기록합니다. 기록하면 관련자 그룹과 과거 분류가 다시 계산됩니다.</p></div>
    ${openNote("U1")}
    <div class="card demo"><div class="h"><b>변경·정정 입력</b></div>
      <p class="muted">변경은 옛 기록을 남기고(언제부터 바뀌었는지), 정정은 증빙이 있을 때만 옛 기록을 근거에서 뺍니다. 변경일을 과거로 넣으면 변경 이력이 됩니다.</p>
      <div class="row"><button class="primary" onclick="mockInput();document.getElementById('mk-2').click()">대리점 정보 변경·정정 입력</button></div></div>
    <div class="card inbox"><div class="h"><b>기록된 변경 ${S.v.ledger_changes.length}건</b></div>
      ${S.v.ledger_changes.length ? `<table>${S.v.ledger_changes.map((l) => `<tr><td style="width:60px">${esc(l.date)}</td><td>${esc(l.text)}</td></tr>`).join("")}</table>` : `<p class="muted pad">아직 없습니다. 원본 마스터는 지금 값 한 장뿐이고 변경 이력이 없습니다.</p>`}</div>`;
}

// ------------------------------------------------------------------ 누구의 걱정인가: 미수금 → 회계
// 미수금은 막는 규칙으로 쓰지 않는다. 관련자 그룹 건은 임원이 조건부 승인하면 회계가 확인하고, 나머지는 위험 표시만.
function arBlock(ids) {
  const ar = S.v.ar, tot = ids.reduce((a, id) => a + ((ar[id] || {}).balance || 0), 0), o90 = ids.reduce((a, id) => a + ((ar[id] || {}).over90_sum || 0), 0),
    n90 = ids.reduce((a, id) => a + ((ar[id] || {}).over90_n || 0), 0);
  if (!tot) return "";
  return `<div class="gsec">회계의 걱정 · 미수금</div>
    <div class="rel"><span>${lb("원본")}receivables.csv · 이 그룹이 아직 안 낸 돈 <b>${won(tot)}원</b>${n90 ? ` · 90일 초과 ${n90}건 <b class="badtx">${won(o90)}원</b>` : ""}</span></div>
    <div class="muted" style="font-size:12px">지급을 막는 규칙은 아닙니다 (규정 미확인 U6). 걸리면 [조건부 승인]으로 회계 확인을 조건으로 걸 수 있습니다.</div>`;
}
function versionLine(r) {
  const vs = r.versions || []; if (vs.length < 2) return vs.length ? `<div class="docver"><b>결재 문서 v1</b> · ${esc(vs[0].date)} 최초 상신</div>` : "";
  return `<div class="docver multi"><b>결재 문서 v${vs.length}</b> (수정본) · 다시 올라온 이유: <b>${esc(vs[vs.length - 1].why)}</b>
    <div class="vs">${vs.map((x) => `<span>v${x.v} ${esc(x.date)} ${esc(x.why)}</span>`).join("")}</div></div>`;
}
function condLine(r) {
  const c = r.cond; if (!c) return versionLine(r);
  return versionLine(r) + condLineOnly(r);
}
function condLineOnly(r) {
  const c = r.cond;
  const cls = c.status === "확인됨" ? "okb" : c.status === "확인 대기" ? "" : "badb";
  return `<div class="banner cond ${cls}"><b>조건부 승인</b> · 조건: ${esc(c.condition)} · ${c.status === "확인 대기" ? `회계·자금 확인 대기 (기한 ${esc(c.due)})` : `${esc(c.status)}${c.note ? ` · ${esc(c.note)}` : ""} (${esc(c.answered || "")})`}
    ${["확인 못 함", "기한 지남"].includes(c.status) ? `<div style="font-weight:400">승인이 풀렸습니다. 다시 결정해 주세요.</div>` : ""}</div>`;
}
async function execConditional(id) {
  const r = S.v.exec.open.find((x) => x.id === id), ids = reqIds(r), ar = S.v.ar;
  const tot = ids.reduce((a, i) => a + ((ar[i] || {}).balance || 0), 0), o90 = ids.reduce((a, i) => a + ((ar[i] || {}).over90_sum || 0), 0);
  const t = await ask(`조건부 승인 · ${ids.join(" · ")}`, {
    note: `승인하되, 다른 부서의 확인을 조건으로 겁니다. 확인 전까지 이 ${r.items.length}건만 지급이 멈추고, 확인하지 못하면 승인이 풀려 다시 올라옵니다.`,
    fields: [["대상", `6월분 ${r.items.length}건 · ${esc(r.sum_now_txt)}원`], ["확인할 곳", "회계·자금 (기한 5영업일)"],
      ["근거", `${lb("원본")}이 그룹 미수금 ${won(tot)}원 · 90일 초과 ${won(o90)}원`]],
    chips: ["회계가 미수금 회수 계획을 확인한 뒤 지급", "90일 초과 미수금 일부 입금 확인 뒤 지급"], ph: "조건 (필수)", ok: "조건부 승인" });
  if (t) send({ type: "exec_conditional", req: id, condition: t });
}
function condCards() {
  const cs = S.v.conds; if (!cs.length) return "";
  return cs.map((c) => `<div class="card gcard condcard ${c.open ? "" : "closed"}">
    <div class="ghead"><h3>조건 확인 요청 · ${c.members.map((m) => esc(m.id)).join(" · ")}</h3>
      <span class="pill ${c.open ? "warn" : c.status === "확인됨" ? "ok" : "bad"}">${esc(c.open ? "회계 확인 대기" : c.status)}</span><span class="sp"></span>
      <span class="amt">${c.rbs.length}건 · <b>${esc(c.sum_txt)}원</b></span></div>
    <div style="padding:0 20px 14px">
      <div class="info">영업임원 조건부 승인 (${esc(c.asked)}) · 조건: <b>${esc(c.condition)}</b> · ${c.open ? `기한 ${esc(c.due)}${c.due_left !== null ? ` (D-${c.due_left})` : ""} · 지나면 임원에게 돌아감` : `${esc(c.status)} · ${esc(c.note || "")} (${esc(c.answered || "")})`}</div>
      <table class="artbl"><tr><th>대리점</th><th class="r">${lb("원본")}미수금 잔액</th><th class="r">90일 초과</th><th>내역 (잔액 · 연체일)</th></tr>
        ${c.members.map((m) => `<tr><td>${esc(m.id)} ${esc(m.name)}</td><td class="r">${esc(m.balance_txt)}원</td><td class="r ${m.over90_n ? "badtx" : ""}">${m.over90_n}건 ${esc(m.over90_sum_txt)}원</td>
          <td class="muted">${m.rows.map((x) => `${esc(x.id)} ${esc(x.balance_txt)}(${x.days}일)`).join(", ")}</td></tr>`).join("")}</table>
      ${c.open ? `<div class="row end" style="margin-top:10px"><button class="danger" onclick="condReply('${c.req}',false)">확인 못 함 → 임원 재결정</button><button class="primary" onclick="condReply('${c.req}',true)">확인됨 → 지급 예정</button></div>` : ""}
    </div></div>`).join("");
}
async function condReply(req, ok) {
  const t = await ask(ok ? "조건 확인됨 → 지급 예정" : "조건을 확인하지 못함 → 임원 재결정", {
    note: ok ? "확인한 내용과 근거를 남깁니다. 이 건들은 지급 예정으로 넘어갑니다." : "확인하지 못한 사유를 남깁니다. 승인이 풀리고 임원이 다시 결정합니다.",
    chips: ok ? ["회수 계획 확인: 7월 중 분할 입금 약정", "90일 초과분 일부 입금 확인"] : ["회수 계획 없음", "대리점 연락 안 됨"], ph: "확인 내용 (필수)" });
  if (t) send({ type: "cond_reply", req, ok, note: t });
}
// 단독 대리점의 연체: 위험 표시만 (막으면 일괄 지급 중단이 된다)
function riskCard() {
  const v = S.v, rows = (v.support.all || []).filter((x) => (x.group || []).length < 2 && (v.ar[x.agency] || {}).over90_n);
  if (!rows.length) return "";
  const open = isOpen("risk");
  return `<div class="card inbox risk"><div class="h"><b>확인할 위험 · 미수금 90일 초과 ${rows.length}곳</b> <span class="grade">표시만</span>
      <span class="muted"> 지급을 막지 않습니다. 연체로 막으면 6월 대상 40곳 중 대부분이 걸려 일괄 중단이 됩니다 (U6)</span>
      <a class="more" style="float:right;cursor:pointer;color:var(--brand-ink);font-size:12px" onclick="toggle('risk')">${open ? "접기" : "펼치기"}</a></div>
    ${open ? `<table><tr><th>대리점</th><th class="r">6월 장려금</th><th class="r">${lb("원본")}미수금 잔액</th><th class="r">90일 초과</th><th class="r">최장 연체</th></tr>
      ${rows.map((x) => { const a = v.ar[x.agency]; return `<tr><td>${esc(x.agency)} ${esc(x.name)}</td><td class="r">${esc(x.amount_txt)}원</td><td class="r">${esc(a.balance_txt)}원</td><td class="r">${a.over90_n}건 ${esc(a.over90_sum_txt)}원</td><td class="r">${a.max_days}일</td></tr>`; }).join("")}</table>` : ""}</div>`;
}
// 감사 착수는 되돌리기 어렵다 → 회사 기록 확인(U2·U3)이 끝나기 전에는 잠근다. 종결(통제 보완)은 그대로 가능.
function auditStartButton(cd) {
  const need = ["U2", "U3"].map(unkOf).filter((u) => u.status !== "회신" && !u.overdue);
  if (!need.length) return `<button onclick="auditDecide('${cd.key}','감사 착수')">감사 착수</button>`;
  return `<button disabled title="${esc(need.map((u) => u.title).join(" / "))}">감사 착수 🔒</button><span class="lockwhy">확인 대기: ${need.map((u) => esc(u.id)).join("·")} (영업지원)</span>`;
}

// ------------------------------------------------------------------ 이름 붙여 꺼내기
// 엔진이 이미 하던 일(사건마다 다시 판정, 사건 기록)에 이름을 붙여 화면에 꺼낸다.
function recheckStrip() {
  const r = S.v.recheck;
  return `<div class="recheck"><b>지급 직전 재확인</b><span>정보가 바뀔 때마다, 그리고 [지급 실행]을 누르는 순간까지 관련자 합산·한도·수취계좌를 다시 판정합니다.</span>
    <span class="muted">지금까지 사건 ${r.n_events}건마다 재판정 · 승인 뒤 한도 초과로 지급 목록에서 뺀 건 ${r.moved} · 계좌가 바뀌어 지급을 잠근 건 ${r.locked}</span></div>`;
}
function showIntegrity() {
  const x = S.v.integrity;
  modal(`<h3>원본 데이터 검증</h3><p class="muted">판정에 쓰는 CSV(data/raw)가 처음 만든 그대로인지, 만들 때 계산해 둔 SHA-256과 비교합니다. 시연 중에는 이 파일을 고치지 않습니다.</p>
    <table><tr><th>파일</th><th>원본 경로</th><th>SHA-256 앞 12자</th><th>결과</th></tr>
    ${x.files.map((f) => `<tr><td>${lb("원본")}${esc(f.file)}</td><td class="muted" style="font-size:12px">${esc(f.origin)}</td><td><code>${esc(f.sha)}</code></td><td>${f.ok ? `<span class="st ok">일치</span>` : `<span class="st un">다름</span>`}</td></tr>`).join("")}</table>
    <div class="row end" style="margin-top:10px"><button class="primary" onclick="closeModal()">닫기</button></div>`, "wide");
}
function csvDownload(name, head, rows) {
  const q = (x) => `"${String(x ?? "").replace(/"/g, '""')}"`;
  const blob = new Blob(["﻿" + [head, ...rows].map((r) => r.map(q).join(",")).join("\n")], { type: "text/csv" });
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = name; a.click();
}
const EXPORTS = {
  "처리 이력 전체": () => csvDownload("처리이력.csv", ["날짜", "누가", "무엇"], S.v.log.map((l) => [l.date, l.who, l.text])),
  "6월 지급 요청 목록": () => csvDownload("지급요청_2026-06.csv", ["요청", "대리점", "이름", "금액", "상태", "승인", "승인 메모", "그룹", "그룹 합산", "지금 차례"],
    (S.v.support.all || []).map((x) => [x.rb, x.agency, x.name, x.amount, x.status, x.approved_by || "", x.approval_note || "", (x.group || []).join(" "), x.group_sum, x.turn])),
  "과거 지급 재검토": () => csvDownload("과거지급_재검토.csv", ["요청", "대리점", "귀속월", "금액", "지급일", "분류", "판정 근거"],
    S.v.pastview.groups.flatMap((g) => g.items.map((x) => [x.rb, x.agency, x.period, x.amount, x.pay_date, x.cls, BASIS_TXT[x.basis] || x.basis || ""]))),
  "확인 요청": () => csvDownload("확인요청.csv", ["번호", "모르는 것", "종류", "영향", "아는 사람", "지금 처리", "상태", "확인 결과"],
    S.v.unknowns.map((u) => [u.id, u.title, u.kind, u.grade, u.who_txt, u.now, u.status, u.answer || ""])),
  "정보 변경 이력": () => csvDownload("정보변경이력.csv", ["날짜", "내용"], S.v.ledger_changes.map((l) => [l.date, l.text])),
};
function renderHistory() {
  const v = S.v, q = S.hq || "";
  const rows = v.log.filter((l) => !q || (l.who + l.text).includes(q)).slice().reverse();
  return `<div class="pagehead"><h2>처리 이력</h2><p class="muted">누가 언제 무엇을 했는지 시간순으로 남습니다. 버튼 하나가 사건 하나이고, 화면의 모든 상태는 이 기록에서 다시 계산됩니다.</p></div>
    <div class="card inbox"><div class="h"><b>자료 내려받기</b> <span class="muted">엑셀에서 열리는 CSV</span></div>
      <div class="row" style="display:flex;gap:8px;flex-wrap:wrap">${Object.keys(EXPORTS).map((k) => `<button class="small" onclick="EXPORTS['${k}']()">${esc(k)}</button>`).join("")}</div></div>
    <div class="card inbox"><div class="h"><b>기록 ${v.log.length}건</b>
      <input placeholder="찾기 (예: 임원, RB-00054, 모의)" value="${esc(q)}" oninput="S.hq=this.value;clearTimeout(S.hqt);S.hqt=setTimeout(()=>{render();},350)" style="float:right;width:260px"></div>
      ${rows.length ? `<table><tr><th style="width:60px">날짜</th><th style="width:150px">누가</th><th>무엇</th></tr>
        ${rows.map((l) => `<tr><td>${esc(l.date)}</td><td>${/모의/.test(l.who) ? lb("모의") : ""}${esc(l.who.replace(" [모의]", ""))}</td><td>${esc(l.text)}</td></tr>`).join("")}</table>` : `<p class="muted pad">아직 기록이 없습니다.</p>`}</div>`;
}

// ------------------------------------------------------------------ 시나리오: 눌러서 재현 (시나리오 목록 = 테스트 목록 = 시연 목록)
S.scn = { list: null, results: {}, all: null };
async function loadScenarios() { if (S.scn.list) return; S.scn.list = await (await fetch("/api/scenarios")).json(); render(); }
function scenarioBlock() {
  if (!S.scn.list) { loadScenarios(); return `<p class="muted pad">시나리오 불러오는 중…</p>`; }
  const kinds = ["정상", "조건 변경", "정보 부족·거절"], all = S.scn.all;
  const card = (s) => { const r = S.scn.results[s.key] || (all && all.find((x) => x.key === s.key));
    return `<div class="scn"><b>${esc(s.title)}</b><p>${esc(s.expect)}</p>
      <div class="row"><button class="primary small" onclick="runScenario('${s.key}')">실행</button>
        ${r ? `<span class="st ${r.ok ? "ok" : "un"}">${r.ok ? "기대와 일치" : "기대와 다름"}</span><span class="muted" style="font-size:12px">${esc(r.text)}</span>` : `<span class="muted" style="font-size:12px">실행하면 결과가 열립니다</span>`}
        ${S.scn.last === s.key ? `<a class="more" onclick="go('${s.open[0]}','${s.open[1]}')">화면 열기 →</a>` : ""}</div></div>`; };
  return `<div class="card demo"><div class="h"><b>세 상황을 눌러서 재현</b>
      <button class="small" style="float:right" onclick="checkAll()">전체 검증 실행</button></div>
      <p class="muted">시나리오를 누르면 내 기록을 비우고 그 상황까지 사건을 다시 쌓습니다. AI는 부르지 않고 준비된 회신을 씁니다. 유리한 경우만 있지 않습니다: 회계가 확인하지 못함, 기한 지남, 반려, 대사 차이도 있습니다.
        ${all ? `<br><b>전체 검증: ${all.filter((x) => x.ok).length} / ${all.length} 통과</b>` : ""}</p>
      ${kinds.map((k) => `<div class="scnk"><span class="kind">${esc(k)}</span></div><div class="scns">${S.scn.list.filter((s) => s.kind === k).map(card).join("")}</div>`).join("")}</div>`;
}
async function runScenario(key) {
  document.body.classList.add("loading");
  try {
    const r = await fetch("/api/scenario", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key }) });
    const j = await r.json(); if (!r.ok) { toast(j.detail || "실행할 수 없습니다"); return; }
    S.scn.results[key] = j.scenario_result; S.scn.last = key; S.v = j; S.open = {}; render();
  } finally { document.body.classList.remove("loading"); }
}
async function checkAll() { S.scn.all = await (await fetch("/api/scenarios/check")).json(); render(); }

// ------------------------------------------------------------------ 직무 분리: 지급과 대사를 다른 사람이
// 화면에서만 나누지 않는다. 누가 눌렀는지를 사건에 남기고, 엔진이 '지급한 사람의 대사 확정'을 거절한다.
const PAY_TYPES = ["pay_execute", "payee_check_request", "cond_reply"], RECON_TYPES = ["recon_memo", "recon_resolve", "bank_recheck_resolve"];
const send0 = window.send;
window.send = async function (e) {
  if (S.page === "work" && ["fin", "recon"].includes(S.role)) {
    if (PAY_TYPES.includes(e.type)) { if (S.role === "recon") { toast("회계 대사 담당은 지급을 실행할 수 없습니다 (직무 분리)"); return false; } e.actor = "회계 지급"; }
    if (RECON_TYPES.includes(e.type)) { if (S.role === "fin") { toast("회계 지급 담당은 대사를 확정할 수 없습니다 (직무 분리). 회계 대사로 들어가세요"); return false; } e.actor = "회계 대사"; }
  }
  return send0(e);
};
function sodStrip() {
  const me = S.role === "recon" ? "회계 대사" : "회계 지급";
  return `<div class="recheck sod"><b>직무 분리</b><span>지금 역할: <b>${me}</b> · ${S.role === "recon" ? "대사 차이의 원인 기록과 확정을 합니다. 지급 실행은 할 수 없습니다." : "조건 확인과 지급 실행을 합니다. 대사 확정은 할 수 없습니다."}</span>
    <span class="muted">지급을 실행한 담당자는 같은 건의 대사를 확정할 수 없습니다. 화면에서 숨기는 것이 아니라 시스템이 거절합니다.</span></div>`;
}

// ------------------------------------------------------------------ 가정 영향: 기준을 흔들어도 결론이 버티나
function renderSens() {
  const rows = S.v.sensitivity, d = (n, a, dr) => a || dr ? `<small class="dlt">${a ? "+" + a : ""}${a && dr ? " / " : ""}${dr ? "−" + dr : ""}</small>` : "";
  return `<div class="pagehead"><h2>가정 영향</h2><p class="muted">확인 요청에서 '판단 변경'으로 표시한 기준을 바꿔 보면 결과가 얼마나 달라지는지 미리 봅니다. 실제 판정은 '현재 기준'으로만 합니다.</p></div>
    <div class="card inbox sens"><table>
      <tr><th>기준</th><th class="r">6월 임원 결재 대상</th><th class="r">과거: 한도 넘는데 전결로 나간 건</th><th>묶이는 그룹</th><th>현재 기준과 차이</th></tr>
      ${rows.map((x, i) => `<tr class="${i === 0 ? "base" : x.same ? "" : "diff"}">
        <td><b>${esc(x.name)}</b><div class="iff">${esc(x.desc)}${x.unknown ? ` · <a onclick="go('${S.role}','ask')" style="cursor:pointer;color:var(--brand-ink)">${esc(x.unknown)}</a>` : ""}</div></td>
        <td class="r"><b>${x.june_n}건</b> ${d(0, x.june_add, x.june_drop)}<div class="iff">${esc(x.june_sum_txt)}원</div></td>
        <td class="r"><b>${x.past_n}건</b> ${d(0, x.past_add, x.past_drop)}<div class="iff">${esc(x.past_sum_txt)}원</div></td>
        <td>${x.groups.map((g) => `<div>${esc(g)}</div>`).join("") || `<span class="muted">없음</span>`}</td>
        <td>${i === 0 ? `<span class="muted">기준</span>` : x.same ? `<span class="st ok">결론 같음</span>` : `<span class="st un">결론 달라짐</span>`}</td></tr>`).join("")}
    </table></div>
    <p class="muted" style="font-size:13px">읽는 법: 여러 기준에서 결과가 같으면 그 판단은 튼튼합니다. 한 기준에서만 달라지면, 그 기준을 아는 사람에게 먼저 물어야 합니다 (확인 요청).</p>`;
}

// ------------------------------------------------------------------ 대리점과 그룹: 50곳 전체
function renderAgencies() {
  const v = S.v, q = (S.aq || "").trim();
  const all = v.agencies, rows = all.filter((x) => !q || [x.id, x.name, x.rep, x.address, x.account].join(" ").includes(q));
  const groups = [...new Set(all.filter((x) => x.group.length).map((x) => x.group.join(" · ")))];
  return `<div class="pagehead"><h2>대리점과 그룹</h2><p class="muted">${lb("원본")}agencies.csv ${all.length}곳. 대표자·주소·계좌 중 2개 이상 같은 곳을 묶습니다. 나머지가 왜 단독인지 직접 찾아볼 수 있습니다.</p></div>
    <div class="unums"><div><b>${all.length}곳</b><span>대리점</span></div><div><b>${all.filter((x) => x.eligible).length}곳</b><span>장려금 대상</span></div>
      <div><b>${groups.length}개</b><span>관련자 그룹</span></div><div><b>${all.filter((x) => x.over90).length}곳</b><span>미수금 90일 초과 (표시만)</span></div></div>
    ${groups.map((g) => `<div class="opennote done"><span class="st ask">그룹</span><div class="tx"><b>${esc(g)}</b><div class="muted">찾기 칸에 대표자 이름이나 계좌를 넣으면 겹치는 정보를 바로 볼 수 있습니다</div></div></div>`).join("")}
    <div class="card inbox ag"><div class="h"><b>대리점 전체 ${rows.length}곳</b>
      <input placeholder="찾기 (예: D-011, 대표자 이름, 412-27, 성남시)" value="${esc(q)}" oninput="S.aq=this.value;clearTimeout(S.aqt);S.aqt=setTimeout(()=>{render();const el=document.querySelector('.ag input');el.focus();el.setSelectionRange(el.value.length,el.value.length);},350)" style="float:right;width:300px"></div>
      <table><tr><th>ID</th><th>이름</th><th>대표자</th><th>주소</th><th>정산계좌</th><th>소속 그룹</th><th>6월 요청</th><th>위험</th></tr>
      ${rows.map((x) => `<tr class="${x.group.length ? "ing" : ""}"><td><a class="src" onclick="openSource('마스터 agencies ${x.row}행')">${esc(x.id)}</a></td><td>${esc(x.name)}</td><td>${esc(x.rep)}</td><td>${esc(x.address)}</td><td>${esc(x.account)}</td>
        <td>${x.group.length ? esc(x.group.join(" · ")) : `<span class="muted">없음</span>`}</td>
        <td>${x.rb ? `${esc(x.amount_txt)}원 ${pillSt(x.status)}` : `<span class="muted">${x.eligible ? esc(x.status) : "비대상"}</span>`}</td>
        <td>${x.over90 ? `<span class="grade">90일 초과 ${x.over90}</span>` : ""}</td></tr>`).join("")}</table></div>`;
}

// ------------------------------------------------------------------ 확인 요청의 답이 바꾸는 것
// 답이 오면 무엇이 풀리거나 바뀌는지 카드마다 보여 준다. 감사 착수 잠금은 U2·U3의 답으로 정한다.
function unkEffect(u) {
  if (u.status !== "회신") return "";
  const a = u.answer || "";
  if (u.id === "U1") return /없음/.test(a) ? "과거 분류의 '잠정'이 풀림 (가정이 확인됨)" : "정보 변경 접수에 입력하면 과거 분류가 다시 계산됨";
  if (u.id === "U2") return /확인 불가/.test(a) ? "내부감사가 직접 판단 (감사 착수 잠금 해제)" : "감사 착수 잠금 조건 중 하나가 풀림";
  if (u.id === "U3") return /확인 불가/.test(a) ? "감사 착수는 계속 잠김. 종결(통제 보완)만 가능" : "감사 착수 잠금 조건 중 하나가 풀림";
  if (u.id === "U6") return "임원 결재 카드의 미수금 근거 옆에 이 답이 표시됨";
  if (u.grade === "판단 변경") return "기준이 바뀌면 '가정 영향'의 해당 줄이 실제 판정이 됨 (기준 변경은 설계 단계)";
  return "";
}
function auditStartButton(cd) {
  const u2 = unkOf("U2"), u3 = unkOf("U3"), why = [];
  if (u2.status !== "회신" && !u2.overdue) why.push("U2 회사 인지 기록");
  if (u3.status !== "회신" && !u3.overdue) why.push("U3 신청서 합산액");
  if (u3.status === "회신" && /확인 불가/.test(u3.answer || "")) why.push("U3 확인 불가 → 종결만 가능");
  if (!why.length) return `<button onclick="auditDecide('${cd.key}','감사 착수')">감사 착수</button>`;
  return `<button disabled>감사 착수 🔒</button><span class="lockwhy">${esc(why.join(" · "))}</span>`;
}
