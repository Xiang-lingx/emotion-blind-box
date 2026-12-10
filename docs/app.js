/* 情绪解忧盒 · 纯前端静态版
 * 数据存 localStorage，AI 回应用内置语料库，不依赖任何后端。
 */
(function () {
  'use strict';

  const D = window.EBB_DATA;
  const CARDS = D.cards;
  const C = D.corpus;
  const STORE_KEY = 'ebb_static_v1';

  const EMOTION_KEY = { A: 'anxious', B: 'low', C: 'tired', D: 'angry', E: 'lost', F: 'calm', X: 'blur' };

  const S = {
    view: 'home',
    card: null,
    chat: [],
    records: loadRecords(),
  };

  /* ---------------- 存储 ---------------- */
  function loadRecords() {
    try { return JSON.parse(localStorage.getItem(STORE_KEY) || '[]'); } catch (e) { return []; }
  }
  function saveRecords() {
    try { localStorage.setItem(STORE_KEY, JSON.stringify(S.records.slice(0, 200))); } catch (e) {}
  }

  /* ---------------- 工具 ---------------- */
  const $ = (sel) => document.querySelector(sel);
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[c]));

  function setEmotion(card) {
    if (!card) { document.body.removeAttribute('data-emotion'); return; }
    document.body.dataset.emotion = EMOTION_KEY[card.code] || 'blur';
  }

  function nowText() {
    const d = new Date();
    const p = (n) => String(n).padStart(2, '0');
    return `${d.getMonth() + 1}月${d.getDate()}日 ${p(d.getHours())}:${p(d.getMinutes())}`;
  }

  /* ---------------- 抽卡 ---------------- */
  function drawCard() {
    if (Math.random() < 0.04) return CARDS.find((c) => c.code === 'X');
    const pool = CARDS.filter((c) => c.code !== 'X');
    return pool[Math.floor(Math.random() * pool.length)];
  }

  /* ---------------- 语料库回应 ---------------- */
  // 直接表达感受的词，优先级高于“作业/考试”这类压力源
  const STRONG = {
    tired: ['好累', '很累', '太累', '累死', '困', '疲惫', '撑不住', '没力气', '想睡'],
    low: ['难过', '想哭', '失落', '没意思', '孤独', '自卑'],
    angry: ['好烦', '很烦', '生气', '气死', '讨厌', '受不了', '委屈'],
    anxious: ['紧张', '心慌', '担心', '睡不着', '焦虑', '怕'],
    calm: ['还不错', '挺好', '挺好的', '开心', '平静', '舒服', '放松'],
    lost: ['迷茫', '不知道往哪', '不知道怎么办'],
  };

  function classify(text) {
    const t = text || '';
    // 1) 强信号：直接的情绪词
    for (const k of Object.keys(STRONG)) {
      if (STRONG[k].some((w) => t.indexOf(w) >= 0)) return k;
    }
    // 2) 弱信号：压力源关键词，按命中数
    let best = null, bestN = 0;
    Object.keys(C.keywords).forEach((k) => {
      const n = C.keywords[k].filter((w) => t.indexOf(w) >= 0).length;
      if (n > bestN) { bestN = n; best = k; }
    });
    return best || 'blur';
  }

  function pick(pool, used) {
    const fresh = pool.filter((x) => used.indexOf(x) < 0);
    const arr = fresh.length ? fresh : pool;
    return arr[Math.floor(Math.random() * arr.length)];
  }

  function respond(text, card) {
    const t = (text || '').trim();
    // 用户说的优先；判断不出情绪时，才用卡片兜底
    const detected = classify(t);
    const bucket = detected !== 'blur' ? detected : (card ? (card.label || 'blur') : 'blur');
    const used = S.chat.slice(-6).map((m) => m.text);

    if (/^(你好|hi|hello|在吗|嗨)/i.test(t)) {
      return { reply: '我在。今天想从哪儿说起都可以，不用组织语言。', question: '现在心里最占地方的那件事，是什么？' };
    }
    if (/(谢谢|感谢|辛苦了)/.test(t)) {
      return { reply: '不用谢。你能把这些说出来，本身就已经在照顾自己了。', question: '接下来想聊聊怎么让自己好受一点吗？' };
    }
    if (/(没用|没有用|不想聊|不想说)/.test(t)) {
      return { reply: '好，那我们先不聊。你可以就待在这儿，什么都不用做。', question: '' };
    }

    const line = pick(C.comfort[bucket] || C.comfort.blur, used);
    const q = pick(C.questions[bucket] || C.questions.blur, used);

    if (t.length <= 6) {
      return { reply: pick(C.openers, []) + line, question: q };
    }
    const snippet = t.split(/[，。！？,.!?；;]/)[0].slice(0, 18);
    const reflect = pick(C.reflect, []).replace('{s}', snippet);
    return { reply: reflect + '\n\n' + line, question: q };
  }

  /* ---------------- 视图 ---------------- */
  function render() {
    const main = $('#main');
    document.querySelectorAll('.tab').forEach((b) => {
      b.classList.toggle('active', b.dataset.tab === (S.view === 'archive' ? 'archive' : 'home'));
    });
    if (S.view === 'home') { setEmotion(null); main.innerHTML = homeHTML(); bindHome(); }
    else if (S.view === 'card') { setEmotion(S.card); main.innerHTML = cardHTML(); bindCard(); }
    else if (S.view === 'chat') { setEmotion(S.card); main.innerHTML = chatHTML(); bindChat(); }
    else if (S.view === 'archive') { setEmotion(null); main.innerHTML = archiveHTML(); bindArchive(); }
    window.scrollTo({ top: 0, behavior: 'auto' });
  }

  function homeHTML() {
    return `
      <section class="st-hero">
        <div class="hero-kicker"><i></i>数字情绪自助 · 抽一张卡</div>
        <h1 class="st-title">拆开情绪，<br>也拆开<em>被看见</em>的自己。</h1>
        <p class="st-sub">不必先想清楚该说什么。抽一张卡，把此刻交给我。</p>
      </section>

      <div class="st-boxstage">
        <div class="st-box" id="boxDraw" role="button" tabindex="0" aria-label="抽一张卡">
          <span class="st-box-lid"></span>
          <span class="st-box-body"><b>?</b></span>
          <span class="st-box-shadow"></span>
        </div>
        <p class="st-hint">点一下，拆开今天</p>
      </div>

      <div class="st-quick">
        <button class="chip" data-quick="A">🫧 有点焦虑</button>
        <button class="chip" data-quick="C">🪫 好累</button>
        <button class="chip" data-quick="E">🧭 有点迷茫</button>
        <button class="chip" data-quick="F">🌿 还不错</button>
      </div>

      <section class="st-about">
        <h2>为什么是盲盒</h2>
        <p>直接问「你怎么了」很难回答。抽一张卡，是把「说」变成一个动作——你只需要承认或否认。</p>
        <p>六张卡对应六种常见状态，每张有一句话、一个 30 秒能做完的小动作，和一个可以问自己的问题。</p>
      </section>
    `;
  }

  function cardHTML() {
    const c = S.card;
    return `
      <section class="st-cardwrap">
        <div class="st-card" style="--card-color:${c.color};--card-soft:${c.color_soft}">
          <span class="st-card-band"></span>
          <span class="ec-code">NO. ${esc(c.code)} / ${esc((c.label || '').toUpperCase())}</span>
          <div class="ec-illust-wrap">
            <img class="ec-illust" src="assets/emotion/${esc(c.code)}.png" alt="${esc(c.emotion)}"
                 onerror="this.style.display='none';this.nextElementSibling.style.display='block'">
            <div class="ec-emoji" style="display:none">${c.emoji}</div>
          </div>
          <h1 class="ec-emotion">${esc(c.emotion)}</h1>
          <p class="ec-tagline">${esc(c.tagline)}</p>

          <div class="ec-row"><span class="k">身体</span><span class="v">${esc(c.body_cue)}</span></div>
          <div class="ec-row"><span class="k">微行动</span><span class="v">${esc(c.micro_action)}</span></div>
          <div class="ec-row"><span class="k">小物</span><span class="v">${esc(c.physical_item)}</span></div>
        </div>

        <div class="st-actions">
          <button class="btn btn-soft" id="btnAgain">换一张</button>
          <button class="btn btn-primary" id="btnTalk">说说此刻的感受</button>
        </div>
      </section>
    `;
  }

  function chatHTML() {
    const c = S.card;
    const msgs = S.chat.length ? S.chat : [{
      role: 'ai',
      text: `我是小盒。你抽到的是「${c.emotion}」。这里不用讲得很有条理，想到什么说什么就好。`,
    }];
    return `
      <section class="st-chat">
        <div class="st-chat-head">
          <button class="st-back" id="btnBack">←</button>
          <div><b>小盒</b><span>正在聊：${esc(c.emotion)}</span></div>
        </div>
        <div class="st-msgs" id="msgs">
          ${msgs.map((m) => `
            <div class="msg ${m.role === 'me' ? 'me' : 'ai'}">
              <div class="bubble">${esc(m.text).replace(/\n/g, '<br>')}</div>
            </div>`).join('')}
        </div>
        <div class="st-input">
          <input id="ta" placeholder="想到什么就说什么…" autocomplete="off">
          <button id="btnSend" class="btn btn-primary">发送</button>
        </div>
        <p class="st-disclaim">小盒不是心理医生，不能替代专业帮助</p>
      </section>
    `;
  }

  function archiveHTML() {
    const rows = S.records;
    return `
      <section class="st-archive">
        <h2>情绪档案</h2>
        <p class="st-sub">只存在这台设备的浏览器里，不上传、不同步。</p>
        ${rows.length ? rows.map((r) => `
          <div class="st-record">
            <span class="st-rec-emoji" style="background:${r.color_soft};color:${r.color}">${r.emoji || '🎁'}</span>
            <div class="st-rec-body">
              <b>${esc(r.emotion)}</b>
              <span>${esc(r.text || '（只抽了卡，没说话）')}</span>
            </div>
            <time>${esc(r.time)}</time>
          </div>`).join('') : `<div class="st-empty"><div>🗂️</div><p>还没有记录。去拆一个吧。</p></div>`}
        ${rows.length ? '<button class="btn btn-soft st-clear" id="btnClear">清空记录</button>' : ''}
      </section>
    `;
  }

  /* ---------------- 事件 ---------------- */
  function bindHome() {
    const draw = () => { S.card = drawCard(); S.chat = []; S.view = 'card'; render(); };
    $('#boxDraw').addEventListener('click', draw);
    $('#boxDraw').addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') draw(); });
    document.querySelectorAll('[data-quick]').forEach((b) => {
      b.addEventListener('click', () => {
        S.card = CARDS.find((c) => c.code === b.dataset.quick) || drawCard();
        S.chat = []; S.view = 'card'; render();
      });
    });
  }

  function bindCard() {
    $('#btnAgain').addEventListener('click', () => { S.card = drawCard(); S.chat = []; render(); });
    $('#btnTalk').addEventListener('click', () => { S.view = 'chat'; render(); });
  }

  function bindChat() {
    const input = $('#ta');
    const send = () => {
      const text = input.value.trim();
      if (!text) return;
      S.chat.push({ role: 'me', text });
      const r = respond(text, S.card);
      S.chat.push({ role: 'ai', text: r.reply + (r.question ? '\n\n' + r.question : '') });
      S.records.unshift({
        emotion: S.card.emotion, color: S.card.color, color_soft: S.card.color_soft,
        emoji: S.card.emoji, text, time: nowText(),
      });
      saveRecords();
      S.view = 'chat';
      render();
      setTimeout(() => { const m = $('#msgs'); if (m) m.scrollTop = m.scrollHeight; }, 30);
    };
    $('#btnSend').addEventListener('click', send);
    input.addEventListener('keydown', (e) => { if (e.key === 'Enter') send(); });
    $('#btnBack').addEventListener('click', () => { S.view = 'card'; render(); });
    const m = $('#msgs'); if (m) m.scrollTop = m.scrollHeight;
  }

  function bindArchive() {
    const btn = $('#btnClear');
    if (btn) btn.addEventListener('click', () => {
      if (confirm('确定清空全部记录？')) { S.records = []; saveRecords(); render(); }
    });
  }

  document.querySelectorAll('.tab').forEach((b) => {
    b.addEventListener('click', () => {
      S.view = b.dataset.tab === 'archive' ? 'archive' : 'home';
      render();
    });
  });

  render();
})();
