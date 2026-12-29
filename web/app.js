/* 前端逻辑：pywebview 桥接调用 + 视图渲染 */
var api = null;
var pollTimer = null;
var running = false;
var lastLogCount = 0;
var GROUP_BADGE = {
  '湖北': 'hubei', '央视': 'cctv', '卫视': 'weis', '4K': '4k',
  'CGTN': 'cgtn', '中国教育': 'edu', '广播': 'radio',
  '凤凰卫视': 'phoenix', '湖北地市': 'cities'
};
var splashShownAt = Date.now();
function hideSplash() {
  var sp = document.getElementById('splash');
  if (!sp || sp.classList.contains('hide')) return;
  var delay = Math.max(0, 900 - (Date.now() - splashShownAt));
  setTimeout(function(){
    sp.classList.add('hide');
    setTimeout(function(){ if (sp.parentNode) sp.parentNode.removeChild(sp); }, 500);
  }, delay);
}

function ready(fn) {
  if (document.readyState !== 'loading') fn();
  else document.addEventListener('DOMContentLoaded', fn);
}

function getApi() {
  if (window.pywebview && window.pywebview.api) return window.pywebview.api;
  return null;
}

function toast(msg) {
  document.getElementById('toastText').textContent = msg;
  var t = document.getElementById('toast');
  t.classList.add('show');
  clearTimeout(toast._timer);
  toast._timer = setTimeout(function(){ t.classList.remove('show'); }, 2400);
}

function esc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, function(c){
    return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c];
  });
}

function copyViaDom(text) {
  try {
    var ta = document.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', '');
    ta.style.position = 'fixed';
    ta.style.left = '-9999px';
    ta.style.top = '0';
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    ta.setSelectionRange(0, ta.value.length);
    var ok = document.execCommand('copy');
    document.body.removeChild(ta);
    return !!ok;
  } catch (e) {
    return false;
  }
}

function copyText(text) {
  text = String(text == null ? '' : text);
  try {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text).then(function(){
        return {ok:true};
      }).catch(function(){
        if (copyViaDom(text)) return {ok:true};
        return (api && api.copyText) ? api.copyText(text) : {ok:false};
      });
    }
  } catch (e) {}
  if (copyViaDom(text)) return Promise.resolve({ok:true});
  return (api && api.copyText) ? api.copyText(text) : Promise.resolve({ok:false});
}

function go(view) {
  document.querySelectorAll('.nav-item').forEach(function(n){ n.classList.toggle('active', n.dataset.view === view); });
  document.querySelectorAll('.view').forEach(function(v){ v.classList.toggle('active', v.id === 'view-' + view); });
  document.querySelector('.content').scrollTop = 0;
  /* 每次进入参数配置页都重新读取磁盘上的实际配置，丢弃未保存的改动；
     同时把分页复位到默认的「基础配置」。 */
  if (view === 'config') {
    if (api) api.getConfig().then(function(c){ fillConfig(c); }).catch(function(){});
    var basicTab = document.querySelector('.cfg-tab[data-cfg="basic"]');
    if (basicTab) basicTab.click();
  }
}

/* ---------- 采集流程条 ---------- */
var stepDefs = [
  ['初始请求','logo / upgrade'],['登录请求','解析鉴权参数'],['获取令牌','多 IP 回退'],
  ['功能鉴权','funcportalauth'],['认证升级','iptvToken'],['频道构建','写出 M3U']
];
function renderPipe(steps) {
  var el = document.getElementById('pipe');
  el.innerHTML = steps.map(function(s, i){
    var cls = s.status === 'done' ? 'done' : (s.status === 'running' ? 'running' : '');
    var icon = s.status === 'done' ? '<svg class="icon sm"><use href="#i-check"/></svg>' : (i+1);
    return '<div class="pipe-step '+cls+'"><div class="pipe-num">'+icon+'</div>'+
      '<div class="pipe-name">'+esc(s.name)+'</div><div class="pipe-sub">'+esc(s.sub)+'</div></div>';
  }).join('');
}
function renderStepper(steps) {
  var el = document.getElementById('stepper');
  el.innerHTML = steps.map(function(s){
    var cls = s.status === 'done' ? 'done' : (s.status === 'running' ? 'running' : '');
    var dot = s.status === 'done' ? '✓' : (s.status === 'running' ? '●' : '·');
    return '<div class="step '+cls+'"><div class="step-dot">'+dot+'</div><div>'+
      '<div class="step-title">'+esc(s.name)+'</div><div class="step-desc">'+esc(s.sub)+'</div></div></div>';
  }).join('');
}

/* ---------- 运行监控 ---------- */
function renderLogs(logs) {
  var con = document.getElementById('console');
  if (logs.length < lastLogCount) { con.innerHTML = ''; lastLogCount = 0; }
  if (logs.length === lastLogCount) return;
  var nearBottom = (con.scrollHeight - con.scrollTop - con.clientHeight) < 80;
  var frag = document.createDocumentFragment();
  for (var i = lastLogCount; i < logs.length; i++) {
    var l = logs[i];
    var cls = 'log-' + (l.level === 'ok' ? 'ok' : l.level === 'warn' ? 'warn' : l.level === 'danger' ? 'danger' : 'info');
    var row = document.createElement('div');
    row.innerHTML = '<span class="log-time">['+esc(l.time)+']</span> <span class="'+cls+'">'+esc(l.msg)+'</span>';
    frag.appendChild(row);
  }
  con.appendChild(frag);
  lastLogCount = logs.length;
  if (nearBottom || con.scrollTop === 0) con.scrollTop = con.scrollHeight;
}

function setRunStatus(text, cls) {
  var el = document.getElementById('runStatus');
  el.textContent = text;
  el.className = 'run-status-badge' + (cls ? ' ' + cls : '');
}
function showRunError(msg) {
  var box = document.getElementById('runErrorBox');
  if (!box) return;
  if (!msg) { box.style.display = 'none'; return; }
  box.style.display = '';
  box.classList.remove('collapsed');
  document.getElementById('runErrorBody').textContent = msg;
}
function tick() {
  if (!api) return;
  api.getProgress().then(function(p){
    renderPipe(p.steps);
    renderStepper(p.steps);
    renderLogs(p.logs);
    document.getElementById('infoOutput').textContent = p.output_file || '—';
    var done = p.steps.filter(function(s){ return s.status === 'done'; }).length;
    document.getElementById('runProgress').style.width = Math.round(done / p.steps.length * 100) + '%';
    if (p.running) {
      running = true;
      document.getElementById('btnRun').disabled = true;
      document.getElementById('heroStart').disabled = true;
      document.getElementById('heroStart2').disabled = true;
      document.getElementById('stopRun').disabled = false;
      document.getElementById('runBadge').textContent = '运行中';
      setRunStatus('运行中 · ' + p.elapsed + 's', 'run');
      document.getElementById('heroStatus').textContent = '采集中 · 请稍候';
      showRunError('');
    } else {
      if (running) {
        running = false;
        document.getElementById('btnRun').disabled = false;
        document.getElementById('heroStart').disabled = false;
        document.getElementById('heroStart2').disabled = false;
        document.getElementById('stopRun').disabled = true;
        document.getElementById('runBadge').textContent = '就绪';
        var ok = p.result && p.result.ok;
        if (ok) {
          setRunStatus('运行成功 · ' + p.result.elapsed + 's', 'ok');
          showRunError('');
        } else if (p.result) {
          var failElapsed = (p.result.elapsed !== undefined && p.result.elapsed !== null) ? p.result.elapsed : 0;
          setRunStatus('运行失败 · ' + failElapsed + 's', 'err');
          showRunError(p.result.error || '未成功', failElapsed);
        } else {
          setRunStatus('尚未运行', '');
          showRunError('');
        }
        document.getElementById('heroStatus').textContent = ok ? '采集完成 · 上次运行成功' : '准备就绪';
        if (ok) toast('采集完成，M3U 已更新');
        refreshAll();
      }
      if (p.result && p.result.stats) {
        var st = p.result.stats;
        document.getElementById('infoToken').textContent = st.token_ip || '—';
        document.getElementById('infoIps').textContent = st.ip_count + ' 个';
        document.getElementById('infoLog').textContent = st.log_file || '—';
      }
    }
  }).catch(function(){});
}

/* 采集前必填参数校验：首次启动账号等为空时，引导用户去参数配置页填写 */
var REQUIRED_FIELDS = [
  ['account', 'user_id', 'IPTV 账号'],
  ['account', 'password', 'IPTV 密码'],
  ['account', 'mac', 'MAC 地址'],
  ['account', 'stb_id', 'STB ID'],
  ['rules', 'epg_url', 'EPG 节目表地址'],
  ['rules', 'gateway', 'IPTV 转发服务器'],
];
function requiredMissing(cfg) {
  return REQUIRED_FIELDS.filter(function(f){
    var group = (cfg && cfg[f[0]]) || {};
    return !String(group[f[1]] == null ? '' : group[f[1]]).trim();
  }).map(function(f){ return f[2]; });
}
function showRequiredModal(missing) {
  var list = document.getElementById('requiredList');
  if (list) list.innerHTML = missing.map(function(name){
    return '<li><svg class="icon"><use href="#i-info"/></svg>' + esc(name) + '</li>';
  }).join('');
  var mask = document.getElementById('requiredMask');
  if (mask) mask.classList.add('show');
}
function hideRequiredModal() {
  var mask = document.getElementById('requiredMask');
  if (mask) mask.classList.remove('show');
}
function startRun() {
  if (!api) return;
  api.getConfig().then(function(cfg){
    var missing = requiredMissing(cfg);
    if (missing.length) { showRequiredModal(missing); return; }
    doStartRun();
  }).catch(function(){ doStartRun(); });
}
function doStartRun() {
  go('run');
  lastLogCount = 0;
  document.getElementById('console').innerHTML = '';
  api.startRun().then(function(r){
    if (!r.ok) toast(r.error || '启动失败');
  });
}

/* ---------- 账号信息校验 ---------- */
var MAC_RE = /^[0-9A-F]{2}(:[0-9A-F]{2}){5}$/;
var STB_RE = /^[0-9A-Z]+$/;
function normalizeMac(v) {
  var hex = (v || '').replace(/[^0-9a-fA-F]/g, '').toUpperCase().slice(0, 12);
  var out = '';
  for (var i = 0; i < hex.length; i += 2) out += (i ? ':' : '') + hex.substr(i, 2);
  return out;
}
function normalizeStb(v) {
  return (v || '').replace(/[^0-9a-zA-Z]/g, '').toUpperCase();
}
function normalizeAccountValue(key, value) {
  if (key === 'cfg_mac') return normalizeMac(value);
  if (key === 'cfg_stb_id') return normalizeStb(value);
  return value;
}
function setFieldError(key, msg) {
  var el = document.getElementById(key);
  if (!el) return;
  var row = el.closest ? el.closest('.form-row') : null;
  if (row) {
    var tip = row.querySelector('.input-err');
    if (!tip) { tip = document.createElement('div'); tip.className = 'input-err'; row.appendChild(tip); }
    tip.textContent = msg || '';
  }
  el.classList.toggle('invalid', !!msg);
  var mirror = document.querySelector('#view-config [data-mirror="'+key+'"]');
  if (mirror) {
    var mrow = mirror.closest ? mirror.closest('.form-row') : null;
    if (mrow) {
      var mtip = mrow.querySelector('.input-err');
      if (!mtip) { mtip = document.createElement('div'); mtip.className = 'input-err'; mrow.appendChild(mtip); }
      mtip.textContent = msg || '';
    }
    mirror.classList.toggle('invalid', !!msg);
  }
}
function validateAccount() {
  var ok = true;
  var checks = [
    {id:'cfg_mac', re:MAC_RE, msg:'MAC 地址需为 00:1A:2B:3C:4D:5E 格式（12 位大写十六进制，冒号分隔）'},
    {id:'cfg_stb_id', re:STB_RE, msg:'STB ID 只能包含大写字母和数字'}
  ];
  checks.forEach(function(c){
    var el = document.getElementById(c.id);
    if (!el) return;
    var v = el.value.trim();
    var good = !v || c.re.test(v);
    if (!good) ok = false;
    setFieldError(c.id, good ? '' : c.msg);
  });
  return ok;
}

/* ---------- 配置 ---------- */
function fillConfig(c) {
  var a = c.account, e = c.endpoints, r = c.rules;
  document.getElementById('cfg_user_id').value = a.user_id;
  document.getElementById('cfg_password').value = a.password;
  document.getElementById('cfg_mac').value = normalizeMac(a.mac);
  document.getElementById('cfg_stb_id').value = normalizeStb(a.stb_id);
  document.getElementById('cfg_ip').value = a.ip;
  document.getElementById('cfg_initial').value = e.initial;
  document.getElementById('cfg_login').value = e.login;
  document.getElementById('cfg_token_urls').value = (e.token_urls || []).join('\n');
  document.getElementById('cfg_function').value = e.function;
  document.getElementById('cfg_auth_upgrade').value = e.auth_upgrade;
  document.getElementById('cfg_frameset').value = e.frameset;
  document.getElementById('cfg_template_m3u').value = r.template_m3u;
  document.getElementById('cfg_epg_url').value = r.epg_url == null ? '' : r.epg_url;
  document.getElementById('cfg_gateway').value = r.gateway;
  document.getElementById('cfg_fcc').value = r.fcc;
  document.getElementById('cfg_filter_ip').value = r.filter_ip;
  document.getElementById('cfg_catchup_params').value = r.catchup_params == null ? '' : r.catchup_params;
  document.getElementById('cfg_group_title').checked = !!r.group_title;
  document.getElementById('cfg_catchup').checked = !!r.catchup;
  document.getElementById('cfg_fcc_param').checked = !!r.fcc_param;
  document.getElementById('cfg_epg').checked = r.epg !== undefined ? !!r.epg : true;
  validateAccount();
  // 基础配置与全部配置里的账号/网关是镜像字段：填充带 id 的输入框后，
  // 手动同步到 data-mirror 输入框（.value 赋值不会触发 input 事件）。
  document.querySelectorAll('#view-config [data-mirror]').forEach(function(m){
    var target = document.getElementById(m.getAttribute('data-mirror'));
    if (target) m.value = target.value;
  });
}
function readConfig() {
  return {
    account: {
      user_id: document.getElementById('cfg_user_id').value.trim(),
      password: document.getElementById('cfg_password').value,
      mac: document.getElementById('cfg_mac').value.trim(),
      stb_id: document.getElementById('cfg_stb_id').value.trim(),
      ip: document.getElementById('cfg_ip').value.trim()
    },
    endpoints: {
      initial: document.getElementById('cfg_initial').value.trim(),
      login: document.getElementById('cfg_login').value.trim(),
      token_urls: document.getElementById('cfg_token_urls').value.split('\n').map(function(x){return x.trim();}).filter(Boolean),
      function: document.getElementById('cfg_function').value.trim(),
      auth_upgrade: document.getElementById('cfg_auth_upgrade').value.trim(),
      frameset: document.getElementById('cfg_frameset').value.trim()
    },
    rules: {
      template_m3u: document.getElementById('cfg_template_m3u').value.trim(),
      epg_url: document.getElementById('cfg_epg_url').value.trim(),
      gateway: document.getElementById('cfg_gateway').value.trim(),
      fcc: document.getElementById('cfg_fcc').value.trim(),
      filter_ip: document.getElementById('cfg_filter_ip').value.trim(),
      catchup_params: document.getElementById('cfg_catchup_params').value.trim(),
      group_title: document.getElementById('cfg_group_title').checked,
      catchup: document.getElementById('cfg_catchup').checked,
      fcc_param: document.getElementById('cfg_fcc_param').checked,
      epg: document.getElementById('cfg_epg').checked
    }
  };
}

/* ---------- 概览 ---------- */
function refreshOverview() {
  api.getOverview().then(function(o){
    document.getElementById('heroCount').textContent = o.channelCount || '—';
    document.getElementById('mCount').textContent = o.channelCount || '—';
    document.getElementById('mAdded').textContent = o.hasResult ? ('+' + o.added) : '—';
    document.getElementById('mRemoved').textContent = o.hasResult ? ('−' + o.removed) : '—';
    document.getElementById('mToken').textContent = o.tokenIpCount || '—';
    document.getElementById('chNavBadge').textContent = o.channelCount || '—';
    document.getElementById('recentFiles').innerHTML = (o.files.length ? o.files : []).map(function(f){
      return '<tr><td class="main-cell">'+esc(f.name)+'</td><td class="mono">'+(f.size/1024).toFixed(1)+' KB</td><td>'+esc(f.mtime)+'</td></tr>';
    }).join('') || '<tr><td colspan="3" style="color:var(--text3)">暂无生成文件，先运行一次采集</td></tr>';
    document.getElementById('runRecords').innerHTML = (o.runLogs || []).map(function(f){
      return '<tr><td class="mono">'+esc(f.mtime)+'</td><td><span class="badge green">完成</span></td><td class="mono">'+esc(f.name.replace('iptv_auth_log_','').replace('.txt',''))+'</td></tr>';
    }).join('') || '<tr><td colspan="3" style="color:var(--text3)">暂无运行记录</td></tr>';
  }).catch(function(){});
}

/* ---------- 频道查看 ---------- */
var allChannels = [];
var CAT_FILTERS = ['全部','未分组','央视','卫视','湖北','4K','CGTN','中国教育','凤凰卫视','湖北地市','广播'];
var catSel = ['全部'];
var sortKey = '';
var sortDir = 1;
function sortValue(c, key) {
  if (key === 'name') return c.name || '';
  if (key === 'group') return (c.group || []).filter(function(g){ return g !== '湖北地市'; }).join(';');
  if (key === 'address') return c.address || c.ip || '';
  if (key === 'catchup') return c.catchup ? 1 : 0;
  if (key === 'catchupUrl') return c.catchupUrl || '';
  return '';
}
function applySort(rows) {
  if (!sortKey) return rows;
  var collator = typeof Intl !== 'undefined' && Intl.Collator ? new Intl.Collator('zh-CN', {numeric:true, sensitivity:'base'}) : null;
  return rows.slice().sort(function(a, b){
    var va = sortValue(a, sortKey), vb = sortValue(b, sortKey);
    var cmp;
    if (sortKey === 'catchup') cmp = va - vb;
    else if (collator) cmp = collator.compare(String(va), String(vb));
    else cmp = String(va).localeCompare(String(vb));
    return cmp * sortDir;
  });
}
function updateSortIndicators() {
  document.querySelectorAll('#chTable th.sortable').forEach(function(th){
    var key = th.getAttribute('data-sort');
    var ind = th.querySelector('.sort-ind');
    th.classList.remove('asc', 'desc');
    if (key === sortKey) {
      th.classList.add(sortDir === 1 ? 'asc' : 'desc');
      if (ind) ind.textContent = sortDir === 1 ? '↑' : '↓';
    } else if (ind) ind.textContent = '↕';
  });
}
function renderCatGrid() {
  var grid = document.getElementById('catGrid');
  if (!grid) return;
  grid.innerHTML = CAT_FILTERS.map(function(cat){
    var n;
    if (cat === '全部') n = allChannels.length;
    else if (cat === '未分组') n = allChannels.filter(function(c){ return !(c.group || []).length; }).length;
    else n = allChannels.filter(function(c){ return (c.group || []).indexOf(cat) >= 0; }).length;
    var on = catSel.indexOf(cat) >= 0;
    var cls = GROUP_BADGE[cat];
    var nameHtml = cls
      ? '<span class="badge g-'+cls+'">'+cat+'</span>'
      : (cat === '未分组' ? '<span class="badge gray">'+cat+'</span>' : '<span>'+cat+'</span>');
    return '<button type="button" class="fopt'+(on?' on':'')+'" data-cat="'+cat+'">'+nameHtml+'<span class="n">'+n+'</span></button>';
  }).join('');
}
function renderCatLabel() {
  var label = (catSel.length === 1 && catSel[0] === '全部') ? '分组：全部' : '分组：'+catSel.join(' + ');
  document.getElementById('catBtn').innerHTML = label + ' <svg class="icon"><use href="#i-chevron"/></svg>';
}
function renderCatOptions() {
  renderCatGrid();
  renderCatLabel();
}
function renderChannels() {
  var q = document.getElementById('chSearch').value.trim().toLowerCase();
  var only = document.getElementById('onlyCatchup').checked;
  var showIgmp = document.getElementById('filterIgmp').checked;
  var showRtsp = document.getElementById('filterRtsp').checked;
  var rows = allChannels.filter(function(c){
    if (q && (c.name + ' ' + (c.address || '') + ' ' + (c.group || []).join(';')).toLowerCase().indexOf(q) === -1) return false;
    if (catSel.indexOf('全部') === -1) {
      var hit = false;
      for (var ci = 0; ci < catSel.length; ci++) {
        var cat = catSel[ci];
        if (cat === '未分组') { if (!(c.group || []).length) hit = true; }
        else if ((c.group || []).indexOf(cat) >= 0) hit = true;
      }
      if (!hit) return false;
    }
    if (only && !c.catchup) return false;
    var t = c.addrType || 'igmp';
    if (t === 'igmp' && !showIgmp) return false;
    if (t === 'rtsp' && !showRtsp) return false;
    return true;
  });
  rows = applySort(rows);
  updateSortIndicators();
  document.getElementById('chBody').innerHTML = rows.map(function(c){
    var visibleGroups = (c.group || []).filter(function(g){ return g !== '湖北地市'; });
    var gb = visibleGroups.length ? visibleGroups.map(function(g){
      var cls = GROUP_BADGE[g] || 'place';
      return '<span class="badge g-'+cls+'">'+esc(g)+'</span>';
    }).join(' ') : '<span class="badge gray">未分组</span>';
    var cuCell = c.catchupUrl
      ? '<td class="mono"><div class="mono-row"><span class="cu-cell" title="'+esc(c.catchupUrl)+'" data-full="'+esc(c.catchupUrl)+'">'+esc(c.catchupUrl)+'</span></div></td>'
      : '<td class="mono" style="color:var(--text3)">—</td>';
    // 频道地址：igmp/rtsp 均显示完整值，超出部分由 CSS 单行省略，title/点击复制保留完整
    var addr = c.address || c.ip || '';
    var typeBadge = (c.addrType === 'rtsp')
      ? '<span class="badge rtsp">RTSP</span>'
      : '<span class="badge blue">IGMP</span>';
    var addrCell = addr
      ? '<td class="mono"><div class="mono-row">'+typeBadge+'<span class="cu-cell" title="'+esc(addr)+'" data-full="'+esc(addr)+'">'+esc(addr)+'</span></div></td>'
      : '<td class="mono" style="color:var(--text3)">—</td>';
    return '<tr data-name="'+esc(c.name+' '+addr)+'" data-group="'+esc(c.group.join(';'))+'">'+
      '<td class="main-cell">'+esc(c.name)+'</td><td class="group-cell">'+gb+'</td>'+addrCell+cuCell+'</tr>';
  }).join('') || '<tr><td colspan="4" style="color:var(--text3);text-align:center">暂无频道数据</td></tr>';
  document.getElementById('chCount').textContent = '显示 ' + rows.length + ' / ' + allChannels.length + ' 个频道';
}
function refreshChannels() {
  api.getChannels().then(function(d){
    allChannels = d.channels || [];
    renderCatOptions();
    renderChannels();
  }).catch(function(){});
}

/* ---------- M3U 文件 ---------- */
var m3uTab = 'out';
var m3uData = null;
function hlM3uLine(line) {
  if (line.indexOf('#EXTM3U') === 0) return '<span class="head">' + esc(line) + '</span>';
  if (line.indexOf('#EXTINF:') === 0) {
    var idx = line.lastIndexOf(',');
    var head = line.slice(0, idx), disp = line.slice(idx + 1);
    head = head.replace(/(group-title)="([^"]*)"/g, '<span class="attr">$1</span>="<span class="gval">$2</span>"');
    head = head.replace(/(tvg-name|catchup-source|catchup)="([^"]*)"/g, '<span class="attr">$1</span>="<span class="url">$2</span>"');
    return '<span class="extinf">' + head + '</span>,<span class="gval">' + esc(disp) + '</span>';
  }
  if (line) return '<span class="url">' + esc(line) + '</span>';
  return '&nbsp;';
}
function renderM3uViewer() {
  var view = document.getElementById('m3uViewer');
  if (!view || !m3uData) return;
  var lines = [];
  if (m3uTab === 'orig') {
    lines = String(m3uData.original || '').replace(/\r/g,'').split('\n');
  } else {
    lines = String(m3uData.generated || '').replace(/\r/g,'').split('\n');
  }
  while (lines.length && lines[lines.length-1] === '') lines.pop();
  var html = lines.map(function(line, i){
    return '<div class="ln"><span class="no">'+(i+1)+'</span><span class="tx">'+hlM3uLine(line)+'</span></div>';
  }).join('');
  view.innerHTML = html || '<div class="ln"><span class="tx">（空）</span></div>';
}
function refreshM3u() {
  api.getM3u().then(function(d){
    m3uData = d;
    var origNames = [], outNames = [];
    d.original.split('\n').forEach(function(l){ if(l.trim().indexOf('#EXTINF:')===0) origNames.push(l.trim()); });
    d.generated.split('\n').forEach(function(l){ if(l.trim().indexOf('#EXTINF:')===0) outNames.push(l.trim()); });
    document.getElementById('m3uOrigCount').textContent = origNames.length;
    document.getElementById('m3uOutCount').textContent = outNames.length;
    var st = d.stats;
    if (st) {
      document.getElementById('m3uAdded').textContent = '+' + st.added.length;
      document.getElementById('m3uRemoved').textContent = '−' + st.removed.length;
    }
    document.getElementById('origName').textContent = d.originalName;
    document.getElementById('outName').textContent = d.outputName;
    renderM3uViewer();
  }).catch(function(){});
}

/* ---------- 日志与 IP ---------- */
var logKeyword = '';
function renderLogDetail() {
  var text = window._logText || '';
  var el = document.getElementById('logDetail');
  var lines = text.replace(/\r/g,'').split('\n');
  var out = [];
  lines.forEach(function(line, i){
    var lv = 'debug';
    if (/\[ERROR\]/.test(line)) lv = 'error';
    else if (/\[WARN\]/.test(line)) lv = 'warn';
    else if (/\[OK\]|\[INFO\]/.test(line)) lv = 'info';
    if (logKeyword && line.toLowerCase().indexOf(logKeyword) === -1) return;
    var m = /^(\[[^\]]+\])\s*\[([^\]]+)\]\s*(.*)$/.exec(line);
    var tag = m ? m[2] : (lv === 'error' ? 'ERROR' : lv === 'warn' ? 'WARN' : lv === 'info' ? 'INFO' : '—');
    var body = m ? m[3] : line;
    out.push('<div class="ln"><span class="no">'+(i+1)+'</span><span class="lv '+lv+'">'+esc(tag)+'</span><span class="msg">'+esc(body)+'</span></div>');
  });
  el.innerHTML = out.join('') || '<div class="ln"><span class="msg" style="color:var(--text3)">没有匹配的日志行</span></div>';
}
function refreshLogs() {
  api.getLogFiles().then(function(files){
    window._logFiles = files;
    document.getElementById('logFiles').innerHTML = files.map(function(f, i){
      return '<button class="file-item'+(i===0?' active':'')+'" data-idx="'+i+'"><div class="file-name">'+esc(f.name)+'</div><div class="file-meta">'+esc(f.mtime)+' · '+(f.size/1024).toFixed(1)+' KB</div></button>';
    }).join('') || '<div style="color:var(--text3);font-size:12px">暂无日志</div>';
    document.querySelectorAll('#logFiles .file-item').forEach(function(b){
      b.addEventListener('click', function(){
        document.querySelectorAll('#logFiles .file-item').forEach(function(x){x.classList.remove('active');});
        this.classList.add('active');
        var f = window._logFiles[parseInt(this.dataset.idx,10)];
        api.readLog(f.name).then(function(text){
          window._logText = text;
          renderLogDetail();
        });
      });
    });
    if (files.length) {
      var f0 = files[0];
      api.readLog(f0.name).then(function(text){
        window._logText = text;
        renderLogDetail();
      });
    }
  }).catch(function(){});
  api.getTokenIps().then(function(rows){
    document.getElementById('tokenCount').textContent = rows.length;
    document.getElementById('tokenTable').innerHTML = rows.map(function(r){
      return '<tr><td class="mono main-cell">'+esc(r.ip)+'</td><td class="mono">'+esc(r.first)+'</td></tr>';
    }).join('') || '<tr><td colspan="2" style="color:var(--text3)">暂无记录</td></tr>';
  }).catch(function(){});
}

function refreshAll() {
  refreshOverview();
  refreshChannels();
  refreshM3u();
  refreshLogs();
}

/* ---------- 绑定事件 ---------- */
function bindEvents() {
  document.querySelectorAll('.nav-item').forEach(function(n){
    n.addEventListener('click', function(){ go(n.dataset.view); });
  });
  document.querySelectorAll('[data-go]').forEach(function(b){
    b.addEventListener('click', function(){ go(b.dataset.go); });
  });

  var themeBtn = document.getElementById('themeBtn');
  if (themeBtn) themeBtn.addEventListener('click', function(){
    var root = document.documentElement;
    var light = root.getAttribute('data-theme') === 'light';
    root.setAttribute('data-theme', light ? 'dark' : 'light');
    this.innerHTML = '<svg class="icon"><use href="#'+(light?'i-moon':'i-sun')+'"/></svg>';
  });

  document.getElementById('btnRun').addEventListener('click', startRun);
  document.getElementById('heroStart').addEventListener('click', startRun);
  document.getElementById('heroStart2').addEventListener('click', startRun);
  var requiredCancel = document.getElementById('requiredCancel');
  if (requiredCancel) requiredCancel.addEventListener('click', hideRequiredModal);
  var requiredGo = document.getElementById('requiredGo');
  if (requiredGo) requiredGo.addEventListener('click', function(){
    hideRequiredModal();
    go('config');
  });
  var requiredMask = document.getElementById('requiredMask');
  if (requiredMask) requiredMask.addEventListener('click', function(e){
    if (e.target === requiredMask) hideRequiredModal();
  });
  document.getElementById('stopRun').addEventListener('click', function(){
    api.stopRun().then(function(){ toast('已发送停止指令'); });
  });
  document.getElementById('clearOut').addEventListener('click', function(){
    document.getElementById('console').innerHTML = '';
    lastLogCount = 0;
    api.clearOutput();
  });

  /* 参数配置：基础/全部配置分页 */
  document.querySelectorAll('.cfg-tab').forEach(function(t){
    t.addEventListener('click', function(){
      document.querySelectorAll('.cfg-tab').forEach(function(x){ x.classList.remove('active'); });
      t.classList.add('active');
      var which = t.getAttribute('data-cfg');
      document.getElementById('cfgPaneBasic').classList.toggle('active', which === 'basic');
      document.getElementById('cfgPaneAll').classList.toggle('active', which === 'all');
    });
  });
  /* 镜像字段同步：基础配置与全部配置里的账号信息/网关保持同步 */
  document.querySelectorAll('#view-config [data-mirror]').forEach(function(m){
    m.addEventListener('input', function(){
      var key = m.getAttribute('data-mirror');
      var v = normalizeAccountValue(key, m.value);
      if (v !== m.value) m.value = v;
      var target = document.getElementById(key);
      if (target) target.value = v;
      if (key === 'cfg_mac' || key === 'cfg_stb_id') validateAccount();
    });
  });
  document.querySelectorAll('#cfgPaneBasic input').forEach(function(m){
    if (!m.id) return;
    m.addEventListener('input', function(){
      var v = normalizeAccountValue(m.id, m.value);
      if (v !== m.value) m.value = v;
      var mirror = document.querySelector('#view-config [data-mirror="'+m.id+'"]');
      if (mirror) mirror.value = v;
      if (m.id === 'cfg_mac' || m.id === 'cfg_stb_id') validateAccount();
    });
  });

  /* 运行监控：错误告警块折叠 / 复制 */
  var errHead = document.getElementById('runErrorHead');
  if (errHead) errHead.addEventListener('click', function(e){
    if (e.target.id === 'runErrorCopy') return;
    document.getElementById('runErrorBox').classList.toggle('collapsed');
  });
  var errCopy = document.getElementById('runErrorCopy');
  if (errCopy) errCopy.addEventListener('click', function(e){
    e.stopPropagation();
    copyText(document.getElementById('runErrorBody').textContent).then(function(r){
      toast(r.ok ? '错误详情已复制' : '复制失败');
    });
  });

  /* M3U 查看器：标签切换 / 自动换行 */
  document.querySelectorAll('.m3u-tab').forEach(function(t){
    t.addEventListener('click', function(){
      document.querySelectorAll('.m3u-tab').forEach(function(x){ x.classList.remove('active'); });
      t.classList.add('active');
      m3uTab = t.getAttribute('data-m3u');
      renderM3uViewer();
    });
  });
  var m3uWrap = document.getElementById('m3uWrap');
  if (m3uWrap) m3uWrap.addEventListener('change', function(){
    document.getElementById('m3uViewer').classList.toggle('nowrap', !m3uWrap.checked);
  });

  /* 日志与 IP：标签切换 / 级别筛选 / 搜索 */
  document.querySelectorAll('.log-tab').forEach(function(t){
    t.addEventListener('click', function(){
      document.querySelectorAll('.log-tab').forEach(function(x){ x.classList.remove('active'); });
      t.classList.add('active');
      var which = t.getAttribute('data-log');
      document.getElementById('logPaneDetail').classList.toggle('active', which === 'detail');
      document.getElementById('logPaneTokens').classList.toggle('active', which === 'tokens');
    });
  });
  var logSearch = document.getElementById('logSearch');
  if (logSearch) logSearch.addEventListener('input', function(){
    logKeyword = logSearch.value.trim().toLowerCase();
    renderLogDetail();
  });

  document.getElementById('saveCfg').addEventListener('click', function(){
    if (!validateAccount()) {
      toast('MAC 地址或 STB ID 格式不正确，请检查后再保存');
      return;
    }
    api.saveConfig(readConfig()).then(function(r){
      toast(r.ok ? '配置已保存到 config.json' : ('保存失败：'+r.error));
    });
  });
  document.getElementById('resetCfg').addEventListener('click', function(){
    api.resetConfig().then(function(r){
      if (r.ok) { fillConfig(r.config); toast('已填入默认参数，点击保存后才生效'); }
    });
  });

  document.getElementById('openDir').addEventListener('click', function(){
    api.openWorkdir();
  });
  document.getElementById('openDirSide').addEventListener('click', function(){
    api.openWorkdir();
  });
  document.getElementById('exportCh').addEventListener('click', function(){
    api.exportChannels().then(function(r){ toast(r.ok ? '频道列表已导出' : ('导出失败：'+r.error)); });
  });
  document.getElementById('copyM3u').addEventListener('click', function(){
    api.getM3u().then(function(d){
      copyText(d.generated).then(function(r){ toast(r.ok ? 'M3U 文件内容已复制' : '复制失败'); });
    });
  });
  document.getElementById('openM3u').addEventListener('click', function(){
    api.getM3u().then(function(d){ api.openFile(d.outputName); });
  });

  function popToggle(btnId, popId){
    var pop = document.getElementById(popId);
    var btn = document.getElementById(btnId);
    var willOpen = !pop.classList.contains('open');
    document.querySelectorAll('.filter-pop').forEach(function(p){ p.classList.remove('open'); });
    document.querySelectorAll('.filter-btn').forEach(function(b){ b.classList.remove('open'); });
    if (willOpen) { pop.classList.add('open'); btn.classList.add('open'); }
  }
  document.getElementById('catBtn').addEventListener('click', function(){
    popToggle('catBtn','catPop');
  });
  document.getElementById('fltBtn').addEventListener('click', function(){ popToggle('fltBtn','fltPop'); });
  document.addEventListener('click', function(e){
    var path = e.composedPath ? e.composedPath() : [];
    var inCtl = path.some(function(el){ return el.classList && el.classList.contains('filter-ctl'); });
    if (!inCtl && !e.target.closest('.filter-ctl')) {
      document.querySelectorAll('.filter-pop').forEach(function(p){ p.classList.remove('open'); });
      document.querySelectorAll('.filter-btn').forEach(function(b){ b.classList.remove('open'); });
    }
  });
  document.getElementById('catGrid').addEventListener('click', function(e){
    e.stopPropagation();
    var opt = e.target.closest('.fopt');
    if (!opt) return;
    var cat = opt.getAttribute('data-cat');
    if (cat === '全部') {
      catSel = ['全部'];
    } else {
      var i = catSel.indexOf(cat);
      if (i >= 0) {
        catSel.splice(i, 1);
        if (!catSel.length) catSel = ['全部'];
      } else {
        if (catSel.indexOf('全部') >= 0) catSel = [];
        catSel.push(cat);
      }
    }
    renderCatGrid();
    renderCatLabel();
    renderChannels();
  });
  document.querySelectorAll('#chTable th.sortable').forEach(function(th){
    th.addEventListener('click', function(){
      var key = th.getAttribute('data-sort');
      if (sortKey === key) sortDir = -sortDir;
      else { sortKey = key; sortDir = 1; }
      renderChannels();
    });
  });
  document.getElementById('chSearch').addEventListener('input', renderChannels);
  document.getElementById('onlyCatchup').addEventListener('change', renderChannels);
  document.getElementById('filterIgmp').addEventListener('change', renderChannels);
  document.getElementById('filterRtsp').addEventListener('change', renderChannels);
  document.getElementById('chBody').addEventListener('click', function(e){
    var cell = e.target.closest('.cu-cell');
    if (cell && api) {
      var full = cell.getAttribute('data-full') || '';
      copyText(full).then(function(r){ toast(r.ok ? '已复制到剪贴板' : '复制失败'); });
    }
  });
  document.getElementById('logSearch').addEventListener('input', function(){
    var q = this.value.trim().toLowerCase();
    var el = document.getElementById('logDetail');
    // 简单高亮：重新读取当前日志并过滤
    if (!window._currentLogText) return;
    if (!q) { el.textContent = window._logFiles && window._logFiles.length ? el.textContent : ''; }
  });
}

/* ---------- 启动 ---------- */
function bootstrap() {
  bindEvents();
  renderCatOptions();
  var wait = setInterval(function(){
    if (getApi()) {
      clearInterval(wait);
      api = getApi();
      api.appInfo().then(function(info){
        document.getElementById('appVer').textContent = info.version;
        document.getElementById('schemeVer').textContent = info.version;
        var spVer = document.getElementById('spVer');
        if (spVer) spVer.textContent = info.version;
        document.getElementById('footDir').textContent = info.workdir.split(/[\\/]/).pop();
        document.title = info.name + ' ' + info.version;
      }).catch(function(){});
      api.getConfig().then(fillConfig).catch(function(){});
      renderPipe(stepDefs.map(function(s){return {name:s[0],sub:s[1],status:'idle'};}));
      renderStepper(stepDefs.map(function(s){return {name:s[0],sub:s[1],status:'idle'};}));
      refreshAll();
      pollTimer = setInterval(tick, 500);
      // 首屏数据已渲染，至少展示启动遮罩 900ms 后再淡出
      hideSplash();
    }
  }, 100);
}
ready(bootstrap);

// 兜底：即使桥接 API 异常，最多 6 秒后也淡出遮罩，避免卡在启动画面
setTimeout(hideSplash, 6000);
