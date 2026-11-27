/* AI Trade page charts: drawn at the container's real width (so text stays readable on a
   phone) and redrawn on resize. One y-axis per chart; hover shows a tooltip. */
(function(){
  var D = window.AI || {};
  var tip = document.getElementById('ai-tip');
  var NS = 'http://www.w3.org/2000/svg';
  var MON = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];

  function el(name, attrs, parent){
    var e = document.createElementNS(NS, name);
    for(var k in attrs) e.setAttribute(k, attrs[k]);
    if(parent) parent.appendChild(e);
    return e;
  }
  function txt(parent, x, y, s, cls, anchor){
    var t = el('text', {x: x, y: y, 'class': cls || 'ax', 'text-anchor': anchor || 'start'}, parent);
    t.textContent = s; return t;
  }
  function ts(d){ return Date.parse(d + 'T00:00:00Z'); }
  function fmtDate(t, withYear){
    var d = new Date(t); return MON[d.getUTCMonth()] + (withYear ? ' ' + d.getUTCFullYear() : '');
  }
  function showTip(e, html){
    tip.innerHTML = html; tip.style.display = 'block';
    var w = tip.offsetWidth, x = e.clientX + 14;
    if(x + w > window.innerWidth - 8) x = e.clientX - w - 14;
    tip.style.left = x + 'px'; tip.style.top = (e.clientY + 14) + 'px';
  }
  function hideTip(){ tip.style.display = 'none'; }
  function bindTip(node, html){
    node.addEventListener('mousemove', function(e){ showTip(e, html); });
    node.addEventListener('mouseleave', hideTip);
  }
  function niceTicks(lo, hi, n){
    var span = hi - lo || 1, step = Math.pow(10, Math.floor(Math.log10(span / n)));
    var err = span / n / step;
    step *= err >= 7.5 ? 10 : err >= 3.5 ? 5 : err >= 1.5 ? 2 : 1;
    var out = [], v = Math.ceil(lo / step) * step;
    for(; v <= hi + 1e-9; v += step) out.push(+v.toFixed(10));
    return out;
  }

  /* ---------- line / dot chart ---------- */
  function lineChart(host, o){
    host.innerHTML = '';
    var W = host.clientWidth || 600, H = o.height || 230, P = {l: 52, r: 16, t: 14, b: 26};
    var svg = el('svg', {width: W, height: H, viewBox: '0 0 ' + W + ' ' + H}, host);
    var all = [];
    (o.series || []).forEach(function(s){ s.pts.forEach(function(p){ all.push([ts(p[0]), p[1]]); }); });
    (o.dots || []).forEach(function(p){ all.push([ts(p.t), p.v]); });
    (o.hlines || []).forEach(function(h){ all.push([null, h.v]); });
    var xs = all.filter(function(p){ return p[0] !== null; }).map(function(p){ return p[0]; });
    var ys = all.map(function(p){ return p[1]; });
    var x0 = o.xmin ? ts(o.xmin) : Math.min.apply(null, xs), x1 = Math.max.apply(null, xs);
    if(o.xpad){ var pad = (x1 - x0) * o.xpad; x0 -= pad; x1 += pad; }
    var y0 = o.ymin !== undefined ? o.ymin : Math.min.apply(null, ys), y1 = Math.max.apply(null, ys);
    var log = !!o.log, f = log ? Math.log : function(v){ return v; };
    if(!log){ var yp = (y1 - y0) * 0.08 || 1; y1 += yp; if(o.ymin === undefined) y0 -= yp; }
    else { y0 = y0 / 1.4; y1 = y1 * 1.4; }
    var X = function(t){ return P.l + (t - x0) / (x1 - x0 || 1) * (W - P.l - P.r); };
    var Y = function(v){ return H - P.b - (f(v) - f(y0)) / (f(y1) - f(y0) || 1) * (H - P.t - P.b); };
    var ticks = log ? [0.5, 1, 2, 5, 10, 20, 50, 100, 200].filter(function(v){ return v >= y0 && v <= y1; })
                    : niceTicks(y0, y1, 4);
    ticks.forEach(function(v){
      el('line', {x1: P.l, x2: W - P.r, y1: Y(v), y2: Y(v), 'class': 'grid'}, svg);
      txt(svg, P.l - 6, Y(v) + 4, (o.yfmt || String)(v), 'ax', 'end');
    });
    var DAY = 864e5, nlab = Math.max(3, Math.floor((W - P.l) / 70));
    if(x1 - x0 < 75 * DAY){                       // short history: label days
      var step = Math.max(1, Math.ceil((x1 - x0) / DAY / nlab));
      for(var t = x0; t <= x1 + 1; t += step * DAY){
        var dd = new Date(t); txt(svg, X(t), H - 8, MON[dd.getUTCMonth()] + ' ' + dd.getUTCDate(), 'ax', 'middle');
      }
    } else {
      var months = Math.max(1, Math.round((x1 - x0) / 2.63e9 / nlab));
      var d = new Date(x0); d = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 1));
      var lastYear = null;
      for(; d.getTime() <= x1; d = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + months, 1))){
        var tm = d.getTime(), yr = d.getUTCFullYear();
        txt(svg, X(tm), H - 8, fmtDate(tm, yr !== lastYear), 'ax', 'middle'); lastYear = yr;
      }
    }
    el('line', {x1: P.l, x2: W - P.r, y1: H - P.b, y2: H - P.b, 'class': 'base'}, svg);
    (o.hlines || []).forEach(function(h){
      el('line', {x1: P.l, x2: W - P.r, y1: Y(h.v), y2: Y(h.v), 'class': 'ref t-' + (h.tone || 'mut')}, svg);
      txt(svg, W - P.r - 4, Y(h.v) - 5, h.label, 'reflbl', 'end');
    });
    (o.series || []).forEach(function(s){
      if(!s.pts.length) return;
      var dpath = s.pts.map(function(p, i){ return (i ? 'L' : 'M') + X(ts(p[0])).toFixed(1) + ',' + Y(p[1]).toFixed(1); }).join('');
      el('path', {d: dpath, 'class': 'ln t-' + (s.tone || 'info') + (s.dash ? ' dash' : '')}, svg);
    });
    (o.dots || []).forEach(function(p){
      var g = el('g', {'class': 'dot t-' + (p.tone || 'info')}, svg);
      el('circle', {cx: X(ts(p.t)), cy: Y(p.v), r: 11, 'class': 'hit'}, g);
      el('circle', {cx: X(ts(p.t)), cy: Y(p.v), r: 5, 'class': p.filled === false ? 'hollow' : 'solid'}, g);
      if(p.label) txt(g, X(ts(p.t)), Y(p.v) - 10, p.label, 'dlbl', 'middle');
      bindTip(g, p.tip);
    });
    if(o.crosshair && o.series && o.series.length){
      var cross = el('line', {y1: P.t, y2: H - P.b, 'class': 'cross', visibility: 'hidden'}, svg);
      var marks = o.series.map(function(s){ return el('circle', {r: 4, 'class': 'mk t-' + (s.tone || 'info'), visibility: 'hidden'}, svg); });
      var rect = el('rect', {x: P.l, y: P.t, width: W - P.l - P.r, height: H - P.t - P.b, 'class': 'hover'}, svg);
      rect.addEventListener('mousemove', function(e){
        var bx = svg.getBoundingClientRect(), mx = e.clientX - bx.left;
        var t = x0 + (mx - P.l) / (W - P.l - P.r) * (x1 - x0), lines = [], date = null;
        o.series.forEach(function(s, i){
          var best = null, bd = Infinity;
          s.pts.forEach(function(p){ var dd = Math.abs(ts(p[0]) - t); if(dd < bd){ bd = dd; best = p; } });
          if(!best) return;
          date = best[0];
          marks[i].setAttribute('cx', X(ts(best[0]))); marks[i].setAttribute('cy', Y(best[1]));
          marks[i].setAttribute('visibility', 'visible');
          lines.push('<span class="sw t-' + (s.tone || 'info') + '"></span>' + s.label + ': <b>' + (o.vfmt || o.yfmt || String)(best[1]) + '</b>');
        });
        cross.setAttribute('x1', mx); cross.setAttribute('x2', mx); cross.setAttribute('visibility', 'visible');
        showTip(e, '<b>' + date + '</b><br>' + lines.join('<br>'));
      });
      rect.addEventListener('mouseleave', function(){
        hideTip(); cross.setAttribute('visibility', 'hidden');
        marks.forEach(function(m){ m.setAttribute('visibility', 'hidden'); });
      });
    }
  }

  /* ---------- bar chart (vertical or horizontal) ---------- */
  function barChart(host, o){
    host.innerHTML = '';
    var W = host.clientWidth || 600, bars = o.bars;
    if(o.horizontal){
      var rowH = 22, H = bars.length * rowH + 24, L = 58, R = 46;
      var svg = el('svg', {width: W, height: H, viewBox: '0 0 ' + W + ' ' + H}, host);
      var lo = Math.min(0, Math.min.apply(null, bars.map(function(b){ return b.value; })));
      var X = function(v){ return L + (v - lo) / (0 - lo || 1) * (W - L - R); };
      niceTicks(lo, 0, 4).forEach(function(v){
        el('line', {x1: X(v), x2: X(v), y1: 4, y2: H - 20, 'class': 'grid'}, svg);
        txt(svg, X(v), H - 6, v + '%', 'ax', 'middle');
      });
      bars.forEach(function(b, i){
        var y = 6 + i * rowH, g = el('g', {'class': 'bar t-' + (b.tone || 'neg')}, svg);
        el('rect', {x: 0, y: y - 3, width: W, height: rowH, 'class': 'hit'}, g);
        txt(g, L - 8, y + 12, b.label, 'blbl', 'end');
        el('rect', {x: X(b.value), y: y + 2, width: Math.max(1, X(0) - X(b.value)), height: rowH - 8, rx: 2, 'class': 'fill'}, g);
        txt(g, X(0) + 5, y + 13, Math.round(b.value) + '%', 'bval', 'start');
        bindTip(g, b.tip);
      });
      return;
    }
    var H = o.height || 230, P = {l: 46, r: 12, t: 22, b: o.under ? 44 : 28};
    var svg = el('svg', {width: W, height: H, viewBox: '0 0 ' + W + ' ' + H}, host);
    var hi = Math.max.apply(null, bars.map(function(b){ return b.value; }).concat(o.ref ? [o.ref.v] : [])) * 1.12;
    var Y = function(v){ return H - P.b - v / hi * (H - P.t - P.b); };
    niceTicks(0, hi, 4).forEach(function(v){
      el('line', {x1: P.l, x2: W - P.r, y1: Y(v), y2: Y(v), 'class': 'grid'}, svg);
      txt(svg, P.l - 6, Y(v) + 4, (o.yfmt || String)(v), 'ax', 'end');
    });
    var slot = (W - P.l - P.r) / bars.length, bw = Math.min(46, slot * 0.62);
    bars.forEach(function(b, i){
      var cx = P.l + slot * (i + 0.5), g = el('g', {'class': 'bar t-' + (b.tone || o.tone || 'info')}, svg);
      el('rect', {x: cx - slot / 2, y: P.t, width: slot, height: H - P.t, 'class': 'hit'}, g);
      el('rect', {x: cx - bw / 2, y: Y(b.value), width: bw, height: Math.max(1, Y(0) - Y(b.value)), rx: 3, 'class': 'fill'}, g);
      if(b.top) txt(g, cx, Y(b.value) - 6, b.top, 'bval', 'middle');
      txt(g, cx, H - P.b + 15, b.label, 'ax', 'middle');
      if(o.under) txt(g, cx, H - 8, b.under, 'under', 'middle');
      bindTip(g, b.tip);
    });
    el('line', {x1: P.l, x2: W - P.r, y1: Y(0), y2: Y(0), 'class': 'base'}, svg);
    if(o.ref){
      el('line', {x1: P.l, x2: W - P.r, y1: Y(o.ref.v), y2: Y(o.ref.v), 'class': 'ref t-' + (o.ref.tone || 'pos')}, svg);
      txt(svg, P.l + 4, Y(o.ref.v) - 6, o.ref.label, 'reflbl', 'start');
    }
  }

  /* ---------- the page's charts ---------- */
  function rebase(pts){ var b = pts.length ? pts[0][1] : 1; return pts.map(function(p){ return [p[0], 100 * p[1] / b]; }); }
  function draw(){
    var g = function(id){ return document.getElementById(id); };
    if(g('ch-cds')) lineChart(g('ch-cds'), {
      dots: D.cds.map(function(p){ return {t: p.t, v: p.v, filled: p.filled, tone: 'neg', tip: p.tip,
                                           label: p.filled ? p.v.toLocaleString() : ''}; }),
      hlines: [{v: 1000, label: '1,000 = distressed', tone: 'neg'}, {v: 500, label: '500', tone: 'warn'}],
      ymin: 0, xpad: 0.06, yfmt: function(v){ return v.toLocaleString(); }});
    if(g('ch-mat')) barChart(g('ch-mat'), {
      bars: D.maturities.map(function(b){ return {label: b.label, value: b.value, tone: 'neg', top: '$' + b.value.toFixed(1) + 'B', tip: b.tip}; }),
      ref: {v: D.liquidity, label: 'liquidity $' + D.liquidity.toFixed(1) + 'B', tone: 'pos'},
      yfmt: function(v){ return '$' + v + 'B'; }});
    if(g('ch-crwv')) lineChart(g('ch-crwv'), {series: [{pts: D.crwv, label: 'CRWV', tone: 'info'}], crosshair: true,
      yfmt: function(v){ return '$' + Math.round(v); }, vfmt: function(v){ return '$' + v.toFixed(2); }});
    if(g('ch-rr')) lineChart(g('ch-rr'), {log: true, height: 280, xpad: 0.03,
      series: [{pts: D.rr.map(function(p){ return [p.t, p.v]; }), label: 'run-rate', tone: 'acc'}],
      dots: D.rr.map(function(p){ return {t: p.t, v: p.v, filled: p.kind !== 'press', tone: p.kind === 'filing' ? 'acc' : 'info',
                                          tip: p.tip, label: '$' + p.v + 'B'}; }),
      yfmt: function(v){ return '$' + v + 'B'; }});
    if(g('ch-q')) barChart(g('ch-q'), {bars: D.quarters, tone: 'acc', under: true, yfmt: function(v){ return '$' + v + 'B'; }});
    if(g('ch-ant')) lineChart(g('ch-ant'), {series: [{pts: D.ant, label: 'ANT', tone: 'acc'}], height: 170, crosshair: true,
      hlines: [{v: D.ipo, label: 'IPO $' + D.ipo, tone: 'mut'}], yfmt: function(v){ return '$' + Math.round(v); },
      vfmt: function(v){ return '$' + v.toFixed(2); }});
    if(g('ch-sox')) lineChart(g('ch-sox'), {series: [{pts: rebase(D.sox), label: 'Semis (SOX)', tone: 'neg'},
                                                     {pts: rebase(D.spy), label: 'S&P 500', tone: 'info'}], crosshair: true,
      hlines: [{v: 100, label: '', tone: 'mut'}], yfmt: function(v){ return Math.round(v); }, vfmt: function(v){ return v.toFixed(1); }});
    if(g('ch-dd')) barChart(g('ch-dd'), {horizontal: true, bars: D.dd.map(function(b){
      return {label: b.label, value: b.value, tip: b.tip, tone: b.value <= -30 ? 'neg' : b.value <= -15 ? 'warn' : 'pos'}; })});
    if(g('ch-hy')) lineChart(g('ch-hy'), {series: [{pts: D.hy, label: 'HY spread', tone: 'info'}], height: 170, crosshair: true,
      hlines: [{v: 4, label: '4% watch', tone: 'warn'}, {v: 5.5, label: '5.5% danger', tone: 'neg'}],
      yfmt: function(v){ return v + '%'; }, vfmt: function(v){ return v.toFixed(2) + '%'; }});
  }
  draw();
  var rt; window.addEventListener('resize', function(){ clearTimeout(rt); rt = setTimeout(draw, 120); });
})();
