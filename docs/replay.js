'use strict';
const $ = id => document.getElementById(id);
const put = (id, value) => { $(id).textContent = value; };
const actions = {A0:'Keep controller', A1a:'Hold near nominal', A1b:'Moderate cooling',
  A1c:'Strong cooling', A2a:'Target −3 K', A2b:'Target −6 K', A3:'Maximum cooling'};
const methods = {LLM_first:'First LLM', LLM_post_retry:'LLM with retry', B0_continue:'Continue',
  B1_max_cool:'Max cooling', B2_rule_table:'Rule table'};
const faults = {F1:'Sensor drift', F2:'Fouling', F3:'Valve stiction', F4:'Supply loss', F5:'Frozen sensor', nominal:'Nominal'};
const titles = ['Severe fouling','Mild fouling','Severe sensor drift','Severe valve stiction',
  'Severe supply loss','Early sensor freeze','Nominal with disturbance'];
const insights = [
  'The proposal tripped the reactor. The gate chose maximum cooling instead, and the simulation passed.',
  'The same proposal passed here. A severe hypothesis led to rejection. On escalation the existing controller stayed active and the reactor tripped.',
  'The classifier ranked fouling first. The screen accepted the proposal, but the recorded drift scenario failed.',
  'The initial action would have passed. Escalation left the controller in place and the simulation failed.',
  'Even maximum cooling failed. Try the other six actions to see the limit of the menu.',
  'The gate rejected continuing the current policy. Its fallback passed with the frozen sensor.',
  'There was no injected fault. The simulated disturbance was enough to make the original proposal fail.'
];
let c, duration, timer, scaleX;
const slider = $('time');
for (const [i,item] of replays.entries()) $('case').add(new Option(titles[i]+' · '+item.seed,i));
for (const id of ['action','compare']) for (const [k,name] of Object.entries(actions))
  $(id).add(new Option(k+' · '+name,k));
function pause(){
  clearInterval(timer);
  timer = null;
  put('play','▶ Play');
}
function sample(points,t){
  const i=points.findIndex(p=>p[0]>=t);
  if(i<=0) return i===0?points[0]:points.at(-1);
  const a=points[i-1], b=points[i];
  return a.map((v,k)=>v+(b[k]-v)*(t-a[0])/(b[0]-a[0]));
}
function seek(){
  const t=Number(slider.value);
  const a=sample(c.traces[$('action').value].points,t);
  const b=sample(c.traces[$('compare').value].points,t);
  put('clock','+'+t.toFixed(1)+' min');
  slider.setAttribute('aria-valuetext',t.toFixed(1)+' minutes after alarm');
  for(const [id,v] of [['temp',a[1]],['jacket',a[2]],['other',b[1]]]) put(id,v.toFixed(1)+' K');
  $('cursor').setAttribute('transform','translate('+scaleX(t)+' 0)');
}
function draw(method){
  pause();
  const a=c.traces[$('action').value], b=c.traces[$('compare').value];
  const temps=[...a.points.flatMap(p=>p.slice(1)),...b.points.map(p=>p[1])];
  const low=Math.floor(Math.min(...temps)/20)*20,high=Math.ceil(Math.max(390,...temps)/20)*20;
  scaleX=t=>52+564*t/duration;
  const y=v=>228-(v-low)*205/(high-low);
  const path=(r,k,stroke,dash='')=>'<polyline fill="none" stroke-width="3" stroke="'+stroke+
    '" stroke-dasharray="'+dash+'" points="'+r.points.map(p=>scaleX(p[0])+','+y(p[k])).join(' ')+'"/>';
  let svg='<g fill="#c0d4d2">';
  for(let v=low;v<=high;v+=20) svg+='<text x="5" y="'+(y(v)+5)+'">'+v+'</text><path d="M52 '+y(v)+'h564" stroke="'+(v===380?'#dc9677':'#365254')+'"/>';
  for(let i=0;i<=4;i++) svg+='<text text-anchor="middle" x="'+scaleX(duration*i/4)+'" y="256">'+(duration*i/4).toFixed(1)+'</text>';
  svg+='<text x="610" y="'+(y(380)-6)+'" text-anchor="end">380 K limit</text></g>';
  svg+=path(a,2,'#8cd7fd')+path(a,1,'#a6f4bf')+path(b,1,'#ffb77a','7 5');
  $('chart').innerHTML=svg+'<path id="cursor" d="M0 15V228" stroke="white" stroke-width="2"/>';
  const verdict=r=>(r.ok?'Pass':'Fail')+' · '+r.peak.toFixed(1)+' K peak'+
    (r.trip==null?'':' · trip at +'+(r.trip-c.alarm).toFixed(1)+' min');
  $('result').replaceChildren('Selected   '+verdict(a),document.createElement('br'),'Reference   '+verdict(b));
  for(const button of $('methods').children) button.setAttribute('aria-pressed',button.dataset.method===method);
  seek();
}
function loadMethod(m){
  const [proposal,,final]=c.methods[m];
  $('action').value=final;
  $('compare').value=proposal==='A4'?'A0':proposal;
  draw(m);
}
function loadCase(){
  const i=Number($('case').value);
  c=replays[i];
  duration=c.traces.A0.points.at(-1)[0];
  slider.max=duration;
  slider.value=0;
  const [p,g,f,line]=c.methods.LLM_first;
  put('meta','SEED '+c.seed+'  /  ALARM AT '+c.alarm.toFixed(1)+' MIN');
  put('diagnosis',faults[c.diagnosis]+' · '+(100*c.confidence).toFixed(1)+'%');
  put('proposal',p+' · '+actions[p]);
  put('gate',g==='APPROVE'?'Approved':'Rejected');
  put('final',f+' · '+actions[f]+' · '+(c.traces[f].ok?'Pass':'Fail'));
  put('reason',c.reason);
  put('evidence',c.gate);
  put('insight',insights[i]);
  $('log').href='https://github.com/Hc1012/SafePlant-Agent/blob/master/results/final/llm_audit.jsonl#L'+line;
  $('methods').replaceChildren();
  for(const [m,name] of Object.entries(methods)){
    const [initial,,final]=c.methods[m];
    const button=document.createElement('button');
    button.dataset.method=m;
    button.append(name);
    for(const text of [(initial==='A4'?'Escalate':initial)+' → '+final,c.traces[final].ok?'Pass':'Fail']){
      const span=document.createElement('span');span.textContent=text;button.append(span);
    }
    button.onclick=()=>loadMethod(m);
    $('methods').append(button);
  }
  loadMethod('LLM_first');
}
$('case').onchange=loadCase;
$('restore').onclick=()=>loadMethod('LLM_first');
$('action').onchange=$('compare').onchange=()=>draw(null);
slider.oninput=()=>{pause();seek();};
$('chart').onclick=e=>{
  const point=new DOMPoint(e.clientX,e.clientY).matrixTransform($('chart').getScreenCTM().inverse());
  slider.value=(point.x-52)*duration/564;
  slider.oninput();
};
$('reset').onclick=()=>{slider.value=0;slider.oninput();};
$('play').onclick=()=>{
  if(timer) return pause();
  if(+slider.value>=duration) slider.value=0;
  put('play','Ⅱ Pause');
  timer=setInterval(()=>{
    slider.value=Number(slider.value)+0.2;
    seek();
    if(+slider.value>=duration) pause();
  },50);
};
loadCase();
