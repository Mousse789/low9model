/* Backtest universe toggle. */
(function(){
  var seg = document.getElementById('bt-useg');
  if(!seg) return;
  seg.querySelectorAll('button').forEach(function(b){
    b.addEventListener('click', function(){
      seg.querySelectorAll('button').forEach(function(x){ x.classList.toggle('on', x === b); });
      document.querySelectorAll('.bt-u').forEach(function(t){ t.hidden = t.dataset.u !== b.dataset.v; });
    });
  });
})();

/* Low-9 / High-9 P/E filter: low-9 rows keep P/E <= slider, high-9 rows keep P/E >= slider.
   Names with no trailing earnings, and the ★ double-9 lists, are never hidden. */
(function(){
  var lowr=document.getElementById('lowr'), highr=document.getElementById('highr'),
      lowv=document.getElementById('lowv'), highv=document.getElementById('highv'),
      showall=document.getElementById('showall'), matchinfo=document.getElementById('matchinfo');
  if(!lowr) return;
  var rows=Array.prototype.slice.call(document.querySelectorAll('tr.row'));
  function apply(){
    var lo=+lowr.value, hi=+highr.value, all=showall.checked;
    lowv.textContent=lo; highv.textContent=hi;
    rows.forEach(function(tr){
      if(tr.dataset.nofilter==='1'){tr.style.display=''; return;}   // ★ double-9 list always shows
      var noearn=tr.dataset.noearn==='1';
      var pe=tr.dataset.pe===''?null:parseFloat(tr.dataset.pe);
      var isLow=tr.classList.contains('low');
      var vis;
      if(all) vis=true;
      else if(noearn||pe===null||isNaN(pe)) vis=true; // always show flagged / missing
      else if(isLow) vis=pe<=lo;
      else vis=pe>=hi;
      tr.style.display=vis?'':'none';
    });
    document.querySelectorAll('table.data').forEach(function(t){
      var trs=t.querySelectorAll('tr.row');
      if(!trs.length) return;
      var shown=Array.prototype.filter.call(trs,function(r){return r.style.display!=='none';}).length;
      var emp=t.querySelector('tr.emptyrow');
      if(emp) emp.style.display=(shown===0)?'':'none';
    });
    var vis=rows.filter(function(r){return r.style.display!=='none';}).length;
    var cf=rows.filter(function(r){return r.style.display!=='none' &&
      (r.classList.contains('conf')||r.classList.contains('conf2'));}).length;
    matchinfo.innerHTML=vis+' of '+rows.length+' rows pass the P/E filter'+
      (cf?' · <span class="cfx">★ '+cf+' double 9</span>':'');
  }
  lowr.addEventListener('input',apply); highr.addEventListener('input',apply);
  showall.addEventListener('change',apply); apply();
})();
