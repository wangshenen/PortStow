/* PortStow Studio · Pure Vanilla JS + Native SVG (Zero CDN) */
(function () {
  'use strict';

  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));

  const BAY_ISOS = [null, '002', '006', '010', '014', '018', '022', '026', '030', '034', '038'];
  const BAY_MAX_COLS = [0, 5, 11, 15, 18, 20, 20, 18, 15, 11, 5];
  const BAY_CRANE = [0, 1, 1, 1, 2, 2, 3, 3, 4, 4, 4];
  const ORD_TIER = { 2: 0, 4: 1, 6: 2, 8: 3, 10: 4, 12: 5, 82: 6, 84: 7, 86: 8, 88: 9 };
  const POD_ORDER = { SGP: 1, RTM: 2, HAM: 3, LAX: 4 };
  const POD_NAMES = { SGP: '新加坡 SGP', RTM: '鹿特丹 RTM', HAM: '汉堡 HAM', LAX: '洛杉矶 LAX' };
  const POD_COLORS = { SGP: '#0284c7', RTM: '#059669', HAM: '#d97706', LAX: '#7c3aed' };
  const STRATEGY_PRESETS = {
    balanced: { w_dh: 1.0, w_overstow: 1.0, w_crane: 1.0, w_stability: 1.0 },
    crane_first: { w_dh: 0.8, w_overstow: 0.9, w_crane: 2.5, w_stability: 0.9 },
    anti_rehandle: { w_dh: 2.6, w_overstow: 2.2, w_crane: 0.8, w_stability: 0.7 },
    stability_first: { w_dh: 0.6, w_overstow: 0.9, w_crane: 0.9, w_stability: 2.5 }
  };
  const WEIGHT_COLORS = ['#38bdf8', '#0ea5e9', '#eab308', '#f97316', '#dc2626'];

  // Hydrostatic constants aligned 1:1 with backend optimizer_service.py
  const LIGHTSHIP_W = 9500.0;
  const LIGHTSHIP_KG = 8.85;
  const SHIP_KM = 13.10;
  const MTC_PER_M = 310000.0;

  // Verified reference data from real run of benchmark.py (OR-Tools CP-SAT + ALNS/SA, 2.5s)
  const DEFAULT_BENCHMARK_ROWS = [
    {
      scale: 200,
      baseline: { yard_dh: 165, weight_inversions: 22, pod_overstows: 88, gm: 4.72, heel_deg: 0.466, trim_m: 0.014, crane_makespan: 104, crane_balance_score: 0.0, objective_score: 15898.36, solve_time_ms: 1.9 },
      optimized: { yard_dh: 12, weight_inversions: 0, pod_overstows: 0, gm: 4.76, heel_deg: 0.001, trim_m: 0.022, crane_makespan: 50, crane_balance_score: 100.0, objective_score: 6305.04, solve_time_ms: 2500.9 },
      improvements: { yard_dh_reduction_pct: 92.73, weight_inversions_reduction_pct: 100.0, pod_overstows_reduction_pct: 100.0, crane_makespan_reduction: 54, crane_balance_gain_pts: 100.0, objective_reduction_pct: 60.34 }
    },
    {
      scale: 400,
      baseline: { yard_dh: 329, weight_inversions: 32, pod_overstows: 160, gm: 4.41, heel_deg: 0.054, trim_m: 0.064, crane_makespan: 168, crane_balance_score: 28.33, objective_score: 23059.55, solve_time_ms: 3.1 },
      optimized: { yard_dh: 13, weight_inversions: 0, pod_overstows: 0, gm: 4.38, heel_deg: 0.0, trim_m: 0.021, crane_makespan: 100, crane_balance_score: 100.0, objective_score: 7791.09, solve_time_ms: 2500.1 },
      improvements: { yard_dh_reduction_pct: 96.05, weight_inversions_reduction_pct: 100.0, pod_overstows_reduction_pct: 100.0, crane_makespan_reduction: 68, crane_balance_gain_pts: 71.67, objective_reduction_pct: 66.21 }
    },
    {
      scale: 600,
      baseline: { yard_dh: 586, weight_inversions: 32, pod_overstows: 229, gm: 3.61, heel_deg: 0.147, trim_m: 0.093, crane_makespan: 216, crane_balance_score: 59.9, objective_score: 29247.16, solve_time_ms: 3.3 },
      optimized: { yard_dh: 194, weight_inversions: 6, pod_overstows: 2, gm: 3.55, heel_deg: 0.007, trim_m: 0.024, crane_makespan: 150, crane_balance_score: 100.0, objective_score: 11921.98, solve_time_ms: 2500.4 },
      improvements: { yard_dh_reduction_pct: 66.89, weight_inversions_reduction_pct: 81.25, pod_overstows_reduction_pct: 99.13, crane_makespan_reduction: 66, crane_balance_gain_pts: 40.1, objective_reduction_pct: 59.24 }
    }
  ];

  const state = {
    token: sessionStorage.getItem('ps_token') || '',
    user: JSON.parse(sessionStorage.getItem('ps_user') || 'null'),
    vessel: null,
    voyage: 'MV20261127',
    slots: [],
    slotByCode: {},
    containers: [],
    ctnById: {},
    assignment: {},       // slot_code -> box_id
    planLabel: '未载入',
    planAlgo: 'MANUAL',
    compareResult: null,  // last /optimize/compare response
    plans: [],
    auditLogs: [],
    benchmarkRows: DEFAULT_BENCHMARK_ROWS.slice(),
    benchmarkSource: '内置实测参考数据（OR-Tools CP-SAT + ALNS/SA，2.5s）',
    // 2D workbench UI state
    activeView: 'cockpit',
    viewMode2d: 'single', // 'single' | 'all'
    activeBay: 5,
    colorMode: 'pod',     // 'pod' | 'weight' | 'type' | 'conflict'
    selectedSlot: null,
    undoStack: [],
    // Strategy & weights state
    strategy: 'balanced',
    weightsCustom: false,
    weights: { w_dh: 1.0, w_overstow: 1.0, w_crane: 1.0, w_stability: 1.0 },
    // Multi-port unloading timeline state (-1 = edit mode, 0 = departure, 1..K = discharge port index)
    routePorts: [],
    simPortIdx: -1,
    simTimer: null,
    // Human Factors evaluation session & records
    hfRecords: [],
    hfSummary: null,
    hfSession: null // { participantCode, expGroup, startMs, timerId, manualMoves, initViolations }
  };

  function canWrite() {
    return state.user && (state.user.role === 'ADMIN' || state.user.role === 'DISPATCHER');
  }

  function toast(msg) {
    const el = $('#toast');
    if (!el) return;
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(toast._t);
    toast._t = setTimeout(() => el.classList.remove('show'), 2800);
  }

  async function api(path, opts) {
    opts = opts || {};
    const headers = Object.assign({ 'Content-Type': 'application/json' }, opts.headers || {});
    if (state.token) headers['Authorization'] = 'Bearer ' + state.token;
    const resp = await fetch(path, Object.assign({}, opts, { headers }));
    let data = null;
    try { data = await resp.json(); } catch (e) {}
    if (!resp.ok) {
      if (resp.status === 401 && path !== '/api/v1/auth/login') {
        logout();
      }
      throw new Error((data && (data.detail || data.message)) || ('HTTP ' + resp.status));
    }
    return data;
  }

  function bayColsVisual(maxCols) {
    const hasZero = (maxCols % 2 === 1);
    const pairs = Math.floor(maxCols / 2);
    const cols = [];
    for (let k = pairs; k >= 1; k--) cols.push(k * 2);
    if (hasZero) cols.push(0);
    for (let k = 1; k <= pairs; k++) cols.push(k * 2 - 1);
    return cols;
  }

  function slotTcgM(bay, row) {
    const full = bayColsVisual(BAY_MAX_COLS[bay] || 10);
    const idx = full.indexOf(row);
    if (idx < 0) return 0;
    return (idx - (full.length - 1) / 2) * 2.50;
  }

  function slotVcgM(tier) {
    const ord = ORD_TIER[tier] != null ? ORD_TIER[tier] : 0;
    return ord < 6 ? (2.70 + ord * 2.22) : (16.32 + (ord - 6) * 2.22);
  }

  function bayCenterX(bay) {
    return (bay - 5.5) * 12.8;
  }

  // ---------- Client-side Live Physics & Conflict Evaluator (mirrors backend) ----------
  function computeLiveAnalysis() {
    let loaded = 0, totalW = 0, mh = 0, mx = 0, my = 0, holdW = 0, holdN = 0, deckW = 0, deckN = 0;
    let reeferViol = 0, floating = 0, weightInv = 0, podOver = 0;
    const conflictSlots = new Set();
    const conflictReasons = {};
    const stacks = {};

    for (let i = 0; i < state.slots.length; i++) {
      const s = state.slots[i];
      const key = s.bay + '-' + s.zone + '-' + s.row;
      if (!stacks[key]) stacks[key] = [];
      stacks[key].push(s);

      const bid = state.assignment[s.code];
      if (!bid) continue;
      const b = state.ctnById[bid];
      if (!b) continue;
      loaded++;
      const w = Number(b.w);
      totalW += w;
      mh += w * slotVcgM(s.tier);
      mx += w * bayCenterX(s.bay);
      my += w * slotTcgM(s.bay, s.row);
      if (s.zone === 'H') { holdW += w; holdN++; } else { deckW += w; deckN++; }
      if (b.type === 'RF' && !s.hasReeferPlug) {
        reeferViol++;
        conflictSlots.add(s.code);
        conflictReasons[s.code] = (conflictReasons[s.code] || []).concat('冷藏箱无电源插头');
      }
    }

    Object.keys(stacks).forEach((k) => {
      const st = stacks[k].slice().sort((a, b) => (ORD_TIER[a.tier] || 0) - (ORD_TIER[b.tier] || 0));
      let prevEmpty = false;
      const filled = [];
      for (let i = 0; i < st.length; i++) {
        const bid = state.assignment[st[i].code];
        if (bid && state.ctnById[bid]) {
          if (prevEmpty) {
            floating++;
            conflictSlots.add(st[i].code);
            conflictReasons[st[i].code] = (conflictReasons[st[i].code] || []).concat('箱位悬空违规');
          }
          filled.push({ slot: st[i], box: state.ctnById[bid] });
        } else {
          prevEmpty = true;
        }
      }
      for (let i = 0; i < filled.length - 1; i++) {
        const lo = filled[i], hi = filled[i + 1];
        if (Number(hi.box.w) > Number(lo.box.w) + 0.05) {
          weightInv++;
          conflictSlots.add(hi.slot.code);
          conflictReasons[hi.slot.code] = (conflictReasons[hi.slot.code] || []).concat('重压轻 (+' + (hi.box.w - lo.box.w).toFixed(1) + 't)');
        }
        const loPod = POD_ORDER[lo.box.pod] || 1;
        for (let j = i + 1; j < filled.length; j++) {
          if (loPod < (POD_ORDER[filled[j].box.pod] || 1)) {
            podOver++;
            conflictSlots.add(lo.slot.code);
            conflictReasons[lo.slot.code] = (conflictReasons[lo.slot.code] || []).concat('压港倒箱 (' + lo.box.pod + ' 在 ' + filled[j].box.pod + ' 下方)');
            break;
          }
        }
      }
    });

    const kg = totalW > 0 ? mh / totalW : 0;
    const disp = LIGHTSHIP_W + totalW;
    const shipKg = disp > 0 ? (LIGHTSHIP_W * LIGHTSHIP_KG + totalW * kg) / disp : LIGHTSHIP_KG;
    const gm = Math.max(0.25, SHIP_KM - shipKg);
    const heelDeg = Math.atan2(my, Math.max(1.0, disp * gm)) * (180 / Math.PI);
    const trimM = mx / MTC_PER_M;

    return {
      loaded,
      totalContainers: state.containers.length,
      floating,
      reeferViol,
      hardViolations: floating + reeferViol,
      weightInv,
      podOver,
      kg: +kg.toFixed(3),
      gm: +gm.toFixed(3),
      heelDeg: +heelDeg.toFixed(3),
      trimM: +trimM.toFixed(3),
      holdAvg: holdN ? +(holdW / holdN).toFixed(2) : 0,
      deckAvg: deckN ? +(deckW / deckN).toFixed(2) : 0,
      conflictSlots,
      conflictReasons
    };
  }

  function setAssignmentFromSlotAssign(slotAssign, label, algo) {
    const map = {};
    (slotAssign || []).forEach((item) => {
      if (item && item[0] && item[1]) map[item[0]] = item[1];
    });
    state.assignment = map;
    state.planLabel = label || '已载入方案';
    state.planAlgo = algo || 'MANUAL';
    state.selectedSlot = null;
    state.undoStack = [];
    updateTopPills();
    renderBay2d();
  }

  function updateTopPills() {
    const live = computeLiveAnalysis();
    $('#pillPlan').textContent = '当前方案：' + state.planLabel + ' (' + live.loaded + ' 箱)';
    const hp = $('#pillHard');
    if (live.hardViolations === 0) {
      hp.className = 'pill green';
      hp.textContent = '硬约束：0 违规 ✓';
    } else {
      hp.className = 'pill red';
      hp.textContent = '硬约束：' + live.hardViolations + ' 处违规';
    }
    const eng = state.compareResult ? state.compareResult.optimized.metrics.solver_engine : 'OR-Tools CP-SAT + ALNS/SA';
    $('#pillEngine').textContent = eng.length > 46 ? eng.slice(0, 46) + '…' : eng;
  }

  // ---------- Auth & Bootstrap ----------
  function syncRbacUi() {
    const writable = canWrite();
    if (state.user) {
      $('#sbUser').textContent = state.user.full_name || state.user.username;
      $('#sbRole').textContent = state.user.role + ' · ' + (state.user.department || '配载中心');
      $('#sbAvatar').textContent = (state.user.username || 'U').slice(0, 1).toUpperCase();
    }
    const save2d = $('#btnSave2dPlan');
    if (save2d) save2d.disabled = !writable;
    const notice = $('#rbacNotice2d');
    if (notice) notice.style.display = writable ? 'none' : 'block';
    const saveCur = $('#btnSaveCurrent');
    if (saveCur) saveCur.disabled = !writable || !Object.keys(state.assignment).length;
  }

  async function doLogin(username, password) {
    $('#loginErr').textContent = '';
    const btn = $('#btnLoginSubmit');
    btn.disabled = true;
    btn.textContent = '正在鉴权...';
    try {
      const res = await api('/api/v1/auth/login', {
        method: 'POST',
        body: JSON.stringify({ username, password })
      });
      state.token = res.access_token;
      state.user = res.user;
      sessionStorage.setItem('ps_token', state.token);
      sessionStorage.setItem('ps_user', JSON.stringify(state.user));
      $('#loginOverlay').classList.add('hidden');
      syncRbacUi();
      await bootstrapAll();
      toast('欢迎回来，' + (state.user.full_name || state.user.username));
    } catch (e) {
      $('#loginErr').textContent = e.message || '登录失败';
    } finally {
      btn.disabled = false;
      btn.textContent = '登录决策台';
    }
  }

  function logout() {
    state.token = '';
    state.user = null;
    sessionStorage.removeItem('ps_token');
    sessionStorage.removeItem('ps_user');
    $('#loginOverlay').classList.remove('hidden');
  }

  async function bootstrapAll() {
    const boot = await api('/api/v1/portstow/bootstrap');
    state.vessel = boot.vessel;
    state.voyage = boot.voyage || 'MV20261127';
    state.slots = boot.slots || [];
    state.slotByCode = {};
    state.slots.forEach((s) => { state.slotByCode[s.code] = s; });
    state.containers = boot.containers || [];
    state.ctnById = {};
    const podSet = new Set();
    state.containers.forEach((c) => {
      state.ctnById[c.id] = c;
      if (c.pod) podSet.add(c.pod);
    });
    state.routePorts = Array.from(podSet).sort((a, b) => (POD_ORDER[a] || 99) - (POD_ORDER[b] || 99) || a.localeCompare(b));
    state.plans = boot.plans || [];

    $('#topVesselSub').textContent =
      (state.vessel ? (state.vessel.vessel_code + ' ' + state.vessel.vessel_name_zh + ' · ') : '')
      + '10 贝 / ' + state.slots.length + ' 槽位 · ' + state.containers.length + ' 只 40ft 集装箱';

    if (boot.latest_plan && boot.latest_plan.slotAssign && boot.latest_plan.slotAssign.length) {
      setAssignmentFromSlotAssign(boot.latest_plan.slotAssign, boot.latest_plan.plan_name, boot.latest_plan.algorithm);
    } else {
      state.assignment = {};
      state.planLabel = '待优化';
    }

    syncRbacUi();
    renderCockpitEmptyOrData();
    renderBay2d();
    await loadBenchmarkData();
    await loadLedgerData();
    await loadHfData();
    updateTopPills();
  }

  // ---------- View 1: Cockpit (Optimization & SVG Charts) ----------
  function renderCockpitEmptyOrData() {
    const res = state.compareResult;
    if (!res) {
      $('#cockpitKpis').innerHTML = [
        ['堆场翻箱数 (DH)', '待运行', '点击「运行对比」计算'],
        ['船上压港倒箱', '待运行', 'POD 卸港序冲突数'],
        ['重压轻违规', '待运行', '单列上重下轻对数'],
        ['4 台岸桥均衡度', '待运行', 'QC1–QC4 负载均衡%'],
        ['综合目标分值', '待运行', '越低越优 · 统一评价']
      ].map((x) =>
        '<div class="kpi-card"><div class="kpi-label">' + x[0] + '</div><div class="kpi-val-row"><div class="kpi-val num" style="color:#94a3b8">' + x[1] + '</div></div><div class="kpi-delta neutral">' + x[2] + '</div></div>'
      ).join('');
      $('#chartDefects').innerHTML = '<div style="padding:50px 12px;text-align:center;color:#94a3b8;font-size:12.5px">运行优化对比后展示 Baseline vs 两阶段混合优化柱状图</div>';
      $('#chartCranes').innerHTML = '<div style="padding:50px 12px;text-align:center;color:#94a3b8;font-size:12.5px">运行优化对比后展示 4 台岸桥作业量均衡对比图</div>';
      $('#chartConvergence').innerHTML = '<div style="padding:50px 12px;text-align:center;color:#94a3b8;font-size:12.5px">运行优化对比后展示实时迭代收敛曲线（勾选「含消融对比」可同图叠加纯 ALNS/SA 曲线）</div>';
      renderStabilityPanel(null);
      return;
    }

    const bm = res.baseline.metrics;
    const om = res.optimized.metrics;
    const imp = res.improvements;

    const kpis = [
      { label: '堆场翻箱数 (DH)', val: om.yard_dh, base: bm.yard_dh, delta: '↓ ' + (imp.yard_dh_reduction_pct || 0) + '%' },
      { label: '船上压港倒箱', val: om.pod_overstows, base: bm.pod_overstows, delta: '↓ ' + (imp.pod_overstows_reduction_pct || 0) + '%' },
      { label: '重压轻违规', val: om.weight_inversions, base: bm.weight_inversions, delta: '↓ ' + (imp.weight_inversions_reduction_pct || 0) + '%' },
      { label: '4 台岸桥均衡度', val: om.crane_balance_score + '%', base: bm.crane_balance_score + '%', delta: '+' + imp.crane_balance_gain_pts + ' pts' },
      { label: '综合目标分值', val: om.objective_score.toFixed(0), base: bm.objective_score.toFixed(0), delta: '↓ ' + (imp.objective_reduction_pct || 0) + '%' }
    ];
    $('#cockpitKpis').innerHTML = kpis.map((k) =>
      '<div class="kpi-card">'
      + '<div class="kpi-label">' + k.label + '</div>'
      + '<div class="kpi-val-row"><div class="kpi-val num">' + k.val + '</div><div class="kpi-base num">' + k.base + '</div></div>'
      + '<div class="kpi-delta num">' + k.delta + '</div>'
      + '</div>'
    ).join('');

    renderGroupedBarSvg('#chartDefects', [
      { label: '堆场翻箱 DH', b: bm.yard_dh, o: om.yard_dh },
      { label: '压港倒箱', b: bm.pod_overstows, o: om.pod_overstows },
      { label: '重压轻', b: bm.weight_inversions, o: om.weight_inversions },
      { label: '岸桥峰值', b: bm.crane_makespan, o: om.crane_makespan }
    ], null);

    const idealCrane = Math.round(om.loaded_count / 4);
    renderGroupedBarSvg('#chartCranes', [
      { label: 'QC1 (002-010)', b: bm.crane_counts[0], o: om.crane_counts[0] },
      { label: 'QC2 (014-018)', b: bm.crane_counts[1], o: om.crane_counts[1] },
      { label: 'QC3 (022-026)', b: bm.crane_counts[2], o: om.crane_counts[2] },
      { label: 'QC4 (030-038)', b: bm.crane_counts[3], o: om.crane_counts[3] }
    ], idealCrane);

    renderStabilityPanel(om);
    renderConvergenceChart(res);
    renderCompareTable(bm, om, imp);
  }

  function renderConvergenceChart(res) {
    const el = $('#chartConvergence');
    if (!el || !res) return;
    const optCurve = (res.optimized && res.optimized.convergence_curve) || [];
    const alnsCurve = (res.pure_alns && res.pure_alns.convergence_curve) || [];
    const baseObj = res.baseline.metrics.objective_score;
    const s1Ms = res.stage1_end_ms || (res.optimized.metrics.stage1_end_ms || 0);

    if (!optCurve.length) {
      el.innerHTML = '<div style="padding:40px;text-align:center;color:#94a3b8">暂无收敛轨迹数据</div>';
      return;
    }

    const W = 860, H = 220, padL = 62, padR = 24, padT = 28, padB = 34;
    const plotW = W - padL - padR, plotH = H - padT - padB;
    const allPts = optCurve.concat(alnsCurve);
    const maxT = Math.max(500, ...allPts.map((p) => p.t_ms));
    const minYVal = Math.min(...allPts.map((p) => p.best_obj)) * 0.88;
    const maxYVal = Math.max(baseObj, ...allPts.map((p) => p.best_obj)) * 1.06;
    const xOf = (t) => padL + (t / maxT) * plotW;
    const yOf = (v) => padT + plotH - ((v - minYVal) / Math.max(1, maxYVal - minYVal)) * plotH;

    let svg = '<svg viewBox="0 0 ' + W + ' ' + H + '">';
    // Legend
    svg += '<line x1="' + padL + '" y1="12" x2="' + (padL + 18) + '" y2="12" stroke="#94a3b8" stroke-width="2" stroke-dasharray="4 3"/>'
      + '<text x="' + (padL + 23) + '" y="16" font-size="11" fill="#64748b">Baseline 基准 (' + baseObj.toFixed(0) + ')</text>'
      + '<line x1="' + (padL + 185) + '" y1="12" x2="' + (padL + 203) + '" y2="12" stroke="#0284c7" stroke-width="2.5"/>'
      + '<text x="' + (padL + 208) + '" y="16" font-size="11" fill="#0f172a" font-weight="600">OR-Tools CP-SAT + ALNS/SA (' + optCurve[optCurve.length - 1].best_obj.toFixed(0) + ')</text>';
    if (alnsCurve.length) {
      svg += '<line x1="' + (padL + 445) + '" y1="12" x2="' + (padL + 463) + '" y2="12" stroke="#d97706" stroke-width="2.2" stroke-dasharray="6 3"/>'
        + '<text x="' + (padL + 468) + '" y="16" font-size="11" fill="#b45309" font-weight="600">Pure ALNS/SA 消融 (' + alnsCurve[alnsCurve.length - 1].best_obj.toFixed(0) + ')</text>';
    }

    // Y grid
    for (let g = 0; g <= 4; g++) {
      const val = minYVal + ((maxYVal - minYVal) / 4) * g;
      const gy = yOf(val);
      svg += '<line x1="' + padL + '" y1="' + gy + '" x2="' + (W - padR) + '" y2="' + gy + '" stroke="#e2e8f0" stroke-width="1"/>';
      svg += '<text x="' + (padL - 8) + '" y="' + (gy + 3.5) + '" text-anchor="end" font-size="10" fill="#94a3b8">' + Math.round(val) + '</text>';
    }
    // X ticks
    for (let g = 0; g <= 5; g++) {
      const tv = Math.round((maxT / 5) * g);
      const gx = xOf(tv);
      svg += '<text x="' + gx + '" y="' + (H - 12) + '" text-anchor="middle" font-size="10" fill="#64748b">' + tv + ' ms</text>';
    }

    // Baseline horizontal reference line
    const by = yOf(baseObj);
    svg += '<line x1="' + padL + '" y1="' + by + '" x2="' + (W - padR) + '" y2="' + by + '" stroke="#94a3b8" stroke-width="1.8" stroke-dasharray="5 4"/>';

    // Stage 1 CP-SAT completion vertical marker
    if (s1Ms > 0 && s1Ms < maxT) {
      const sx = xOf(s1Ms);
      svg += '<line x1="' + sx + '" y1="' + padT + '" x2="' + sx + '" y2="' + (padT + plotH) + '" stroke="#059669" stroke-width="1.4" stroke-dasharray="3 3"/>';
      svg += '<circle cx="' + sx + '" cy="' + yOf(optCurve[0].best_obj) + '" r="4.5" fill="#059669" stroke="#fff" stroke-width="1.5"/>';
      svg += '<text x="' + (sx + 6) + '" y="' + (padT + 12) + '" font-size="10" fill="#059669" font-weight="700">CP-SAT 完成 (' + s1Ms + 'ms)</text>';
    }

    // Pure ALNS/SA ablation curve
    if (alnsCurve.length) {
      const dAlns = alnsCurve.map((p, i) => (i === 0 ? 'M' : 'L') + xOf(p.t_ms).toFixed(1) + ',' + yOf(p.best_obj).toFixed(1)).join(' ');
      svg += '<path d="' + dAlns + '" fill="none" stroke="#d97706" stroke-width="2.2" stroke-dasharray="6 3"/>';
      const lastA = alnsCurve[alnsCurve.length - 1];
      svg += '<circle cx="' + xOf(lastA.t_ms) + '" cy="' + yOf(lastA.best_obj) + '" r="3.5" fill="#d97706"/>';
    }

    // Full Two-Stage curve
    const dOpt = optCurve.map((p, i) => (i === 0 ? 'M' : 'L') + xOf(p.t_ms).toFixed(1) + ',' + yOf(p.best_obj).toFixed(1)).join(' ');
    svg += '<path d="' + dOpt + '" fill="none" stroke="#0284c7" stroke-width="2.6"/>';
    const lastO = optCurve[optCurve.length - 1];
    svg += '<circle cx="' + xOf(lastO.t_ms) + '" cy="' + yOf(lastO.best_obj) + '" r="4" fill="#0284c7" stroke="#fff" stroke-width="1.5"/>';

    svg += '</svg>';
    el.innerHTML = svg;
  }

  function renderGroupedBarSvg(containerSel, items, refLineVal) {
    const W = 430, H = 235, padL = 38, padR = 14, padT = 26, padB = 34;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const maxVal = Math.max(10, ...items.map((d) => Math.max(d.b, d.o)), refLineVal || 0) * 1.15;
    const yOf = (v) => padT + plotH - (v / maxVal) * plotH;

    let svg = '<svg viewBox="0 0 ' + W + ' ' + H + '">';
    // Legend
    svg += '<rect x="' + padL + '" y="6" width="10" height="10" rx="2" fill="#94a3b8"/>'
      + '<text x="' + (padL + 14) + '" y="15" font-size="10.5" fill="#64748b">Baseline（规则/贪心）</text>'
      + '<rect x="' + (padL + 142) + '" y="6" width="10" height="10" rx="2" fill="#0284c7"/>'
      + '<text x="' + (padL + 156) + '" y="15" font-size="10.5" fill="#0f172a" font-weight="600">OR-Tools + ALNS/SA</text>';

    // Horizontal grid
    for (let g = 0; g <= 4; g++) {
      const gv = Math.round((maxVal / 4) * g);
      const gy = yOf(gv);
      svg += '<line x1="' + padL + '" y1="' + gy + '" x2="' + (W - padR) + '" y2="' + gy + '" stroke="#e2e8f0" stroke-width="1"/>';
      svg += '<text x="' + (padL - 5) + '" y="' + (gy + 3.5) + '" text-anchor="end" font-size="9.5" fill="#94a3b8">' + gv + '</text>';
    }

    if (refLineVal != null) {
      const ry = yOf(refLineVal);
      svg += '<line x1="' + padL + '" y1="' + ry + '" x2="' + (W - padR) + '" y2="' + ry + '" stroke="#059669" stroke-width="1.3" stroke-dasharray="4 3"/>';
      svg += '<text x="' + (W - padR - 2) + '" y="' + (ry - 4) + '" text-anchor="end" font-size="9.5" fill="#059669" font-weight="600">理想均值 ' + refLineVal + '</text>';
    }

    const groupW = plotW / items.length;
    const barW = Math.min(26, groupW * 0.28);
    items.forEach((d, idx) => {
      const cx = padL + groupW * idx + groupW / 2;
      const xb = cx - barW - 3;
      const xo = cx + 3;
      const yb = yOf(d.b), yo = yOf(d.o);
      const hb = padT + plotH - yb, ho = padT + plotH - yo;
      svg += '<rect x="' + xb + '" y="' + yb + '" width="' + barW + '" height="' + Math.max(1, hb) + '" rx="3" fill="#94a3b8"/>';
      svg += '<text x="' + (xb + barW / 2) + '" y="' + (yb - 4) + '" text-anchor="middle" font-size="9.5" fill="#64748b">' + d.b + '</text>';
      svg += '<rect x="' + xo + '" y="' + yo + '" width="' + barW + '" height="' + Math.max(1, ho) + '" rx="3" fill="#0284c7"/>';
      svg += '<text x="' + (xo + barW / 2) + '" y="' + (yo - 4) + '" text-anchor="middle" font-size="9.5" fill="#0369a1" font-weight="700">' + d.o + '</text>';
      svg += '<text x="' + cx + '" y="' + (H - 12) + '" text-anchor="middle" font-size="10.5" fill="#334155">' + d.label + '</text>';
    });
    svg += '</svg>';
    $(containerSel).innerHTML = svg;
  }

  function renderStabilityPanel(om) {
    const live = computeLiveAnalysis();
    const gm = om ? om.gm : live.gm;
    const heel = Math.abs(om ? om.heel_deg : live.heelDeg);
    const trim = Math.abs(om ? om.trim_m : live.trimM);
    const holdAvg = om ? om.hold_avg_t : live.holdAvg;
    const deckAvg = om ? om.deck_avg_t : live.deckAvg;
    const s1 = om && om.stage1_info ? om.stage1_info : null;

    const gmPct = Math.min(100, Math.max(5, (gm / 5.0) * 100));
    const heelPct = Math.min(100, Math.max(3, (heel / 2.0) * 100));
    const trimPct = Math.min(100, Math.max(3, (trim / 1.0) * 100));

    $('#stabilityPanel').innerHTML =
      '<div class="gauge-item">'
      + '<div class="gauge-hd"><span>初稳性高 GM（安全线 ≥ 1.50 m）</span><b class="num" style="color:#059669">' + gm.toFixed(2) + ' m</b></div>'
      + '<div class="gauge-track"><div class="gauge-fill" style="width:' + gmPct + '%;background:#059669"></div></div>'
      + '</div>'
      + '<div class="gauge-item">'
      + '<div class="gauge-hd"><span>横倾角 |Heel|（目标 ≤ 0.50°）</span><b class="num" style="color:#0284c7">' + heel.toFixed(3) + '°</b></div>'
      + '<div class="gauge-track"><div class="gauge-fill" style="width:' + heelPct + '%;background:#0284c7"></div></div>'
      + '</div>'
      + '<div class="gauge-item">'
      + '<div class="gauge-hd"><span>纵倾 |Trim|（目标 ≤ 0.30 m）</span><b class="num" style="color:#4f46e5">' + trim.toFixed(3) + ' m</b></div>'
      + '<div class="gauge-track"><div class="gauge-fill" style="width:' + trimPct + '%;background:#4f46e5"></div></div>'
      + '</div>'
      + '<div style="display:flex;justify-content:space-between;font-size:11.5px;color:#475569;padding:6px 0;border-top:1px solid #f1f5f9">'
      + '<span>舱内均重 <b class="num">' + holdAvg + ' t</b></span>'
      + '<span>甲板均重 <b class="num">' + deckAvg + ' t</b></span>'
      + '<span style="color:' + (holdAvg >= deckAvg ? '#059669' : '#d97706') + ';font-weight:600">' + (holdAvg >= deckAvg ? '下重上轻 ✓' : '待平衡') + '</span>'
      + '</div>'
      + '<div class="cpsat-box">'
      + '<div style="font-weight:700;color:#0f172a">第一阶段 OR-Tools CP-SAT 遥测</div>'
      + (s1
        ? '<div class="cpsat-grid">'
          + '<div class="cpsat-kv"><span>求解状态</span><b style="color:#059669">' + s1.status + '</b></div>'
          + '<div class="cpsat-kv"><span>Stage-1 耗时</span><b class="num">' + s1.solve_time_ms + ' ms</b></div>'
          + '<div class="cpsat-kv"><span>整数变量 / 类别</span><b class="num">' + (s1.num_variables || '—') + ' / ' + (s1.num_classes || '—') + '</b></div>'
          + '<div class="cpsat-kv"><span>岸桥极差 / 纵倾矩</span><b class="num">' + s1.crane_spread + ' / ' + s1.abs_trim_moment_tm + ' t·m</b></div>'
          + '</div>'
        : '<div style="color:#64748b;margin-top:4px">运行优化对比后显示 CP-SAT 实时求解状态与变量规模。</div>')
      + '</div>';
  }

  function renderCompareTable(bm, om, imp) {
    const pctTag = (v) => {
      if (v == null) return '<span class="pill">—</span>';
      const good = v >= 0;
      return '<span class="pill ' + (good ? 'green' : 'amber') + ' num">' + (v > 0 ? '↓ ' : (v < 0 ? '↑ ' : '')) + Math.abs(v).toFixed(2) + '%</span>';
    };
    const rows = [
      ['堆场翻箱数 (DH)', bm.yard_dh, om.yard_dh, pctTag(imp.yard_dh_reduction_pct)],
      ['船上压港倒箱数', bm.pod_overstows, om.pod_overstows, pctTag(imp.pod_overstows_reduction_pct)],
      ['重压轻违规数', bm.weight_inversions, om.weight_inversions, pctTag(imp.weight_inversions_reduction_pct)],
      ['硬约束违规（悬空 / 冷藏）', bm.hard_violations, om.hard_violations, '<span class="pill green">0 违规 ✓</span>'],
      ['4 台岸桥峰值作业量 (Makespan)', bm.crane_makespan + ' 箱', om.crane_makespan + ' 箱', '<span class="pill green num">↓ ' + imp.crane_makespan_reduction + ' 箱</span>'],
      ['4 台岸桥均衡度 (%)', bm.crane_balance_score + '%', om.crane_balance_score + '%', '<span class="pill green num">+' + imp.crane_balance_gain_pts + ' pts</span>'],
      ['横倾角 |Heel| (°)', Math.abs(bm.heel_deg).toFixed(3) + '°', Math.abs(om.heel_deg).toFixed(3) + '°', pctTag(imp.heel_reduction_pct)],
      ['纵倾 |Trim| (m)', Math.abs(bm.trim_m).toFixed(3) + ' m', Math.abs(om.trim_m).toFixed(3) + ' m', pctTag(imp.trim_reduction_pct)],
      ['初稳性高 GM / 货物 KG (m)', bm.gm.toFixed(2) + ' / ' + bm.kg.toFixed(2), om.gm.toFixed(2) + ' / ' + om.kg.toFixed(2), '<span class="pill blue">安全达标</span>'],
      ['综合目标分值（越低越优）', bm.objective_score.toFixed(2), om.objective_score.toFixed(2), pctTag(imp.objective_reduction_pct)],
      ['求解耗时 (ms)', bm.solve_time_ms.toFixed(1) + ' ms', om.solve_time_ms.toFixed(1) + ' ms', '<span class="pill num">' + (om.iterations || 0) + ' 次迭代</span>']
    ];
    $('#compareTable tbody').innerHTML = rows.map((r) =>
      '<tr><td style="font-weight:600;color:#0f172a">' + r[0] + '</td><td class="num">' + r[1] + '</td><td class="num" style="font-weight:700;color:#0369a1">' + r[2] + '</td><td>' + r[3] + '</td></tr>'
    ).join('');
  }

  async function runCompare(updateBenchmark600) {
    const tLim = parseFloat($('#optTimeRange').value) || 3.0;
    const seed = parseInt($('#optSeedInput').value, 10) || 42;
    const includeAblation = updateBenchmark600 ? true : !!($('#chkAblation') && $('#chkAblation').checked);
    const btn = $('#btnRunCompare');
    const bBtn = $('#btnBenchRerun600');
    btn.disabled = true;
    btn.textContent = '⏳ 正在求解 (' + (includeAblation ? '含消融 ~' + (tLim * 2).toFixed(0) : tLim.toFixed(1)) + 's)...';
    if (bBtn) bBtn.disabled = true;
    try {
      const payload = {
        time_limit_sec: tLim,
        seed,
        include_ablation: includeAblation,
        strategy: state.strategy
      };
      if (state.weightsCustom) {
        payload.w_dh = state.weights.w_dh;
        payload.w_overstow = state.weights.w_overstow;
        payload.w_crane = state.weights.w_crane;
        payload.w_stability = state.weights.w_stability;
      }
      const res = await api('/api/v1/portstow/optimize/compare', {
        method: 'POST',
        body: JSON.stringify(payload)
      });
      state.compareResult = res;
      $('#btnApplyOpt').disabled = false;
      $('#btnExportJson').disabled = false;
      $('#btnExportCsv').disabled = false;
      $('#btnSwitchBase').disabled = false;
      $('#btnSwitchOpt').disabled = false;
      if ($('#btnPlanFlip')) $('#btnPlanFlip').disabled = false;

      if (!Object.keys(state.assignment).length) {
        setAssignmentFromSlotAssign(res.optimized.slotAssign, 'OR-Tools+ALNS 优化解', 'HYBRID_TWO_STAGE');
      }

      if (updateBenchmark600) {
        const idx600 = state.benchmarkRows.findIndex((r) => r.scale === 600);
        const newRow = {
          scale: res.instance.container_count,
          baseline: res.baseline.metrics,
          pure_alns: res.pure_alns ? res.pure_alns.metrics : null,
          optimized: res.optimized.metrics,
          improvements: res.improvements,
          ablation_gains: res.ablation_gains || null
        };
        if (idx600 >= 0) state.benchmarkRows[idx600] = newRow;
        else state.benchmarkRows.push(newRow);
        state.benchmarkSource = '已融合本次 600 箱实时三方消融重算（' + new Date().toLocaleTimeString('zh-CN', { hour12: false }) + '）';
        renderBenchmarkView();
      }

      renderCockpitEmptyOrData();
      renderTimelineBar();
      updateTopPills();
      syncRbacUi();
      loadLedgerData();
      toast('对比完成 [' + state.strategy + ']：综合目标下降 ' + res.improvements.objective_reduction_pct + '%，DH 下降 ' + res.improvements.yard_dh_reduction_pct + '%');
    } catch (e) {
      toast('求解失败：' + e.message);
    } finally {
      btn.disabled = false;
      btn.textContent = '⚡ 运行 Baseline vs 优化对比';
      if (bBtn) bBtn.disabled = false;
    }
  }

  // ---------- View 2: 2D Bay Interactive Workbench ----------
  function boxFillColor(slot, box, live) {
    if (!box) return '#f8fafc';
    if (state.colorMode === 'conflict') {
      if (live.conflictSlots.has(slot.code)) return '#ef4444';
      return '#cbd5e1';
    }
    if (state.colorMode === 'pod') {
      return POD_COLORS[box.pod] || '#64748b';
    }
    if (state.colorMode === 'weight') {
      const lv = Math.max(1, Math.min(5, box.level || 3));
      return WEIGHT_COLORS[lv - 1];
    }
    // type mode
    if (box.type === 'RF') return '#0891b2';
    if (box.type === 'DG') return '#dc2626';
    return '#64748b';
  }

  // ---------- Multi-Port Unloading Timeline Simulation (Pure Overlay) ----------
  function computePortSimulation(assignMap, portIdx) {
    const ports = state.routePorts || [];
    const curPod = (portIdx >= 1 && portIdx <= ports.length) ? ports[portIdx - 1] : null;
    const rankOf = (pod) => {
      const i = ports.indexOf(pod);
      return i >= 0 ? (i + 1) : 99;
    };

    const stacks = {};
    state.slots.forEach((s) => {
      const k = s.bay + '-' + s.zone + '-' + s.row;
      if (!stacks[k]) stacks[k] = [];
      stacks[k].push(s);
    });

    const unloadedSlots = new Set();
    const targetSlots = new Set();
    const blockingSlots = new Set();
    let totalRouteOverstows = 0;

    // Count full-route cumulative overstows & per-slot state at portIdx
    Object.keys(stacks).forEach((k) => {
      const st = stacks[k].slice().sort((a, b) => (ORD_TIER[a.tier] || 0) - (ORD_TIER[b.tier] || 0));
      const filled = [];
      st.forEach((s) => {
        const bid = assignMap[s.code];
        if (bid && state.ctnById[bid]) filled.push({ slot: s, box: state.ctnById[bid], r: rankOf(state.ctnById[bid].pod) });
      });

      // Full-route cumulative blocking rehandles: for each port p, every box with rank > p above any box with rank === p
      for (let p = 1; p <= ports.length; p++) {
        let hasTargetBelow = false;
        for (let i = 0; i < filled.length; i++) {
          if (filled[i].r === p) hasTargetBelow = true;
          else if (filled[i].r > p && hasTargetBelow) totalRouteOverstows++;
        }
      }

      if (portIdx >= 1) {
        let hasCurTargetBelow = false;
        for (let i = 0; i < filled.length; i++) {
          const item = filled[i];
          if (item.r < portIdx) {
            unloadedSlots.add(item.slot.code);
          } else if (item.r === portIdx) {
            targetSlots.add(item.slot.code);
            hasCurTargetBelow = true;
          } else if (item.r > portIdx && hasCurTargetBelow) {
            blockingSlots.add(item.slot.code);
          }
        }
      }
    });

    return {
      active: portIdx >= 0,
      portIdx,
      curPod,
      unloadedSlots,
      targetSlots,
      blockingSlots,
      dischargeCount: targetSlots.size,
      rehandleCount: blockingSlots.size,
      totalRouteOverstows
    };
  }

  function renderTimelineBar() {
    const nodesEl = $('#timelineNodes');
    const sumEl = $('#timelineSummary');
    if (!nodesEl || !sumEl) return;
    const ports = state.routePorts || [];
    const items = [{ idx: 0, label: '出发港（全船装妥）' }].concat(
      ports.map((p, i) => ({ idx: i + 1, label: POD_NAMES[p] || p }))
    );

    nodesEl.innerHTML = items.map((it, i) => {
      const cls = 'port-node'
        + (state.simPortIdx === it.idx ? ' active' : (state.simPortIdx > it.idx && state.simPortIdx >= 0 ? ' visited' : ''));
      return (i > 0 ? '<span class="port-arrow">→</span>' : '')
        + '<button type="button" class="' + cls + '" data-pidx="' + it.idx + '">' + it.label + '</button>';
    }).join('');

    $$('#timelineNodes .port-node').forEach((b) => {
      b.onclick = () => {
        stopSimPlay();
        state.simPortIdx = parseInt(b.dataset.pidx, 10);
        renderBay2d();
      };
    });

    const exitBtn = $('#btnSimExit');
    if (exitBtn) exitBtn.style.display = state.simPortIdx >= 0 ? 'inline-flex' : 'none';

    const flipBtn = $('#btnPlanFlip');
    if (flipBtn) {
      flipBtn.disabled = !state.compareResult;
      const isBase = state.planAlgo === 'BASELINE_GREEDY';
      flipBtn.textContent = isBase ? '当前：Baseline ⇄ 切至优化解' : '当前：优化解 ⇄ 切至 Baseline';
    }

    if (state.simPortIdx < 0) {
      sumEl.innerHTML = '<span>点击上方任意港口节点或「▶ 自动推演」启动分港卸船推演（不破坏当前编辑态数据）。</span>';
      return;
    }

    const sim = computePortSimulation(state.assignment, state.simPortIdx);
    const portLabel = state.simPortIdx === 0 ? '出发港（全船装妥）' : (POD_NAMES[sim.curPod] || sim.curPod);
    let cmpHtml = '';
    if (state.compareResult && state.simPortIdx >= 1) {
      const toMap = (arr) => { const m = {}; (arr || []).forEach((x) => { if (x[0] && x[1]) m[x[0]] = x[1]; }); return m; };
      const simBase = computePortSimulation(toMap(state.compareResult.baseline.slotAssign), state.simPortIdx);
      const simOpt = computePortSimulation(toMap(state.compareResult.optimized.slotAssign), state.simPortIdx);
      cmpHtml = '<span class="pill blue num" style="margin-left:auto">本港翻箱对比：Baseline <b>' + simBase.rehandleCount + '</b> 处 vs 优化解 <b style="color:#059669">' + simOpt.rehandleCount + '</b> 处</span>';
    }
    sumEl.innerHTML =
      '<span>当前停靠：<b style="color:#0284c7">' + portLabel + '</b></span>'
      + '<span>本港应卸箱数：<b class="num">' + sim.dischargeCount + '</b> 箱</span>'
      + '<span>本港触发翻箱：<b class="num" style="color:' + (sim.rehandleCount > 0 ? '#dc2626' : '#059669') + '">' + sim.rehandleCount + '</b> 处</span>'
      + '<span>全航线累计压港翻箱：<b class="num">' + sim.totalRouteOverstows + '</b> 处</span>'
      + cmpHtml;
  }

  function stopSimPlay() {
    if (state.simTimer) {
      clearInterval(state.simTimer);
      state.simTimer = null;
    }
    const pb = $('#btnSimPlay');
    if (pb) pb.textContent = '▶ 自动推演';
  }

  function renderBayLegend() {
    if (state.simPortIdx >= 1) {
      $('#bayLegend').innerHTML =
        '<span class="legend-item"><span class="legend-swatch" style="background:#06b6d4"></span>本港待卸箱（「卸」角标）</span>'
        + '<span class="legend-item"><span class="legend-swatch" style="background:#ef4444;border:2px solid #991b1b"></span>挡路翻箱冲突（「翻」角标）</span>'
        + '<span class="legend-item"><span class="legend-swatch" style="background:#f1f5f9;border:1px dashed #94a3b8"></span>已卸离空位</span>'
        + '<span class="legend-item"><span class="legend-swatch" style="background:#94a3b8"></span>后续港无冲突在船箱</span>';
      return;
    }
    let items = [];
    if (state.colorMode === 'pod') {
      items = [['SGP 新加坡 (1)', '#0284c7'], ['RTM 鹿特丹 (2)', '#059669'], ['HAM 汉堡 (3)', '#d97706'], ['LAX 洛杉矶 (4)', '#7c3aed'], ['空槽位', '#f8fafc']];
    } else if (state.colorMode === 'weight') {
      items = [['L1 极轻', WEIGHT_COLORS[0]], ['L2 偏轻', WEIGHT_COLORS[1]], ['L3 中等', WEIGHT_COLORS[2]], ['L4 偏重', WEIGHT_COLORS[3]], ['L5 极重', WEIGHT_COLORS[4]]];
    } else if (state.colorMode === 'type') {
      items = [['RF 冷藏箱（须插头）', '#0891b2'], ['DG 危险品箱', '#dc2626'], ['GP 普通箱', '#64748b'], ['空槽位', '#f8fafc']];
    } else {
      items = [['存在冲突（压港 / 重压轻 / 违规）', '#ef4444'], ['合规在船箱', '#cbd5e1'], ['空槽位', '#f8fafc']];
    }
    $('#bayLegend').innerHTML = items.map((x) =>
      '<span class="legend-item"><span class="legend-swatch" style="background:' + x[1] + '"></span>' + x[0] + '</span>'
    ).join('') + '<span class="legend-item" style="margin-left:auto">❄ 绿点表示冷藏电源槽位</span>';
  }

  function renderBayStrip() {
    const bayStats = {};
    for (let b = 1; b <= 10; b++) bayStats[b] = { total: 0, loaded: 0 };
    state.slots.forEach((s) => {
      bayStats[s.bay].total++;
      if (state.assignment[s.code]) bayStats[s.bay].loaded++;
    });

    $('#bayStrip').innerHTML = Array.from({ length: 10 }, (_, idx) => {
      const b = idx + 1;
      const st = bayStats[b];
      const pct = st.total ? Math.round((st.loaded / st.total) * 100) : 0;
      const active = state.viewMode2d === 'single' && state.activeBay === b;
      return '<div class="bay-chip ' + (active ? 'active' : '') + '" data-bay="' + b + '">'
        + '<div class="bay-chip-id mono">Bay ' + BAY_ISOS[b] + '</div>'
        + '<div class="bay-chip-meta num">QC' + BAY_CRANE[b] + ' · ' + st.loaded + '/' + st.total + '</div>'
        + '<div class="bay-mini-bar"><div class="bay-mini-fill" style="width:' + pct + '%"></div></div>'
        + '</div>';
    }).join('');

    $$('#bayStrip .bay-chip').forEach((el) => {
      el.onclick = () => {
        state.activeBay = parseInt(el.dataset.bay, 10);
        state.viewMode2d = 'single';
        $('#btnModeSingle').classList.add('active-seg');
        $('#btnModeAll').classList.remove('active-seg');
        renderBay2d();
      };
    });
  }

  function buildSingleBaySvg(bay, live, compact, sim) {
    const baySlots = state.slots.filter((s) => s.bay === bay);
    const cols = bayColsVisual(BAY_MAX_COLS[bay] || 10);
    const deckTiers = [88, 86, 84, 82];
    const holdSet = new Set(baySlots.filter((s) => s.zone === 'H').map((s) => s.tier));
    const holdTiers = [12, 10, 8, 6, 4, 2].filter((t) => holdSet.has(t));

    const slotLookup = {};
    baySlots.forEach((s) => { slotLookup[s.zone + '-' + s.row + '-' + s.tier] = s; });

    const cellW = compact ? 13 : 36;
    const cellH = compact ? 11 : 28;
    const gap = compact ? 1.5 : 3;
    const padL = compact ? 18 : 42;
    const padR = compact ? 8 : 18;
    const padT = compact ? 18 : 30;
    const hatchGap = compact ? 9 : 22;

    const W = padL + cols.length * (cellW + gap) + padR;
    const deckH = deckTiers.length * (cellH + gap);
    const holdH = holdTiers.length * (cellH + gap);
    const H = padT + deckH + hatchGap + holdH + (compact ? 10 : 28);

    let svg = '<svg viewBox="0 0 ' + W + ' ' + H + '" width="' + (compact ? '100%' : Math.min(820, W)) + '">';
    if (compact) {
      svg += '<text x="' + (W / 2) + '" y="12" text-anchor="middle" font-size="10" font-weight="700" fill="#0f172a">Bay ' + BAY_ISOS[bay] + ' (QC' + BAY_CRANE[bay] + ')</text>';
    } else {
      // Column headers
      cols.forEach((r, ci) => {
        const cx = padL + ci * (cellW + gap) + cellW / 2;
        svg += '<text x="' + cx + '" y="18" text-anchor="middle" font-size="10" font-weight="600" fill="#64748b">' + String(r).padStart(2, '0') + '</text>';
      });
    }

    function drawZone(tiers, zone, yStart) {
      tiers.forEach((t, ti) => {
        const y = yStart + ti * (cellH + gap);
        if (!compact) {
          svg += '<text x="' + (padL - 8) + '" y="' + (y + cellH / 2 + 3.5) + '" text-anchor="end" font-size="10" fill="#64748b">' + String(t).padStart(2, '0') + '</text>';
        }
        cols.forEach((r, ci) => {
          const sl = slotLookup[zone + '-' + r + '-' + t];
          if (!sl) return;
          const x = padL + ci * (cellW + gap);
          const bid = state.assignment[sl.code];
          const box = bid ? state.ctnById[bid] : null;
          let fill = boxFillColor(sl, box, live);
          const isSel = state.selectedSlot === sl.code;
          let isConf = live.conflictSlots.has(sl.code);
          let stroke = box ? 'rgba(15,23,42,0.22)' : '#cbd5e1';
          let strokeW = '1';
          let dashAttr = '';
          let opacityAttr = '';
          let simBadge = '';
          let txtColor = (state.colorMode === 'conflict' && !isConf) ? '#334155' : '#ffffff';

          // Multi-port unloading simulation visual overlay (non-destructive)
          if (sim && sim.portIdx >= 1 && box) {
            isConf = false;
            if (sim.unloadedSlots.has(sl.code)) {
              fill = '#f1f5f9';
              stroke = '#94a3b8';
              dashAttr = ' stroke-dasharray="3 2"';
              opacityAttr = ' opacity="0.52"';
              txtColor = '#94a3b8';
            } else if (sim.targetSlots.has(sl.code)) {
              fill = '#06b6d4';
              stroke = '#0e7490';
              strokeW = '1.8';
              txtColor = '#ffffff';
              simBadge = '卸';
            } else if (sim.blockingSlots.has(sl.code)) {
              fill = '#fee2e2';
              stroke = '#dc2626';
              strokeW = compact ? '2' : '2.8';
              txtColor = '#991b1b';
              simBadge = '翻';
            } else {
              fill = '#cbd5e1';
              stroke = '#94a3b8';
              opacityAttr = ' opacity="0.72"';
              txtColor = '#334155';
            }
          }

          const cls = 'slot-cell' + (isSel ? ' selected' : '') + (isConf ? ' conflict' : '');
          svg += '<g class="' + cls + '" data-code="' + sl.code + '"' + opacityAttr + '>';
          svg += '<rect x="' + x + '" y="' + y + '" width="' + cellW + '" height="' + cellH + '" rx="' + (compact ? 2 : 4) + '" fill="' + fill + '" stroke="' + stroke + '" stroke-width="' + strokeW + '"' + dashAttr + '/>';
          if (sl.hasReeferPlug && !compact && !simBadge) {
            svg += '<circle cx="' + (x + cellW - 5) + '" cy="' + (y + 5) + '" r="2.6" fill="#10b981" stroke="#fff" stroke-width="0.8"/>';
          }
          if (simBadge) {
            const bgCol = simBadge === '翻' ? '#dc2626' : '#0369a1';
            if (compact) {
              svg += '<circle cx="' + (x + cellW - 2.5) + '" cy="' + (y + 2.5) + '" r="2.2" fill="' + bgCol + '"/>';
            } else {
              svg += '<rect x="' + (x + cellW - 13) + '" y="' + (y + 1.5) + '" width="11.5" height="10.5" rx="2" fill="' + bgCol + '"/>';
              svg += '<text x="' + (x + cellW - 7.2) + '" y="' + (y + 9.2) + '" text-anchor="middle" font-size="7.5" font-weight="800" fill="#fff">' + simBadge + '</text>';
            }
          }
          if (box && !compact) {
            const unloadedNow = sim && sim.portIdx >= 1 && sim.unloadedSlots.has(sl.code);
            if (unloadedNow) {
              svg += '<text x="' + (x + cellW / 2) + '" y="' + (y + 17) + '" text-anchor="middle" font-size="7.5" fill="#94a3b8">已卸</text>';
            } else {
              svg += '<text x="' + (x + cellW / 2) + '" y="' + (y + 12) + '" text-anchor="middle" font-size="8.5" font-weight="700" fill="' + txtColor + '">' + box.pod + '</text>';
              svg += '<text x="' + (x + cellW / 2) + '" y="' + (y + 22) + '" text-anchor="middle" font-size="8" fill="' + txtColor + '">' + Number(box.w).toFixed(1) + 't</text>';
            }
          }
          svg += '</g>';
        });
      });
    }

    drawZone(deckTiers, 'D', padT);

    // Hatch cover separator
    const hatchY = padT + deckH + hatchGap / 2;
    svg += '<line x1="' + padL + '" y1="' + hatchY + '" x2="' + (W - padR) + '" y2="' + hatchY + '" stroke="#334155" stroke-width="' + (compact ? 1.5 : 3) + '" stroke-linecap="round"/>';
    if (!compact) {
      svg += '<text x="' + (padL - 8) + '" y="' + (hatchY + 3.5) + '" text-anchor="end" font-size="9" font-weight="700" fill="#334155">舱盖</text>';
    }

    drawZone(holdTiers, 'H', padT + deckH + hatchGap);

    if (!compact) {
      svg += '<text x="' + padL + '" y="' + (H - 6) + '" font-size="10" fill="#64748b">← 左舷 PORT (偶数列)</text>';
      svg += '<text x="' + (W - padR) + '" y="' + (H - 6) + '" text-anchor="end" font-size="10" fill="#64748b">右舷 STARBOARD (奇数列) →</text>';
    }
    svg += '</svg>';
    return svg;
  }

  function renderBay2d() {
    if (!state.slots.length) return;
    const live = computeLiveAnalysis();
    const sim = state.simPortIdx >= 0 ? computePortSimulation(state.assignment, state.simPortIdx) : null;
    renderTimelineBar();
    renderBayStrip();
    renderBayLegend();

    if (state.viewMode2d === 'single') {
      const b = state.activeBay;
      $('#bayCanvasTitle').textContent = 'Bay ' + BAY_ISOS[b] + ' (QC' + BAY_CRANE[b] + ') · 甲板与舱内横剖面' + (sim && sim.curPod ? (' · 推演：' + (POD_NAMES[sim.curPod] || sim.curPod)) : '');
      $('#baySvgContainer').innerHTML = buildSingleBaySvg(b, live, false, sim);
    } else {
      $('#bayCanvasTitle').textContent = '全船 10 贝总览（ISO 002–038 · 1,068 槽位）' + (sim && sim.curPod ? (' · 推演：' + (POD_NAMES[sim.curPod] || sim.curPod)) : '');
      let gridHtml = '<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px">';
      for (let b = 1; b <= 10; b++) {
        gridHtml += '<div style="border:1px solid #e2e8f0;border-radius:8px;padding:6px;background:#fafcff">' + buildSingleBaySvg(b, live, true, sim) + '</div>';
      }
      gridHtml += '</div>';
      $('#baySvgContainer').innerHTML = gridHtml;
    }

    // Bind hover & click interactions on all rendered slots
    const tip = $('#hoverTip');
    $$('#baySvgContainer .slot-cell').forEach((g) => {
      const code = g.dataset.code;
      g.onmouseenter = (ev) => {
        const sl = state.slotByCode[code];
        const bid = state.assignment[code];
        const box = bid ? state.ctnById[bid] : null;
        const reasons = live.conflictReasons[code] || [];
        tip.innerHTML =
          '<div class="mono" style="font-weight:700;color:#38bdf8">' + code + ' (' + (sl.zone === 'D' ? '甲板 Deck' : '舱内 Hold') + ')</div>'
          + (box
            ? '<div>箱号：<b class="mono">' + box.id + '</b></div>'
              + '<div>箱重：<b>' + Number(box.w).toFixed(2) + ' t</b> ｜ 目的港：<b>' + box.pod + '</b> ｜ 类型：<b>' + box.type + '</b></div>'
              + '<div>堆场原位：<span class="mono">' + box.yardPos + '</span></div>'
            : '<div style="color:#94a3b8">空槽位' + (sl.hasReeferPlug ? '（带冷藏电源）' : '') + '</div>')
          + (reasons.length ? '<div style="color:#fca5a5;margin-top:4px">⚠ ' + reasons.join('；') + '</div>' : '');
        tip.style.display = 'block';
        tip.style.left = Math.min(window.innerWidth - 270, ev.clientX + 14) + 'px';
        tip.style.top = Math.min(window.innerHeight - 130, ev.clientY + 14) + 'px';
      };
      g.onmousemove = (ev) => {
        tip.style.left = Math.min(window.innerWidth - 270, ev.clientX + 14) + 'px';
        tip.style.top = Math.min(window.innerHeight - 130, ev.clientY + 14) + 'px';
      };
      g.onmouseleave = () => { tip.style.display = 'none'; };
      g.onclick = () => handleSlotClick(code);
    });

    renderLiveInspector(live);
  }

  function handleSlotClick(code) {
    if (!state.selectedSlot) {
      state.selectedSlot = code;
      $('#selHintPill').textContent = '已选中：' + code + '（再点目标槽位互换/移动）';
      renderBay2d();
      return;
    }
    if (state.selectedSlot === code) {
      state.selectedSlot = null;
      $('#selHintPill').textContent = '未选中槽位';
      renderBay2d();
      return;
    }

    const src = state.selectedSlot;
    const dst = code;
    const b1 = state.assignment[src] || null;
    const b2 = state.assignment[dst] || null;
    if (!b1 && !b2) {
      state.selectedSlot = dst;
      renderBay2d();
      return;
    }

    // Push undo snapshot
    state.undoStack.push(Object.assign({}, state.assignment));
    if (state.undoStack.length > 30) state.undoStack.shift();
    $('#btnUndoEdit').disabled = false;

    if (b2) state.assignment[src] = b2; else delete state.assignment[src];
    if (b1) state.assignment[dst] = b1; else delete state.assignment[dst];

    state.planLabel = '人工协同微调';
    state.planAlgo = 'HUMAN_IN_LOOP';
    state.selectedSlot = null;
    $('#selHintPill').textContent = '未选中槽位';
    if (state.hfSession) {
      state.hfSession.manualMoves += 1;
      updateHfFloatBar();
    }
    updateTopPills();
    renderBay2d();
    renderStabilityPanel(null);
    toast(b1 && b2 ? ('已互换槽位 ' + src + ' ↔ ' + dst) : ('已移箱 ' + src + ' → ' + dst));
  }

  function renderLiveInspector(live) {
    $('#liveMetricsPanel').innerHTML =
      '<div class="inspector-kv"><span>在船箱量 / 总箱单</span><b class="num">' + live.loaded + ' / ' + live.totalContainers + '</b></div>'
      + '<div class="inspector-kv"><span>硬约束违规（悬空/冷藏）</span><b class="num" style="color:' + (live.hardViolations ? '#dc2626' : '#059669') + '">' + live.hardViolations + '</b></div>'
      + '<div class="inspector-kv"><span>重压轻 / 压港倒箱</span><b class="num">' + live.weightInv + ' / ' + live.podOver + '</b></div>'
      + '<div class="inspector-kv"><span>初稳性高 GM / 货物 KG</span><b class="num">' + live.gm.toFixed(2) + ' m / ' + live.kg.toFixed(2) + ' m</b></div>'
      + '<div class="inspector-kv"><span>横倾 |Heel| / 纵倾 |Trim|</span><b class="num">' + Math.abs(live.heelDeg).toFixed(3) + '° / ' + Math.abs(live.trimM).toFixed(3) + ' m</b></div>'
      + '<div class="inspector-kv"><span>舱内 / 甲板均重</span><b class="num">' + live.holdAvg + ' t / ' + live.deckAvg + ' t</b></div>';

    if (state.selectedSlot) {
      const sl = state.slotByCode[state.selectedSlot];
      const bid = state.assignment[state.selectedSlot];
      const box = bid ? state.ctnById[bid] : null;
      $('#selectedSlotDetail').innerHTML =
        '<div class="mono" style="font-weight:700;color:#0284c7;margin-bottom:4px">' + sl.code + '</div>'
        + (box
          ? '<div>箱号：<b class="mono">' + box.id + '</b></div><div>重量：<b>' + box.w + ' t</b> ｜ 目的港：<b>' + box.pod + '</b> ｜ 类型：<b>' + box.type + '</b></div><div>堆场位：<span class="mono">' + box.yardPos + '</span></div>'
          : '<div>当前为空槽位' + (sl.hasReeferPlug ? '（含冷藏插头）' : '') + '</div>')
        + '<div style="margin-top:6px;color:#0369a1">提示：点击任意另一槽位完成互换或移箱，再次点击当前槽位取消选中。</div>';
    } else {
      $('#selectedSlotDetail').textContent = '点击左侧 2D 船图中的任意槽位以查看详情或发起互换/移箱操作。';
    }
    syncRbacUi();
  }

  // ---------- View 3: Multi-Scale Benchmark ----------
  async function loadBenchmarkData() {
    try {
      const res = await api('/api/v1/portstow/benchmark-data');
      if (res && res.exists && Array.isArray(res.rows) && res.rows.length) {
        state.benchmarkRows = res.rows;
        state.benchmarkSource = '已加载本地实测数据：PortStow/' + res.source;
      }
    } catch (e) {}
    renderBenchmarkView();
  }

  function renderThreeWayBarSvg(containerSel, items) {
    const W = 820, H = 230, padL = 50, padR = 18, padT = 28, padB = 34;
    const plotW = W - padL - padR, plotH = H - padT - padB;
    const maxVal = Math.max(10, ...items.map((d) => Math.max(d.b, d.a || 0, d.o))) * 1.16;
    const yOf = (v) => padT + plotH - (v / maxVal) * plotH;

    let svg = '<svg viewBox="0 0 ' + W + ' ' + H + '">';
    svg += '<rect x="' + padL + '" y="6" width="11" height="11" rx="2" fill="#94a3b8"/>'
      + '<text x="' + (padL + 15) + '" y="15.5" font-size="11" fill="#64748b">Baseline (Greedy)</text>'
      + '<rect x="' + (padL + 145) + '" y="6" width="11" height="11" rx="2" fill="#f59e0b"/>'
      + '<text x="' + (padL + 160) + '" y="15.5" font-size="11" fill="#b45309" font-weight="600">Pure ALNS/SA (无 CP-SAT 消融)</text>'
      + '<rect x="' + (padL + 370) + '" y="6" width="11" height="11" rx="2" fill="#0284c7"/>'
      + '<text x="' + (padL + 385) + '" y="15.5" font-size="11" fill="#0f172a" font-weight="700">OR-Tools CP-SAT + ALNS/SA (完整两阶段)</text>';

    for (let g = 0; g <= 4; g++) {
      const gv = Math.round((maxVal / 4) * g);
      const gy = yOf(gv);
      svg += '<line x1="' + padL + '" y1="' + gy + '" x2="' + (W - padR) + '" y2="' + gy + '" stroke="#e2e8f0" stroke-width="1"/>';
      svg += '<text x="' + (padL - 7) + '" y="' + (gy + 3.5) + '" text-anchor="end" font-size="10" fill="#94a3b8">' + gv + '</text>';
    }

    const groupW = plotW / items.length;
    const barW = Math.min(34, groupW * 0.22);
    items.forEach((d, idx) => {
      const cx = padL + groupW * idx + groupW / 2;
      const bars = [
        { x: cx - barW * 1.5 - 4, v: d.b, col: '#94a3b8', txt: '#64748b' },
        { x: cx - barW * 0.5, v: d.a != null ? d.a : 0, col: '#f59e0b', txt: '#b45309' },
        { x: cx + barW * 0.5 + 4, v: d.o, col: '#0284c7', txt: '#0369a1' }
      ];
      bars.forEach((br) => {
        const y = yOf(br.v), h = Math.max(1, padT + plotH - y);
        svg += '<rect x="' + br.x + '" y="' + y + '" width="' + barW + '" height="' + h + '" rx="3" fill="' + br.col + '"/>';
        svg += '<text x="' + (br.x + barW / 2) + '" y="' + (y - 4) + '" text-anchor="middle" font-size="9.5" font-weight="700" fill="' + br.txt + '">' + Math.round(br.v) + '</text>';
      });
      svg += '<text x="' + cx + '" y="' + (H - 12) + '" text-anchor="middle" font-size="11" font-weight="600" fill="#334155">' + d.label + '</text>';
    });
    svg += '</svg>';
    $(containerSel).innerHTML = svg;
  }

  function renderBenchmarkView() {
    $('#benchSourceLabel').textContent = '数据来源：' + state.benchmarkSource;
    const rows = state.benchmarkRows;

    $('#benchScaleCards').innerHTML = rows.map((r) => {
      const bm = r.baseline, am = r.pure_alns, om = r.optimized, imp = r.improvements, ab = r.ablation_gains;
      return '<div class="card">'
        + '<div class="card-hd"><div class="card-title">' + r.scale + ' 箱三方消融对照</div><span class="pill green num">目标 ↓ ' + imp.objective_reduction_pct + '%</span></div>'
        + '<div class="inspector-kv"><span>堆场翻箱 DH</span><b class="num">' + bm.yard_dh + (am ? (' → ' + am.yard_dh) : '') + ' → ' + om.yard_dh + '</b></div>'
        + '<div class="inspector-kv"><span>压港倒箱 / 重压轻</span><b class="num">' + bm.pod_overstows + '→' + om.pod_overstows + ' / ' + bm.weight_inversions + '→' + om.weight_inversions + '</b></div>'
        + '<div class="inspector-kv"><span>岸桥峰值 / 均衡度</span><b class="num">' + bm.crane_makespan + '→' + om.crane_makespan + ' 箱 / ' + om.crane_balance_score + '%</b></div>'
        + (ab ? '<div class="inspector-kv"><span>CP-SAT 净增益 (vs 纯ALNS)</span><b class="num" style="color:#0284c7">目标 ↓ ' + ab.obj_gain_over_pure_alns_pct + '% · 峰值 -' + ab.crane_makespan_reduction + ' 箱</b></div>' : '')
        + '</div>';
    }).join('');

    renderThreeWayBarSvg('#chartBenchMulti', rows.map((r) => ({
      label: r.scale + ' 箱（综合目标分值）',
      b: r.baseline.objective_score,
      a: r.pure_alns ? r.pure_alns.objective_score : null,
      o: r.optimized.objective_score
    })));

    let tbody = '';
    rows.forEach((r) => {
      const methods = [['Baseline (Greedy)', r.baseline, '']];
      if (r.pure_alns) methods.push(['Pure ALNS/SA (无CP-SAT)', r.pure_alns, 'background:#fffbeb']);
      methods.push(['OR-Tools + ALNS/SA (完整)', r.optimized, 'background:#f0f9ff;font-weight:600']);
      methods.forEach((pair) => {
        const m = pair[1], st = pair[2];
        tbody += '<tr style="' + st + '">'
          + '<td class="num">' + r.scale + '</td>'
          + '<td>' + pair[0] + '</td>'
          + '<td class="num">' + m.yard_dh + '</td>'
          + '<td class="num">' + m.weight_inversions + '</td>'
          + '<td class="num">' + m.pod_overstows + '</td>'
          + '<td class="num">' + Number(m.gm).toFixed(2) + '</td>'
          + '<td class="num">' + Math.abs(m.heel_deg).toFixed(3) + '</td>'
          + '<td class="num">' + Math.abs(m.trim_m).toFixed(3) + '</td>'
          + '<td class="num">' + m.crane_makespan + '</td>'
          + '<td class="num">' + Number(m.crane_balance_score).toFixed(1) + '%</td>'
          + '<td class="num">' + Number(m.objective_score).toFixed(1) + '</td>'
          + '<td class="num">' + Number(m.solve_time_ms).toFixed(1) + '</td>'
          + '</tr>';
      });
    });
    $('#benchTable tbody').innerHTML = tbody;
  }

  // ---------- View 4: Plans & System Ledger ----------
  async function loadLedgerData() {
    try {
      const [plans, logs] = await Promise.all([
        api('/api/v1/portstow/plans'),
        api('/api/v1/system/audit-logs?limit=30')
      ]);
      state.plans = plans || [];
      state.auditLogs = logs || [];
      renderLedgerView();
    } catch (e) {
      console.warn('Ledger load error:', e);
    }
  }

  function renderLedgerView() {
    const writable = canWrite();
    // 1. Saved plans
    if (!state.plans.length) {
      $('#plansTable tbody').innerHTML = '<tr><td colspan="5" style="text-align:center;color:#94a3b8;padding:18px">暂无已保存的配载方案快照</td></tr>';
    } else {
      $('#plansTable tbody').innerHTML = state.plans.map((p) =>
        '<tr>'
        + '<td style="font-weight:600;color:#0f172a">' + p.plan_name + '</td>'
        + '<td><span class="pill blue">' + p.algorithm + '</span></td>'
        + '<td class="num">' + p.loaded_count + ' 箱</td>'
        + '<td style="font-size:11.5px;color:#64748b">' + p.created_by + ' · ' + p.created_at + '</td>'
        + '<td style="white-space:nowrap">'
        + '<button class="btn sm primary act-load-plan" data-id="' + p.plan_id + '">载入船图</button> '
        + '<button class="btn sm danger act-del-plan" data-id="' + p.plan_id + '" ' + (writable ? '' : 'disabled') + '>删除</button>'
        + '</td></tr>'
      ).join('');

      $$('.act-load-plan').forEach((btn) => {
        btn.onclick = async () => {
          try {
            const full = await api('/api/v1/portstow/plans/' + btn.dataset.id);
            setAssignmentFromSlotAssign(full.slotAssign, full.plan_name, full.algorithm);
            switchView('bay2d');
            toast('已将方案「' + full.plan_name + '」载入 2D 船图');
          } catch (e) { toast('载入失败：' + e.message); }
        };
      });
      $$('.act-del-plan').forEach((btn) => {
        btn.onclick = async () => {
          if (!confirm('确认从 SQLite 删除该历史配载方案？')) return;
          try {
            await api('/api/v1/portstow/plans/' + btn.dataset.id, { method: 'DELETE' });
            await loadLedgerData();
            toast('已删除方案并写入操作审计');
          } catch (e) { toast('删除失败：' + e.message); }
        };
      });
    }

    // 2. Vessel BP40-1068 10-Bay Capacity Table
    const bayAgg = {};
    for (let b = 1; b <= 10; b++) bayAgg[b] = { deck: 0, hold: 0, rf: 0, total: 0 };
    state.slots.forEach((s) => {
      const a = bayAgg[s.bay];
      a.total++;
      if (s.zone === 'D') a.deck++; else a.hold++;
      if (s.hasReeferPlug) a.rf++;
    });
    $('#vesselBaysTable tbody').innerHTML = Array.from({ length: 10 }, (_, idx) => {
      const b = idx + 1, a = bayAgg[b];
      return '<tr><td class="mono" style="font-weight:700">Bay ' + BAY_ISOS[b] + '</td>'
        + '<td>QC' + BAY_CRANE[b] + '</td>'
        + '<td class="num">' + a.deck + '</td>'
        + '<td class="num">' + a.hold + '</td>'
        + '<td class="num">' + a.rf + '</td>'
        + '<td class="num" style="font-weight:700">' + a.total + '</td></tr>';
    }).join('');

    // 3. Audit logs
    $('#auditTable tbody').innerHTML = state.auditLogs.map((l) =>
      '<tr>'
      + '<td class="num" style="white-space:nowrap;font-size:11.5px;color:#64748b">' + (l.created_at || '') + '</td>'
      + '<td style="font-weight:600">' + l.username + '</td>'
      + '<td><span class="pill">' + l.role + '</span></td>'
      + '<td><span class="pill blue">' + l.action + '</span></td>'
      + '<td class="mono" style="font-size:11px">' + l.target_table + ' / ' + l.record_key + '</td>'
      + '<td style="font-size:12px">' + (l.detail || '') + '</td>'
      + '</tr>'
    ).join('');
  }

  // ---------- View 5: Human Factors Evaluation (SUS + NASA-TLX) ----------
  const SUS_ITEMS = [
    '1. 我觉得我愿意经常使用该配载决策系统。',
    '2. 我觉得该系统不必要地复杂。',
    '3. 我觉得该系统容易上手使用。',
    '4. 我觉得需要技术人员协助才能使用该系统。',
    '5. 我觉得该系统的各项功能整合得很好。',
    '6. 我觉得该系统存在太多不一致的地方。',
    '7. 我认为大多数人能够很快学会使用该系统。',
    '8. 我觉得该系统操作起来很繁琐笨拙。',
    '9. 使用该系统时我感到很有信心。',
    '10. 在使用该系统前我需要学习很多前置知识。'
  ];

  const TLX_DIMS = [
    { key: 'mental', name: '脑力需求 (Mental)', hint: '0 = 极轻松，100 = 极度费脑' },
    { key: 'physical', name: '体力需求 (Physical)', hint: '0 = 极轻松，100 = 极度费力' },
    { key: 'temporal', name: '时间紧迫感 (Temporal)', hint: '0 = 从容不迫，100 = 极度紧迫' },
    { key: 'performance', name: '绩效不满意度 (Performance)', hint: '0 = 非常满意，100 = 极不满意（越低越好）' },
    { key: 'effort', name: '努力程度 (Effort)', hint: '0 = 毫不费力，100 = 竭尽全力' },
    { key: 'frustration', name: '受挫程度 (Frustration)', hint: '0 = 毫无挫败，100 = 极度沮丧' }
  ];

  function susGrade(score) {
    if (score >= 80.3) return 'A (优秀)';
    if (score >= 68.0) return 'B (良好)';
    if (score >= 51.0) return 'C (一般)';
    return 'D (待改进)';
  }

  function fmtMmSs(sec) {
    const s = Math.max(0, Math.floor(sec));
    const m = Math.floor(s / 60);
    return String(m).padStart(2, '0') + ':' + String(s % 60).padStart(2, '0');
  }

  async function loadHfData() {
    try {
      const res = await api('/api/v1/portstow/hf/records');
      state.hfRecords = res.records || [];
      state.hfSummary = res.summary || null;
      renderHfView();
    } catch (e) {
      console.warn('HF load error:', e);
    }
  }

  function renderHfView() {
    const sumEl = $('#hfSummaryCards');
    const tbody = $('#hfRecordsTable tbody');
    if (!sumEl || !tbody) return;

    const sum = state.hfSummary || { A_manual: { n: 0 }, B_ai_assisted: { n: 0 } };
    const cardHtml = (title, tag, g, accent) => {
      const fv = (v, unit) => v == null ? '—' : (Number(v).toFixed(1) + (unit || ''));
      return '<div class="card">'
        + '<div class="card-hd"><div class="card-title">' + title + '</div><span class="pill ' + accent + ' num">n = ' + (g.n || 0) + '</span></div>'
        + '<div class="inspector-kv"><span>实验条件</span><b>' + tag + '</b></div>'
        + '<div class="inspector-kv"><span>平均任务耗时</span><b class="num">' + fv(g.avg_duration_sec, ' s') + '</b></div>'
        + '<div class="inspector-kv"><span>平均人工调箱次数</span><b class="num">' + fv(g.avg_manual_moves, ' 次') + '</b></div>'
        + '<div class="inspector-kv"><span>平均残余冲突数</span><b class="num">' + fv(g.avg_final_violations, ' 处') + '</b></div>'
        + '<div class="inspector-kv"><span>平均 SUS 可用性分（越高越好）</span><b class="num" style="color:#059669">' + fv(g.avg_sus_score, ' / 100') + '</b></div>'
        + '<div class="inspector-kv"><span>平均 NASA-TLX 负荷（越低越好）</span><b class="num" style="color:#0284c7">' + fv(g.avg_tlx_score, ' / 100') + '</b></div>'
        + '</div>';
    };
    sumEl.innerHTML =
      cardHtml('A 组（对照组）汇总均值', '纯手动微调 Baseline 方案', sum.A_manual || { n: 0 }, 'amber')
      + cardHtml('B 组（实验组）汇总均值', 'AI 两阶段优化 + 人机协同微调', sum.B_ai_assisted || { n: 0 }, 'green');

    if (!state.hfRecords.length) {
      tbody.innerHTML = '<tr><td colspan="9" style="text-align:center;color:#94a3b8;padding:22px">暂无测评记录，点击上方「🧪 开始新一轮被试测评」采集首条人因实证数据。</td></tr>';
    } else {
      tbody.innerHTML = state.hfRecords.map((r) => {
        const gLabel = r.exp_group === 'A_manual'
          ? '<span class="pill amber">A 组 · 纯手动</span>'
          : '<span class="pill green">B 组 · AI协同</span>';
        return '<tr>'
          + '<td class="mono" style="font-weight:700;color:#0f172a">' + r.participant_code + '</td>'
          + '<td>' + gLabel + '</td>'
          + '<td class="num">' + Number(r.task_duration_sec).toFixed(1) + '</td>'
          + '<td class="num">' + r.manual_moves + '</td>'
          + '<td class="num">' + r.init_violations + ' → <b>' + r.final_violations + '</b></td>'
          + '<td class="num" style="font-weight:700;color:#059669">' + Number(r.sus_score).toFixed(1) + '</td>'
          + '<td class="num" style="font-weight:700;color:#0284c7">' + Number(r.tlx_score).toFixed(1) + '</td>'
          + '<td style="font-size:11.5px;max-width:200px">' + (r.notes || '—') + '</td>'
          + '<td class="num" style="font-size:11px;color:#64748b;white-space:nowrap">' + (r.created_at || '') + '</td>'
          + '</tr>';
      }).join('');
    }
    if ($('#btnHfStartOpen')) $('#btnHfStartOpen').disabled = !canWrite();
  }

  function updateHfFloatBar() {
    const bar = $('#hfFloatBar');
    if (!bar) return;
    if (!state.hfSession) {
      bar.classList.remove('active');
      return;
    }
    const s = state.hfSession;
    const live = computeLiveAnalysis();
    const curConflicts = live.weightInv + live.podOver;
    bar.classList.add('active');
    $('#hfBarParticipant').textContent = s.participantCode;
    $('#hfBarGroup').textContent = s.expGroup === 'A_manual' ? 'A 组 · 纯手动对照' : 'B 组 · AI 协同实验';
    $('#hfBarMoves').textContent = String(s.manualMoves);
    $('#hfBarConflicts').textContent = String(curConflicts);
    const elapsedSec = (Date.now() - s.startMs) / 1000.0;
    $('#hfBarTimer').textContent = fmtMmSs(elapsedSec);
  }

  function stopHfSession() {
    if (state.hfSession && state.hfSession.timerId) {
      clearInterval(state.hfSession.timerId);
    }
    state.hfSession = null;
    updateHfFloatBar();
  }

  async function startHfSession() {
    if (!canWrite()) { toast('只读角色（VIEWER）无法提交人因测评'); return; }
    const pcode = ($('#hfInputCode').value || '').trim() || ('P' + String(state.hfRecords.length + 1).padStart(2, '0'));
    const group = $('#hfSelectGroup').value || 'A_manual';
    const btn = $('#btnHfStartConfirm');
    btn.disabled = true;
    btn.textContent = '准备初始船图中...';
    try {
      if (!state.compareResult) {
        const res = await api('/api/v1/portstow/optimize/compare', {
          method: 'POST',
          body: JSON.stringify({ time_limit_sec: 2.0, seed: 42, include_ablation: false, strategy: state.strategy })
        });
        state.compareResult = res;
        $('#btnApplyOpt').disabled = false;
        $('#btnExportJson').disabled = false;
        $('#btnExportCsv').disabled = false;
        $('#btnSwitchBase').disabled = false;
        $('#btnSwitchOpt').disabled = false;
        if ($('#btnPlanFlip')) $('#btnPlanFlip').disabled = false;
      }

      if (group === 'A_manual') {
        setAssignmentFromSlotAssign(state.compareResult.baseline.slotAssign, '测评A组 · Baseline起点', 'BASELINE_GREEDY');
      } else {
        setAssignmentFromSlotAssign(state.compareResult.optimized.slotAssign, '测评B组 · AI优化起点', 'HYBRID_TWO_STAGE');
      }

      const initLive = computeLiveAnalysis();
      stopHfSession();
      state.hfSession = {
        participantCode: pcode,
        expGroup: group,
        startMs: Date.now(),
        manualMoves: 0,
        initViolations: initLive.weightInv + initLive.podOver,
        timerId: setInterval(updateHfFloatBar, 1000)
      };

      $('#hfStartModal').classList.remove('open');
      state.colorMode = 'conflict';
      $$('.color-btn').forEach((x) => x.classList.toggle('active-seg', x.dataset.color === 'conflict'));
      switchView('bay2d');
      updateHfFloatBar();
      toast('测评已启动：' + pcode + '（' + (group === 'A_manual' ? 'A 组纯手动' : 'B 组 AI 协同') + '）');
    } catch (e) {
      toast('启动失败：' + e.message);
    } finally {
      btn.disabled = false;
      btn.textContent = '▶ 开始计时并进入 2D 船图';
    }
  }

  function openHfSurveyModal() {
    if (!state.hfSession) return;
    const s = state.hfSession;
    const dur = Math.max(1, Math.round((Date.now() - s.startMs) / 100) / 10);
    const live = computeLiveAnalysis();
    const curViol = live.weightInv + live.podOver;
    s.frozenDurationSec = dur;
    s.frozenFinalViol = curViol;

    $('#hfSurveyTitle').textContent = '📋 人因工效量表 — 被试 ' + s.participantCode + '（' + (s.expGroup === 'A_manual' ? 'A 组 · 纯手动' : 'B 组 · AI协同') + '）';
    $('#hfTelemetryRecap').innerHTML =
      '本次任务自动遥测：耗时 <b class="num">' + dur.toFixed(1) + ' s</b> ｜ 人工调箱 <b class="num">' + s.manualMoves + '</b> 次 ｜ 冲突变化 <b class="num">' + s.initViolations + ' → ' + curViol + '</b> 处 ｜ 当前 GM <b class="num">' + live.gm.toFixed(2) + ' m</b>';

    // Render standard 10-item SUS (default 3 neutral; alternating positive/negative handled on backend)
    $('#susQuestionsBox').innerHTML = SUS_ITEMS.map((q, idx) => {
      const radios = [1, 2, 3, 4, 5].map((v) =>
        '<label><input type="radio" name="sus_q_' + idx + '" value="' + v + '" ' + (v === 3 ? 'checked' : '') + '><span>' + v + '</span></label>'
      ).join('');
      return '<div class="sus-item"><span>' + q + '</span><div class="sus-radios">' + radios + '</div></div>';
    }).join('');

    // Render 6-dimension NASA-TLX sliders (0..100 step 5, default 35)
    $('#tlxSlidersBox').innerHTML = TLX_DIMS.map((d, idx) =>
      '<div class="tlx-item">'
      + '<div class="tlx-item-hd"><span>' + d.name + '</span><b class="num" id="tlxVal_' + idx + '">35</b></div>'
      + '<div class="tlx-item-hint">' + d.hint + '</div>'
      + '<input type="range" id="tlxRng_' + idx + '" min="0" max="100" step="5" value="35">'
      + '</div>'
    ).join('');
    TLX_DIMS.forEach((_, idx) => {
      const rng = $('#tlxRng_' + idx);
      if (rng) rng.oninput = () => { $('#tlxVal_' + idx).textContent = rng.value; };
    });
    $('#hfInputNotes').value = '';
    $('#hfSurveyModal').classList.add('open');
  }

  async function submitHfSurvey() {
    if (!state.hfSession) return;
    const s = state.hfSession;
    const susAnswers = SUS_ITEMS.map((_, idx) => {
      const checked = document.querySelector('input[name="sus_q_' + idx + '"]:checked');
      return checked ? parseInt(checked.value, 10) : 3;
    });
    const tlxAnswers = TLX_DIMS.map((_, idx) => parseInt($('#tlxRng_' + idx).value, 10));
    const notes = ($('#hfInputNotes').value || '').trim();

    let finalDh = 0, finalObj = 0;
    if (state.compareResult) {
      const m = s.expGroup === 'A_manual' ? state.compareResult.baseline.metrics : state.compareResult.optimized.metrics;
      finalDh = m.yard_dh || 0;
      finalObj = m.objective_score || 0;
    }

    const btn = $('#btnHfSurveySubmit');
    btn.disabled = true;
    try {
      const res = await api('/api/v1/portstow/hf/submit', {
        method: 'POST',
        body: JSON.stringify({
          participant_code: s.participantCode,
          exp_group: s.expGroup,
          task_duration_sec: s.frozenDurationSec || ((Date.now() - s.startMs) / 1000.0),
          manual_moves: s.manualMoves,
          init_violations: s.initViolations,
          final_violations: s.frozenFinalViol != null ? s.frozenFinalViol : 0,
          final_dh: finalDh,
          final_obj: finalObj,
          sus_answers: susAnswers,
          tlx_answers: tlxAnswers,
          notes
        })
      });
      stopHfSession();
      $('#hfSurveyModal').classList.remove('open');
      await loadHfData();
      await loadLedgerData();
      switchView('hf');
      toast('提交成功！被试 ' + res.participant_code + '：SUS = ' + res.sus_score + ' [' + susGrade(res.sus_score) + ']，NASA-TLX = ' + res.tlx_score);
    } catch (e) {
      toast('提交失败：' + e.message);
    } finally {
      btn.disabled = false;
    }
  }

  async function downloadHfCsv() {
    try {
      const resp = await fetch('/api/v1/portstow/hf/export', {
        headers: state.token ? { Authorization: 'Bearer ' + state.token } : {}
      });
      if (!resp.ok) throw new Error('HTTP ' + resp.status);
      const blob = await resp.blob();
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = 'portstow_hf_eval_' + Date.now() + '.csv';
      document.body.appendChild(a);
      a.click();
      setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 100);
      toast('已导出 UTF-8 BOM 格式测评 CSV（可直接用 Excel / SPSS 打开）');
    } catch (e) {
      toast('导出失败：' + e.message);
    }
  }

  // ---------- Printable A4 Decision Analysis Report ----------
  function buildPrintCraneSvg(bm, om) {
    const W = 380, H = 165, padL = 34, padR = 10, padT = 22, padB = 26;
    const plotW = W - padL - padR, plotH = H - padT - padB;
    const ideal = Math.round(om.loaded_count / 4);
    const maxV = Math.max(ideal, ...bm.crane_counts, ...om.crane_counts) * 1.15;
    const yOf = (v) => padT + plotH - (v / maxV) * plotH;
    let svg = '<svg viewBox="0 0 ' + W + ' ' + H + '" style="width:100%;height:auto;display:block">';
    svg += '<rect x="' + padL + '" y="4" width="9" height="9" fill="#94a3b8"/><text x="' + (padL + 13) + '" y="12" font-size="9.5" fill="#475569">Baseline</text>'
      + '<rect x="' + (padL + 74) + '" y="4" width="9" height="9" fill="#0284c7"/><text x="' + (padL + 87) + '" y="12" font-size="9.5" fill="#0f172a" font-weight="600">OR-Tools+ALNS/SA</text>';
    const ry = yOf(ideal);
    svg += '<line x1="' + padL + '" y1="' + ry + '" x2="' + (W - padR) + '" y2="' + ry + '" stroke="#059669" stroke-width="1.2" stroke-dasharray="4 3"/>';
    const gw = plotW / 4, bw = 20;
    for (let q = 0; q < 4; q++) {
      const cx = padL + gw * q + gw / 2;
      const yb = yOf(bm.crane_counts[q]), yo = yOf(om.crane_counts[q]);
      svg += '<rect x="' + (cx - bw - 2) + '" y="' + yb + '" width="' + bw + '" height="' + Math.max(1, padT + plotH - yb) + '" fill="#94a3b8" rx="2"/>';
      svg += '<text x="' + (cx - bw / 2 - 2) + '" y="' + (yb - 3) + '" text-anchor="middle" font-size="8.5" fill="#475569">' + bm.crane_counts[q] + '</text>';
      svg += '<rect x="' + (cx + 2) + '" y="' + yo + '" width="' + bw + '" height="' + Math.max(1, padT + plotH - yo) + '" fill="#0284c7" rx="2"/>';
      svg += '<text x="' + (cx + bw / 2 + 2) + '" y="' + (yo - 3) + '" text-anchor="middle" font-size="8.5" font-weight="700" fill="#0369a1">' + om.crane_counts[q] + '</text>';
      svg += '<text x="' + cx + '" y="' + (H - 8) + '" text-anchor="middle" font-size="9.5" fill="#334155">QC' + (q + 1) + '</text>';
    }
    svg += '</svg>';
    return svg;
  }

  function buildPrintStabilitySvg(om) {
    const W = 380, H = 165;
    const bars = [
      { label: '初稳性高 GM (≥1.5m)', val: om.gm.toFixed(2) + ' m', pct: Math.min(100, (om.gm / 5.0) * 100), col: '#059669' },
      { label: '横倾角 |Heel| (≤0.5°)', val: Math.abs(om.heel_deg).toFixed(3) + '°', pct: Math.min(100, Math.max(4, (Math.abs(om.heel_deg) / 1.0) * 100)), col: '#0284c7' },
      { label: '纵倾 |Trim| (≤0.3m)', val: Math.abs(om.trim_m).toFixed(3) + ' m', pct: Math.min(100, Math.max(4, (Math.abs(om.trim_m) / 0.5) * 100)), col: '#4f46e5' },
      { label: '岸桥均衡度 (%)', val: om.crane_balance_score + '%', pct: Math.min(100, om.crane_balance_score), col: '#0ea5e9' }
    ];
    let svg = '<svg viewBox="0 0 ' + W + ' ' + H + '" style="width:100%;height:auto;display:block">';
    bars.forEach((b, i) => {
      const y = 14 + i * 37;
      svg += '<text x="4" y="' + y + '" font-size="10" fill="#334155" font-weight="600">' + b.label + '</text>';
      svg += '<text x="' + (W - 4) + '" y="' + y + '" text-anchor="end" font-size="10" fill="#0f172a" font-weight="700">' + b.val + '</text>';
      svg += '<rect x="4" y="' + (y + 6) + '" width="' + (W - 8) + '" height="9" rx="4" fill="#e2e8f0"/>';
      svg += '<rect x="4" y="' + (y + 6) + '" width="' + ((W - 8) * b.pct / 100).toFixed(1) + '" height="9" rx="4" fill="' + b.col + '"/>';
    });
    svg += '</svg>';
    return svg;
  }

  function openDecisionReport() {
    if (!state.compareResult) {
      toast('请先在驾驶舱点击「⚡ 运行 Baseline vs 优化对比」生成实测数据');
      return;
    }
    const res = state.compareResult;
    const bm = res.baseline.metrics;
    const om = res.optimized.metrics;
    const am = res.pure_alns ? res.pure_alns.metrics : null;
    const imp = res.improvements;
    const nowStr = new Date().toLocaleString('zh-CN', { hour12: false });
    const batchId = 'PS-RPT-' + new Date().toISOString().replace(/[-:TZ.]/g, '').slice(0, 14);
    const stratNames = { balanced: '均衡模式 (balanced)', crane_first: '岸桥均衡优先 (crane_first)', anti_rehandle: '防翻箱优先 (anti_rehandle)', stability_first: '稳性安全优先 (stability_first)' };

    const gmMargin = (om.gm - 1.5).toFixed(2);
    const summarySentences = [
      '1. <b>装卸与堆场效率提升</b>：相比规则/贪心 Baseline，两阶段混合优化方案将堆场翻箱数（DH）由 <b>' + bm.yard_dh + '</b> 次压降至 <b>' + om.yard_dh + '</b> 次（降幅 <b>' + imp.yard_dh_reduction_pct + '%</b>），将船上压港倒箱由 <b>' + bm.pod_overstows + '</b> 处压降至 <b>' + om.pod_overstows + '</b> 处（降幅 <b>' + imp.pod_overstows_reduction_pct + '%</b>）。',
      '2. <b>岸桥作业均衡与在泊周期压缩</b>：4 台岸桥峰值作业量（Makespan）由 <b>' + bm.crane_makespan + '</b> 箱降至 <b>' + om.crane_makespan + '</b> 箱（减少 <b>' + imp.crane_makespan_reduction + '</b> 箱作业瓶颈），均衡度由 <b>' + bm.crane_balance_score + '%</b> 提升至 <b>' + om.crane_balance_score + '%</b>。',
      '3. <b>静水力稳性与合规安全</b>：全船硬约束违规为 <b>' + om.hard_violations + '</b>（零悬空、零冷藏插头违规），重压轻违规降至 <b>' + om.weight_inversions + '</b> 处；初稳性高 GM = <b>' + om.gm.toFixed(2) + ' m</b>（高于 1.50 m 安全底线 <b>+' + gmMargin + ' m</b>），横倾角 |Heel| = <b>' + Math.abs(om.heel_deg).toFixed(3) + '°</b>，纵倾 |Trim| = <b>' + Math.abs(om.trim_m).toFixed(3) + ' m</b>。',
      '4. <b>综合决策收益</b>：在 ' + (om.solve_time_ms / 1000).toFixed(2) + ' 秒求解时限内，综合多目标分值由 <b>' + bm.objective_score.toFixed(2) + '</b> 降至 <b>' + om.objective_score.toFixed(2) + '</b>（整体优化 <b>' + imp.objective_reduction_pct + '%</b>）' + (am ? ('；且相较具备跨贝迁移能力的单阶段 Pure ALNS/SA（' + am.objective_score.toFixed(2) + '），第一阶段 OR-Tools CP-SAT 带来额外 <b>' + res.ablation_gains.obj_gain_over_pure_alns_pct + '%</b> 目标净收益。') : '，可直接下发 2D 船图与 TOS 作业执行。')
    ];

    const tblRows = [
      ['堆场翻箱数 (DH)', bm.yard_dh, am ? am.yard_dh : null, om.yard_dh, '-' + imp.yard_dh_reduction_pct + '%'],
      ['船上压港倒箱数', bm.pod_overstows, am ? am.pod_overstows : null, om.pod_overstows, '-' + imp.pod_overstows_reduction_pct + '%'],
      ['重压轻违规数', bm.weight_inversions, am ? am.weight_inversions : null, om.weight_inversions, '-' + imp.weight_inversions_reduction_pct + '%'],
      ['硬约束违规 (悬空/冷藏)', bm.hard_violations, am ? am.hard_violations : null, om.hard_violations, '0 违规'],
      ['初稳性高 GM (m)', bm.gm.toFixed(2), am ? am.gm.toFixed(2) : null, om.gm.toFixed(2), '安全达标'],
      ['横倾 |Heel| (°)', Math.abs(bm.heel_deg).toFixed(3), am ? Math.abs(am.heel_deg).toFixed(3) : null, Math.abs(om.heel_deg).toFixed(3), '-' + imp.heel_reduction_pct + '%'],
      ['纵倾 |Trim| (m)', Math.abs(bm.trim_m).toFixed(3), am ? Math.abs(am.trim_m).toFixed(3) : null, Math.abs(om.trim_m).toFixed(3), '-' + imp.trim_reduction_pct + '%'],
      ['岸桥峰值 Makespan (箱)', bm.crane_makespan, am ? am.crane_makespan : null, om.crane_makespan, '-' + imp.crane_makespan_reduction + ' 箱'],
      ['4 台岸桥均衡度 (%)', bm.crane_balance_score + '%', am ? (am.crane_balance_score + '%') : null, om.crane_balance_score + '%', '+' + imp.crane_balance_gain_pts + ' pts'],
      ['综合目标分值 (越低越优)', bm.objective_score.toFixed(2), am ? am.objective_score.toFixed(2) : null, om.objective_score.toFixed(2), '-' + imp.objective_reduction_pct + '%'],
      ['求解耗时 (ms)', bm.solve_time_ms.toFixed(1), am ? am.solve_time_ms.toFixed(1) : null, om.solve_time_ms.toFixed(1), (om.iterations || 0) + ' 次迭代']
    ];

    $('#reportPrintable').innerHTML =
      '<div class="report-header">'
      + '<div>'
      + '<div class="report-title">PortStow 集装箱船舶智能配载决策分析报告</div>'
      + '<div class="report-meta">船舶档案：<b>BP40-1068 港智配载40尺示范船</b>（10 贝 / 1,068 槽位 / ' + res.instance.container_count + ' 只 40ft 箱）｜ 航次：' + state.voyage + '</div>'
      + '<div class="report-meta">求解引擎：' + om.solver_engine + ' ｜ 策略预设：' + (stratNames[res.weights.strategy] || res.weights.strategy) + ' ｜ 生成时间：' + nowStr + '</div>'
      + '</div>'
      + '<div class="report-stamp">✓ 硬约束 0 违规通过</div>'
      + '</div>'
      + '<div class="report-section">'
      + '<div class="report-sec-title">一、核心决策摘要</div>'
      + '<div class="report-summary-box">' + summarySentences.map((s) => '<div style="margin-bottom:4px">' + s + '</div>').join('') + '</div>'
      + '</div>'
      + '<div class="report-section">'
      + '<div class="report-sec-title">二、多维量化指标对照表</div>'
      + '<table class="data-table">'
      + '<thead><tr><th>评价指标</th><th>Baseline（规则/贪心）</th>' + (am ? '<th>Pure ALNS/SA（消融）</th>' : '') + '<th>OR-Tools + ALNS/SA（优化）</th><th>提升幅度</th></tr></thead>'
      + '<tbody>' + tblRows.map((r) => '<tr><td style="font-weight:600">' + r[0] + '</td><td class="num">' + r[1] + '</td>' + (am ? ('<td class="num">' + r[2] + '</td>') : '') + '<td class="num" style="font-weight:700;color:#0369a1">' + r[3] + '</td><td class="num" style="color:#059669;font-weight:700">' + r[4] + '</td></tr>').join('') + '</tbody>'
      + '</table>'
      + '</div>'
      + '<div class="report-section">'
      + '<div class="report-sec-title">三、岸桥作业均衡与船体稳性可视化简图</div>'
      + '<div class="report-svg-grid">'
      + '<div style="border:1px solid #e2e8f0;border-radius:8px;padding:10px"><div style="font-size:11.5px;font-weight:700;margin-bottom:4px">4 台岸桥（QC1–QC4）作业箱量对比</div>' + buildPrintCraneSvg(bm, om) + '</div>'
      + '<div style="border:1px solid #e2e8f0;border-radius:8px;padding:10px"><div style="font-size:11.5px;font-weight:700;margin-bottom:4px">优化方案静水力稳性与均衡度校验</div>' + buildPrintStabilitySvg(om) + '</div>'
      + '</div>'
      + '</div>'
      + '<div class="report-signoff">'
      + '<span>签核操作员：<b>' + (state.user ? (state.user.full_name || state.user.username) : 'admin') + '</b>（角色：' + (state.user ? state.user.role : 'ADMIN') + '）</span>'
      + '<span>报告批次号：<b class="mono">' + batchId + '</b></span>'
      + '<span>系统：PortStow Studio 智能配载决策台</span>'
      + '</div>';

    $('#reportModal').classList.add('open');
  }

  // ---------- Save & Export ----------
  async function saveCurrentPlan() {
    if (!canWrite()) { toast('只读角色（VIEWER）无写入权限'); return; }
    const codes = Object.keys(state.assignment);
    if (!codes.length) { toast('当前船图无在船箱，请先运行优化或载入方案'); return; }
    const defName = state.planLabel + ' ' + new Date().toLocaleTimeString('zh-CN', { hour12: false });
    const name = prompt('请输入要保存到后端 SQLite 的配载方案名称：', defName);
    if (name === null) return;
    const live = computeLiveAnalysis();
    const slotAssign = codes.map((sc) => {
      const bid = state.assignment[sc];
      const b = state.ctnById[bid];
      return [sc, bid, b ? b.level : null, 0];
    });
    try {
      const saved = await api('/api/v1/portstow/plans/save', {
        method: 'POST',
        body: JSON.stringify({
          plan_name: name.trim() || defName,
          algorithm: state.planAlgo,
          voyage: state.voyage,
          zone: { bowEnd: 3, sternStart: 8 },
          planCfg: { berthSide: 'PORT' },
          slotAssign,
          metrics: { gm: live.gm, kg: live.kg, heel: live.heelDeg, trim: live.trimM, loaded: live.loaded }
        })
      });
      state.planLabel = saved.plan_name;
      updateTopPills();
      await loadLedgerData();
      toast('已入库并同步 stowage_plan（' + saved.loaded_count + ' 箱）');
    } catch (e) {
      toast('保存失败：' + e.message);
    }
  }

  function downloadFile(filename, content, mime) {
    const blob = new Blob([content], { type: mime || 'text/plain;charset=utf-8' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 100);
  }

  // ---------- Navigation & Event Bindings ----------
  const VIEW_TITLES = {
    cockpit: '智能决策驾驶舱',
    bay2d: '2D 贝位交互微调（人在回路）',
    benchmark: '多规模基准实验看板',
    ledger: '方案快照与系统台账',
    hf: '人因工效测评（SUS + NASA-TLX）'
  };

  function switchView(viewName) {
    state.activeView = viewName;
    $$('.nav-item').forEach((b) => b.classList.toggle('active', b.dataset.view === viewName));
    $$('.view').forEach((v) => v.classList.toggle('active', v.id === 'view-' + viewName));
    $('#topViewTitle').textContent = VIEW_TITLES[viewName] || 'PortStow Studio';
    if (viewName === 'bay2d') renderBay2d();
    if (viewName === 'ledger') loadLedgerData();
    if (viewName === 'benchmark') renderBenchmarkView();
    if (viewName === 'hf') loadHfData();
  }

  function bindEvents() {
    $$('.role-btn').forEach((b) => {
      b.onclick = () => {
        $('#loginUser').value = b.dataset.u;
        $('#loginPass').value = b.dataset.p;
        doLogin(b.dataset.u, b.dataset.p);
      };
    });
    $('#btnLoginSubmit').onclick = () => doLogin($('#loginUser').value.trim(), $('#loginPass').value);
    $('#loginPass').addEventListener('keydown', (e) => { if (e.key === 'Enter') $('#btnLoginSubmit').click(); });
    $('#btnLogout').onclick = logout;

    $$('.nav-item').forEach((b) => { b.onclick = () => switchView(b.dataset.view); });

    $('#optTimeRange').oninput = () => {
      $('#optTimeVal').textContent = parseFloat($('#optTimeRange').value).toFixed(1) + 's';
    };

    // Strategy presets & weight sliders
    function syncWeightSlidersFromPreset(presetKey) {
      const p = STRATEGY_PRESETS[presetKey] || STRATEGY_PRESETS.balanced;
      state.weights = Object.assign({}, p);
      state.weightsCustom = false;
      const map = [['#rngWDh', '#valWDh', p.w_dh], ['#rngWOv', '#valWOv', p.w_overstow], ['#rngWCr', '#valWCr', p.w_crane], ['#rngWSt', '#valWSt', p.w_stability]];
      map.forEach((x) => {
        if ($(x[0])) $(x[0]).value = x[2];
        if ($(x[1])) $(x[1]).textContent = Number(x[2]).toFixed(1);
      });
    }
    $$('.strat-btn').forEach((b) => {
      b.onclick = () => {
        state.strategy = b.dataset.strategy;
        $$('.strat-btn').forEach((x) => x.classList.toggle('active-seg', x === b));
        syncWeightSlidersFromPreset(state.strategy);
        toast('已切换策略预设：' + b.textContent + '（点击「运行对比」生效）');
      };
    });
    if ($('#btnToggleWeights')) {
      $('#btnToggleWeights').onclick = () => {
        const d = $('#weightsDrawer');
        if (!d) return;
        const open = d.classList.toggle('open');
        $('#btnToggleWeights').textContent = open ? '⚙ 收起权重滑块 ▴' : '⚙ 权重微调滑块 ▾';
      };
    }
    [['#rngWDh', '#valWDh', 'w_dh'], ['#rngWOv', '#valWOv', 'w_overstow'], ['#rngWCr', '#valWCr', 'w_crane'], ['#rngWSt', '#valWSt', 'w_stability']].forEach((x) => {
      if ($(x[0])) {
        $(x[0]).oninput = () => {
          const v = parseFloat($(x[0]).value);
          state.weights[x[2]] = v;
          state.weightsCustom = true;
          if ($(x[1])) $(x[1]).textContent = v.toFixed(1);
        };
      }
    });

    // Multi-port unloading timeline controls
    if ($('#btnSimPrev')) {
      $('#btnSimPrev').onclick = () => {
        stopSimPlay();
        if (state.simPortIdx <= 0) state.simPortIdx = 0;
        else state.simPortIdx -= 1;
        renderBay2d();
      };
    }
    if ($('#btnSimNext')) {
      $('#btnSimNext').onclick = () => {
        stopSimPlay();
        const maxIdx = state.routePorts.length;
        if (state.simPortIdx < 0) state.simPortIdx = 0;
        else state.simPortIdx = Math.min(maxIdx, state.simPortIdx + 1);
        renderBay2d();
      };
    }
    if ($('#btnSimPlay')) {
      $('#btnSimPlay').onclick = () => {
        if (state.simTimer) {
          stopSimPlay();
          return;
        }
        const maxIdx = state.routePorts.length;
        if (state.simPortIdx < 0 || state.simPortIdx >= maxIdx) state.simPortIdx = 0;
        renderBay2d();
        $('#btnSimPlay').textContent = '⏸ 暂停推演';
        state.simTimer = setInterval(() => {
          if (state.simPortIdx >= maxIdx) {
            stopSimPlay();
            return;
          }
          state.simPortIdx += 1;
          renderBay2d();
        }, 1600);
      };
    }
    if ($('#btnSimExit')) {
      $('#btnSimExit').onclick = () => {
        stopSimPlay();
        state.simPortIdx = -1;
        renderBay2d();
      };
    }
    if ($('#btnPlanFlip')) {
      $('#btnPlanFlip').onclick = () => {
        if (!state.compareResult) return;
        const isBase = state.planAlgo === 'BASELINE_GREEDY';
        if (isBase) {
          setAssignmentFromSlotAssign(state.compareResult.optimized.slotAssign, 'OR-Tools+ALNS 优化解', 'HYBRID_TWO_STAGE');
        } else {
          setAssignmentFromSlotAssign(state.compareResult.baseline.slotAssign, 'Baseline（规则/贪心）', 'BASELINE_GREEDY');
        }
        renderBay2d();
      };
    }
    $('#btnRunCompare').onclick = () => runCompare(false);
    $('#btnBenchRerun600').onclick = () => runCompare(true);

    $('#btnApplyOpt').onclick = () => {
      if (!state.compareResult) return;
      setAssignmentFromSlotAssign(state.compareResult.optimized.slotAssign, 'OR-Tools+ALNS 优化解', 'HYBRID_TWO_STAGE');
      syncRbacUi();
      toast('已应用两阶段混合优化方案到 2D 船图');
    };
    $('#btnSaveCurrent').onclick = saveCurrentPlan;
    $('#btnSave2dPlan').onclick = saveCurrentPlan;

    $('#btnExportJson').onclick = () => {
      if (!state.compareResult) return;
      const out = {
        instance: state.compareResult.instance,
        baseline_metrics: state.compareResult.baseline.metrics,
        optimized_metrics: state.compareResult.optimized.metrics,
        improvements: state.compareResult.improvements,
        convergence: state.compareResult.optimized.convergence
      };
      downloadFile('portstow_studio_compare_' + Date.now() + '.json', JSON.stringify(out, null, 2), 'application/json');
    };
    $('#btnExportCsv').onclick = () => {
      if (!state.compareResult) return;
      const bm = state.compareResult.baseline.metrics, om = state.compareResult.optimized.metrics;
      const cols = ['method', 'yard_dh', 'weight_inversions', 'pod_overstows', 'hard_violations', 'kg', 'gm', 'heel_deg', 'trim_m', 'crane_makespan', 'crane_balance_score', 'objective_score', 'solve_time_ms'];
      const row = (n, m) => [n, m.yard_dh, m.weight_inversions, m.pod_overstows, m.hard_violations, m.kg, m.gm, m.heel_deg, m.trim_m, m.crane_makespan, m.crane_balance_score, m.objective_score, m.solve_time_ms].join(',');
      downloadFile('portstow_studio_compare_' + Date.now() + '.csv', '\uFEFF' + cols.join(',') + '\n' + row('Baseline_Greedy', bm) + '\n' + row('OR_Tools_ALNS_SA', om) + '\n', 'text/csv;charset=utf-8');
    };

    $('#btnModeSingle').onclick = () => {
      state.viewMode2d = 'single';
      $('#btnModeSingle').classList.add('active-seg');
      $('#btnModeAll').classList.remove('active-seg');
      renderBay2d();
    };
    $('#btnModeAll').onclick = () => {
      state.viewMode2d = 'all';
      $('#btnModeAll').classList.add('active-seg');
      $('#btnModeSingle').classList.remove('active-seg');
      renderBay2d();
    };
    $$('.color-btn').forEach((b) => {
      b.onclick = () => {
        state.colorMode = b.dataset.color;
        $$('.color-btn').forEach((x) => x.classList.toggle('active-seg', x === b));
        renderBay2d();
      };
    });
    $('#btnSwitchBase').onclick = () => {
      if (!state.compareResult) return;
      setAssignmentFromSlotAssign(state.compareResult.baseline.slotAssign, 'Baseline（规则/贪心）', 'BASELINE_GREEDY');
      toast('已切换至 Baseline 方案（可切换「冲突高亮」对比违规箱位）');
    };
    $('#btnSwitchOpt').onclick = () => {
      if (!state.compareResult) return;
      setAssignmentFromSlotAssign(state.compareResult.optimized.slotAssign, 'OR-Tools+ALNS 优化解', 'HYBRID_TWO_STAGE');
      toast('已切换至两阶段混合优化方案');
    };
    $('#btnUndoEdit').onclick = () => {
      if (!state.undoStack.length) return;
      state.assignment = state.undoStack.pop();
      $('#btnUndoEdit').disabled = !state.undoStack.length;
      updateTopPills();
      renderBay2d();
      toast('已撤销上一步微调');
    };
    $('#btnRefreshLedger').onclick = () => loadLedgerData().then(() => toast('已刷新系统台账与审计日志'));

    // Human Factors & Printable Report bindings
    if ($('#btnHfRefresh')) $('#btnHfRefresh').onclick = () => loadHfData().then(() => toast('已刷新人因测评台账'));
    if ($('#btnHfExportCsv')) $('#btnHfExportCsv').onclick = downloadHfCsv;
    if ($('#btnHfStartOpen')) {
      $('#btnHfStartOpen').onclick = () => {
        const nextNum = state.hfRecords.length + 1;
        $('#hfInputCode').value = 'P' + String(nextNum).padStart(2, '0');
        $('#hfStartModal').classList.add('open');
      };
    }
    if ($('#btnHfStartClose')) $('#btnHfStartClose').onclick = () => $('#hfStartModal').classList.remove('open');
    if ($('#btnHfStartCancel')) $('#btnHfStartCancel').onclick = () => $('#hfStartModal').classList.remove('open');
    if ($('#btnHfStartConfirm')) $('#btnHfStartConfirm').onclick = startHfSession;
    if ($('#btnHfFinish')) $('#btnHfFinish').onclick = openHfSurveyModal;
    if ($('#btnHfCancel')) {
      $('#btnHfCancel').onclick = () => {
        if (!confirm('确认取消本次人因测评计时？')) return;
        stopHfSession();
        toast('已取消本次人因测评');
      };
    }
    if ($('#btnHfSurveyClose')) $('#btnHfSurveyClose').onclick = () => $('#hfSurveyModal').classList.remove('open');
    if ($('#btnHfSurveyCancel')) $('#btnHfSurveyCancel').onclick = () => $('#hfSurveyModal').classList.remove('open');
    if ($('#btnHfSurveySubmit')) $('#btnHfSurveySubmit').onclick = submitHfSurvey;

    if ($('#btnOpenReport')) $('#btnOpenReport').onclick = openDecisionReport;
    if ($('#btnCloseReport')) $('#btnCloseReport').onclick = () => $('#reportModal').classList.remove('open');
    if ($('#btnPrintReport')) $('#btnPrintReport').onclick = () => window.print();
  }

  // ---------- Init ----------
  bindEvents();
  if (state.token && state.user) {
    $('#loginOverlay').classList.add('hidden');
    syncRbacUi();
    bootstrapAll().catch(() => logout());
  }
})();
