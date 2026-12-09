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
