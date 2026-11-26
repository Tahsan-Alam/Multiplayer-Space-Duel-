"use strict";

const byId = id => document.getElementById(id);
const canvas = document.querySelector("canvas");
const ctx = canvas.getContext("2d");
const keys = new Set();
const colors = ["#80e9eb", "#ffa06d"];
const wins = [0,0];
let world = Duel.create(), phase = "ready", round = 1, last = 0, elapsed = 0, countdown = 0;

function panel(label, title, detail, action) {
  byId("overlay").hidden = false;
  byId("eyebrow").textContent = label;
  byId("heading").textContent = title;
  byId("detail").textContent = detail;
  byId("action").textContent = action;
  byId("pause").disabled = true;
  byId("action").focus({preventScroll:true});
}
function begin() {
  if (phase === "over") { world = Duel.create(); round++; }
  phase = "countdown";
  countdown = 1.5;
  elapsed = 0;
  last = performance.now();
  keys.clear();
  byId("action").blur();
  byId("overlay").hidden = true;
}
function pause() {
  if (!["play","countdown"].includes(phase)) return;
  phase = "paused";
  keys.clear();
  panel("Flight paused","Holding position","Both ships and the match clock are paused.","Resume duel");
}
function finish() {
  phase = "over";
  const winner = world.result;
  if (winner !== "draw") wins[winner === "player" ? 0 : 1]++;
  panel("Round "+round, winner==="draw" ? "Draw" : winner==="player" ? "Duel won" : "Duel lost",
    (world.tick>=5400 ? "Time expired. " : "")+"Your hull "+world.ships[0].hp+" HP · CPU hull "+world.ships[1].hp+" HP","Rematch");
}
byId("action").onclick = begin;
byId("pause").onclick = pause;
const controls = ["KeyW","KeyS","KeyA","KeyD","ArrowUp","ArrowDown","ArrowLeft","ArrowRight","Space","ShiftLeft","ShiftRight"];
window.addEventListener("keydown", e=>{
  if (e.code==="Escape" && !e.repeat) { if (phase==="paused") begin(); else pause(); }
  if (phase==="play" && controls.includes(e.code)) { e.preventDefault(); keys.add(e.code); }
});
window.addEventListener("keyup", e=>keys.delete(e.code));
window.addEventListener("blur",pause);
document.addEventListener("visibilitychange",()=>{if (document.hidden) pause();});
for (const button of document.querySelectorAll("[data-key]")) {
  button.onpointerdown = e=>{
    e.preventDefault(); button.setPointerCapture(e.pointerId);
    if (phase==="play") keys.add(button.dataset.key);
  };
  button.onlostpointercapture = ()=>keys.delete(button.dataset.key);
}
function input() {
  const held = (a,b)=>keys.has(a)||keys.has(b);
  return {turn:held("KeyD","ArrowRight")-held("KeyA","ArrowLeft"),
    thrust:held("KeyW","ArrowUp")-0.65*held("KeyS","ArrowDown"),
    fire:keys.has("Space"),boost:held("ShiftLeft","ShiftRight")};
}

function polygon(points, fill, stroke) {
  ctx.beginPath();
  points.forEach(([x,y],i)=>i ? ctx.lineTo(x,y) : ctx.moveTo(x,y));
  ctx.closePath(); ctx.fillStyle=fill; ctx.fill();
  if (stroke) {ctx.strokeStyle=stroke; ctx.stroke();}
}
function circle(x,y,r,color) {
  ctx.beginPath(); ctx.arc(x,y,r,0,Math.PI*2); ctx.fillStyle=color; ctx.fill();
}
// Paint the stationary star chart once. All positions below use simulation units.
const backdrop = document.createElement("canvas");
backdrop.width=1000; backdrop.height=520;
function background() {
  const b=backdrop.getContext("2d");
  const glow=b.createRadialGradient(360,125,12,490,250,620);
  glow.addColorStop(0,"#172e45"); glow.addColorStop(.55,"#101e31"); glow.addColorStop(1,"#080f1e");
  b.fillStyle=glow; b.fillRect(0,0,1000,520);
  let seed=13;
  const random=()=>{seed=(1664525*seed+1013904223)>>>0;return seed/4294967296;};
  for(let i=0;i<520;i++){
    const x=random()*1000,y=random()*520,r=random();
    b.fillStyle=r>.95?"#b7d6e9":"rgba(159,193,224,"+(.16+.52*r)+")";
    b.fillRect(x,y,1+r,1+r);
    if(r>.985){b.fillRect(x-2,y+.5,6,1);b.fillRect(x+.5,y-2,1,6);}
  }
  b.strokeStyle="#8bbbe411"; b.lineWidth=1;
  for(const radius of [120,220,320,420]) {
    b.beginPath(); b.ellipse(495,260,radius*1.6,radius*.7,-.35,0,Math.PI*2);b.stroke();
  }
  for(let x=20;x<1000;x+=20){b.fillStyle="#7794aa66";b.fillRect(x,6,1,x%100===0?8:3);}
}
background();
function asteroid(r,i) {
  ctx.save(); ctx.translate(r.x,r.y);ctx.rotate(world.tick*.001*(i%2?1:-1)+i);
  const points=Array.from({length:10},(_,j)=>{
    const a=j*Math.PI/5, size=r.r*(.88+.12*Math.sin(j*3+i));
    return [Math.cos(a)*size,Math.sin(a)*size];
  });
  polygon(points,"#404e62","#8994a4");
  polygon([points[1],points[2],points[3],[-r.r*.22,0]],"#5b6777");
  polygon([points[5],points[6],points[7],[r.r*.1,-r.r*.16]],"#546073");
  polygon([points[8],points[9],points[0],[r.r*.2,r.r*.35]],"#303b50");
  ctx.restore();
}
function ship(s,i) {
  if (!s.hp) return;
  ctx.save();ctx.translate(s.x,s.y);ctx.rotate(s.angle);
  if(s.thrust>0 || s.boost>224){
    const length=(s.boost>224?34:18)+5*Math.sin(world.tick);
    polygon([[-10,-5],[-10-length,0],[-10,5]],colors[i]);
  }
  polygon([[20,0],[-14,-13],[-8,-3],[-8,3],[-14,13]],s.flash?"white":"#253447",colors[i]);
  polygon([[15,0],[-6,-4],[-3,0],[-6,4]],colors[i]);
  if(s.flash){ctx.beginPath();ctx.arc(0,0,22,0,Math.PI*2);ctx.strokeStyle=colors[i];ctx.stroke();}
  ctx.restore();
}
function draw() {
  ctx.drawImage(backdrop,0,0);
  world.rocks.forEach(asteroid);
  world.shots.forEach(p=>{
    ctx.strokeStyle=colors[p.owner];ctx.lineWidth=3;ctx.beginPath();ctx.moveTo(p.x-p.vx*.026,p.y-p.vy*.026);ctx.lineTo(p.x,p.y);ctx.stroke();circle(p.x,p.y,2,"white");
  });
  ctx.lineWidth=1.6;world.ships.forEach(ship);
  if (phase==="countdown") {
    ctx.fillStyle="white";ctx.font="bold 52px Consolas,monospace";ctx.textAlign="center";
    ctx.fillText(Math.ceil(countdown*2),500,276);
  }
  world.ships.forEach((s,i)=>{byId("hp"+i).textContent=s.hp+" HP";byId("bar"+i).value=s.hp;});
  const seconds=Math.ceil((5400-world.tick)/60);
  byId("timer").textContent=String(Math.floor(seconds/60)).padStart(2,"0")+":"+String(seconds%60).padStart(2,"0");
  byId("boost").textContent=world.ships[0].boost ? Math.ceil(world.ships[0].boost/60)+"s" : "READY";
  byId("score").textContent=wins.join(" – ");
  byId("round").textContent=String(round).padStart(2,"0");
}
function frame(now) {
  const delta=Math.min(.1,(now-last)/1000); last=now;
  if (phase==="countdown"){
    countdown-=delta;
    if(countdown<=0){phase="play";byId("pause").disabled=false;}
  } else if(phase==="play"){
    elapsed+=delta;
    while(elapsed>=Duel.dt && phase==="play"){
      Duel.step(world,[input(),Duel.pilot(world)]);
      elapsed-=Duel.dt;
      if(world.result!==null) finish();
    }
  }
  draw(); requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
