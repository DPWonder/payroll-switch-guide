/* Payroll Switch Guide: the date-and-cost box near the top of pages people land on. Reads window.SB: the longest switch
   time each provider's own pages state, and each listed base fee and fee per person, inlined by build.py from the same
   readings as the switch planner and the cost calculator. Providers A to Z, never by fit or price; no partner link in the
   box; no libraries; the number of people typed is kept in the browser tab by the head's script, nothing else is stored. */
(function(){
  var S=window.SB,d=document,box=d.getElementById("your-dates");
  if(!S||!box)return;
  function g(i){return d.getElementById(i);}
  var M=["January","February","March","April","May","June","July","August","September","October","November","December"];
  function two(n){return("0"+n).slice(-2);}
  function iso(x){return x.getFullYear()+"-"+two(x.getMonth()+1)+"-"+two(x.getDate());}
  function long(s){var p=s.split("-");return M[+p[1]-1]+" "+(+p[2])+", "+p[0];}
  function money(x){return"$"+(Math.round(x*100)/100).toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2}).replace(".00","");}
  var now=new Date(),today=new Date(now.getFullYear(),now.getMonth(),now.getDate());
  // business days after today and before the date, bank holidays off (the switch planner's own count)
  function bdays(when){var n=0,x=new Date(today);x.setDate(x.getDate()+1);while(x<when){var w=x.getDay();if(w&&w<6&&S.h.indexOf(iso(x))<0)n++;x.setDate(x.getDate()+1);}return n;}
  // the switch planner's rule: the longest time stated is inside the calendar days, and any lead time inside the business days
  function fits(t,days,bd){return!(t.b!=null&&t.b>bd)&&t.d<=days;}
  var date=g("sb-date"),num=g("sb-n"),when=g("sb-when"),cost=g("sb-cost"),goW=g("sb-go-when"),goC=g("sb-go-cost"),q=g("sb-q");
  var H="hr"+"ef",baseW=goW.getAttribute(H),baseC=goC.getAttribute(H),sent=false,tm=null;
  // the first Friday at least two weeks away
  var first=new Date(today);first.setDate(first.getDate()+14);while(first.getDay()!==5)first.setDate(first.getDate()+1);
  date.min=iso(today);date.value=iso(first);
  // the number of people typed into another tool of this site, kept in this browser tab (build.py, PEOPLE_JS)
  var asked=/[?&]people=(\d{1,4})(?:&|$)/.exec(window.PEOPLE||location.search);if(asked&&+asked[1]>0&&+asked[1]<1001)num.value=+asked[1];
  // the next start of each quarter
  var starts=[0,3,6,9].map(function(m){var x=new Date(today.getFullYear(),m,1);return x>today?x:new Date(today.getFullYear()+1,m,1);}).sort(function(a,b){return a-b;});
  starts.forEach(function(x){var b=d.createElement("button");b.type="button";b.textContent=M[x.getMonth()]+" 1";b.value=iso(x);
    b.addEventListener("click",function(){date.value=b.value;dates();used();});q.appendChild(b);});
  function line(p,parts){parts.forEach(function(x){if(typeof x==="string")p.appendChild(d.createTextNode(x));else{var a=d.createElement("a");a.setAttribute(H,"/"+x.p+"/");a.textContent=x.n;p.appendChild(a);}});return p;}
  function dates(){
    var v=date.value,p=v?v.split("-"):null,w=p?new Date(+p[0],+p[1]-1,+p[2]):null,days=w?Math.round((w-today)/864e5):NaN;
    when.textContent="";goW.setAttribute(H,baseW);
    [].forEach.call(q.querySelectorAll("button"),function(b){b.setAttribute("aria-pressed",b.value===v?"true":"false");});
    if(isNaN(days)){when.appendChild(line(d.createElement("p"),["Pick a date."]));return;}
    if(days<0){when.appendChild(line(d.createElement("p"),["That date has passed. Pick a later one."]));return;}
    var bd=bdays(w),ok=S.t.filter(function(t){return fits(t,days,bd);}),say=[];
    say.push(days+(days===1?" day":" days")+" from today to "+long(v)+", with "+bd+" business days before it."+(S.h.indexOf(v)>=0?" That day is a bank holiday, so direct deposit does not arrive on it.":""));
    when.appendChild(line(d.createElement("p"),say));
    say=[S.t.length+" of the "+S.k+" providers read here give a switch time that can be counted in days. "];
    if(!ok.length)say.push("Going by the longest time each one gives, none of them fits before your date.");
    else{say.push("Going by the longest time each one gives, "+(ok.length===1?"one of them fits":ok.length===S.t.length?"all "+ok.length+" fit":ok.length+" of them fit")+" before your date"+(ok.length>1?", A to Z: ":": "));ok.forEach(function(t,i){if(i)say.push(", ");say.push(t);say.push(" ("+t.d+" days)");});say.push(".");}
    when.appendChild(line(d.createElement("p"),say));
    goW.setAttribute(H,baseW+"?date="+v+"#planner");
  }
  function price(){
    var v=num.value.trim(),k=+v;cost.textContent="";goC.setAttribute(H,baseC);
    if(!/^\d+$/.test(v)||k<1||k>1000){cost.appendChild(line(d.createElement("p"),["Type a whole number from 1 to 1,000."]));return;}
    var all=S.r.map(function(r){return r[0]+r[1]*k;}),who=k===1?"1 person":k.toLocaleString("en-US")+" people";
    cost.appendChild(line(d.createElement("p"),["For "+who+", the "+all.length+" plans listed as a base fee plus a fee per person come to "+money(Math.min.apply(null,all))+" to "+money(Math.max.apply(null,all))+" a month. Taxes, add-ons and offers are not included."]));
    goC.setAttribute(H,baseC+"?people="+k+"#calc");
  }
  function tell(n,x){if(typeof window.gtag==="function")window.gtag("event",n,x);}
  function used(){clearTimeout(tm);tm=setTimeout(function(){if(!sent){sent=true;tell("switchbox_used",{first_payday:date.value,people:num.value});}},1500);}
  date.addEventListener("change",function(){dates();used();});
  num.addEventListener("input",function(){price();used();});
  goW.addEventListener("click",function(){tell("switchbox_go",{to:"planner"});});
  goC.addEventListener("click",function(){tell("switchbox_go",{to:"calculator"});});
  g("sb-off").hidden=true;g("sb-on").hidden=false;dates();price();
  window.addEventListener("pageshow",function(){dates();price();});   // after Back the browser fills the fields in again, later than this script runs
})();
