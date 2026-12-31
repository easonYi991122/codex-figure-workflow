// 在无界面浏览器里跑：量文字、画整图、给每个 data-gap 单元画透明度遮罩，全部 POST 回本机命令。
const post = (p, b) => fetch(p, {method: 'POST', body: b}).then(r => { if (!r.ok) throw Error('回传失败：' + p) });
const S = 'defs,clipPath,mask,linearGradient,radialGradient,filter,pattern,symbol,marker,style,title,desc,metadata';
const DRAW = 'path,rect,circle,ellipse,line,polyline,polygon,text,image,use', SHOWN = new Set(DRAW.split(','));
const NS = 'http://www.w3.org/2000/svg', KINDS = ['item', 'frame', 'link', 'bg'];
// CSS 里引用外部文件的那一段；先还原转义（u\72l(…)），再把 data: 内容去掉，免得误认
function cssExternal(t) {
  t = t.replace(/\\([0-9a-f]{1,6})\s?|\\([^\n])/gi, (_, h, c) => h ? String.fromCodePoint(Math.min(parseInt(h, 16) || 65533, 0x10ffff)) : c)
    .replace(/(["'])\s*data:(?:(?!\1)[^])*\1/gi, '"data:"').replace(/@namespace[^;]*;/gi, '').replace(/\btype\([^)]*\)/gi, '');
  const m = t.match(/@import[^;]*/i) || t.match(/\b(?:url|src)\(\s*["']?\s*(?!#|data:|["'\s)])[^)]*/i) || t.match(/image-set\([^;}]*?["'](?!\s*(?:#|data:|["'\s,)]))[^;}]*/i);
  return m && m[0].slice(0, 60);
}
const xml = n => new XMLSerializer().serializeToString(n);

async function raster(svg, w, h) {
  svg.setAttribute('width', w); svg.setAttribute('height', h);
  const u = URL.createObjectURL(new Blob([xml(svg)], {type: 'image/svg+xml'})), im = new Image();
  im.src = u;
  try { await im.decode() } catch (_) { throw Error('浏览器画不出这个 SVG') }
  const c = new OffscreenCanvas(w, h), x = c.getContext('2d', {willReadFrequently: true});
  if (!x) throw Error('画布太大，请调低 --dpi');
  return {c, x, draw: () => { x.drawImage(im, 0, 0, w, h); URL.revokeObjectURL(u) }};
}

function texts(s) {
  const z = s.getScreenCTM(), k = 1 / z.a, o = [], memo = {};
  const fam1 = c => c.fontFamily.split(',')[0].replace(/["']/g, '').trim(), cx = document.createElement('canvas').getContext('2d');
  const has = f => memo[f] ??= ['monospace', 'serif', 'sans-serif'].some(g => {
    const t = 'mmmmWWWiiiGQ@&'; cx.font = '72px ' + g; const a = cx.measureText(t).width; cx.font = `72px "${f}",${g}`; return cx.measureText(t).width != a });
  const glyphs = e => { const r = {}, w = document.createTreeWalker(e, 4); let n; while (n = w.nextNode()) { const c = getComputedStyle(n.parentElement), q = [fam1(c), +c.fontWeight >= 600 ? 1 : 0, c.fontStyle === 'normal' ? 0 : 1].join('|'); r[q] = (r[q] || '') + n.textContent } return r };
  s.querySelectorAll('text').forEach((t, i) => {
    if (!t.textContent.trim()) return;
    const L = [...t.querySelectorAll('tspan')].filter(x => (x.hasAttribute('x') || x.hasAttribute('dy')) && !x.parentElement.closest('tspan[x],tspan[dy]')), S = (L.length ? L : [t]).map(e => ({e, r: e.getBoundingClientRect(), s: e.textContent, chars: glyphs(e)}));
    if (L.length) {  // 不在定位 tspan 里的那几个字单独量
      const w = document.createTreeWalker(t, 4); let n;
      while (n = w.nextNode()) if (n.textContent.trim() && !L.some(x => x.contains(n))) { const g = document.createRange(), e = n.parentElement, q = getComputedStyle(e); g.selectNodeContents(n);
        S.push({e, r: g.getBoundingClientRect(), s: n.textContent, chars: {[[fam1(q), +q.fontWeight >= 600 ? 1 : 0, q.fontStyle === 'normal' ? 0 : 1].join('|')]: n.textContent}}) }
    }
    S.forEach(({e, r, s: txt, chars}, j) => {
      const c = getComputedStyle(e), m = e.getScreenCTM() || t.getScreenCTM(); if (!r.width) return;
      const runs = [e, ...e.querySelectorAll('tspan')].filter(x => [...x.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())).map(x => getComputedStyle(x)).filter(q => /^(baseline|0(px)?)$/.test(q.baselineShift || 'baseline'));  // 上下标可以小
      const size = Math.min(...(runs.length ? runs : [c]).map(q => parseFloat(q.fontSize))), miss = Object.keys(chars).map(q => q.split('|')[0]).find(f => !has(f));
      o.push({id: t.id || 'text#' + i, line: j, text: txt.trim().slice(0, 60), x: (r.left - z.e) * k, y: (r.top - z.f) * k, w: r.width * k, h: r.height * k,
        pt: size * Math.min(Math.hypot(m.a, m.b), Math.hypot(m.c, m.d)) * k / 25.4 * 72, font: miss || fam1(c), font_ok: !miss, fill: c.fill, chars, approx: Math.abs(m.b) > 1e-3 || !!t.querySelector('textPath')});
    });
  });
  if (o.length > 2000) throw Error(`文字有 ${o.length} 段，最多 2000 段：密集的数据标签先转成图形`);
  return o;
}

// 找出每个标记单元，规则见 check.py 开头
function units(svg) {
  const U = [], un = [], ok = e => (e.dataset.gapOk || '').split(/\s+/).filter(Boolean), lab = e => e.id || e.tagName + ':' + e.outerHTML.slice(0, 80);
  const add = (e, kind, text) => { U.push({id: e.id || e.tagName + '#' + U.length, kind, ok: ok(e), text}); e.setAttribute('data-u', U.length - 1) };
  const onlyText = e => e.tagName === 'text' || !!e.querySelector('text') && ![...e.querySelectorAll(DRAW)].some(x => x.tagName !== 'text' && !x.closest(S) && getComputedStyle(x).fill + getComputedStyle(x).stroke !== 'nonenone');
  const walk = (e, k) => {
    if (e.matches(S)) return;
    let q = e.dataset?.gap || null;
    if (q && !KINDS.includes(q)) { un.push(`${lab(e)}（data-gap="${q}" 不认识，只有 ${KINDS.join('、')}）`); q = null }
    if (q && !k) { add(e, q, onlyText(e)); k = q } else if (q && k === 'frame') { add(e, q, e.tagName === 'text'); k = q }
    if (k === 'frame' && !q && SHOWN.has(e.tagName)) {
      const f = e.closest('[data-u]');
      if (SHOWN.has(f.tagName) || f.dataset.shape || ['text', 'image', 'use'].includes(e.tagName)) { un.push(lab(e)); e.setAttribute('data-u', 'x') } else f.dataset.shape = 1;
    }
    if (!k && SHOWN.has(e.tagName)) un.push(lab(e));
    for (const x of e.children) walk(x, k);
  };
  for (const x of svg.children) walk(x, null);
  return {U, un};
}

async function mask(svg, i, kind, w, h) {
  const s = svg.cloneNode(true), e = s.querySelector(`[data-u="${i}"]`);
  e.classList.add('gshow'); e.querySelectorAll('[data-u]').forEach(x => x.style.display = 'none');
  s.querySelectorAll('image').forEach(x => { if (!e.contains(x) && !x.closest(S)) x.remove() });
  const st = document.createElementNS('http://www.w3.org/2000/svg', 'style');
  st.textContent = `svg *{visibility:hidden!important} svg :is(${S}):not(#_x),svg :is(${S}) *:not(#_x),svg .gshow:not(#_x),svg .gshow *:not(#_x){visibility:visible!important}`;
  s.append(st);
  const r = await raster(s, w, h); r.draw();
  const a = r.x.getImageData(0, 0, w, h).data, n = w * h, bits = new Uint8Array((n + 7) >> 3), lim = kind === 'item' ? 70 : kind === 'frame' ? 5 : 25;
  for (let p = 0, q = 3; p < n; p++, q += 4) if (a[q] > lim) bits[p >> 3] |= 128 >> (p & 7);
  await post('mask_' + i, bits);
}

(async () => {
  const job = await (await fetch('job.json')).json(), doc = new DOMParser().parseFromString(job.svg, 'image/svg+xml'), pe = doc.querySelector('parsererror');
  if (pe) throw Error('SVG 不是合法 XML：' + pe.textContent.replace(/\s+/g, ' ').slice(0, 200));
  const src = doc.documentElement, v = src.viewBox?.baseVal;
  if (!v || !v.width || !v.height) throw Error('SVG 根元素要有 viewBox（单位 mm）');
  const bad = [...doc.childNodes].filter(n => n.nodeType === 7).map(n => '<?' + n.target + '?>');
  document.addEventListener('securitypolicyviolation', e => bad.push('外部内容 ' + e.blockedURI.slice(0, 60)));  // 兜底：漏掉的外链会被 CSP 拦下并记在这里
  // Inkscape 之类的附加信息直接去掉；混进来的 HTML 元素（如 <h:meta http-equiv=refresh>）能把页面带走，去掉并报出来
  [...src.querySelectorAll('*')].forEach(e => { if (e.namespaceURI !== NS) { if (/xhtml/.test(e.namespaceURI) && !e.closest('foreignObject')) bad.push('HTML 元素 ' + e.localName); e.remove() } });
  src.querySelectorAll('script,foreignObject').forEach(e => { bad.push(e.localName + (e.id ? '#' + e.id : '')); e.remove() });
  [src, ...src.querySelectorAll('*')].forEach(e => { for (const a of [...e.attributes]) if (a.localName === 'href' && !/^\s*(#|data:)/i.test(a.value) && e.localName !== 'a') { bad.push(e.localName + ' → ' + a.value.slice(0, 60)); e.removeAttributeNode(a) }
    else if (/^on/i.test(a.localName)) { bad.push(e.localName + ' 的 ' + a.name); e.removeAttributeNode(a) }
    else if (a.localName !== 'href' && a.prefix !== 'xmlns' && a.name !== 'xmlns' && cssExternal(a.value)) { bad.push(`${e.localName} 的 ${a.name} → ${a.value.slice(0, 60)}`); e.removeAttributeNode(a) } });
  src.querySelectorAll('style').forEach(e => { const x = cssExternal(e.textContent); if (x) { bad.push('style → ' + x); e.remove() } });
  const px = d => [Math.max(1, Math.round(v.width * d)), Math.max(1, Math.round(v.height * d))], [W, H] = px(job.dpi / 25.4), [w, h] = px(job.ppmm);
  if (W * H > 8e7) throw Error(`要画 ${W}×${H} 像素，太大了，请调低 --dpi`);
  if (job.gap && w * h > 2e7) throw Error(`画布 ${v.width}×${v.height} mm 太大，量不了间距。viewBox 的单位应当是 mm`);
  const full = await raster(src, W, H); if (!job.clear) { full.x.fillStyle = '#fff'; full.x.fillRect(0, 0, W, H) } full.draw();  // clear：背景透明，给 PPT 里的小图片用
  await post('render.png', await full.c.convertToBlob({type: 'image/png'}));
  const live = document.importNode(src, true); live.style.display = 'block'; document.body.append(live); live.getBoundingClientRect(); await document.fonts.ready;
  const ids = {}; for (const e of [live, ...live.querySelectorAll('[id]')]) if (e.id) ids[e.id] = (ids[e.id] || 0) + 1;
  const out = {vb: [v.x, v.y, v.width, v.height], texts: texts(live), dup: Object.keys(ids).filter(i => ids[i] > 1), unsupported: bad, gap: [w, h]};
  if (job.gap) {
    const {U, un} = units(live); if (U.length > 600) throw Error(`标了 data-gap 的有 ${U.length} 个，最多 600 个：标在组件的组上，不要标每个零件`); out.units = U; out.unmarked = un;
    let i = 0; await Promise.all([0, 1].map(async () => { while (i < U.length) { const n = i++; if (U[n].kind !== 'bg') await mask(live, n, U[n].kind, w, h) } }));
  }
  await new Promise(r => setTimeout(r, 50)); out.unsupported = [...new Set(bad)];
  await post('result', JSON.stringify(out));
})().catch(e => post('error', String(e.message || e)));
