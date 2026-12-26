/* =========================================================
 * script-src.js  ——  验证逻辑源码（可读版，仅供维护参考）
 * 实际部署的 script.js 是本文件经 javascript-obfuscator
 * 混淆后的产物。修改本文件后需重新运行 build.sh 生成 script.js
 * ========================================================= */
(function () {
  'use strict';

  /* ---------- 常量区 ---------- */
  // SHA-256("rqjh") 的十六进制摘要
  var HASH_A = '7f2163fd' + 'ba892b90' + 'd8926968' + '2ea6d0d5';
  var HASH_B = '1e492972' + 'dd327536' + 'beeb29ac' + '00c6b03c';
  var EXPECTED = HASH_A + HASH_B;

  var SESSION_KEY   = '__p__';
  var ATTEMPT_KEY   = '__a__';
  var LOCKOUT_KEY   = '__l__';
  var MAX_ATTEMPTS  = 5;      // 连续失败次数上限
  var LOCK_MS       = 60000;  // 触发上限后锁定 60 秒
  var AUTH_TTL_MS   = 2 * 60 * 60 * 1000; // 授权有效期 2 小时

  /* ---------- 工具函数 ---------- */
  function toHex(buf) {
    return Array.prototype.map
      .call(new Uint8Array(buf), function (b) {
        return ('00' + b.toString(16)).slice(-2);
      })
      .join('');
  }

  function now() { return Date.now(); }

  function getJSON(k) {
    try { return JSON.parse(sessionStorage.getItem(k)); } catch (e) { return null; }
  }
  function setJSON(k, v) {
    try { sessionStorage.setItem(k, JSON.stringify(v)); } catch (e) {}
  }

  /* ---------- 防绕过 1：直接访问 main.html 时拦截 ---------- */
  function guardMainPage() {
    if (!/main\.html/.test(location.pathname)) return;
    var s = getJSON(SESSION_KEY);
    var ok = !!(s && s.exp > now());
    if (!ok) location.replace('./');
  }

  /* ---------- 防绕过 2：入口页完整性自校验 ---------- *
   * 构建时生成独立的 fp.js（内容形如 window.__PAGE_FP__="<sha256>";），
   * 并在 index.html 的 <!--FP--> 插槽处注入 <script src="fp.js"></script>。
   * 此处重新抓取页面源码，将该行剥离（替换回 <!--FP-->
   * 插槽）后计算 SHA-256，与内嵌值比对；不一致说明入口页被篡改
   * （例如删掉了验证逻辑），立即清除授权状态并强制重载。       */
  function pageIntegrityCheck() {
    if (!/index\.html$|^\/$|\/$/.test(location.pathname)) return;
    var expected = window.__PAGE_FP__;
    if (!expected) return;                       // 未注入指纹的环境跳过
    fetch(location.href.split('#')[0].split('?')[0], { cache: 'no-store' })
      .then(function (r) { return r.text(); })
      .then(function (t) {
        var norm = t.replace(/<script src="fp\.js"><\/script>/g, '<!--FP-->');
        return crypto.subtle.digest('SHA-256', new TextEncoder().encode(norm));
      })
      .then(function (d) {
        if (toHex(d) !== expected) {
          try { sessionStorage.clear(); } catch (e) {}
          location.reload();
        }
      })
      .catch(function () { /* file:// 等环境忽略 */ });
  }

  /* ---------- 已授权则直接进入主站 ---------- */
  function autoForward() {
    var s = getJSON(SESSION_KEY);
    if (s && s.exp > now()) {
      var f = document.getElementById('gate');
      if (f) f.style.display = 'none';
      location.replace('./main.html');
    }
  }

  /* ---------- 锁定状态检查 ---------- */
  function lockRemaining() {
    var l = getJSON(LOCKOUT_KEY);
    if (l && l.until > now()) return l.until - now();
    if (l) { setJSON(LOCKOUT_KEY, null); setJSON(ATTEMPT_KEY, 0); }
    return 0;
  }

  function renderLock(ms) {
    var tip = document.getElementById('tip');
    var btn = document.getElementById('go');
    var inp = document.getElementById('pw');
    if (!tip) return;
    tip.textContent = '尝试次数过多，请 ' + Math.ceil(ms / 1000) + ' 秒后再试';
    tip.className = 'tip err';
    if (btn) btn.disabled = true;
    if (inp) inp.disabled = true;
    setTimeout(function () {
      if (lockRemaining() <= 0 && tip) {
        tip.textContent = '';
        tip.className = 'tip';
        if (btn) btn.disabled = false;
        if (inp) inp.disabled = false;
      } else if (tip) {
        renderLock(lockRemaining());
      }
    }, 1000);
  }

  /* ---------- 核心：提交校验 ---------- */
  function submit(e) {
    e.preventDefault();
    var rem = lockRemaining();
    if (rem > 0) { renderLock(rem); return; }

    var inp = document.getElementById('pw');
    var tip = document.getElementById('tip');
    var v = inp ? inp.value : '';
    if (!v) { if (tip) { tip.textContent = '请输入访问口令'; tip.className = 'tip err'; } return; }

    crypto.subtle.digest('SHA-256', new TextEncoder().encode(v))
      .then(function (d) {
        var h = toHex(d);
        if (h === EXPECTED) {
          setJSON(SESSION_KEY, { exp: now() + AUTH_TTL_MS });
          setJSON(ATTEMPT_KEY, 0);
          if (tip) { tip.textContent = '验证成功，正在进入…'; tip.className = 'tip ok'; }
          setTimeout(function () { location.href = './main.html'; }, 450);
        } else {
          var a = (getJSON(ATTEMPT_KEY) || 0) + 1;
          setJSON(ATTEMPT_KEY, a);
          if (a >= MAX_ATTEMPTS) {
            setJSON(LOCKOUT_KEY, { until: now() + LOCK_MS });
            setJSON(ATTEMPT_KEY, 0);
            renderLock(LOCK_MS);
          } else {
            if (tip) { tip.textContent = '口令错误（剩余尝试 ' + (MAX_ATTEMPTS - a) + ' 次）'; tip.className = 'tip err'; }
          }
          if (inp) { inp.value = ''; inp.focus(); }
        }
      })
      .catch(function () {
        if (tip) { tip.textContent = '当前环境不支持 WebCrypto，请使用 http(s) 访问'; tip.className = 'tip err'; }
      });
  }

  /* ---------- 初始化 ---------- */
  function init() {
    guardMainPage();
    pageIntegrityCheck();
    autoForward();
    var form = document.getElementById('form');
    if (form) form.addEventListener('submit', submit);
    var rem = lockRemaining();
    if (rem > 0) renderLock(rem);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
