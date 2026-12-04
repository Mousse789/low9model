/* Shared page behaviour: theme toggle, mobile menu, timestamps in the site timezone. */
(function(){
  var root=document.documentElement, tz=root.getAttribute('data-tz')||undefined;

  // theme — follows the OS until toggled; the choice is remembered per browser
  var tb=document.getElementById('theme-btn');
  function current(){
    var t=root.getAttribute('data-theme');
    if(t) return t;
    return window.matchMedia&&matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light';
  }
  if(tb) tb.addEventListener('click',function(){
    var next=current()==='dark'?'light':'dark';
    root.setAttribute('data-theme',next);
    try{localStorage.setItem('theme',next);}catch(e){}
  });

  // mobile menu
  var nav=document.getElementById('nav'), mb=document.getElementById('menu-btn');
  if(nav&&mb) mb.addEventListener('click',function(){
    mb.setAttribute('aria-expanded',nav.classList.toggle('open')?'true':'false');
  });

  // <time data-ts="ISO" data-fmt="date|datetime" [data-ago]>
  function ago(ms){
    var m=Math.round(ms/60000);
    if(m<1) return 'just now';
    if(m<60) return m+'m ago';
    var h=Math.round(m/60);
    if(h<48) return h+'h ago';
    return Math.round(h/24)+'d ago';
  }
  var els=document.querySelectorAll('time[data-ts]');
  for(var i=0;i<els.length;i++){
    var el=els[i], d=new Date(el.getAttribute('data-ts'));
    if(isNaN(d)) continue;
    var opts=el.getAttribute('data-fmt')==='date'
      ?{month:'short',day:'numeric',year:'numeric',timeZone:tz}
      :{month:'short',day:'numeric',hour:'numeric',minute:'2-digit',timeZone:tz,timeZoneName:'short'};
    try{el.textContent=d.toLocaleString('en-US',opts);}catch(e){}
    el.setAttribute('datetime',d.toISOString());
    if(el.hasAttribute('data-ago')){
      var s=document.createElement('span');
      s.className='ago'; s.textContent=' · '+ago(Date.now()-d.getTime());
      el.parentNode.insertBefore(s,el.nextSibling);
    }
  }
})();
