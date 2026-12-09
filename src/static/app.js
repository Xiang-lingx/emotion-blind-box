/**
 * 情绪盲盒 · 前端单页应用
 * =======================
 *
 * 无构建、无框架、单文件，便于部署与评审阅读。
 * 结构：
 *   store      —— 极简状态（会话、当前卡、会话中的对话）
 *   api        —— 统一请求封装（超时、错误提示、降级）
 *   views      —— home / reveal / chat / archive / mine
 *   components —— 卡牌、呼吸引导、AI 气泡、热线条、图表
 */

(function () {
  'use strict';

  /* ------------------------------------------------------------------ */
  /* 状态与工具                                                          */
  /* ------------------------------------------------------------------ */
  const S = {
    session: null,
    cards: [],
    card: null,
    recordId: null,
    analysis: null,
    chat: [],
    chatCard: null,
    profile: { nickname: '' },
    archive: { days: 7, stats: null, report: null, records: [], filter: '' },
    busy: false,
    online: true,
  };

  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

  const esc = (s) => String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');

  const nl2br = (s) => esc(s).replace(/\n/g, '<br>');

  function toast(msg, ms) {
    const el = $('#toast');
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(toast._t);
    toast._t = setTimeout(() => el.classList.remove('show'), ms || 2400);
  }

  function fmtTime(ts) {
    const d = new Date(ts * 1000);
    const now = new Date();
    const diff = (now - d) / 1000;
    if (diff < 60) return '刚刚';
    if (diff < 3600) return Math.floor(diff / 60) + ' 分钟前';
    if (d.toDateString() === now.toDateString()) return '今天 ' + String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
    return (d.getMonth() + 1) + '月' + d.getDate() + '日';
  }

  const weekName = ['日', '一', '二', '三', '四', '五', '六'];

  async function api(path, opts) {
    opts = opts || {};
    // 演示/截图模式：把 ?demo= 透传到 API（服务端默认关闭该能力）
    const demo = new URLSearchParams(location.search).get('demo');
    if (demo && path.startsWith('/api/') && !path.includes('demo=')) {
      path += (path.includes('?') ? '&' : '?') + 'demo=' + encodeURIComponent(demo);
    }
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), opts.timeout || 25000);
    try {
      const res = await fetch(path, {
        method: opts.method || 'GET',
        headers: opts.body ? { 'Content-Type': 'application/json' } : undefined,
        body: opts.body ? JSON.stringify(opts.body) : undefined,
        signal: ctrl.signal,
        credentials: 'same-origin',
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        const msg = (data.error && data.error.message) || '请求失败（' + res.status + '）';
        throw new Error(msg);
      }
      return data;
    } catch (e) {
      if (e.name === 'AbortError') throw new Error('等太久了，可能网络不太好，再试一次？');
      throw e;
    } finally {
      clearTimeout(timer);
    }
  }

  /* ------------------------------------------------------------------ */
  /* 路由                                                                */
  /* ------------------------------------------------------------------ */
  const routes = {};
  let currentRoute = '';

  function parseHash() {
    const h = (location.hash || '#/').replace(/^#/, '');
    const [path, qs] = h.split('?');
    const parts = path.split('/').filter(Boolean);
    return { name: parts[0] || 'home', arg: parts[1] || '', query: new URLSearchParams(qs || '') };
  }

  function nav(hash) {
    if (location.hash === hash) render();
    else location.hash = hash;
  }

  const EMOTION_KEY = {
    A: 'anxious', B: 'low', C: 'tired',
    D: 'angry', E: 'lost', F: 'calm', X: 'blur',
  };

  function applyEmotion(card) {
    const key = card && (EMOTION_KEY[card.code] || card.key);
    if (key) document.body.dataset.emotion = key;
    else document.body.removeAttribute('data-emotion');
  }

  async function render() {
    const r = parseHash();
    currentRoute = r.name;
    if (r.name !== 'reveal' && r.name !== 'chat') {
      document.body.removeAttribute('data-emotion');
    }
    $$('.tab').forEach((t) => {
      const tab = t.dataset.tab;
      const active = (tab === 'home' && r.name === 'home') || tab === r.name;
      t.classList.toggle('active', active);
    });
    const view = routes[r.name] || routes.home;
    const main = $('#main');
    main.innerHTML = '<div class="view" id="viewRoot"></div>';
    main.classList.remove('chat-mode');
    const ov = $('#overlay');
    ov.innerHTML = '';
    ov.classList.remove('show');
    try {
      await view($('#viewRoot'), r);
    } catch (e) {
      $('#viewRoot').innerHTML = `<div class="empty"><div class="e-ico">🫥</div><h3>页面没能打开</h3><p>${esc(e.message || '未知错误')}</p><button class="btn btn-soft" onclick="location.reload()">刷新试试</button></div>`;
    }
    window.scrollTo({ top: 0, behavior: 'instant' in window ? 'instant' : 'auto' });
  }

  /* ------------------------------------------------------------------ */
  /* 复用组件                                                            */
  /* ------------------------------------------------------------------ */
  const boxSVG = `
  <svg viewBox="0 0 200 200" width="200" height="200" aria-hidden="true">
    <defs>
      <linearGradient id="boxG" x1="0" y1="0" x2="1" y2="1">
        <stop offset="0" stop-color="#A99BFF"/><stop offset="55%" stop-color="#7C6CF0"/><stop offset="100%" stop-color="#5C4AD2"/>
      </linearGradient>
      <linearGradient id="lidG" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0" stop-color="#C3B8FF"/><stop offset="100%" stop-color="#8E7CF4"/>
      </linearGradient>
    </defs>
    <ellipse cx="100" cy="176" rx="66" ry="9" fill="#6B59E8" opacity=".12"/>
    <rect x="34" y="74" width="132" height="92" rx="14" fill="url(#boxG)"/>
    <rect x="34" y="74" width="132" height="20" rx="10" fill="#fff" opacity=".16"/>
    <path d="M100 74v92" stroke="#fff" stroke-width="3" opacity=".35"/>
    <rect x="26" y="52" width="148" height="34" rx="12" fill="url(#lidG)"/>
    <rect x="26" y="52" width="148" height="12" rx="6" fill="#fff" opacity=".22"/>
    <path d="M64 52c0-14 8-22 20-22 9 0 14 6 16 14 2-8 7-14 16-14 12 0 20 8 20 22" fill="none" stroke="#F6BDB4" stroke-width="7" stroke-linecap="round"/>
    <circle cx="100" cy="128" r="22" fill="#fff" opacity=".95"/>
    <text x="100" y="137" font-size="26" font-weight="700" text-anchor="middle" fill="#7C6CF0" font-family="Georgia,serif">?</text>
    <circle cx="44" cy="112" r="4" fill="#fff" opacity=".35"/>
    <circle cx="156" cy="140" r="6" fill="#fff" opacity=".22"/>
    <circle cx="150" cy="104" r="3" fill="#fff" opacity=".3"/>
  </svg>`;

  function emojiStyle(card) {
    return `background:${card.color_soft};color:${card.color}`;
  }

  function intensityDots(n, color) {
    let out = '<span class="intensity" style="color:' + color + '">';
    for (let i = 1; i <= 5; i++) out += `<i class="${i <= n ? 'on' : ''}"></i>`;
    return out + '</span>';
  }

  function safetyBlock(risk) {
    if (!risk || risk.level < 2) return '';
    const list = (risk.resources || []).map((r) => `
      <div class="hotline">
        <div class="hl-l"><b>${esc(r.name)}</b><small>${esc(r.note || '')}</small></div>
        <a href="tel:${esc(String(r.phone).replace(/[^\d+]/g, ''))}">${esc(r.phone)}</a>
      </div>`).join('');
    return `<div class="safety-banner">
      <h4>🫂 你不需要一个人扛</h4>
      <p>你的感受是真实的。在继续之前，先联系一个真实的人——室友、朋友、家人，或者下面这些电话。如果情况紧急，请直接拨打 110 / 120。</p>
      <div class="hotlines">${list}</div>
    </div>`;
  }

  /* ------------------------------------------------------------------ */
  /* 视图：首页                                                          */
  /* ------------------------------------------------------------------ */
  routes.home = async function (root) {
    const s = S.session;
    const today = s && s.today_draw;
    root.innerHTML = `
      <section class="hero">
        <span class="hero-kicker"><i></i>数字情绪自助 · 抽一张卡</span>
        <h1>拆开情绪，<br>也拆开<em>被看见</em>的自己</h1>
        <p class="lead">不必先想清楚该说什么。抽一张卡，把此刻交给我。</p>
      </section>

      <div class="box-stage">
        <span class="box-glow"></span>
        <span class="box-shadow"></span>
        <span class="tap-ring"></span>
        <button class="blind-box" id="boxBtn" aria-label="点击抽取情绪盲盒">
          ${boxSVG}
        </button>
      </div>
      <div class="box-hint">
        <strong id="boxHint">点一下，拆开今天</strong>
        <span>每个盲盒里，有一张属于此刻的情绪卡</span>
      </div>

      ${today ? `<div class="card today-card" id="todayCard" role="button" tabindex="0">
        <div class="tc-emoji" id="todayEmoji">🎁</div>
        <div class="tc-main"><b id="todayTitle">今天已经拆过一次</b><span>点这里回去看看那张卡</span></div>
        <span class="muted">→</span>
      </div>` : ''}

      <div class="quick-row">
        <button class="chip" data-quick="anxious">😰 有点焦虑</button>
        <button class="chip" data-quick="tired">🪫 好累</button>
        <button class="chip" data-quick="lost">🧭 有点迷茫</button>
        <button class="chip" data-quick="calm">🌿 还不错</button>
      </div>

      <div class="section-title"><h2>为什么是盲盒</h2><span>设计说明</span></div>
      <div class="card panel" style="margin-top:0">
        <div class="ec-row" style="margin-bottom:12px">
          <span class="k" style="width:40px">01</span>
          <span class="v"><b>降低表达门槛。</b>直接问"你怎么了"很难回答，抽一张卡却很容易——它先替你说了半句。</span>
        </div>
        <div class="ec-row" style="margin-bottom:12px">
          <span class="k" style="width:40px">02</span>
          <span class="v"><b>把抽象情绪变成可以点开的一张卡。</b>每张卡对应一句共情、一个 30 秒微行动和一个引导问题。</span>
        </div>
        <div class="ec-row">
          <span class="k" style="width:40px">03</span>
          <span class="v"><b>不评判，只陪伴。</b>AI 不给诊断、不讲大道理，只做三件事：看见你、换个角度、给一个 30 秒能做到的小动作。</span>
        </div>
      </div>
      <p class="tiny" style="text-align:center;margin-top:18px">匿名 · 不收集身份信息 · 记录随时可删</p>
    `;

    const box = $('#boxBtn');
    box.addEventListener('click', () => doDraw(null));
    $$('[data-quick]').forEach((b) => b.addEventListener('click', () => doDraw(b.dataset.quick)));

    if (today && S.cards.length) {
      const c = S.cards.find((x) => x.code === today.code);
      if (c) {
        $('#todayEmoji').textContent = c.emoji;
        $('#todayEmoji').setAttribute('style', emojiStyle(c));
        $('#todayTitle').textContent = '今天的卡：' + c.emotion;
        const go = () => nav('#/reveal/' + c.code);
        $('#todayCard').addEventListener('click', go);
        $('#todayCard').addEventListener('keydown', (e) => { if (e.key === 'Enter') go(); });
      }
    }
  };

  async function doDraw(label) {
    if (S.busy) return;
    const box = $('#boxBtn');
    if (!box) return;
    S.busy = true;
    box.classList.add('shaking');
    $('#boxHint').textContent = '正在摇一摇…';
    try {
      const data = await api('/api/draw', { method: 'POST', body: { label: label || '' } });
      S.card = data.card;
      box.classList.remove('shaking');
      box.classList.add('opening');
      setTimeout(() => {
        S.busy = false;
        nav('#/reveal/' + data.card.code);
      }, 560);
    } catch (e) {
      S.busy = false;
      box.classList.remove('shaking');
      $('#boxHint').textContent = '点一下，拆开今天';
      toast(e.message || '抽卡失败，再试一次');
    }
  }

  /* ------------------------------------------------------------------ */
  /* 视图：开卡 + 记录                                                   */
  /* ------------------------------------------------------------------ */
  routes.reveal = async function (root, r) {
    let card = S.card && S.card.code === r.arg ? S.card : S.cards.find((c) => c.code === r.arg);
    if (!card) {
      try {
        const data = await api('/api/card/' + encodeURIComponent(r.arg || 'A'));
        card = data.card;
        S.card = card;
      } catch (e) {
        root.innerHTML = `<div class="empty"><div class="e-ico">🃏</div><h3>没有找到这张卡</h3><p>它可能已经回到盒子里了</p><a class="btn btn-soft" href="#/">去拆一个</a></div>`;
        return;
      }
    }
    S.analysis = null;
    S.recordId = null;
    applyEmotion(card);

    root.innerHTML = `
      <div class="flip-stage">
        <div class="flip-inner" id="flip">
          <div class="flip-face flip-front">
            <div class="card-cover">
              <span class="cover-seal">EMOTION BLIND BOX</span>
              <span class="cover-title">情 绪 盲 盒</span>
              <span class="cover-sub">拆开之前，先允许自己不知道</span>
              <span class="cover-num">NO. ${esc(card.code)}</span>
            </div>
          </div>
          <div class="flip-face flip-back">
            <div class="emotion-card" style="--card-color:${card.color};--card-soft:${card.color_soft}">
              <div class="ec-top">
                <span class="ec-code">NO. ${esc(card.code)} / ${esc(card.label.toUpperCase())}</span>
                <span class="ec-rarity">${card.rarity === 'hidden' ? '✦ 隐藏款' : '今日卡'}</span>
              </div>
              <div class="ec-illust-wrap">
                <img class="ec-illust" src="/assets/emotion/${esc(card.code)}.png"
                     alt="${esc(card.emotion)}" loading="lazy"
                     onerror="this.style.display='none';this.nextElementSibling.style.display='block'">
                <div class="ec-emoji ec-emoji-fallback" style="display:none">${card.emoji}</div>
              </div>
              <div class="ec-emotion">${esc(card.emotion)}</div>
              <p class="ec-tagline">${esc(card.tagline)}</p>
              <div class="ec-meta">
                <div class="ec-row"><span class="k">身体</span><span class="v">${esc(card.body_cue)}</span></div>
                <div class="ec-row"><span class="k">微行动</span><span class="v">${esc(card.micro_action)}</span></div>
                <div class="ec-row"><span class="k">小物</span><span class="v">${esc(card.physical_item)}</span></div>
              </div>
              <div class="ec-foot">
                <div>
                  <div class="fp">扫码把这张卡带回手机</div>
                  <div class="fp" style="margin-top:2px">情绪盲盒 · 湘潭理工学院</div>
                </div>
                <div class="ec-qr" data-qr="${esc(card.code)}"></div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div class="reveal-actions">
        <button class="btn btn-ghost" id="btnFlip">翻回去</button>
        <button class="btn btn-primary" id="btnFeel">说说此刻的感受</button>
      </div>

      <div id="checkinSlot"></div>

      <div class="section-title"><h2>把它拆得更开一点</h2></div>
      <div class="card panel" style="margin-top:0">
        <div class="ec-row"><span class="k" style="width:52px">呼吸</span>
          <span class="v">跟着圆环做 ${card.breath.rounds} 轮 ${card.breath.inhale}-${card.breath.hold}-${card.breath.exhale} 呼吸，先让身体慢下来。</span></div>
        <div class="ec-row" style="margin-top:10px"><span class="k" style="width:52px">聊一聊</span>
          <span class="v">不想一个人消化？点下面的按钮，我陪你慢慢说。</span></div>
        <div style="display:flex;gap:9px;margin-top:14px">
          <button class="btn btn-soft btn-sm" id="btnBreath" style="flex:1">开始呼吸引导</button>
          <button class="btn btn-soft btn-sm" id="btnChat" style="flex:1">和小盒聊聊</button>
        </div>
      </div>
      <p class="tiny" style="text-align:center;margin-top:16px">抽到「${esc(card.emotion)}」不代表你被定义了，它只描述此刻。</p>
    `;

    // 截图/演示模式：?shot=1 时直接呈现卡牌正面，避免 CSS 过渡在截图中处于中间态
    const instant = new URLSearchParams(location.search).get('shot') === '1';
    if (instant) $('#flip').classList.add('instant');
    setTimeout(() => $('#flip').classList.add('flipped'), instant ? 30 : 380);
    $('#btnFlip').addEventListener('click', () => $('#flip').classList.toggle('flipped'));
    $('#btnFeel').addEventListener('click', () => openCheckin(card));
    $('#btnBreath').addEventListener('click', () => startBreathing(card));
    $('#btnChat').addEventListener('click', () => {
      S.chatCard = card;
      S.chat = [];
      nav('#/chat/' + card.code);
    });

    // 卡面右下角：一枚手绘小印章（预告不做实物后，二维码不再承载功能）
    $$('[data-qr]').forEach((el) => {
      el.innerHTML = '<span class="ec-stamp">存下这张卡</span>';
    });
  };

  function openCheckin(card) {
    const slot = $('#checkinSlot');
    if (slot.dataset.open === '1') { slot.scrollIntoView({ behavior: 'smooth', block: 'center' }); return; }
    slot.dataset.open = '1';
    slot.innerHTML = `
      <div class="card panel">
        <h3>此刻，你感觉怎么样？</h3>
        <p class="sub">不用组织语言，写几个字就行。你说的只用于这次回应。</p>
        <textarea class="input" id="feelInput" rows="3" maxlength="500"
          placeholder="比如：明天要交论文，但我一个字都写不出来，越想越慌…"></textarea>
        <div class="input-meta"><span id="feelCount">0 / 500</span><span>Enter 发送 · Shift+Enter 换行</span></div>
        <div class="quick-sentences">
          <button class="chip" data-fill="脑子很乱，停不下来">脑子很乱</button>
          <button class="chip" data-fill="很累，什么都不想做">很累，不想动</button>
          <button class="chip" data-fill="不知道自己在干什么">不知道在干什么</button>
          <button class="chip" data-fill="有点想哭，但说不清为什么">想哭，说不清</button>
        </div>
        <button class="btn btn-primary btn-block" id="btnSubmitFeel" style="margin-top:14px">让小盒听听</button>
      </div>
      <div id="aiSlot"></div>`;

    const ta = $('#feelInput');
    const cnt = $('#feelCount');
    ta.addEventListener('input', () => { cnt.textContent = ta.value.length + ' / 500'; });
    ta.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submitFeel(card); }
    });
    $$('[data-fill]', slot).forEach((b) => b.addEventListener('click', () => {
      ta.value = b.dataset.fill; cnt.textContent = ta.value.length + ' / 500'; ta.focus();
    }));
    $('#btnSubmitFeel').addEventListener('click', () => submitFeel(card));
    setTimeout(() => ta.focus(), 120);
  }

  async function submitFeel(card) {
    const ta = $('#feelInput');
    const text = (ta.value || '').trim();
    if (!text) { toast('写一句吧，哪怕只有几个字'); ta.focus(); return; }
    const slot = $('#aiSlot');
    slot.innerHTML = `<div class="ai-reply"><div class="ai-avatar">小</div>
      <div class="ai-bubble"><div class="ai-typing"><i></i><i></i><i></i></div>
      <p class="tiny" style="margin-top:6px" id="aiStatus">小盒在听…</p></div></div>`;
    const btn = $('#btnSubmitFeel');
    btn.disabled = true;

    try {
      const data = await api('/api/checkin', {
        method: 'POST',
        body: { text: text, card_code: card.code, source: 'box' },
        timeout: 30000,
      });
      S.analysis = data.analysis;
      S.recordId = data.record_id;
      renderAnalysis(data.analysis);
      $('#checkinSlot').dataset.open = '0';
      $('#checkinSlot').innerHTML = '';
      const rec = $('#analysisCard');
      if (rec) rec.scrollIntoView({ behavior: 'smooth', block: 'center' });
    } catch (e) {
      slot.innerHTML = `<div class="card panel" style="margin-top:14px">
        <p>刚才没接住，可能是网络问题。你的话还在，再试一次就好。</p>
        <p class="tiny" style="margin-top:6px;color:#C0564B">${esc(e.message)}</p></div>`;
      btn.disabled = false;
    }
  }

  function renderAnalysis(a) {
    const card = S.card || {};
    const risk = a.risk || {};
    const riskBanner = safetyBlock(risk);
    const isSafety = risk.level >= 2;
    const html = `
      <div id="analysisCard" class="ai-reply" style="margin-top:18px">
        <div class="ai-avatar">小</div>
        <div class="ai-bubble">
          <div class="ai-label">小盒 · ${isSafety ? '安全优先' : '听见你了'}
            ${a.degraded ? '<span class="tag warn" style="margin-left:4px">离线模式</span>' : ''}</div>
          ${a.validation.split('\n\n').map((p) => `<p>${nl2br(p)}</p>`).join('')}
          <div class="ai-meta">
            <span class="tag">${esc(a.emotion)}</span>
            <span class="tag">强度 ${a.intensity}/5</span>
            ${(a.keywords || []).slice(0, 3).map((k) => `<span class="tag">${esc(k)}</span>`).join('')}
            <span class="tag">${a.provider === 'deepseek' ? 'DeepSeek 实时生成' : (a.provider === 'safety' ? '安全兜底' : '规则引擎')}</span>
          </div>
        </div>
      </div>
      ${riskBanner}
      ${a.reframe ? `<div class="action-box" style="margin-top:12px">
        <span class="ab-ico">🔄</span>
        <div><b>换个角度</b><p>${nl2br(a.reframe)}</p></div></div>` : ''}
      ${a.action ? `<div class="action-box">
        <span class="ab-ico">🫱</span>
        <div><b>现在就能做</b><p>${nl2br(a.action)}</p></div></div>` : ''}
      ${a.question ? `<div class="action-box" style="background:var(--primary-soft);border-color:transparent">
        <span class="ab-ico" style="background:#fff">💬</span>
        <div><b>如果愿意，可以接着说</b><p>${esc(a.question)}</p></div></div>` : ''}
      ${!isSafety ? `<div class="reveal-actions" style="margin-top:14px">
        <button class="btn btn-ghost" id="btnBreath2">做个呼吸</button>
        <button class="btn btn-primary" id="btnChat2">继续聊聊</button>
      </div>` : ''}
    `;
    const slot = document.createElement('div');
    slot.innerHTML = html;
    const target = $('#main');
    const after = target.querySelector('.section-title');
    if (after) after.parentNode.insertBefore(slot, after);
    else target.appendChild(slot);

    if ($('#btnBreath2')) $('#btnBreath2').addEventListener('click', () => startBreathing(S.card));
    if ($('#btnChat2')) $('#btnChat2').addEventListener('click', () => {
      S.chatCard = S.card; S.chat = []; nav('#/chat/' + (S.card ? S.card.code : 'A'));
    });
  }

  /* ------------------------------------------------------------------ */
  /* 呼吸引导                                                            */
  /* ------------------------------------------------------------------ */
  function startBreathing(card) {
    const b = (card && card.breath) || { inhale: 4, hold: 4, exhale: 6, rounds: 3, guide: '跟着圆环呼吸。' };
    openSheet('先停 30 秒', `
      <div class="breathe">
        <div class="breathe-orb" id="orb"><div style="text-align:center">
          <div class="breathe-text" id="bText">准备</div>
          <div class="breathe-count" id="bCount"></div>
        </div></div>
        <div class="breathe-rounds" id="bRounds">${Array.from({ length: b.rounds }).map(() => '<i></i>').join('')}</div>
        <p class="breathe-guide">${esc(b.guide)}</p>
        <button class="btn btn-ghost btn-sm" id="bStop" style="margin-top:14px">结束</button>
      </div>`);
    const orb = $('#orb'), txt = $('#bText'), cnt = $('#bCount'), roundsEl = $('#bRounds');
    let stopped = false, round = 0;

    const wait = (ms) => new Promise((res) => setTimeout(res, ms));
    const phase = async (name, secs, cls) => {
      if (stopped) throw new Error('stop');
      txt.textContent = name;
      orb.className = 'breathe-orb ' + cls;
      for (let i = secs; i > 0; i--) {
        if (stopped) throw new Error('stop');
        cnt.textContent = i + ' 秒';
        await wait(1000);
      }
    };

    (async () => {
      try {
        for (round = 0; round < b.rounds; round++) {
          await phase('吸气', b.inhale, 'inhale');
          await phase('屏住', b.hold, '');
          await phase('呼气', b.exhale, 'exhale');
          const dots = $$('i', roundsEl);
          if (dots[round]) dots[round].classList.add('done');
        }
        txt.textContent = '好了';
        cnt.textContent = '把这份松，带回去';
        orb.className = 'breathe-orb';
        if (S.recordId) api('/api/feedback', { method: 'POST', body: { score: 5, comment: '完成呼吸引导' } }).catch(() => {});
      } catch (e) { /* 手动结束 */ }
    })();

    $('#bStop').addEventListener('click', () => { stopped = true; closeSheet(); });
  }

  /* ------------------------------------------------------------------ */
  /* 视图：对话                                                          */
  /* ------------------------------------------------------------------ */
  routes.chat = async function (root, r) {
    const card = S.cards.find((c) => c.code === r.arg) || S.chatCard || null;
    S.chatCard = card;
    if (!S.chat || !S.chat.length) {
      S.chat = [{
        role: 'ai',
        text: `我是小盒。${card ? '你抽到的是「' + card.emotion + '」。' : ''}这里不用讲得很有条理，想到什么说什么就好。`,
      }];
    }
    renderChat(root, card);
  };

  function renderChat(root, card) {
    $('#main').classList.add('chat-mode');
    // 截图/演示：?shot=1 时预置一段多轮对话，便于展示真实使用形态
    if (new URLSearchParams(location.search).get('shot') === '1' && S.chat.length <= 1) {
      S.chat.push({ role: 'me', text: '连续三天赶作业，眼睛都是酸的，回宿舍只想躺着，但一躺下又觉得自己在浪费时间。' });
      S.chat.push({
        role: 'ai',
        text: '「一躺下又觉得自己在浪费时间」——这句话里有两种累叠在一起：身体的累，和"不该休息"的愧疚。\n\n你不是懒，你是真的耗太多了。休息不是完成任务后的奖励，它是继续生活的必要成本。',
        question: '如果今晚只允许自己休息 20 分钟，你最想做的是什么？',
      });
      S.chat.push({ role: 'me', text: '可能就是什么都不做，躺着听会儿歌。' });
      S.chat.push({
        role: 'ai',
        text: '那就把"什么都不做"当成今晚的一项正式安排，而不是偷懒。\n\n设一个 20 分钟的闹钟，戴上耳机，躺着就好。闹钟响了以后，你再决定要不要起来——通常那时候，身体会自己告诉你答案。',
        question: '',
      });
    }
    const log = S.chat.map((m) => m.role === 'me'
      ? `<div class="msg me"><div class="m-avatar">我</div><div class="bubble">${nl2br(m.text)}</div></div>`
      : `<div class="msg ai"><div class="m-avatar">小</div><div class="bubble">${nl2br(m.text)}${m.question ? `<div class="q">${esc(m.question)}</div>` : ''}
         ${m.risk && m.risk.level >= 2 ? safetyBlock(m.risk) : ''}</div></div>`).join('');

    root.innerHTML = `
      <div class="chat-head">
        <button class="back" id="chatBack" aria-label="返回">←</button>
        <div class="ch-t"><b>小盒</b><span>${card ? '正在聊：' + esc(card.emotion) : '情绪陪伴'}</span></div>
        <button class="icon-btn" id="chatSafety" aria-label="心理援助资源">🫂</button>
      </div>
      <div class="chat-log" id="chatLog">${log}</div>
      <div class="chat-input-wrap">
        <div class="chat-input">
          <textarea id="chatInput" rows="1" maxlength="500" placeholder="想到什么就说什么…"></textarea>
          <button class="send" id="chatSend" aria-label="发送">
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 12 20 4l-6 16-3-7-7-1z"/></svg>
          </button>
        </div>
        <p class="tiny" style="text-align:center;margin-top:7px">小盒不是心理医生，不能替代专业帮助</p>
      </div>`;

    const input = $('#chatInput');
    const send = $('#chatSend');
    const logEl = $('#chatLog');
    // 输入条挂到 .app 直属的 overlay 上：避免被 .view 的动画 transform 影响 fixed 定位
    const wrap = $('.chat-input-wrap');
    if (wrap) $('#overlay').appendChild(wrap);
    const scroll = () => { logEl.scrollIntoView({ block: 'end' }); window.scrollTo({ top: document.body.scrollHeight, behavior: 'smooth' }); };
    scroll();

    input.addEventListener('input', () => {
      input.style.height = 'auto';
      input.style.height = Math.min(input.scrollHeight, 110) + 'px';
    });
    input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendMsg(); }
    });
    send.addEventListener('click', sendMsg);
    $('#chatBack').addEventListener('click', () => history.length > 1 ? history.back() : nav('#/'));
    $('#chatSafety').addEventListener('click', showHelp);

    async function sendMsg() {
      const text = (input.value || '').trim();
      if (!text) return;
      input.value = ''; input.style.height = 'auto';
      S.chat.push({ role: 'me', text: text });
      logEl.insertAdjacentHTML('beforeend', `<div class="msg me"><div class="m-avatar">我</div><div class="bubble">${nl2br(text)}</div></div>`);
      const typing = document.createElement('div');
      typing.className = 'msg ai';
      typing.innerHTML = `<div class="m-avatar">小</div><div class="bubble"><div class="ai-typing"><i></i><i></i><i></i></div></div>`;
      logEl.appendChild(typing);
      scroll();
      send.disabled = true;

      try {
        const history = S.chat.slice(-8).map((m) => ({ role: m.role === 'me' ? 'user' : 'assistant', content: m.text }));
        const data = await api('/api/chat', {
          method: 'POST',
          body: { text: text, card_code: card ? card.code : '', record_id: S.recordId || null },
          timeout: 30000,
        });
        const rp = data.reply;
        S.chat.push({ role: 'ai', text: rp.text, question: rp.question, risk: rp.risk });
        typing.remove();
        logEl.insertAdjacentHTML('beforeend', `<div class="msg ai"><div class="m-avatar">小</div><div class="bubble">${nl2br(rp.text)}${rp.question ? `<div class="q">${esc(rp.question)}</div>` : ''}${rp.risk && rp.risk.level >= 2 ? safetyBlock(rp.risk) : ''}</div></div>`);
      } catch (e) {
        typing.remove();
        toast(e.message || '没发送成功');
      } finally {
        send.disabled = false;
        scroll();
        input.focus();
      }
    }
  }

  /* ------------------------------------------------------------------ */
  /* 视图：情绪档案                                                      */
  /* ------------------------------------------------------------------ */
  routes.archive = async function (root) {
    root.innerHTML = `
      <div class="section-title" style="margin-top:8px"><h2>情绪档案</h2>
        <span>只属于你，别人看不到</span></div>
      <div class="stat-grid">
        <div class="stat"><b id="stTotal">–</b><span>累计记录</span></div>
        <div class="stat"><b id="stDays">–</b><span>记录天数</span></div>
        <div class="stat"><b id="stStreak">–</b><span>连续天数</span></div>
      </div>

      <div class="card chart-card">
        <div class="chart-head"><h3>最近 7 天的情绪强度</h3>
          <div class="chips" style="gap:5px">
            <button class="chip btn-sm" data-days="7" style="padding:4px 10px;font-size:11.5px">7 天</button>
            <button class="chip btn-sm" data-days="30" style="padding:4px 10px;font-size:11.5px">30 天</button>
          </div>
        </div>
        <div class="bars" id="bars"><p class="muted">还没有数据</p></div>
        <p class="tiny" style="margin-top:4px">柱子越高表示当时的情绪强度越大，不是"越差"。</p>
      </div>

      <div class="card chart-card">
        <div class="chart-head"><h3>这周最常出现的情绪</h3></div>
        <div class="dist-list" id="dist"><p class="muted">还没有数据</p></div>
      </div>

      <div class="card chart-card">
        <div class="chart-head"><h3>小盒的观察</h3><span class="tiny" id="reportProvider"></span></div>
        <p id="reportText" style="font-size:13.5px;line-height:1.8;color:var(--ink-2)">正在整理…</p>
        <div class="action-box" id="reportSug" style="display:none">
          <span class="ab-ico">🌱</span><div><b>可以试试</b><p id="reportSugText"></p></div>
        </div>
      </div>

      <div class="section-title"><h2>最近的记录</h2><span id="recCount"></span></div>
      <div class="chips" id="filterChips" style="margin-bottom:12px">
        <button class="chip on" data-filter="">全部</button>
        ${['anxious', 'low', 'tired', 'angry', 'lost', 'calm', 'blur'].map((l) => {
          const c = (S.cards.find((x) => x.label === l) || {});
          return `<button class="chip" data-filter="${l}">${c.emoji || ''} ${c.emotion || l}</button>`;
        }).join('')}
      </div>
      <div class="record-list" id="recList"><p class="muted">加载中…</p></div>
    `;

    const load = async (days) => {
      S.archive.days = days;
      $$('[data-days]').forEach((b) => b.classList.toggle('on', Number(b.dataset.days) === days));
      try {
        const data = await api('/api/stats/weekly?days=' + days);
        S.archive.stats = data.stats;
        S.archive.report = data.report;
        renderStats(data.stats, data.report);
      } catch (e) { toast(e.message); }
    };

    const loadRecords = async (label) => {
      S.archive.filter = label;
      try {
        const data = await api('/api/records?limit=30' + (label ? '&label=' + label : ''));
        S.archive.records = data.records;
        renderRecords(data.records);
      } catch (e) { toast(e.message); }
    };

    $$('[data-days]').forEach((b) => b.addEventListener('click', () => load(Number(b.dataset.days))));
    $$('[data-filter]').forEach((b) => b.addEventListener('click', () => {
      $$('[data-filter]').forEach((x) => x.classList.remove('on'));
      b.classList.add('on');
      loadRecords(b.dataset.filter);
    }));

    load(7);
    loadRecords('');
  };

  function renderStats(st, report) {
    $('#stTotal').textContent = st.total || 0;
    $('#stDays').textContent = st.daily.filter((d) => d.count > 0).length;
    $('#stStreak').textContent = st.streak || 0;

    const max = Math.max(5, ...st.daily.map((d) => d.avg || 0));
    $('#bars').innerHTML = st.daily.map((d) => {
      const h = Math.max(4, Math.round((d.avg / max) * 100));
      const dt = new Date(d.date + 'T00:00:00');
      return `<div class="bar" title="${d.date} 强度 ${d.avg || 0}">
        <i style="height:${d.count ? h : 3}%;${d.count ? '' : 'background:#E8E4DC'}"></i>
        <em>${weekName[dt.getDay()]}</em></div>`;
    }).join('');

    if (!st.distribution.length) {
      $('#dist').innerHTML = '<p class="muted">这周还没有记录。下一次心里有波动时，来拆一个盲盒。</p>';
    } else {
      $('#dist').innerHTML = st.distribution.map((d) => {
        const c = S.cards.find((x) => x.label === d.label) || { color: '#7C6CF0', emoji: '🎁' };
        return `<div class="dist-row"><span class="dn">${c.emoji} ${esc(d.emotion)}</span>
          <span class="dt"><i style="width:${d.pct}%;background:${c.color}"></i></span>
          <span class="dc">${d.count}</span></div>`;
      }).join('');
    }

    if (report) {
      $('#reportText').textContent = report.summary;
      $('#reportProvider').textContent = report.provider === 'deepseek' ? 'DeepSeek 生成' : '规则引擎';
      if (report.suggestion) {
        $('#reportSug').style.display = 'flex';
        $('#reportSugText').textContent = report.suggestion;
      }
    }
  }

  function renderRecords(rows) {
    const el = $('#recList');
    $('#recCount').textContent = rows.length ? rows.length + ' 条' : '';
    if (!rows.length) {
      el.innerHTML = `<div class="empty"><div class="e-ico">🗒️</div><h3>还没有记录</h3>
        <p>记录不是为了监督你，是为了让你看见自己的变化。</p>
        <a class="btn btn-soft" href="#/">去拆第一个盲盒</a></div>`;
      return;
    }
    el.innerHTML = rows.map((r) => {
      const c = S.cards.find((x) => x.code === r.card_code || x.label === r.label) || { color: '#7C6CF0', color_soft: '#EFECFE', emoji: '🎁' };
      return `<div class="record" data-id="${r.id}">
        <div class="r-emoji" style="${emojiStyle(c)}">${c.emoji}</div>
        <div class="r-main">
          <div class="r-top"><b>${esc(r.emotion)}</b>${intensityDots(r.intensity, c.color)}<time>${fmtTime(r.created_at)}</time></div>
          <p class="r-text">${esc(r.content)}</p>
        </div>
      </div>`;
    }).join('');
    $$('.record', el).forEach((n) => n.addEventListener('click', () => {
      const rec = S.archive.records.find((x) => String(x.id) === n.dataset.id);
      if (rec) showRecord(rec);
    }));
  }

  function showRecord(r) {
    const c = S.cards.find((x) => x.code === r.card_code) || {};
    openSheet('那一次 · ' + fmtTime(r.created_at), `
      <div class="ai-reply" style="margin-top:0">
        <div class="ai-avatar" style="${emojiStyle(c)};background:${c.color_soft};color:${c.color}">${c.emoji || '🎁'}</div>
        <div class="ai-bubble">
          <div class="ai-label">${esc(r.emotion)} · 强度 ${r.intensity}/5</div>
          <p>${nl2br(r.content)}</p>
        </div>
      </div>
      ${r.ai_validation ? `<div class="action-box" style="margin-top:12px"><span class="ab-ico">🫧</span>
        <div><b>当时小盒说</b><p>${nl2br(r.ai_validation)}</p></div></div>` : ''}
      ${r.ai_action ? `<div class="action-box"><span class="ab-ico">🫱</span>
        <div><b>当时的小行动</b><p>${nl2br(r.ai_action)}</p></div></div>` : ''}
      <p class="tiny" style="margin-top:14px">内容仅存储在本机数据库中，可在「我的」里一键删除。</p>`);
  }

  /* ------------------------------------------------------------------ */
  /* 视图：我的                                                          */
  /* ------------------------------------------------------------------ */
  routes.mine = async function (root) {
    const s = S.session || {};
    const st = (s.stats) || { total: 0, days: 0 };
    root.innerHTML = `
      <div class="profile-head">
        <div class="avatar-lg">🌱</div>
        <div class="ph-main">
          <b id="nickText">${esc(s.nickname || '匿名的你')}</b>
          <span>已记录 ${st.total || 0} 次 · ${st.days || 0} 天</span>
        </div>
        <button class="icon-btn" id="btnNick" aria-label="修改昵称">✎</button>
      </div>

      <div class="section-title"><h2>数据与隐私</h2></div>
      <div class="setting-list">
        <button class="setting" id="btnExport">
          <span class="s-ico">⬇️</span>
          <span class="s-main"><b>导出我的数据</b><span>下载 JSON 文件，随时带走</span></span>
          <span class="s-arrow">›</span>
        </button>
        <button class="setting" id="btnHowData">
          <span class="s-ico">🔒</span>
          <span class="s-main"><b>我们怎么处理你的话</b><span>匿名、最小化、可删除</span></span>
          <span class="s-arrow">›</span>
        </button>
        <button class="setting danger" id="btnDelete">
          <span class="s-ico">🗑️</span>
          <span class="s-main"><b>删除全部记录</b><span>不可恢复，请谨慎操作</span></span>
          <span class="s-arrow">›</span>
        </button>
      </div>

      <div class="section-title"><h2>关于这个作品</h2></div>
      <div class="setting-list">
        <button class="setting" id="btnAbout">
          <span class="s-ico">🎁</span>
          <span class="s-main"><b>情绪盲盒是什么</b><span>面向大学生的数字情绪自助应用</span></span>
          <span class="s-arrow">›</span>
        </button>
        <button class="setting" id="btnTools">
          <span class="s-ico">🤖</span>
          <span class="s-main"><b>AI 工具使用说明</b><span>用了什么、用在哪一步</span></span>
          <span class="s-arrow">›</span>
        </button>
        <button class="setting" id="btnHelp2">
          <span class="s-ico">🫂</span>
          <span class="s-main"><b>需要帮助</b><span>心理援助热线与校内资源</span></span>
          <span class="s-arrow">›</span>
        </button>
      </div>

      <div class="card panel" style="margin-top:16px">
        <div class="ec-row"><span class="k" style="width:56px">AI 通道</span>
          <span class="v" id="aiInfo">读取中…</span></div>
        <div class="ec-row" style="margin-top:8px"><span class="k" style="width:56px">数据存储</span>
          <span class="v">本机 SQLite；不采集姓名、学号、手机号、位置</span></div>
        <div class="ec-row" style="margin-top:8px"><span class="k" style="width:56px">版本</span>
          <span class="v" id="verInfo">v1.0.0</span></div>
      </div>

      <div class="disclaimer">
        <b>重要说明：</b>「情绪盲盒」是面向大学生的情绪自助与陪伴工具，不是医疗器械，不提供心理诊断或治疗。
        如果你持续感到痛苦、影响到睡眠与日常生活，请及时联系学校心理健康教育中心或专业机构。
        紧急情况请拨打 <a href="tel:110" style="color:#B04A40;font-weight:600">110</a> /
        <a href="tel:120" style="color:#B04A40;font-weight:600">120</a>。
      </div>
      <p class="tiny" style="text-align:center;margin-top:18px">湘潭理工学院 · 计算机学院 · 「AI 想 AI 创」参赛作品</p>
    `;

    fetch('/api/health').then((r) => r.json()).then((d) => {
      $('#aiInfo').textContent = d.ai.online
        ? `DeepSeek（${d.ai.model}）· 在线实时生成`
        : '离线规则引擎（未配置 Key，功能完整、体验降级）';
      $('#verInfo').textContent = 'v' + d.version;
    }).catch(() => {});

    $('#btnNick').addEventListener('click', editNickname);
    $('#btnExport').addEventListener('click', () => { location.href = '/api/export'; });
    $('#btnDelete').addEventListener('click', confirmDelete);
    $('#btnHowData').addEventListener('click', showPrivacy);
    $('#btnAbout').addEventListener('click', showAbout);
    $('#btnTools').addEventListener('click', showTools);
    $('#btnHelp2').addEventListener('click', showHelp);
  };

  function editNickname() {
    openSheet('给自己起个名字', `
      <p class="muted" style="margin-bottom:12px">只是显示用，不需要真实姓名。</p>
      <input class="input" id="nickInput" maxlength="20" placeholder="比如：小满" value="${esc((S.session && S.session.nickname) || '')}">
      <button class="btn btn-primary btn-block" id="nickSave" style="margin-top:14px">保存</button>`);
    $('#nickSave').addEventListener('click', async () => {
      const v = ($('#nickInput').value || '').trim();
      try {
        await api('/api/nickname', { method: 'POST', body: { nickname: v } });
        S.session.nickname = v;
        $('#nickText').textContent = v || '匿名的你';
        closeSheet();
        toast('已保存');
      } catch (e) { toast(e.message); }
    });
  }

  function confirmDelete() {
    openSheet('确定要删除全部记录吗？', `
      <p>这会永久删除你在本机的全部情绪记录与对话，<b>无法恢复</b>。</p>
      <p class="muted" style="margin-top:8px">如果你只是不想看到某些记录，也可以先导出备份。</p>
      <div style="display:flex;gap:10px;margin-top:18px">
        <button class="btn btn-ghost" id="delCancel" style="flex:1">再想想</button>
        <button class="btn btn-primary" id="delOk" style="flex:1;background:#C0564B;box-shadow:none">确认删除</button>
      </div>`);
    $('#delCancel').addEventListener('click', closeSheet);
    $('#delOk').addEventListener('click', async () => {
      try {
        await api('/api/delete', { method: 'POST' });
        S.session = await api('/api/session', { method: 'POST' });
        closeSheet();
        toast('已删除，我们也重新认识一下');
        nav('#/');
      } catch (e) { toast(e.message); }
    });
  }

  function showPrivacy() {
    openSheet('我们怎么处理你的话', `
      <p><b>1. 匿名。</b>不要求登录，不采集姓名、学号、手机号、位置。系统只用一个随机字符串识别"同一个浏览器"。</p>
      <p style="margin-top:10px"><b>2. 最小化。</b>只保存你主动写下的情绪文字、抽到的卡、AI 的回应，以及时间。</p>
      <p style="margin-top:10px"><b>3. 高风险内容不落库。</b>如果检测到自伤/自杀风险，只记录"发生过一次高风险对话"，不保存原文。</p>
      <p style="margin-top:10px"><b>4. 可带走、可删除。</b>「导出我的数据」下载 JSON；「删除全部记录」立即清除。</p>
      <p style="margin-top:10px"><b>5. 不训练模型。</b>你的内容仅用于当次生成，不用于训练。</p>
      <p class="tiny" style="margin-top:14px">技术实现：SQLite 本地存储 + HttpOnly Cookie 会话；传输层可一键切换 HTTPS。</p>`);
  }

  function showAbout() {
    openSheet('情绪盲盒是什么', `
      <p>一款面向大学生的数字情绪自助应用：六张情绪卡对应六种常见状态。抽一张卡、说一句话，AI 会听你说、给你一个 30 秒的小行动，并把这次情绪记进你的私人档案。</p>
      <p style="margin-top:10px"><b>它解决什么：</b>大学生"想说但说不出口、想求助但不知道找谁"的那几分钟。</p>
      <p style="margin-top:10px"><b>它不做什么：</b>不诊断、不治疗、不评判、不替代专业帮助。</p>
      <p style="margin-top:10px"><b>技术：</b>Python 标准库 HTTP 服务 + SQLite + 原生 JS；DeepSeek 负责情绪识别与回应生成，规则引擎负责断网兜底与安全分级。</p>`);
  }

  function showTools() {
    openSheet('AI 工具使用说明', `
      <p><b>DeepSeek（深度求索）</b>：用于①情绪识别与结构化标注；②共情回应与微行动生成；③多轮陪伴对话；④周报文字总结。</p>
      <p style="margin-top:10px"><b>调用方式：</b>服务端调用 <code>chat/completions</code>，开启 JSON Output，<code>thinking: disabled</code>，温度 0.85，单次 max_tokens ≤ 700。</p>
      <p style="margin-top:10px"><b>人工把控：</b>系统提示词限定"不诊断、不说教、不承诺、不越界"；返回结果做字段白名单与长度校验，不合格自动降级到规则引擎；自伤/自杀风险不进入模型自由生成，直接返回经审校的安全话术。</p>
      <p style="margin-top:10px"><b>未使用</b>清单外的非自研 AI 工具；卡牌插画、界面、代码均为原创。</p>
      <p class="tiny" style="margin-top:14px">完整说明见提交材料《AI 工具使用说明文档》。</p>`);
  }

  function showHelp() {
    openSheet('你不需要一个人扛', `
      <div class="safety-banner" style="margin-top:0">
        <h4>🫂 如果现在很难受</h4>
        <p>请先联系一个真实的人：室友、朋友、家人、辅导员。如果情况紧急，请直接拨打 110 / 120。</p>
        <div class="hotlines">
          <div class="hotline"><div class="hl-l"><b>全国统一心理援助热线</b><small>24 小时</small></div><a href="tel:12356">12356</a></div>
          <div class="hotline"><div class="hl-l"><b>北京心理危机研究与干预中心</b><small>24 小时</small></div><a href="tel:01082951332">010-82951332</a></div>
          <div class="hotline"><div class="hl-l"><b>希望 24 热线</b><small>24 小时 · 按 1 转学生专线</small></div><a href="tel:4001619995">400-161-9995</a></div>
          <div class="hotline"><div class="hl-l"><b>学校心理健康教育中心</b><small>工作日可预约面对面咨询</small></div><a href="#/mine">校内</a></div>
        </div>
      </div>
      <p class="tiny" style="margin-top:12px">以上为公开信息，请以当地最新公布为准。情绪盲盒不是危机干预机构。</p>`);
  }

  /* ------------------------------------------------------------------ */
  /* Sheet                                                               */
  /* ------------------------------------------------------------------ */
  function openSheet(title, html) {
    $('#sheetTitle').textContent = title;
    $('#sheetBody').innerHTML = html;
    $('#sheet').hidden = false;
    document.body.style.overflow = 'hidden';
  }

  function closeSheet() {
    $('#sheet').hidden = true;
    document.body.style.overflow = '';
  }

  /* ------------------------------------------------------------------ */
  /* 启动                                                                */
  /* ------------------------------------------------------------------ */
  async function boot() {
    $('#sheet').addEventListener('click', (e) => {
      if (e.target.dataset.close || e.target.classList.contains('sheet-mask')) closeSheet();
    });
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeSheet(); });
    $('#btnHelp').addEventListener('click', showHelp);

    try {
      const data = await api('/api/session', { method: 'POST' });
      S.session = data.session;
      const cardsData = await api('/api/cards');
      S.cards = cardsData.cards;
    } catch (e) {
      toast('服务连接失败：' + e.message);
    }

    try {
      const h = await api('/api/health');
      const badge = $('#aiBadge');
      if (h.ai.online) {
        badge.querySelector('span').textContent = 'AI 在线';
        badge.classList.remove('offline');
      } else {
        badge.querySelector('span').textContent = '离线模式';
        badge.classList.add('offline');
        badge.title = '未配置 DeepSeek API Key，当前使用本地规则引擎';
      }
    } catch (e) { /* 忽略 */ }

    if (!localStorage.getItem('ebb_intro_seen')) {
      // 演示/截图模式：?skipintro=1 直接跳过引导
      if (new URLSearchParams(location.search).get('skipintro') === '1') {
        localStorage.setItem('ebb_intro_seen', '1');
      } else {
        $('#intro').hidden = false;
        $('#btnIntroStart').addEventListener('click', () => {
          localStorage.setItem('ebb_intro_seen', '1');
          $('#intro').hidden = true;
        });
      }
    }

    window.addEventListener('hashchange', render);
    render();
  }

  boot();
})();
