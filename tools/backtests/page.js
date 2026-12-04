/* Backtests page: interval ("forest") charts with a hover tooltip, and segmented controls. */
(function(){
  var D = window.BK || {};
  var tip = document.getElementById('bk-tip');

  function pct(x, d){ return (x*100).toFixed(d==null?1:d); }
  function signed(x){ var v = x*100; return (v>0?'+':'') + v.toFixed(1); }
  function evidence(lo, hi){
    if(lo > 0) return ['pos', 'clear edge'];
    if(hi < 0) return ['neg', 'worse than random'];
    return ['mut', 'no clear edge'];
  }
  function niceMax(m){
    var steps = [1, 2, 3, 5, 8, 10, 15, 20, 30, 50];
    for(var i=0;i<steps.length;i++) if(m <= steps[i]) return steps[i];
    return Math.ceil(m/10)*10;
  }

  // rows: [{label, sub, left, est, lo, hi, tip}] with est/lo/hi as fractions (0.048 = 4.8 pts)
  function forest(el, rows, opts){
    opts = opts || {};
    if(!rows || !rows.length){ el.innerHTML = '<div class="empty">No results yet — run the study.</div>'; return; }
    var m = 0;
    rows.forEach(function(r){ m = Math.max(m, Math.abs(r.lo*100), Math.abs(r.hi*100), Math.abs(r.est*100)); });
    var M = niceMax(Math.max(m, 1));
    var x = function(v){ return (50 + 50 * (v*100) / M).toFixed(2) + '%'; };
    var html = '', group = null;
    rows.forEach(function(r, i){
      var ev = evidence(r.lo, r.hi);
      if(r.group && r.group !== group){ group = r.group; html += '<div class="fg">' + group + '</div>'; }
      html += '<div class="fr" data-i="' + i + '">' +
        '<div class="fl"><b>' + r.label + '</b>' + (r.sub ? '<span>' + r.sub + '</span>' : '') + '</div>' +
        '<div class="fs">' + (r.left || '') + '</div>' +
        '<div class="fp"><span class="zero"></span>' +
          '<span class="ci t-' + ev[0] + '" style="left:' + x(Math.min(r.lo, r.hi)) + ';width:calc(' + x(Math.max(r.lo, r.hi)) + ' - ' + x(Math.min(r.lo, r.hi)) + ')"></span>' +
          '<span class="pt t-' + ev[0] + '" style="left:' + x(r.est) + '"></span></div>' +
        '<div class="fv"><b>' + signed(r.est) + '</b><span class="ev t-' + ev[0] + '">' + ev[1] + '</span></div>' +
      '</div>';
    });
    var ticks = [-M, -M/2, 0, M/2, M];
    html += '<div class="fr axis"><div class="fl"></div><div class="fs"></div><div class="fp">' +
      ticks.map(function(t){ return '<span class="tk" style="left:' + (50 + 50*t/M) + '%">' + (t>0?'+':'') + t + '</span>'; }).join('') +
      '</div><div class="fv"><span class="unit">' + (opts.unit || 'points') + '</span></div></div>';
    el.innerHTML = html;
    el.querySelectorAll('.fr[data-i]').forEach(function(row){
      row.addEventListener('mousemove', function(e){
        var r = rows[+row.dataset.i];
        tip.innerHTML = r.tip; tip.style.display = 'block';
        var w = tip.offsetWidth, px = e.clientX + 14;
        if(px + w > window.innerWidth - 8) px = e.clientX - w - 14;
        tip.style.left = px + 'px'; tip.style.top = (e.clientY + 14) + 'px';
      });
      row.addEventListener('mouseleave', function(){ tip.style.display = 'none'; });
    });
  }

  // ---------- section 1: signals vs random entry ----------
  var st = { h: D.defaultH || '20', u: D.defaultU, m: 'edge' };
  function drawSignals(){
    var el = document.getElementById('bk-signals');
    if(!el) return;
    var rows = ((D.signals || {})[st.u] || {})[st.h] || [];
    var same = st.m === 'sd';
    forest(el, rows.map(function(r){
      var est = same ? r.sd : r.edge, ci = same ? r.sd_ci : r.edge_ci;
      return { label: r.label, sub: r.sub,
        group: r.direction === 'short' ? 'High 9 · measured as shorts — a win is a falling price' : 'Low 9 · measured as buys',
        left: pct(r.win) + '% <span>vs ' + pct(same ? r.win - r.sd : r.base) + '%</span>',
        est: est, lo: ci[0], hi: ci[1],
        tip: '<b>' + r.label + ' · ' + r.sub + '</b>' +
             '<div>' + r.n.toLocaleString() + ' signals on ' + r.dates.toLocaleString() + ' days</div>' +
             '<div>win rate ' + pct(r.win) + '% (95% ' + pct(r.win_ci[0]) + '–' + pct(r.win_ci[1]) + ')</div>' +
             '<div>random ' + (r.direction === 'short' ? 'shorts' : 'entries') + ' ' + pct(r.base) + '% · same-day ' + pct(r.win - r.sd) + '%</div>' +
             '<div>average trade ' + signed(r.net) + '% · vs S&amp;P ' + signed(r.exc) + '%</div>' };
    }));
  }

  // ---------- section 2: pre-registered regime test ----------
  var pr = { u: 'E1' };
  function drawPrereg(){
    var el = document.getElementById('bk-prereg');
    if(!el || !D.prereg) return;
    forest(el, (D.prereg.rows[pr.u] || []).map(function(r){
      return { label: r.side, group: r.label, left: r.n.toLocaleString() + ' <span>signals</span>',
        est: r.sd, lo: r.ci[0], hi: r.ci[1],
        tip: '<b>' + r.label + ' · ' + r.side + '</b><div>' + r.n.toLocaleString() + ' signals, 20-day hold</div>' +
             '<div>same-day edge ' + signed(r.sd) + ' (95% ' + signed(r.ci[0]) + ' to ' + signed(r.ci[1]) + ')</div>' };
    }));
  }

  // ---------- section 3: pre-registered RSI / ensemble test ----------
  var rs = { p: 'holdout' };
  function drawRsi(){
    var el = document.getElementById('bk-rsi');
    if(!el || !D.rsi) return;
    forest(el, (D.rsi[rs.p] || []).map(function(r){
      var lvl = Math.round(r.level * 100);
      return { label: r.label, sub: r.sub, group: r.group,
        left: pct(r.win) + '% <span>vs ' + pct(r.win - r.sd) + '%</span>',
        est: r.sd, lo: r.ci[0], hi: r.ci[1],
        tip: '<b>' + r.label + '</b><div>' + r.sub + '</div>' +
             '<div>' + r.n.toLocaleString() + ' signals on ' + r.dates.toLocaleString() + ' days</div>' +
             '<div>win rate ' + pct(r.win) + '% · random ' + pct(r.base) + '% · same day ' + pct(r.win - r.sd) + '%</div>' +
             '<div>same-day edge ' + signed(r.sd) + ' (' + lvl + '% range ' + signed(r.ci[0]) + ' to ' + signed(r.ci[1]) + ')</div>' };
    }));
  }

  // segmented controls: <div class="seg" data-key="h" data-target="signals"><button data-v="5">
  document.querySelectorAll('.seg[data-key]').forEach(function(seg){
    seg.querySelectorAll('button').forEach(function(b){
      b.addEventListener('click', function(){
        seg.querySelectorAll('button').forEach(function(x){ x.classList.remove('on'); x.setAttribute('aria-pressed', 'false'); });
        b.classList.add('on'); b.setAttribute('aria-pressed', 'true');
        if(seg.dataset.target === 'prereg'){ pr[seg.dataset.key] = b.dataset.v; drawPrereg(); }
        else if(seg.dataset.target === 'rsi'){ rs[seg.dataset.key] = b.dataset.v; drawRsi(); }
        else { st[seg.dataset.key] = b.dataset.v; drawSignals(); }
      });
    });
  });
  drawSignals(); drawPrereg(); drawRsi();
})();
