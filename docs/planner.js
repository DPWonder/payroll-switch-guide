/* Payroll Switch Guide: the switch planner. Reads window.PLANNER (each provider's own readings on switch time, and the
   longest number of days they state) and window.PLANNER_CTA (each provider's button), both inlined by build.py.
   Lists providers alphabetically, never by fit. No libraries, nothing stored. */
(function(){
  var P=window.PLANNER,C=window.PLANNER_CTA||{},box=document.getElementById("planner");
  if(!P||!box)return;
  var M=["January","February","March","April","May","June","July","August","September","October","November","December"];
  var H="hr"+"ef";   // crawlers read a literal address attribute in this file as a link and asked for it (404s, 2026-12-05)
  function esc(s){return String(s).replace(/[&<>"']/g,function(c){return{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c];});}
  function iso(d){return d.getFullYear()+"-"+("0"+(d.getMonth()+1)).slice(-2)+"-"+("0"+d.getDate()).slice(-2);}
  function long(s){var p=s.split("-");return M[+p[1]-1]+" "+(+p[2])+", "+p[0];}
  function short(u){var a=document.createElement("a");a.href=u;var s=a.hostname.replace(/^www\./,"")+a.pathname.replace(/\/$/,"");return s.length>60?s.slice(0,57)+"...":s;}
  function sentence(v){v=v.trim();if(v&&".!?)".indexOf(v.slice(-1))<0)v+=".";return v.charAt(0).toUpperCase()+v.slice(1);}
  // business days after today and before the date, bank holidays off (the same list build.py counts with, 12-14)
  var HOL=window.PLANNER_HOL||[];
  function bdays(when){var n=0,x=new Date(today);x.setDate(x.getDate()+1);while(x<when){var w=x.getDay();if(w&&w<6&&HOL.indexOf(iso(x))<0)n++;x.setDate(x.getDate()+1);}return n;}
  // the last day to send payroll for a payday, n business days before it: some providers' times run to that day, not to the payday (sent_bd, 2026-12-22)
  function sent(when,n){var x=new Date(when);while(n>0){x.setDate(x.getDate()-1);var w=x.getDay();if(w&&w<6&&HOL.indexOf(iso(x))<0)n--;}return x;}
  function midnight(d){return new Date(d.getFullYear(),d.getMonth(),d.getDate());}
  // default date: in December the first Friday at least two weeks away, as in the date-and-cost box (January 1 is a bank holiday, 2026-12-22), else 30 days from today
  var today=midnight(new Date()),start=new Date(today);
  if(today.getMonth()===11){start.setDate(start.getDate()+14);while(start.getDay()!==5||HOL.indexOf(iso(start))>=0)start.setDate(start.getDate()+1);}
  else start.setDate(start.getDate()+30);
  var rows=P.slice().sort(function(a,b){return a.name.localeCompare(b.name);});
  function btn(p){
    var c=C[p.slug];if(!c||!c.url)return"";
    var rel=c.sponsored?"sponsored nofollow noopener":"noopener";
    var ext=/^https?:/.test(c.url)&&c.url.indexOf(location.hostname)<0;
    return'<div class="pl-cta"><a class="btn'+(c.sponsored?'':' btn--sec')+'" '+H+'="'+esc(c.url)+'" rel="'+rel+'"'+(ext?' target="_blank"':'')+' data-out="'+esc(p.slug)+'" data-pos="planner">'+esc(c.label)+'</a>'+
      (c.note?'<p class="pl-fine">'+esc(c.note)+'</p>':"")+"</div>";
  }
  function said(p){
    if(!p.stated.length)return'<p class="pl-said">Its pages read did not state a time.</p>';
    return p.stated.map(function(s){
      return'<p class="pl-said">'+esc(sentence(s.value))+' <span class="pl-src">Source: <a '+H+'="'+esc(s.url)+'" rel="noopener">'+esc(short(s.url))+"</a>, read "+long(s.date_read)+
        (s.summary_only?" (seen only through a page summary, not confirmed in the page's own text)":"")+".</span></p>";
    }).join("");
  }
  // the one rule for "does it fit" (make_planner.status() is the same rule; check.py runs both and compares, 12-14).
  // "none" only when there is no number at all (Toast's readings begin "No ... stated" but carry four to six weeks);
  // a lead time in business days (Justworks: history reports 6-15 business days before) is set against business days.
  function none(p){return !p.stated.length||p.stated.every(function(s){return/^(not stated|no\b[^.]*\bstated)/i.test(s.value.trim());});}
  function status(p,days,bd){
    if(p.max_days==null&&p.lead_bd==null)return none(p)?["none","Its pages state no time"]:["vague","Its stated time gives no number of days to compare"];
    if(p.lead_bd!=null&&p.lead_bd>bd)return["long","Its pages ask for up to "+p.lead_bd+" business days before the first payroll"+(p.lead_words?" (the long end of "+p.lead_words+")":"")+"; you have "+bd];
    if(p.max_days==null)return["vague","Its stated time gives no number of days to compare"];
    return p.max_days<=days?["fits","Its stated time fits before your date"]:["long","Its stated time is longer than the days you have"];
  }
  // the words beside the verdict once the shortest stated time is known too; the verdict itself stays status()'s
  function words(p,s,days){
    if(p.min_days==null||p.lead_bd!=null)return s[1];
    if(s[0]==="long"&&p.max_days!=null&&p.min_days<p.max_days&&p.min_days<=days)return"Its shortest stated time fits before your date, its longest does not";
    if(s[0]==="vague"&&p.slug==="onpay"&&p.min_days<=days)return"Its help page recommends a first payday at least 1 week away, and yours is";
    if(s[0]==="vague")return p.min_days<=days?"The shortest time its pages state fits before your date; they give no longest one in days":"Even the shortest time its pages state is longer than the days you have";
    return s[1];
  }
  box.innerHTML='<div class="pl-pick"><label for="pl-date">Date of your first payroll with the new provider</label>'+
    '<input type="date" id="pl-date" min="'+iso(today)+'" value="'+iso(start)+'"><p class="pl-days" aria-live="polite"></p></div>'+
    '<ol class="pl-list"></ol>';
  var input=box.querySelector("#pl-date"),out=box.querySelector(".pl-days"),list=box.querySelector(".pl-list"),used=false;
  function draw(){
    var v=input.value,d=v?v.split("-"):null,when=d?new Date(+d[0],+d[1]-1,+d[2]):null;
    var days=when?Math.round((when-today)/864e5):NaN;
    var bd=when&&days>=0?bdays(when):NaN;
    if(isNaN(days)){out.textContent="Pick a date to compare.";}
    else if(days<0){out.textContent="That date has passed. Pick a later one.";}
    else{out.textContent=days+(days===1?" day":" days")+" from today to "+long(v)+", and "+bd+" business days before it (Monday to Friday, bank holidays off). Each provider's longest stated time below is set against the "+days+" calendar days, or, where its line says so, against the days until payroll has to be sent; a time its pages state in business days before the first payroll, against the "+bd+" business days.";}
    list.innerHTML=rows.map(function(p){
      var ok=!isNaN(days)&&days>=0,by=ok&&p.sent_bd?sent(when,p.sent_bd):null,have=by?Math.round((by-today)/864e5):days,s=ok?status(p,have,bd):null;
      return'<li class="pl-row"><div class="pl-head"><a class="pl-name" '+H+'="/'+esc(p.page)+'/">'+esc(p.name)+"</a>"+
        (s?'<span class="pl-st pl-'+s[0]+'">'+words(p,s,have)+"</span>":"")+"</div>"+said(p)+
        (p.max_days!=null?'<p class="pl-fine">Longest time its pages state, as days: '+p.max_days+(by?". It runs to the first payroll run, and payroll has to be sent by "+M[by.getMonth()]+" "+by.getDate()+", "+p.sent_bd+" business days before your date: "+Math.max(have,0)+(have===1?" day":" days")+" from today":"")+".</p>":"")+
        (p.lead_bd!=null?'<p class="pl-fine">Business days its pages ask for before the first payroll, at the long end: '+p.lead_bd+(p.lead_words?" (of "+esc(p.lead_words)+")":"")+".</p>":"")+btn(p)+"</li>";
    }).join("");
    return days;
  }
  var asked=/[?&]date=(\d{4}-\d{2}-\d{2})(?:&|$)/.exec(location.search);   // the date-and-cost box sends the reader's date (12-21)
  if(asked)input.value=asked[1];
  draw();
  window.addEventListener("pageshow",draw);   // after Back the browser fills the date in again, later than this script runs
  input.addEventListener("change",function(){
    var days=draw();
    if(!used&&!isNaN(days)&&typeof window.gtag==="function")window.gtag("event","planner_used",{days:days});
    used=true;
  });
})();
