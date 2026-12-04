/* AI Trade charts: drawn at the container's real width and redrawn on resize.
   One y-axis per chart; hover shows a tooltip. */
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
  function bindTip(node, html){
    node.addEventListener('mousemove', function(e){
      tip.innerHTML = html; tip.style.display = 'block';
      var w = tip.offsetWidth, x = e.clientX + 14;
      if(x + w > window.innerWidth - 8) x = e.clientX - w - 14;
      tip.style.left = x + 'px'; tip.style.top = (e.clientY + 14) + 'px';
    });
    node.addEventListener('mouseleave', function(){ tip.style.display = 'none'; });
  }
  function niceTicks(lo, hi, n){
    var span = hi - lo || 1, step = Math.pow(10, Math.floor(Math.log10(span / n)));
    var err = span / n / step;
    step *= err >= 7.5 ? 10 : err >= 3.5 ? 5 : err >= 1.5 ? 2 : 1;
    var out = [];
    for(var v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(+v.toFixed(10));
    return out;
  }

  /* dots over time, optionally joined by a line and on a log scale */
  function dotChart(host, o){
    host.innerHTML = '';
    var W = host.clientWidth || 600, H = o.height || 230, P = {l: 50, r: 16, t: 18, b: 26};
    var svg = el('svg', {width: W, height: H, viewBox: '0 0 ' + W + ' ' + H}, host);
    var series = o.series || [{dots: o.dots, tone: o.tone, line: o.line}];
    var all = [];
    series.forEach(function(s){ all = all.concat(s.dots); });
    var xs = all.map(function(p){ return ts(p.t); });
    var ys = all.map(function(p){ return p.v; }).concat((o.hlines || []).map(function(h){ return h.v; }));
    var x0 = Math.min.apply(null, xs), x1 = Math.max.apply(null, xs), pad = (x1 - x0) * 0.05;
    x0 -= pad; x1 += pad;
    var log = !!o.log, f = log ? Math.log : function(v){ return v; };
    var y0 = log ? Math.min.apply(null, ys) / 1.5 : 0, y1 = Math.max.apply(null, ys) * (log ? 1.6 : 1.12);
    var X = function(t){ return P.l + (t - x0) / (x1 - x0) * (W - P.l - P.r); };
    var Y = function(v){ return H - P.b - (f(v) - f(y0)) / (f(y1) - f(y0)) * (H - P.t - P.b); };
    var ticks = log ? [1, 2, 5, 10, 20, 50, 100, 200].filter(function(v){ return v >= y0 && v <= y1; }) : niceTicks(y0, y1, 4);
    ticks.forEach(function(v){
      el('line', {x1: P.l, x2: W - P.r, y1: Y(v), y2: Y(v), 'class': 'grid'}, svg);
      txt(svg, P.l - 6, Y(v) + 4, o.yfmt(v), 'ax', 'end');
    });
    var n = Math.max(2, Math.floor((W - P.l) / 80)), months = Math.max(1, Math.round((x1 - x0) / 2.63e9 / n)), lastYear = null;
    for(var d = new Date(x0), m = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 1)); m.getTime() <= x1;
        m = new Date(Date.UTC(m.getUTCFullYear(), m.getUTCMonth() + months, 1))){
      var yr = m.getUTCFullYear();
      if(X(m.getTime()) > W - P.r - 14) break;   // a label this close to the edge would be cut off
      txt(svg, X(m.getTime()), H - 8, MON[m.getUTCMonth()] + (yr !== lastYear ? ' ' + yr : ''), 'ax', 'middle');
      lastYear = yr;
    }
    el('line', {x1: P.l, x2: W - P.r, y1: H - P.b, y2: H - P.b, 'class': 'base'}, svg);
    (o.hlines || []).forEach(function(h){
      el('line', {x1: P.l, x2: W - P.r, y1: Y(h.v), y2: Y(h.v), 'class': 'ref t-' + h.tone}, svg);
      txt(svg, P.l + 4, Y(h.v) - 5, h.label, 'reflbl', 'start');
    });
    series.forEach(function(s){
      if(s.line){
        el('path', {d: s.dots.map(function(p, i){ return (i ? 'L' : 'M') + X(ts(p.t)).toFixed(1) + ',' + Y(p.v).toFixed(1); }).join(''),
                    'class': 'ln t-' + s.tone}, svg);
      }
      var narrow = W < 520, last = s.dots.length - 1;
      s.dots.forEach(function(p, i){
        var g = el('g', {'class': 'dot t-' + (p.tone || s.tone)}, svg);
        el('circle', {cx: X(ts(p.t)), cy: Y(p.v), r: 11, 'class': 'hit'}, g);
        el('circle', {cx: X(ts(p.t)), cy: Y(p.v), r: 5, 'class': p.filled === false ? 'hollow' : 'solid'}, g);
        // on a phone, label only each line's first and last point so labels don't collide
        if(p.label && (!narrow || !o.series || i === 0 || i === last))
          txt(g, X(ts(p.t)), Y(p.v) + (s.below ? 18 : -10), p.label, 'dlbl', i === last && narrow ? 'end' : 'middle');
        bindTip(g, p.tip);
      });
    });
    if(o.legend){
      var lx = P.l + 6;
      series.forEach(function(s){
        el('rect', {x: lx, y: 4, width: 10, height: 3, rx: 1.5, 'class': 'fill t-' + s.tone}, svg);
        var t = txt(svg, lx + 14, 9, s.label, 'reflbl', 'start');
        lx += 14 + t.getComputedTextLength() + 16;
      });
    }
  }

  /* vertical bars; a bar with `values` is drawn as a side-by-side pair */
  function barChart(host, o){
    host.innerHTML = '';
    var W = host.clientWidth || 600, H = o.height || 230, P = {l: 46, r: 12, t: 22, b: o.under ? 44 : 28};
    var svg = el('svg', {width: W, height: H, viewBox: '0 0 ' + W + ' ' + H}, host);
    var vals = [];
    o.bars.forEach(function(b){ vals = vals.concat(b.values || [b.value]); });
    if(o.ref) vals.push(o.ref.v);
    var hi = Math.max.apply(null, vals) * 1.15;
    var Y = function(v){ return H - P.b - v / hi * (H - P.t - P.b); };
    niceTicks(0, hi, 4).forEach(function(v){
      el('line', {x1: P.l, x2: W - P.r, y1: Y(v), y2: Y(v), 'class': 'grid'}, svg);
      txt(svg, P.l - 6, Y(v) + 4, '$' + v + 'B', 'ax', 'end');
    });
    var slot = (W - P.l - P.r) / o.bars.length;
    o.bars.forEach(function(b, i){
      var cx = P.l + slot * (i + 0.5), g = el('g', {'class': 'bar'}, svg);
      el('rect', {x: cx - slot / 2, y: P.t, width: slot, height: H - P.t, 'class': 'hit'}, g);
      var vs = b.values || [b.value], tones = o.tones || [o.tone], bw = Math.min(40, slot * 0.62 / vs.length);
      vs.forEach(function(v, k){
        var x = cx - bw * vs.length / 2 + k * bw;
        el('rect', {x: x + 1, y: Y(v), width: bw - 2, height: Math.max(1, Y(0) - Y(v)), rx: 3, 'class': 'fill t-' + tones[k]}, g);
      });
      if(b.top) txt(g, cx, Y(Math.max.apply(null, vs)) - 6, b.top, 'bval', 'middle');
      txt(g, cx, H - P.b + 15, b.label, 'ax', 'middle');
      if(o.under) txt(g, cx, H - 8, b.under, 'under', 'middle');
      bindTip(g, b.tip);
    });
    el('line', {x1: P.l, x2: W - P.r, y1: Y(0), y2: Y(0), 'class': 'base'}, svg);
    if(o.ref){
      el('line', {x1: P.l, x2: W - P.r, y1: Y(o.ref.v), y2: Y(o.ref.v), 'class': 'ref t-' + o.ref.tone}, svg);
      txt(svg, P.l + 4, Y(o.ref.v) - 6, o.ref.label, 'reflbl', 'start');
    }
    if(o.legend){
      var lx = W - P.r;
      o.legend.slice().reverse().forEach(function(l, k){
        var t = txt(svg, lx, 10, l, 'reflbl', 'end'), w = t.getComputedTextLength();
        el('rect', {x: lx - w - 13, y: 2, width: 9, height: 9, rx: 2, 'class': 'fill t-' + o.tones[o.legend.length - 1 - k]}, svg);
        lx -= w + 26;
      });
    }
  }

  function draw(){
    var g = function(id){ return document.getElementById(id); };
    var rrDots = function(pts){ return pts.map(function(p){ return {t: p.t, v: p.v, filled: p.kind !== 'press', tip: p.tip, label: '$' + p.v + 'B'}; }); };
    if(g('ch-rr')) dotChart(g('ch-rr'), {log: true, height: 270, legend: true,
      series: [{dots: rrDots(D.rr), tone: 'acc', line: true, label: 'Anthropic'},
               {dots: rrDots(D.oai || []), tone: 'info', line: true, label: 'OpenAI (net of partners)', below: true}],
      yfmt: function(v){ return '$' + v + 'B'; }});
    if(g('ch-q')) barChart(g('ch-q'), {bars: D.quarters, tone: 'acc', under: true});
    if(g('ch-fund')) barChart(g('ch-fund'), {bars: D.funding.map(function(b){ return {label: b.label, values: b.values, tip: b.tip}; }),
      tones: ['neg', 'info'], legend: ['capex', 'operating cash flow']});
    if(g('ch-mat')) barChart(g('ch-mat'), {tone: 'neg',
      bars: D.maturities.map(function(b){ return {label: b.label, value: b.value, top: '$' + b.value.toFixed(1) + 'B', tip: b.tip}; }),
      ref: {v: D.liquidity, label: 'cash $' + D.liquidity.toFixed(1) + 'B', tone: 'pos'}});
    if(g('ch-cds')) dotChart(g('ch-cds'), {tone: 'neg',
      dots: D.cds.map(function(p){ return {t: p.t, v: p.v, filled: p.filled, tip: p.tip, label: p.filled ? p.v.toLocaleString() : ''}; }),
      hlines: [{v: 1000, label: '1,000 distressed', tone: 'neg'}, {v: 500, label: '500', tone: 'warn'}],
      yfmt: function(v){ return v.toLocaleString(); }});
  }
  draw();
  var rt; window.addEventListener('resize', function(){ clearTimeout(rt); rt = setTimeout(draw, 120); });
})();
