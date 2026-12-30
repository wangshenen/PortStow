/* PortStow Independent APP-Style Step-by-Step Interactive Tutorial (Zero CDN)
 * Supports:
 *   1) PortStow Studio (/studio or /)
 *   2) TOS Admin Console (/tos)
 *   3) Legacy 3D Workbench (/legacy)
 * Manual step-by-step control (User clicks 下一步 / 上一步 / optional demo buttons).
 * URL triggers: ?demo=1 (auto-login & start step 1 manually), ?embed=1 (embedded in /demo stage)
 */
(function () {
  'use strict';

  if (window.PortStowTutorial) return;

  const wait = (ms) => new Promise((r) => setTimeout(r, ms));

  function detectAppId() {
    const tag = document.currentScript || document.querySelector('script[data-tutorial-app]');
    if (tag && tag.getAttribute('data-tutorial-app')) {
      return tag.getAttribute('data-tutorial-app');
    }
    const p = (window.location.pathname || '/').toLowerCase();
    if (p.startsWith('/tos')) return 'tos';
    if (p.startsWith('/legacy')) return 'legacy';
    return 'studio';
  }

  function isVisible(el) {
    if (!el) return false;
    const style = window.getComputedStyle(el);
    if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
    const r = el.getBoundingClientRect();
    return r.width > 2 && r.height > 2;
  }

  function safeClick(sel) {
    const el = typeof sel === 'string' ? document.querySelector(sel) : sel;
    if (el && !el.disabled) {
      el.click();
      return true;
    }
    return false;
  }

  function isOnLoginScreen(appId) {
    if (appId === 'studio') {
      const ov = document.querySelector('#loginOverlay');
      return !!(ov && !ov.classList.contains('hidden'));
    }
    if (appId === 'tos') {
      const lv = document.querySelector('#loginView');
      return !!(lv && !lv.classList.contains('hidden'));
    }
    if (appId === 'legacy') {
      const lp = document.querySelector('#login');
      return !!(lp && lp.classList.contains('on'));
    }
    return false;
  }

  async function ensureStudioLoggedIn() {
    const ov = document.querySelector('#loginOverlay');
    if (ov && !ov.classList.contains('hidden')) {
      const adminBtn = document.querySelector('.role-btn[data-u="admin"]');
      if (adminBtn) adminBtn.click();
      else {
        const u = document.querySelector('#loginUser');
        const p = document.querySelector('#loginPass');
        if (u) u.value = 'admin';
        if (p) p.value = 'Admin@123';
        safeClick('#btnLoginSubmit');
      }
      for (let i = 0; i < 30; i++) {
        await wait(150);
        if (ov.classList.contains('hidden')) break;
      }
      await wait(260);
    }
  }

  async function ensureTosLoggedIn() {
    const lv = document.querySelector('#loginView');
    if (lv && !lv.classList.contains('hidden')) {
      const u = document.querySelector('#loginUser');
      const p = document.querySelector('#loginPass');
      if (u) u.value = 'admin';
      if (p) p.value = 'Admin@123';
      if (typeof window.doLogin === 'function') await window.doLogin();
      else safeClick('#loginView .btn-primary');
      for (let i = 0; i < 30; i++) {
        await wait(150);
        if (lv.classList.contains('hidden')) break;
      }
      await wait(350);
    }
  }

  async function ensureLegacyLoggedIn() {
    const lp = document.querySelector('#login');
    if (lp && lp.classList.contains('on')) {
      const u = document.querySelector('#u');
      const p = document.querySelector('#p');
      if (u) u.value = 'admin';
      if (p) p.value = 'Admin@123';
      safeClick('#btnLogin');
      for (let i = 0; i < 30; i++) {
        await wait(150);
        if (!lp.classList.contains('on')) break;
      }
      await wait(420);
    }
  }

  const SCRIPTS = {
    studio: {
      appName: 'PortStow Studio 主决策台',
      welcomeTitle: '欢迎使用 PortStow Studio 智能配载决策台',
      welcomeSub: '首次进入已为您准备 10 步交互式新手引导，带您逐步了解「多目标优化 → 2D 交互微调 → 分港推演 → 人因测评」全流程。',
      welcomeHighlights: [
        '⚡ <b>两阶段混合优化</b>：一键对比 Baseline 与 OR-Tools CP-SAT + ALNS/SA，现场看收敛曲线与 A4 报表',
        '▦ <b>1,068 槽位 2D 人在回路</b>：两步点击互换微调、实时重算稳性、动态推演四港卸船翻箱',
        '🧪 <b>基准消融 &amp; 人因实证</b>：查看 200/400/600 箱消融数据，体验内置 SUS + NASA-TLX 测评'
      ],
      topbarSelectors: ['.topbar .status-pills'],
      nextSystem: { label: '继续演示：TOS 船舶档案后台 →', href: '/tos?demo=1' },
      ensureReady: ensureStudioLoggedIn,
      steps: [
        {
          chapter: '01 · 系统总览',
          title: '认识 PortStow Studio 导航与示范船底座',
          selector: '.sidebar .brand',
          desc: 'PortStow Studio 是本项目的核心新版决策台，内置示范船 BP40-1068（10 贝 / 1,068 槽位 / 600 只 40ft 箱 / 四港航线），全程零外链离线运行。',
          points: [
            '左侧 5 大模块组成完整业务与科研闭环，底部兼容直达「旧版 3D 工作台」与「原 TOS 后台」',
            '点击「下一步」逐步浏览各功能，也可直接点击卡片内的实操按钮或高亮区里的真实控件'
          ],
          onEnter: async () => {
            await ensureStudioLoggedIn();
            safeClick('.nav-item[data-view="cockpit"]');
          }
        },
        {
          chapter: '02 · 安全与权限',
          title: 'RBAC 三角色鉴权与硬约束实时监控',
          selector: '.topbar .status-pills',
          desc: '顶部状态胶囊实时显示当前求解引擎、在船箱量与硬约束违规状态；后端基于 PBKDF2-SHA256 + HS256 JWT 隔离管理员、配载师与只读观察员权限。',
          points: [
            '绿色胶囊「硬约束：0 违规」实时校验零悬空与冷藏箱供电插头合规性',
            '可随时点击顶栏「🎓 新手教程」重新打开本引导'
          ]
        },
        {
          chapter: '03 · 多目标策略配置',
          title: '自由切换业务策略偏好与四维权重滑块',
          selector: '.strategy-bar',
          desc: '支持「均衡模式 / 岸桥均衡优先 / 防翻箱优先 / 稳性安全优先」4 种策略预设，还可展开权重滑块微调堆场翻箱、压港倒箱、岸桥均衡与船体稳性权重。',
          points: [
            '上方支持调节求解时限（2.0–5.0s）、固定随机种子（42）及勾选「含消融对比」'
          ],
          actions: [
            { label: '⚙ 展开 / 收起权重滑块', run: () => safeClick('#btnToggleWeights') },
            { label: '体验「防翻箱优先」预设', run: () => safeClick('.strat-btn[data-strategy="anti_rehandle"]') },
            { label: '切回「均衡模式」', run: () => safeClick('.strat-btn[data-strategy="balanced"]') }
          ]
        },
        {
          chapter: '04 · 两阶段混合优化',
          title: '一键运行 Baseline vs 两阶段混合优化对比',
          selector: '#btnRunCompare',
          desc: '点击按钮将在统一评价函数下，现场对比规则/贪心 Baseline 与「OR-Tools CP-SAT + 增量 ALNS/SA」求解成效。',
          points: [
            '第一阶段 CP-SAT 毫秒级实现 4 台岸桥 100% 均衡与纵倾控制',
            '第二阶段 O(1) 增量搜索可达约 3.6 万次/秒，大幅压降翻箱与倒箱'
          ],
          actions: [
            {
              label: '⚡ 现场运行一次优化对比（2.5s）',
              run: async () => {
                const rng = document.querySelector('#optTimeRange');
                if (rng) { rng.value = '2.5'; rng.dispatchEvent(new Event('input')); }
                safeClick('#btnRunCompare');
              }
            }
          ]
        },
        {
          chapter: '05 · 量化成效与报表',
          title: '多维对比图表、静水力稳性与 A4 决策报告',
          selector: '.charts-grid',
          desc: '求解完成后，这里联动绘制缺陷对比柱状图、QC1–QC4 岸桥均衡图、船体 GM/横倾/纵倾稳性仪表、CP-SAT 遥测与实时迭代收敛曲线。',
          points: [
            '支持导出 JSON / CSV（Excel 无乱码），也可一键预览 A4 排版决策报告并另存为 PDF'
          ],
          actions: [
            { label: '📄 预览 A4 决策分析报告', run: () => safeClick('#btnOpenReport') },
            { label: '关闭报告弹窗', run: () => safeClick('#btnCloseReport') }
          ]
        },
        {
          chapter: '06 · 人在回路 2D 船图',
          title: '1,068 槽位 2D 贝位交互微调',
          selector: '#baySvgContainer',
          desc: '已切换至「2D 贝位交互微调」。支持单贝精看 / 全船 10 贝总览，以及目的港、重量分档、冷藏/危品、冲突高亮 4 种着色模式。',
          points: [
            '两步点击任意槽位即可互换或移箱，右侧面板实时重算稳性与冲突，支持 30 步撤销',
            '微调完成后点「💾 保存微调方案」写入 SQLite 并同步至 TOS stowage_plan 表'
          ],
          onEnter: async () => {
            safeClick('#btnCloseReport');
            safeClick('.nav-item[data-view="bay2d"]');
            await wait(240);
          },
          actions: [
            { label: '切至「冲突高亮」', run: () => safeClick('.color-btn[data-color="conflict"]') },
            { label: '切至「目的港」', run: () => safeClick('.color-btn[data-color="pod"]') },
            { label: '全船 10 贝总览', run: () => safeClick('#btnModeAll') },
            { label: '单贝精看', run: () => safeClick('#btnModeSingle') }
          ]
        },
        {
          chapter: '07 · 分港卸船推演',
          title: '多港卸船动态时间轴与同港翻箱对比',
          selector: '#timelineBar',
          desc: '沿着 SGP → RTM → HAM → LAX 四港航线，无损叠加高亮每个港口的待卸箱（「卸」）与挡路翻箱（「翻」），直观验证配载方案质量。',
          points: [
            '在同一停靠港点右侧「Baseline ⇄ 优化解」按钮，可直观对比两方案本港翻箱数差距'
          ],
          actions: [
            { label: '▶ 启动 / 暂停分港推演', run: () => safeClick('#btnSimPlay') },
            { label: '退出推演', run: () => safeClick('#btnSimExit') }
          ]
        },
        {
          chapter: '08 · 多规模消融基准',
          title: '200 / 400 / 600 箱三方消融基准实验看板',
          selector: '#benchScaleCards',
          desc: '展示轻载、中载、重载三种规模下 Baseline、Pure ALNS/SA 与完整两阶段算法的量化消融对比，验证第一阶段 CP-SAT 的净增益。',
          points: [
            '右上角支持点击按钮在现场实时重算 600 箱三方消融实验'
          ],
          onEnter: async () => {
            safeClick('#btnSimExit');
            safeClick('.nav-item[data-view="benchmark"]');
            await wait(240);
          }
        },
        {
          chapter: '09 · 方案台账与审计',
          title: '历史方案快照、船贝容量台账与审计日志',
          selector: '#view-ledger .ledger-grid',
          desc: '已保存方案可一键回载至 2D 船图；示范船 10 贝容量表直连原 TOS 数据库，下方审计表全链路记录登录、求解、保存与删除操作。',
          points: [
            '体现新旧系统共用统一数据库、强外键一致与审计合规的工程设计'
          ],
          onEnter: async () => {
            safeClick('.nav-item[data-view="ledger"]');
            await wait(240);
          }
        },
        {
          chapter: '10 · 内置人因测评',
          title: 'A/B 对照遥测 + 标准 SUS / NASA-TLX 测评',
          selector: '#view-hf .action-bar',
          desc: '支持发起 A 组（纯手动）vs B 组（AI 优化+人工微调）计时遥测，并直接填报 SUS 可用性量表与 NASA-TLX 认知负荷量表，一键导出 SPSS/Excel CSV。',
          points: [
            '🎉 已完成 PortStow Studio 全部 10 步引导！可点击顶部或下方切换另两个旧系统继续查看。'
          ],
          onEnter: async () => {
            safeClick('.nav-item[data-view="hf"]');
            await wait(240);
          }
        }
      ]
    },

    tos: {
      appName: '原 TOS 船舶档案后台',
      welcomeTitle: '欢迎使用 TOS 船舶档案与 2D 船图后台',
      welcomeSub: '首次进入已为您准备 7 步交互式新手引导，带您快速掌握 2D 船图七大工具、船舶档案、规则校验与基础字典。',
      welcomeHighlights: [
        '🚢 <b>2D 船图与右侧七大功能</b>：拖动划绿区、批量标危/冷/超/顶/架属性、拖拽集装箱合规对调',
        '📋 <b>船舶档案 &amp; 合规校验器</b>：建船自动补录外键船公司/船东，独立测试特种货物准入规则',
        '🗂️ <b>基础字典 &amp; 操作审计</b>：管理 7 张码头核心字典表，全链路写入 sys_audit_log'
      ],
      topbarSelectors: ['.topbar-right'],
      nextSystem: { label: '继续演示：旧版 3D 工作台 →', href: '/legacy?demo=1' },
      ensureReady: ensureTosLoggedIn,
      steps: [
        {
          chapter: '01 · TOS 系统定位',
          title: 'TOS 船舶静态档案与 2D 船图配载后台',
          selector: '.sidebar',
          desc: '本系统为直连 tos.sqlite 的传统码头 TOS 管理后台，提供船舶建档、贝位网格生成、箱位特种属性标记与合规校验能力，是整个平台的数据底座。',
          points: [
            '左侧包含 6 大管理模块，与新版 PortStow Studio 共享账号权限与 stowage_plan 实船在箱表'
          ],
          onEnter: async () => {
            await ensureTosLoggedIn();
            const nav = document.querySelector('.nav-item[data-tab="bayplan"]');
            if (nav) nav.click();
            await wait(260);
          }
        },
        {
          chapter: '02 · 自适应 2D 船图',
          title: '全库最大船规模测算与 2D 船体横剖面',
          selector: '#shipSceneBox',
          desc: '按海运规范绘制左舷偶数列、右舷奇数列、甲板/舱盖板/舱内横剖面，大船自动启用紧凑缩放；支持一键模拟装船与新增贝位自动建网格。',
          points: [
            '点击下方按钮可现场缩放船图或体验一键模拟装船'
          ],
          actions: [
            { label: '🔍 切换紧凑 / 标准视图', run: () => { if (typeof window.toggleCompactMode === 'function') window.toggleCompactMode(); } },
            { label: '✨ 体验一键模拟装船', run: () => { if (typeof window.seedBayContainers === 'function') window.seedBayContainers(); } }
          ]
        },
        {
          chapter: '03 · 右侧 7 大核心功能',
          title: '刷选划绿区、特种箱批量标记与拖拽换位',
          selector: '.right-panel',
          desc: '模式 1 拖动划分绿色可用区；模式 2–6 批量标记危险品、380V 冷藏插座、超限/开顶/框架准入；模式 7 启用点击装卸箱与拖拽对调（违规实时拦截）。',
          points: [
            '每次批量标记和拖拽换位都实时落库并生成审计记录'
          ],
          actions: [
            { label: '切至「3. 冷藏箱插座标记」', run: () => safeClick('.tool-btn-7[data-mode="rf"]') },
            { label: '切至「7. 集装箱配载/拖拽换位」', run: () => safeClick('.tool-btn-7[data-mode="ctn"]') }
          ]
        },
        {
          chapter: '04 · 船舶静态档案',
          title: '船舶档案管理与关联实体自动补录',
          selector: '#tab-vessels .card',
          desc: '检索查看在册船舶的尺寸、贝位数、总箱位数与冷箱位；新增船舶时若填写了新船公司或船东代码，后端会自动补录字典避免外键报错。',
          points: [
            '点击任意船舶右侧「船图」按钮可直接跳回该船 2D 横剖面'
          ],
          onEnter: async () => {
            const nav = document.querySelector('.nav-item[data-tab="vessels"]');
            if (nav) nav.click();
            await wait(260);
          }
        },
        {
          chapter: '05 · 自动配载校验器',
          title: '特种箱单槽位准入规则校验器',
          selector: '#tab-stowage .card',
          desc: '选择船舶、贝位、目标箱位与 ISO 箱型，勾选冷箱/危品/超限/开顶/框架属性后点击校验，即可查看逐条放行或拦截原因。',
          points: [
            '点击下方按钮立即在现场执行一次合规校验'
          ],
          onEnter: async () => {
            const nav = document.querySelector('.nav-item[data-tab="stowage"]');
            if (nav) nav.click();
            await wait(350);
          },
          actions: [
            { label: '✅ 现场执行一次合规校验', run: () => { if (typeof window.runStowageCheck === 'function') window.runStowageCheck(); } }
          ]
        },
        {
          chapter: '06 · 码头基础资料中心',
          title: '7 张核心基础字典表与外键防误删保护',
          selector: '#tab-master .card',
          desc: '集中管理船公司、船东、泊位、堆场区域、全球港口、ISO 箱型与航线类型，受 SQLite ON DELETE RESTRICT 保护防止误删在用数据。',
          points: [
            '支持点击上方标签切换字典表并新增记录'
          ],
          onEnter: async () => {
            const nav = document.querySelector('.nav-item[data-tab="master"]');
            if (nav) nav.click();
            await wait(300);
          }
        },
        {
          chapter: '07 · 系统总览与审计',
          title: '全局统计 KPI、审计日志与用户权限管理',
          selector: '#tab-dashboard',
          desc: '汇总展示全库船舶/贝位/箱位/冷箱/港口统计指标，以及按时间倒序排列的数据库级联与标记审计日志；「用户与权限管理」支持管理员新增账号。',
          points: [
            '🎉 已完成原 TOS 后台全部 7 步引导！可继续查看旧版 3D 工作台或新版主台。'
          ],
          onEnter: async () => {
            const nav = document.querySelector('.nav-item[data-tab="dashboard"]');
            if (nav) nav.click();
            await wait(300);
          }
        }
      ]
    },

    legacy: {
      appName: '旧版 3D 工作台 (BERTHPLAN)',
      welcomeTitle: '欢迎使用 BERTHPLAN 3D 集装箱配载工作台',
      welcomeSub: '首次进入已为您准备 7 步交互式新手引导，带您体验 3D 码头数字孪生、2D/3D 一体化预分、双剖面协同与 BAPLIE 报文。',
      welcomeHighlights: [
        '🧊 <b>3D 自动化码头数字孪生</b>：自由切换 4 大港口机位、0–24h 昼夜光照与装船作业倍速',
        '📐 <b>重量匹配一体化预分</b>：2D 侧视划区 + 3D 立体倒梯形透视 + 一键十档重轻阶梯',
        '◈ <b>船堆双剖面 &amp; BAPLIE 2.2</b>：船舶/堆场双 2D 协同微调，一键导出国际标准 EDIFACT 报文'
      ],
      topbarSelectors: ['#home .topbar .who', '#preload .topbar .who', '#manual .topbar .who'],
      nextSystem: { label: '前往新版：PortStow Studio 主台 →', href: '/studio?demo=1' },
      ensureReady: ensureLegacyLoggedIn,
      steps: [
        {
          chapter: '01 · 3D 码头数字孪生',
          title: '实时 3D 港口视口、多机位与昼夜光照',
          selector: '#vp',
          desc: '旧版工作台首页采用 Canvas 实时渲染三维自动化码头（岸桥、泊位、船舶、集装箱堆场），支持左键拖拽旋转、4 大机位切换与昼夜光照调节。',
          points: [
            '点击下方按钮可随时切换机位与黄昏/夜景光照'
          ],
          onEnter: async () => {
            await ensureLegacyLoggedIn();
            window.location.hash = '#home';
            await wait(320);
          },
          actions: [
            { label: '🎥 切换「岸桥前沿」', run: () => safeClick('#vp [data-vp="1"]') },
            { label: '🎥 切换「船舶泊位」', run: () => safeClick('#vp [data-vp="3"]') },
            { label: '🎥 切回「全港鸟瞰」', run: () => safeClick('#vp [data-vp="0"]') },
            {
              label: '🌙 切换黄昏/昼夜光照',
              run: () => {
                const tod = document.querySelector('#tod');
                if (tod) {
                  tod.value = tod.value === '20' ? '15.5' : '20';
                  tod.dispatchEvent(new Event('input'));
                }
              }
            }
          ]
        },
        {
          chapter: '02 · 统一后端直连',
          title: '旧版工作台同样直连统一优化引擎与方案库',
          selector: '#home .topbar .who',
          desc: '顶部工具条无缝对接统一 FastAPI 后端与 tos.sqlite，可直接在旧版工作台运行算法优化对比、保存方案快照、载入历史方案与跳转 TOS 后台。',
          points: [
            '保留全部三维可视化资产的同时，实现了新旧版本数据完全互通'
          ]
        },
        {
          chapter: '03 · 2D/3D 一体化预分',
          title: '重量匹配预分 — 2D 侧视与 3D 立体倒梯形船体',
          selector: '#preload .rulebox',
          desc: '已切入「预分设置」页。画布展示 10 个 40ft 贝位甲板 4 层满铺 + 首尾对称倒梯形舱底，支持拖动白虚线划区，或一键切换 3D 透视船体。',
          points: [
            '点击下方按钮可立即切换到 3D 立体船体视图观看甲板透视与 00 中轴列'
          ],
          onEnter: async () => {
            window.location.hash = '#preload';
            await wait(320);
          },
          actions: [
            { label: '🧊 切换 3D 立体船体视图', run: () => safeClick('#btnView3D') },
            { label: '📐 切回 2D 侧视交互', run: () => safeClick('#btnView2D') }
          ]
        },
        {
          chapter: '04 · 十档阶梯与硬约束',
          title: '船头/中/尾权重等级与十档底重顶轻阶梯',
          selector: '#preload .lv-cards',
          desc: '支持按船段、舱内/甲板与 10 层独立档位灵活配置目标重量等级，并可启用「船中底层放最重箱」与重量区间硬约束。',
          points: [
            '画布与下方参数卡片实时双向同步，点按钮可一键生成十档底重顶轻阶梯'
          ],
          actions: [
            { label: '⚡ 一键十档阶梯（底重顶轻）', run: () => safeClick('#btnTierLadder') }
          ]
        },
        {
          chapter: '05 · 前置数据校验',
          title: '600 箱基础数据与前置合规校验流程',
          selector: '#checkList',
          desc: '预分前自动校验 ISO 6346 箱号、10 位堆场位编码与 1,068 船箱位容量匹配度，校验通过后解锁「开始预分」。',
          points: [
            '点击下方按钮立即执行一次数据校验'
          ],
          actions: [
            { label: '✓ 体验执行数据校验', run: () => safeClick('#btnCheck') }
          ]
        },
        {
          chapter: '06 · 双 2D 剖面协同',
          title: '人工再分配 — 船贝剖面 & 堆场剖面联动微调',
          selector: '#manual .title-row',
          desc: '已切入「人工再分配」页。上侧为船舶单贝 2D 横剖面，下侧为堆场单贝 2D 横剖面，支持跨贝拖拽、撤销/重做、按堆场位定位与同属性换箱消 DH。',
          points: [
            '点击下方按钮可一键执行自动预分填满双剖面图'
          ],
          onEnter: async () => {
            window.location.hash = '#manual';
            await wait(350);
          },
          actions: [
            { label: '⚡ 一键自动预分', run: () => safeClick('#btnQuickPre') }
          ]
        },
        {
          chapter: '07 · 国际标准报文',
          title: 'UN/EDIFACT SMDG BAPLIE 2.2 配载报文预览与导出',
          selector: '#btnOpenBaplie',
          desc: '支持将实船配载方案一键生成符合国际航运电子数据交换标准的 BAPLIE 2.2 报文，可在线预览、复制或下载 .EDI 文件。',
          points: [
            '🎉 已完成旧版 3D 工作台全部 7 步引导！可点顶部或下方前往新版 PortStow Studio。'
          ],
          actions: [
            { label: '◈ 预览 BAPLIE 2.2 报文', run: () => safeClick('#btnOpenBaplie') },
            { label: '关闭报文弹窗', run: () => safeClick('#baplieClose') }
          ]
        }
      ]
    }
  };

  class TutorialEngine {
    constructor(appId) {
      this.appId = appId;
      this.cfg = SCRIPTS[appId] || SCRIPTS.studio;
      this.storageKey = 'pst_hide_auto_' + appId;
      this.active = false;
      this.welcomeOpen = false;
      this.autoTriggeredOnce = false;
      this.stepIdx = 0;
      this.autoTimer = null;
      this.presenterMode = false;
      this.tocOpen = false;
      this.userDragged = false;
      this.els = {};
      this.params = new URLSearchParams(window.location.search || '');
      this.isEmbed = this.params.get('embed') === '1';

      this._onResize = () => { if (this.active) this.reposition(); };
      this._onKeyDown = (e) => this.handleKeyDown(e);

      this.injectTopbarButtons();
      this.mountFab();
      this.mountLoginBanner();
      this.watchLoginTransition();
      this.checkInitialEntry();
    }

    isAutoHidden() {
      try { return localStorage.getItem(this.storageKey) === '1'; } catch (e) { return false; }
    }

    setAutoHidden(val) {
      try {
        if (val) localStorage.setItem(this.storageKey, '1');
        else localStorage.removeItem(this.storageKey);
      } catch (e) {}
    }

    injectTopbarButtons() {
      if (this.isEmbed) return;
      (this.cfg.topbarSelectors || []).forEach((sel) => {
        const host = document.querySelector(sel);
        if (!host || host.querySelector('.pst-topbar-pill')) return;
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'pst-topbar-pill';
        btn.title = '打开当前系统的交互式新手教学引导';
        btn.innerHTML = '<span class="pst-topbar-dot"></span><span>🎓 新手教程</span>';
        btn.onclick = () => this.start(0, false);
        host.insertBefore(btn, host.firstChild);
      });
    }

    mountFab() {
      const wrap = document.createElement('div');
      wrap.className = 'pst-fab-wrap';
      wrap.id = 'pstFabWrap';

      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'pst-fab-btn';
      btn.id = 'pstLaunchBtn';
      btn.innerHTML = '<span>🎓</span><span>新手教程</span>';
      btn.onclick = () => this.start(0, false);
      wrap.appendChild(btn);

      if (!this.isEmbed) {
        const hub = document.createElement('a');
        hub.className = 'pst-fab-hub';
        hub.href = '/demo';
        hub.innerHTML = '<span>🎬</span><span>三系统切换</span>';
        wrap.appendChild(hub);
      }

      document.body.appendChild(wrap);
      this.els.fabWrap = wrap;
    }

    mountLoginBanner() {
      if (this.isEmbed) return;
      const bar = document.createElement('div');
      bar.className = 'pst-login-banner';
      bar.id = 'pstLoginBanner';
      bar.style.display = 'none';
      bar.innerHTML = `
        <span>👋 <b>新手教学模式</b>：免填密码直接进入「${this.cfg.appName}」分步引导</span>
        <button type="button" id="pstLoginDemoBtn">▶ 开启新手教程</button>
        <a href="/demo">🎬 三系统切换</a>
      `;
      document.body.appendChild(bar);
      bar.querySelector('#pstLoginDemoBtn').onclick = () => {
        bar.style.display = 'none';
        this.start(0, false);
      };
      this.els.loginBanner = bar;
      this.syncLoginBannerVisibility();
    }

    syncLoginBannerVisibility() {
      if (!this.els.loginBanner) return;
      const onLogin = isOnLoginScreen(this.appId);
      this.els.loginBanner.style.display = (onLogin && !this.active && !this.welcomeOpen) ? 'flex' : 'none';
    }

    watchLoginTransition() {
      let wasOnLogin = isOnLoginScreen(this.appId);
      setInterval(() => {
        const nowOnLogin = isOnLoginScreen(this.appId);
        this.syncLoginBannerVisibility();
        if (wasOnLogin && !nowOnLogin && !this.active && !this.welcomeOpen && !this.autoTriggeredOnce) {
          this.autoTriggeredOnce = true;
          if (!this.isAutoHidden()) {
            setTimeout(() => {
              if (!this.active && !this.welcomeOpen && !isOnLoginScreen(this.appId)) {
                this.showWelcomeModal();
              }
            }, 550);
          }
        }
        wasOnLogin = nowOnLogin;
      }, 450);
    }

    checkInitialEntry() {
      if (this.params.get('demo') === '1') {
        this.autoTriggeredOnce = true;
        const autoPlay = this.params.get('auto') === '1';
        setTimeout(() => this.start(0, autoPlay), 420);
        return;
      }
      if (!this.isEmbed && !this.isAutoHidden()) {
        setTimeout(() => {
          if (!this.active && !this.welcomeOpen && !isOnLoginScreen(this.appId) && !this.autoTriggeredOnce) {
            this.autoTriggeredOnce = true;
            this.showWelcomeModal();
          }
        }, 650);
      }
    }

    showWelcomeModal() {
      if (this.welcomeOpen || this.active) return;
      this.welcomeOpen = true;
      this.syncLoginBannerVisibility();

      const mask = document.createElement('div');
      mask.className = 'pst-welcome-mask';
      mask.id = 'pstWelcomeMask';
      mask.innerHTML = `
        <div class="pst-welcome-card">
          <div class="pst-welcome-hero">
            <div class="pst-welcome-badge">🎓 APP 新手交互式教学引导 · ${this.cfg.steps.length} 步速览</div>
            <h3>${this.cfg.welcomeTitle}</h3>
            <p>${this.cfg.welcomeSub}</p>
          </div>
          <div class="pst-welcome-body">
            <ul class="pst-welcome-list">
              ${(this.cfg.welcomeHighlights || []).map((h) => `<li><span>${h}</span></li>`).join('')}
            </ul>
            <div class="pst-welcome-actions">
              <button type="button" class="pst-btn primary" id="pstWelStart">▶ 立即开启新手引导</button>
              <button type="button" class="pst-btn" id="pstWelSkip">跳过，先自己看看</button>
            </div>
          </div>
          <div class="pst-welcome-ft">
            <label style="display:inline-flex;align-items:center;gap:5px;cursor:pointer">
              <input type="checkbox" id="pstWelNoMore" ${this.isAutoHidden() ? 'checked' : ''} style="accent-color:#0284c7" />
              <span>下次进入不再自动弹出（仍可点顶栏「🎓 新手教程」重开）</span>
            </label>
          </div>
        </div>
      `;

      document.body.appendChild(mask);
      const chk = mask.querySelector('#pstWelNoMore');
      const closeWelcome = () => {
        if (chk) this.setAutoHidden(chk.checked);
        mask.remove();
        this.welcomeOpen = false;
        this.syncLoginBannerVisibility();
      };

      mask.querySelector('#pstWelStart').onclick = () => { closeWelcome(); this.start(0, false); };
      mask.querySelector('#pstWelSkip').onclick = () => { closeWelcome(); };
    }

    buildOverlayDom() {
      if (this.els.card) return;

      const backdrop = document.createElement('div');
      backdrop.className = 'pst-backdrop';
      backdrop.style.display = 'none';

      const spot = document.createElement('div');
      spot.className = 'pst-spotlight';
      spot.style.display = 'none';
      spot.innerHTML = '<div class="pst-spot-tag" id="pstSpotTag"></div>';

      const card = document.createElement('div');
      card.className = 'pst-card';
      card.innerHTML = `
        <div class="pst-arrow" id="pstArrow"></div>
        <div class="pst-card-inner">
          <div class="pst-card-hd" id="pstDragHandle">
            <div class="pst-hd-left">
              <span class="pst-app-badge" id="pstAppBadge"></span>
              <span class="pst-step-badge" id="pstStepBadge"></span>
            </div>
            <div class="pst-hd-actions">
              <button type="button" class="pst-icon-btn" id="pstBtnToc" title="展开/收起章节目录">目录</button>
              <button type="button" class="pst-icon-btn" id="pstBtnPresenter" title="投影汇报大字模式">大字</button>
              <button type="button" class="pst-icon-btn" id="pstBtnClose" title="退出引导 (Esc)">✕</button>
            </div>
          </div>
          <div class="pst-progress-track"><div class="pst-progress-fill" id="pstProgressFill"></div></div>
          <div class="pst-toc-drawer" id="pstTocDrawer"></div>
          <div class="pst-card-body">
            <div class="pst-chapter-tag" id="pstChapterTag"></div>
            <div class="pst-title" id="pstTitle"></div>
            <div class="pst-body-desc" id="pstDesc"></div>
            <div class="pst-points" id="pstPointsBox"></div>
            <div class="pst-action-row" id="pstActionRow"></div>
            <div class="pst-cross-links" id="pstCrossLinks" style="display:none"></div>
          </div>
          <div class="pst-dots" id="pstDots"></div>
          <div class="pst-card-ft">
            <div class="pst-ft-left">
              <button type="button" class="pst-btn" id="pstBtnAuto">▶ 自动翻页</button>
              <button type="button" class="pst-btn ghost-skip" id="pstBtnSkip">跳过</button>
            </div>
            <div class="pst-ft-right">
              <button type="button" class="pst-btn" id="pstBtnPrev">← 上一步</button>
              <button type="button" class="pst-btn primary" id="pstBtnNext">下一步 →</button>
            </div>
          </div>
          <div class="pst-footer-opts">
            <label>
              <input type="checkbox" id="pstChkNoAuto" style="accent-color:#0284c7" />
              <span>不再自动弹出</span>
            </label>
            <span>快捷键：←/→ 切步 · Esc 退出</span>
          </div>
        </div>
      `;

      document.body.appendChild(backdrop);
      document.body.appendChild(spot);
      document.body.appendChild(card);

      this.els.backdrop = backdrop;
      this.els.spot = spot;
      this.els.spotTag = spot.querySelector('#pstSpotTag');
      this.els.card = card;
      this.els.arrow = card.querySelector('#pstArrow');
      this.els.appBadge = card.querySelector('#pstAppBadge');
      this.els.stepBadge = card.querySelector('#pstStepBadge');
      this.els.progressFill = card.querySelector('#pstProgressFill');
      this.els.tocDrawer = card.querySelector('#pstTocDrawer');
      this.els.chapterTag = card.querySelector('#pstChapterTag');
      this.els.title = card.querySelector('#pstTitle');
      this.els.desc = card.querySelector('#pstDesc');
      this.els.pointsBox = card.querySelector('#pstPointsBox');
      this.els.actionRow = card.querySelector('#pstActionRow');
      this.els.crossLinks = card.querySelector('#pstCrossLinks');
      this.els.dots = card.querySelector('#pstDots');
      this.els.btnToc = card.querySelector('#pstBtnToc');
      this.els.btnPresenter = card.querySelector('#pstBtnPresenter');
      this.els.btnClose = card.querySelector('#pstBtnClose');
      this.els.btnSkip = card.querySelector('#pstBtnSkip');
      this.els.btnAuto = card.querySelector('#pstBtnAuto');
      this.els.btnPrev = card.querySelector('#pstBtnPrev');
      this.els.btnNext = card.querySelector('#pstBtnNext');
      this.els.chkNoAuto = card.querySelector('#pstChkNoAuto');

      this.els.chkNoAuto.checked = this.isAutoHidden();
      this.els.chkNoAuto.onchange = () => this.setAutoHidden(this.els.chkNoAuto.checked);

      this.els.btnClose.onclick = () => this.stop();
      this.els.btnSkip.onclick = () => this.stop();
      this.els.btnPrev.onclick = () => { this.pauseAuto(); this.go(this.stepIdx - 1); };
      this.els.btnNext.onclick = () => {
        this.pauseAuto();
        if (this.stepIdx >= this.cfg.steps.length - 1) this.stop();
        else this.go(this.stepIdx + 1);
      };
      this.els.btnAuto.onclick = () => this.toggleAuto();
      this.els.btnToc.onclick = () => {
        this.tocOpen = !this.tocOpen;
        this.els.tocDrawer.classList.toggle('open', this.tocOpen);
        this.els.btnToc.classList.toggle('active', this.tocOpen);
      };
      this.els.btnPresenter.onclick = () => {
        this.presenterMode = !this.presenterMode;
        this.els.card.classList.toggle('pst-presenter', this.presenterMode);
        this.els.btnPresenter.classList.toggle('active', this.presenterMode);
        this.reposition();
      };

      this.enableDragging(card.querySelector('#pstDragHandle'), card);
    }

    enableDragging(handle, card) {
      let dragging = false, sx = 0, sy = 0, ox = 0, oy = 0;
      handle.addEventListener('mousedown', (e) => {
        if (e.target.closest('button')) return;
        dragging = true;
        this.userDragged = true;
        const r = card.getBoundingClientRect();
        sx = e.clientX; sy = e.clientY; ox = r.left; oy = r.top;
        card.style.transition = 'none';
        if (this.els.arrow) this.els.arrow.className = 'pst-arrow';
      });
      window.addEventListener('mousemove', (e) => {
        if (!dragging) return;
        const nx = Math.max(8, Math.min(window.innerWidth - card.offsetWidth - 8, ox + (e.clientX - sx)));
        const ny = Math.max(8, Math.min(window.innerHeight - 60, oy + (e.clientY - sy)));
        card.style.left = nx + 'px';
        card.style.top = ny + 'px';
      });
      window.addEventListener('mouseup', () => {
        if (dragging) { dragging = false; card.style.transition = ''; }
      });
    }

    async start(index = 0, autoPlay = false) {
      const oldWel = document.querySelector('#pstWelcomeMask');
      if (oldWel) { oldWel.remove(); this.welcomeOpen = false; }

      this.buildOverlayDom();
      this.active = true;
      this.autoTriggeredOnce = true;
      this.userDragged = false;
      this.syncLoginBannerVisibility();
      if (this.els.fabWrap) this.els.fabWrap.style.display = 'none';
      this.els.card.style.display = 'block';
      if (this.els.chkNoAuto) this.els.chkNoAuto.checked = this.isAutoHidden();

      window.addEventListener('resize', this._onResize);
      window.addEventListener('scroll', this._onResize, true);
      window.addEventListener('keydown', this._onKeyDown);

      if (typeof this.cfg.ensureReady === 'function') {
        try { await this.cfg.ensureReady(); } catch (e) {}
      }
      this.injectTopbarButtons();

      await this.go(index);
      if (autoPlay) this.startAuto();
    }

    stop() {
      this.pauseAuto();
      this.active = false;
      if (this.els.backdrop) this.els.backdrop.style.display = 'none';
      if (this.els.spot) this.els.spot.style.display = 'none';
      if (this.els.card) this.els.card.style.display = 'none';
      if (this.els.fabWrap) this.els.fabWrap.style.display = 'flex';
      this.syncLoginBannerVisibility();
      window.removeEventListener('resize', this._onResize);
      window.removeEventListener('scroll', this._onResize, true);
      window.removeEventListener('keydown', this._onKeyDown);
    }

    startAuto() {
      this.pauseAuto();
      this.els.btnAuto.textContent = '⏸ 暂停翻页';
      this.els.btnAuto.classList.add('success');
      this.autoTimer = setInterval(() => {
        if (!this.active) return this.pauseAuto();
        if (this.stepIdx >= this.cfg.steps.length - 1) { this.pauseAuto(); return; }
        this.go(this.stepIdx + 1);
      }, 6500);
    }

    pauseAuto() {
      if (this.autoTimer) { clearInterval(this.autoTimer); this.autoTimer = null; }
      if (this.els.btnAuto) {
        this.els.btnAuto.textContent = '▶ 自动翻页';
        this.els.btnAuto.classList.remove('success');
      }
    }

    toggleAuto() {
      if (this.autoTimer) this.pauseAuto();
      else this.startAuto();
    }

    handleKeyDown(e) {
      if (!this.active) return;
      const tag = (e.target && e.target.tagName) || '';
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      if (e.key === 'Escape') { e.preventDefault(); this.stop(); }
      else if (e.key === 'ArrowRight') { e.preventDefault(); this.pauseAuto(); if (this.stepIdx < this.cfg.steps.length - 1) this.go(this.stepIdx + 1); }
      else if (e.key === 'ArrowLeft') { e.preventDefault(); this.pauseAuto(); if (this.stepIdx > 0) this.go(this.stepIdx - 1); }
    }

    renderTocAndDots() {
      this.els.tocDrawer.innerHTML = this.cfg.steps.map((s, idx) =>
        `<button type="button" class="pst-toc-item ${idx === this.stepIdx ? 'active' : ''}" data-i="${idx}">
          <span class="pst-toc-num">${idx + 1}</span>
          <span>${s.title}</span>
        </button>`
      ).join('');
      this.els.tocDrawer.querySelectorAll('.pst-toc-item').forEach((b) => {
        b.onclick = () => { this.pauseAuto(); this.go(parseInt(b.dataset.i, 10)); };
      });

      this.els.dots.innerHTML = this.cfg.steps.map((s, idx) =>
        `<button type="button" class="pst-dot ${idx === this.stepIdx ? 'active' : (idx < this.stepIdx ? 'done' : '')}" title="${idx + 1}. ${s.title}" data-i="${idx}"></button>`
      ).join('');
      this.els.dots.querySelectorAll('.pst-dot').forEach((d) => {
        d.onclick = () => { this.pauseAuto(); this.go(parseInt(d.dataset.i, 10)); };
      });
    }

    async go(idx) {
      const total = this.cfg.steps.length;
      this.stepIdx = Math.max(0, Math.min(total - 1, idx));
      const step = this.cfg.steps[this.stepIdx];

      if (typeof step.onEnter === 'function') {
        try { await step.onEnter(); } catch (e) {}
      }

      this.els.appBadge.textContent = this.cfg.appName;
      this.els.stepBadge.textContent = `第 ${this.stepIdx + 1} / ${total} 步`;
      this.els.spotTag.textContent = `第 ${this.stepIdx + 1} 步 · ${step.chapter || '重点区域'}`;
      this.els.progressFill.style.width = `${((this.stepIdx + 1) / total) * 100}%`;
      this.els.chapterTag.textContent = step.chapter || `步骤 ${this.stepIdx + 1}`;
      this.els.title.textContent = step.title;
      this.els.desc.textContent = step.desc;

      if (step.points && step.points.length) {
        this.els.pointsBox.style.display = 'block';
        this.els.pointsBox.innerHTML =
          '<div class="pst-points-hd">💡 讲解要点</div><ul>' +
          step.points.map((p) => `<li>${p}</li>`).join('') +
          '</ul>';
      } else {
        this.els.pointsBox.style.display = 'none';
      }

      this.els.actionRow.innerHTML = '';
      if (step.actions && step.actions.length) {
        step.actions.forEach((act) => {
          const btn = document.createElement('button');
          btn.type = 'button';
          btn.className = 'pst-demo-action-btn';
          btn.textContent = act.label;
          btn.onclick = async () => {
            btn.classList.add('done');
            try { await act.run(); } catch (e) {}
            setTimeout(() => this.reposition(), 260);
          };
          this.els.actionRow.appendChild(btn);
        });
      }

      const isLast = this.stepIdx === total - 1;
      if (isLast && !this.isEmbed) {
        this.els.crossLinks.style.display = 'flex';
        const nextHtml = this.cfg.nextSystem
          ? `<a class="pst-btn success" href="${this.cfg.nextSystem.href}">${this.cfg.nextSystem.label}</a>`
          : '';
        this.els.crossLinks.innerHTML = `${nextHtml}<a class="pst-btn" href="/demo">🎬 返回三系统演示</a>`;
      } else {
        this.els.crossLinks.style.display = 'none';
      }

      this.els.btnPrev.disabled = this.stepIdx === 0;
      this.els.btnNext.textContent = isLast ? '完成演练 ✓' : '下一步 →';
      this.renderTocAndDots();

      const target = step.selector ? document.querySelector(step.selector) : null;
      if (target && isVisible(target)) {
        try { target.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'nearest' }); } catch (e) {}
        await wait(240);
      }
      this.reposition();

      if (window.parent && window.parent !== window) {
        try {
          window.parent.postMessage({
            type: 'PST_STEP_UPDATE',
            appId: this.appId,
            step: this.stepIdx + 1,
            total,
            title: step.title
          }, '*');
        } catch (e) {}
      }
    }

    reposition() {
      if (!this.active || !this.els.card) return;
      const step = this.cfg.steps[this.stepIdx];
      const target = step && step.selector ? document.querySelector(step.selector) : null;
      const card = this.els.card;
      const arrow = this.els.arrow;
      const vw = window.innerWidth;
      const vh = window.innerHeight;
      const pad = 6;

      if (target && isVisible(target)) {
        const r = target.getBoundingClientRect();
        const top = Math.max(4, r.top - pad);
        const left = Math.max(4, r.left - pad);
        const width = Math.min(vw - left - 4, r.width + pad * 2);
        const height = Math.min(vh - top - 4, r.height + pad * 2);

        this.els.backdrop.style.display = 'none';
        this.els.spot.style.display = 'block';
        this.els.spot.style.top = top + 'px';
        this.els.spot.style.left = left + 'px';
        this.els.spot.style.width = width + 'px';
        this.els.spot.style.height = height + 'px';

        // Place tag below the spotlight if too close to viewport top so it NEVER covers text inside!
        if (this.els.spotTag) {
          if (top < 34) {
            this.els.spotTag.style.top = 'auto';
            this.els.spotTag.style.bottom = '-26px';
            this.els.spotTag.style.left = '0px';
          } else {
            this.els.spotTag.style.bottom = 'auto';
            this.els.spotTag.style.top = '-28px';
            this.els.spotTag.style.left = '0px';
          }
        }

        if (!this.userDragged) {
          const cw = card.offsetWidth || 430;
          const ch = card.offsetHeight || 360;
          const margin = 16;
          let cx, cy, arrowCls = '';

          if (r.right + margin + cw <= vw - 8) {
            cx = r.right + margin;
            cy = Math.max(12, Math.min(vh - ch - 12, r.top));
            arrowCls = 'pos-left';
          } else if (r.left - margin - cw >= 8) {
            cx = r.left - margin - cw;
            cy = Math.max(12, Math.min(vh - ch - 12, r.top));
            arrowCls = 'pos-right';
          } else if (r.bottom + margin + ch <= vh - 8) {
            cx = Math.max(12, Math.min(vw - cw - 12, r.left));
            cy = r.bottom + margin;
            arrowCls = 'pos-top';
          } else if (r.top - margin - ch >= 8) {
            cx = Math.max(12, Math.min(vw - cw - 12, r.left));
            cy = r.top - margin - ch;
            arrowCls = 'pos-bottom';
          } else {
            cx = Math.max(12, vw - cw - 18);
            cy = Math.max(12, vh - ch - 18);
            arrowCls = '';
          }

          card.style.left = Math.round(cx) + 'px';
          card.style.top = Math.round(cy) + 'px';
          if (arrow) arrow.className = 'pst-arrow' + (arrowCls ? ' ' + arrowCls : '');
        }
      } else {
        this.els.spot.style.display = 'none';
        this.els.backdrop.style.display = 'block';
        if (arrow) arrow.className = 'pst-arrow';
        if (!this.userDragged) {
          const cw = card.offsetWidth || 430;
          const ch = card.offsetHeight || 360;
          card.style.left = Math.round(Math.max(12, (vw - cw) / 2)) + 'px';
          card.style.top = Math.round(Math.max(12, (vh - ch) / 2)) + 'px';
        }
      }
    }
  }

  function init() {
    const appId = detectAppId();
    const engine = new TutorialEngine(appId);
    window.PortStowTutorial = engine;

    window.addEventListener('message', (ev) => {
      const msg = ev.data;
      if (!msg || typeof msg !== 'object') return;
      if (msg.type === 'PST_CMD_START') engine.start(msg.step || 0, false);
      if (msg.type === 'PST_CMD_STOP') engine.stop();
      if (msg.type === 'PST_CMD_NEXT') { engine.pauseAuto(); engine.go(engine.stepIdx + 1); }
      if (msg.type === 'PST_CMD_PREV') { engine.pauseAuto(); engine.go(engine.stepIdx - 1); }
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
