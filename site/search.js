// Пошук Maschtab: статичний індекс заголовків по місяцях (/search/uk/РРРР-ММ.json), від найновіших.
(function(){
  var form=document.getElementById('sform'); if(!form) return;
  var en=form.getAttribute('data-lang')==='en', base=en?'/search/en/':'/search/uk/';
  var q=document.getElementById('q'), sr=document.getElementById('sr'), stat=document.getElementById('sstat'), box=document.getElementById('sres'), ol=box.querySelector('ol'), more=document.getElementById('smore');
  var MON=en?['January','February','March','April','May','June','July','August','September','October','November','December']:['січня','лютого','березня','квітня','травня','червня','липня','серпня','вересня','жовтня','листопада','грудня'];
  var MONN=en?MON:['січні','лютому','березні','квітні','травні','червні','липні','серпні','вересні','жовтні','листопаді','грудні'];
  var idx=null, cache={}, run=0, shown=0, mi=0, words=[], rub='', LIMIT=50;
  function norm(s){return (s||'').toLowerCase().replace(/[’ʼ`´]/g,"'").replace(/ё/g,'е').replace(/[«»"“”.,:;!?()\[\]—–-]+/g,' ')}
  function kyiv(min){var d=new Date(min*60000);try{var p=new Intl.DateTimeFormat('en-GB',{timeZone:'Europe/Kyiv',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).formatToParts(d),o={};p.forEach(function(x){o[x.type]=x.value});return o}catch(e){return {year:d.getFullYear(),month:('0'+(d.getMonth()+1)).slice(-2),day:('0'+d.getDate()).slice(-2),hour:('0'+d.getHours()).slice(-2),minute:('0'+d.getMinutes()).slice(-2)}}}
  function li(r){
    var o=kyiv(r[1]), a=document.createElement('a'), l=document.createElement('li'), tm=document.createElement('time'), tag=document.createElement('span'), src=document.createElement('span');
    tm.textContent=o.hour+':'+o.minute; a.href=(en?'/en/news/':'/news/')+r[0]+'/';
    tag.className='tag'; tag.textContent=(idx.rub[r[2]]||'').toUpperCase(); a.appendChild(tag); a.appendChild(document.createTextNode(r[3]));
    src.className='src'; src.textContent=(+o.day)+' '+MON[+o.month-1]+' '+o.year+(en?' · via ':' · за ')+r[4]; a.appendChild(src);
    l.appendChild(tm); l.appendChild(a); return l;
  }
  function load(m){ if(cache[m]) return Promise.resolve(cache[m]); return fetch(base+m+'.json').then(function(r){return r.json()}).then(function(rows){rows.forEach(function(r){r.n=norm(r[3]+' '+r[4])}); cache[m]=rows; return rows}); }
  function monthName(m){return MONN[+m.slice(5)-1]+' '+m.slice(0,4)}
  function step(my){
    if(my!==run) return;
    if(mi>=idx.months.length){ more.hidden=true; stat.textContent=shown?(en?'Found '+shown+' — end of archive.':'Знайдено '+shown+' — це весь архів.'):(en?'Nothing found. Try fewer or different words.':'Нічого не знайдено. Спробуйте інші або менше слів.'); return; }
    var m=idx.months[mi][0]; stat.textContent=(en?'Searching '+monthName(m)+'… found ':'Шукаю в '+monthName(m)+'… знайдено ')+shown;
    load(m).then(function(rows){
      if(my!==run) return;
      rows.forEach(function(r){ if(rub!==''&&String(r[2])!==rub) return; for(var i=0;i<words.length;i++) if(r.n.indexOf(words[i])<0) return; ol.appendChild(li(r)); shown++; });
      box.hidden=!shown; mi++;
      if(shown>=LIMIT && mi<idx.months.length){ more.hidden=false; stat.textContent=(en?'Found '+shown+' in recent stories (to ':'Знайдено '+shown+' у новинах до ')+monthName(m)+(en?').':' включно).'); LIMIT=shown+50; return; }
      step(my);
    }).catch(function(){ stat.textContent=en?'Search is unavailable right now. Please try later.':'Пошук зараз недоступний. Спробуйте пізніше.'; });
  }
  function start(){
    words=norm(q.value).split(/\s+/).filter(function(w){return w.length>0}); rub=sr.value; if(!words.length) return;
    run++; shown=0; mi=0; LIMIT=50; ol.innerHTML=''; box.hidden=true; more.hidden=true;
    var u=new URL(location.href); u.searchParams.set('q',q.value); if(rub) u.searchParams.set('r',rub); else u.searchParams.delete('r'); history.replaceState(null,'',u);
    var my=run; (idx?Promise.resolve(idx):fetch(base+'index.json',{cache:'no-cache'}).then(function(r){return r.json()}).then(function(d){idx=d;return d})).then(function(){step(my)}).catch(function(){stat.textContent=en?'Search is unavailable right now.':'Пошук зараз недоступний.'});
  }
  form.addEventListener('submit',function(ev){ev.preventDefault(); start();});
  more.addEventListener('click',function(){more.hidden=true; step(run);});
  var p=new URLSearchParams(location.search); if(p.get('q')){ q.value=p.get('q'); if(p.get('r')) sr.value=p.get('r'); start(); }
})();
