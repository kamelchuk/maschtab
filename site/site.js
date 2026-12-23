// Курс НБУ (офіційний відкритий API) — у шапці та в сайдбарі. Якщо недоступний, блок просто ховається.
(function(){
  var box=document.getElementById('fxbox'), top=document.getElementById('fx'), d=document.getElementById('fxdate');
  fetch('https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange?json').then(function(r){return r.json()}).then(function(a){
    var m={}; a.forEach(function(x){m[x.cc]=x});
    var f=function(v){return v.toFixed(2).replace('.',',')};
    if(top&&m.USD&&m.EUR) top.textContent='USD '+f(m.USD.rate)+' · EUR '+f(m.EUR.rate);
    if(box){box.innerHTML=['USD','EUR','PLN','GBP'].filter(function(c){return m[c]}).map(function(c){return '<div class="row"><span>'+c+' ('+m[c].txt+')</span><b>'+f(m[c].rate)+'</b></div>'}).join('')+'<span class="note">Джерело: НБУ</span>';}
    if(d&&m.USD) d.textContent='на '+m.USD.exchangedate;
  }).catch(function(){ if(box) box.closest('.box').hidden=true; });
})();
// Архів: дата в шапці, свіжі «Втрати» і «Головне зараз» на сторінках, що збираються один раз, перехід до дати.
(function(){
  var en=document.documentElement.lang==='en', now=new Date(), t=document.getElementById('today');
  try{ if(t) t.textContent=now.toLocaleDateString(en?'en-GB':'uk-UA',{weekday:'long',day:'numeric',month:'long',year:'numeric',timeZone:'Europe/Kyiv'}).replace(/ р\.$/,'').replace(/^./,function(c){return c.toUpperCase()}); }catch(e){}
  var live=document.querySelectorAll('[data-live]');
  if(live.length) fetch(en?'/en/live.json':'/live.json',{cache:'no-cache'}).then(function(r){return r.json()}).then(function(d){
    live.forEach(function(el){ var h=d[el.getAttribute('data-live')]; if(typeof h==='string') el.innerHTML=h; });
  }).catch(function(){});
  document.querySelectorAll('form[data-jump]').forEach(function(f){
    f.addEventListener('submit',function(ev){ ev.preventDefault(); var v=f.querySelector('input[type=date]').value; if(v) location.href=f.getAttribute('data-jump')+v+'/'; });
  });
})();
// Cookies: Google Analytics вмикається лише після «Погоджуюсь». Вибір зберігається в браузері; змінити його можна на /cookies/.
(function(){
  var m=document.querySelector('meta[name="ga-id"]'), id=m&&m.content, en=document.documentElement.lang==='en', K='maschtab-cookies', v=null;
  var get=function(){ try{ return localStorage.getItem(K); }catch(e){ return v; } };
  var set=function(x){ v=x; try{ if(x) localStorage.setItem(K,x); else localStorage.removeItem(K); }catch(e){} };
  function ga(){
    window.dataLayer=window.dataLayer||[]; window.gtag=function(){ window.dataLayer.push(arguments); };
    gtag('js',new Date()); gtag('config',id);
    var s=document.createElement('script'); s.async=true; s.src='https://www.googletagmanager.com/gtag/js?id='+id; document.head.appendChild(s);
  }
  function clear(){ // прибрати cookies аналітики, поставлені раніше
    document.cookie.split(';').forEach(function(c){ var n=c.split('=')[0].trim();
      if(/^_ga/.test(n)) ['','; domain='+location.hostname,'; domain=.'+location.hostname].forEach(function(d){ document.cookie=n+'=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/'+d; }); });
  }
  function ask(){
    var b=document.createElement('div'); b.className='consent'; b.setAttribute('role','region'); b.setAttribute('aria-label','Cookies');
    b.innerHTML=(en?'<p>We use Google Analytics cookies to see which stories are read. They are switched on only if you agree. <a href="/cookies/">More (in Ukrainian)</a></p>':'<p>Ми використовуємо cookies Google Analytics, щоб розуміти, які матеріали читають. Вони вмикаються лише з вашої згоди. <a href="/cookies/">Докладніше</a></p>')
      +'<div><button class="btn" type="button" data-c="all">'+(en?'I agree':'Погоджуюсь')+'</button><button class="btn" type="button" data-c="necessary">'+(en?'Necessary only':'Лише необхідні')+'</button></div>';
    b.addEventListener('click',function(ev){ var c=ev.target.getAttribute('data-c'); if(!c) return; set(c); b.remove(); if(c==='all') ga(); });
    document.body.appendChild(b);
  }
  if(id){ var c=get(); if(c==='all') ga(); else { clear(); if(c!=='necessary') ask(); } }
  document.querySelectorAll('[data-consent-reset]').forEach(function(x){ x.addEventListener('click',function(){ set(null); clear(); location.reload(); }); });
})();
