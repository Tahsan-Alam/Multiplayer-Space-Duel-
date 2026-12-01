"use strict";
const $ = id => document.getElementById(id);
const canvas = document.querySelector("canvas"), ctx = canvas.getContext("2d");
const keys = new Set();
const colors = ["#80eaff","#ffb45c"];
const names = ["Blue","Amber"];
const sheets = ["interceptor","raider","rock0","rock1","rock2","rock3","rock4"].map(name=>{
  const img = new Image();
  img.src = "/assets/"+name+".png";
  return img;
});
const stars = Array.from({length:130},()=>[Math.random()*880,Math.random()*530,Math.random()+.5]);
let socket, state, prior, arrived=0, seat=null, role="visitor", position=0, ready=false;
const seatKey="duel-seat";
let token=sessionStorage.getItem(seatKey) || localStorage.getItem(seatKey) || "";
let resumeStarted=0, retryTimer, seq=0, rtt=0, lastPong=0, nextAction="";
let sentInputs=0, received=0;
const tones = {
  fire:[[910,210,.09]], hit:[[145,46,.18]], boost:[[90,590,.23]],
  start:[[330,330,.09],[660,660,.14]],
  win:[[440,440,.1],[554,554,.1],[660,660,.1],[880,880,.22]],
  loss:[[330,330,.13],[262,262,.13],[196,145,.23]], draw:[[330,330,.13],[330,330,.18]]
};
let audio, volume;
let soundOn = localStorage.getItem("duel-muted")!=="yes";
function unlockAudio(){
  const Audio = window.AudioContext || window.webkitAudioContext;
  if(!Audio || !soundOn)return;
  if(!audio){
    audio=new Audio();volume=audio.createGain();
    volume.connect(audio.destination);
  }
  volume.gain.value=1;
  if(audio.state==="suspended")audio.resume().catch(()=>{});
}
function cue(name){
  if(!soundOn || audio?.state!=="running" || document.hidden)return;
  let t=audio.currentTime;
  for(const [start,end,duration] of tones[name]){
    const osc=audio.createOscillator(), env=audio.createGain();
    osc.type="triangle";
    osc.frequency.setValueAtTime(start,t);
    osc.frequency.exponentialRampToValueAtTime(end,t+duration);
    env.gain.setValueAtTime(0,t);
    env.gain.linearRampToValueAtTime(.13,t+.006);
    env.gain.exponentialRampToValueAtTime(.0001,t+duration);
    osc.connect(env);env.connect(volume);
    osc.onended=()=>{osc.disconnect();env.disconnect();};
    osc.start(t);osc.stop(t+duration);t+=duration;
  }
}
function soundButton(){
  $("sound").textContent=soundOn?"Sound on":"Sound off";
  $("sound").setAttribute("aria-pressed",String(soundOn));
}
function toggleSound(){
  soundOn=!soundOn;localStorage.setItem("duel-muted",soundOn?"no":"yes");
  if(soundOn){unlockAudio();cue("start");}
  else if(volume)volume.gain.value=0;
  soundButton();
}
soundButton();$("sound").onclick=toggleSound;
window.addEventListener("pointerdown",unlockAudio);
window.addEventListener("keydown",e=>{
  if(e.code==="KeyM" && !e.repeat)toggleSound();
  else unlockAudio();
});
function matchAudio(old,next){
  if(seat===null || !old)return;
  if(next.phase==="over" && old.phase!=="over"){
    cue(next.result.includes("wins")?(next.result.startsWith(names[seat])?"win":"loss"):"draw");
  } else if(next.phase==="play"){
    if(old.phase==="countdown"){cue("start");return;}
    if(old.epoch!==next.epoch || old.tick===next.tick)return;
    if(next.ships.some((s,i)=>s[3]<old.ships[i][3]))cue("hit");
    if(next.ships[seat][4]>old.ships[seat][4])cue("boost");
    if(next.traces.some(t=>!old.traces.some(p=>p[4]===t[4]) || next.tick-old.tick>=6))cue("fire");
  }
}
function send(type,fields={}) {
  if(socket?.readyState===WebSocket.OPEN) socket.send(JSON.stringify({type,...fields}));
}
let peer, gameChannel, lastRtc=0, rtcPackets=0, shotId=0, pendingShot=null, lastShot=-Infinity;
function closePeer(){
  const old=peer;
  peer=null;gameChannel=null;
  if(old)old.close();
}
async function answerOffer(offer,ws){
  if(!window.RTCPeerConnection)return;
  closePeer();
  const pc=new RTCPeerConnection({iceServers:offer.stun?[{urls:offer.stun}]:[]});
  peer=pc;
  const fallback=()=>{
    if(peer!==pc)return;
    closePeer();send("fallback");
  };
  pc.onconnectionstatechange=()=>{if(pc.connectionState==="failed")fallback();};
  pc.ondatachannel=e=>{
    const ch=e.channel;
    if(ch.label!=="game" || ch.ordered || ch.maxRetransmits!==0){ch.close();return;}
    ch.onopen=()=>{
      if(peer!==pc)return;
      gameChannel=ch;lastRtc=performance.now();ch.send("ready");
    };
    ch.onmessage=event=>{
      if(peer!==pc)return;
      lastRtc=performance.now();rtcPackets++;receive(JSON.parse(event.data));
    };
    ch.onclose=fallback;
  };
  try{
    await pc.setRemoteDescription({type:"offer",sdp:offer.sdp});
    await pc.setLocalDescription(await pc.createAnswer());
    if(pc.iceGatheringState!=="complete"){
      await new Promise(resolve=>{
        const done=()=>{clearTimeout(timer);pc.removeEventListener("icegatheringstatechange",changed);resolve();};
        const changed=()=>{if(pc.iceGatheringState==="complete")done();};
        const timer=setTimeout(done,3500);
        pc.addEventListener("icegatheringstatechange",changed);
        changed();
      });
    }
    if(peer===pc && socket===ws)send("answer_sdp",{sdp:pc.localDescription.sdp});
  }catch{fallback();}
}
function realtime(type,fields){
  if(gameChannel?.readyState==="open"){
    if(gameChannel.bufferedAmount<16384)gameChannel.send(JSON.stringify({type,...fields}));
  }else send(type,fields);
}
function requestShot(){
  const now=performance.now();
  if(now-lastShot<285)return;
  lastShot=now;
  pendingShot={epoch:state.epoch,shot:++shotId};
  realtime("fire",pendingShot);
}
function clearSeat(forget=true){
  if(forget && token && localStorage.getItem(seatKey)===token) localStorage.removeItem(seatKey);
  seat=null; token=""; role="visitor"; ready=false;
  sessionStorage.removeItem(seatKey); keys.clear();
}
function connect(){
  socket=new WebSocket((location.protocol==="https:"?"wss://":"ws://")+location.host+"/ws");
  socket.onopen=()=>{
    lastPong=performance.now(); role=token?"resuming":"visitor";
    resumeStarted=lastPong;
    if(token) send("resume",{token});
    menu();
  };
  socket.onmessage=e=>receive(JSON.parse(e.data));
  socket.onclose=()=>{
    closePeer();pendingShot=null;clearTimeout(retryTimer);
    role="offline"; state=prior=null; keys.clear(); menu();
    setTimeout(connect,1000);
  };
}
function receive(m){
    if(m.type==="offer_sdp"){answerOffer(m,socket);return;}
    if(m.type==="shot_ack"){
      if(pendingShot?.shot===m.shot && pendingShot.epoch===m.epoch)pendingShot=null;
      return;
    }
    if(m.type==="pong"){lastPong=performance.now();rtt=Math.round(lastPong-m.at);return;}
    if(m.type==="state"){
      if(state && m.serial<=state.serial) return;
      matchAudio(state,m);
      prior=state && m.epoch===state.epoch ? state : null;
      if(!prior){keys.clear();seq=0;ready=false;pendingShot=null;lastShot=-Infinity;}
      state=m; arrived=performance.now(); received++;
    } else if(m.type==="seat"){
      seat=m.seat;token=m.token;
      sessionStorage.setItem(seatKey,token);
      localStorage.setItem(seatKey,token);
      role="pilot";ready=false;
    } else if(m.type==="visitor" || m.type==="seat_busy"){
      // A fresh tab can reach the room before the previous socket times out.
      // Older hosts also use "visitor" for this transient response.
      if(role==="resuming" && !m.expired && performance.now()-resumeStarted<7000){
        retryTimer=setTimeout(()=>send("resume",{token}),400);
      } else {
        clearSeat(role!=="resuming" || m.expired===true);
      }
    }
    else if(m.type==="queue"){role="queue";position=m.position;}
    else if(m.type==="offer") role="offer";
    else if(m.type==="ready") ready=true;
    menu();
  }
function menu(){
  let heading="",detail="",button="";
  nextAction="";
  if(socket?.readyState!==WebSocket.OPEN){heading="Connecting";detail="Waiting for the host laptop.";}
  else if(role==="resuming"){heading="Rejoining";detail="Restoring your seat.";}
  else if(role==="offer"){heading="Seat available";detail="Accept within ten seconds.";button="Accept seat";nextAction="join";}
  else if(role==="queue"){heading="In the queue";detail="Position "+position+" · Waiting for a free ship.";}
  else if(seat===null){heading="Space Duel";detail="Two pilots. One arena. Choose Join to take a seat.";button="Join duel";nextAction="join";}
  else if(!state || state.phase==="lobby"){heading="Waiting for a pilot";detail="You fly "+names[seat]+". The other pilot can join using the guest link.";}
  else if(state.phase==="paused"){heading="Connection lost";detail="Round frozen · "+state.remaining+"s to reconnect.";}
  else if(state.phase==="countdown"){heading=String(state.remaining||1);detail="You fly "+names[seat];}
  else if(state.phase==="over"){
    heading=state.result;detail=ready?"Waiting for the other pilot.":"Final hull · Blue "+state.ships[0][3]+" / Amber "+state.ships[1][3];
    if(!state.occupied.every(Boolean))detail+=" ? Waiting for a new rival.";
    else if(!ready){button="Ready for rematch";nextAction="rematch";}
  }
  $("heading").textContent=heading;$("detail").textContent=detail;
  $("overlay").hidden=!heading;$("action").hidden=!button;$("action").textContent=button;
  $("leave").hidden=seat===null && role!=="queue" && role!=="offer";
  $("blue").textContent=seat===0?"BLUE · YOU":"BLUE";$("amber").textContent=seat===1?"AMBER · YOU":"AMBER";
  if(!state)return;
  for(let i=0;i<2;i++){const hp=state.ships[i][3];$("hp"+i).textContent=hp+" HP";$("bar"+i).value=hp;}
  const seconds=Math.ceil((5400-state.tick)/60);
  $("timer").textContent=Math.floor(seconds/60)+":"+String(seconds%60).padStart(2,"0");
  $("round").textContent=state.round?"ROUND "+state.round:"LOBBY";
  $("score").textContent=state.wins.join(" – ");
  $("boost").textContent=seat===null?"—":state.ships[seat][4]?Math.ceil(state.ships[seat][4]/60)+"s":"READY";
  $("stats").textContent=(gameChannel?.readyState==="open"?"WebRTC game channel":"WebSocket fallback")+" | RTC snapshots "+rtcPackets+" | WebSocket RTT "+rtt+" ms · server tick "+state.tick+" · inputs sent "+sentInputs+" · states received "+received+" · last accepted input "+(state.ack[seat]??"—");
}
$("action").onclick=()=>{if(nextAction)send(nextAction);};
$("leave").onclick=()=>send("leave");
function playing(){return seat!==null && state?.phase==="play" && socket.readyState===WebSocket.OPEN;}
const valid=["KeyA","KeyD","KeyS","KeyW","ArrowLeft","ArrowRight","ArrowDown","ArrowUp","ShiftLeft","ShiftRight","Space"];
function press(code){
  if(!playing())return;
  if(code==="Space" && !keys.has(code))requestShot();
  keys.add(code);
}
window.addEventListener("keydown",e=>{if(playing() && valid.includes(e.code)){e.preventDefault();press(e.code);}});
window.addEventListener("keyup",e=>keys.delete(e.code));
window.addEventListener("blur",()=>keys.clear());
for(const b of document.querySelectorAll("[data-key]")){
  b.onpointerdown=e=>{e.preventDefault();b.setPointerCapture(e.pointerId);press(b.dataset.key);};
  b.onlostpointercapture=()=>keys.delete(b.dataset.key);
}
const down=(a,b)=>Number(keys.has(a)||keys.has(b));
const turn=()=>down("KeyD","ArrowRight")-down("KeyA","ArrowLeft");
setInterval(()=>{
  if(!playing())return;
  realtime("input",{epoch:state.epoch,seq:++seq,turn:turn(),thrust:down("KeyW","ArrowUp")-.65*down("KeyS","ArrowDown"),boost:!!down("ShiftLeft","ShiftRight")});
  if(pendingShot && performance.now()-lastShot<250)realtime("fire",pendingShot);
  if(keys.has("Space"))requestShot();
  sentInputs++;
},1000/30);
setInterval(()=>{
  if(socket?.readyState!==WebSocket.OPEN)return;
  if(gameChannel && performance.now()-lastRtc>3000){closePeer();send("fallback");}
  if(performance.now()-lastPong>6000)socket.close();
  else send("ping",{at:performance.now()});
},1000);
function sprite(image,x,y,angle){
  if(!image.complete || !image.naturalWidth)return;
  const size=image.naturalWidth/8,count=8*image.naturalHeight/size;
  const frame=((Math.round(angle*count/(2*Math.PI))%count)+count)%count;
  ctx.drawImage(image,frame%8*size,Math.floor(frame/8)*size,size,size,x-size/2,y-size/2,size,size);
}
function draw(now){
  ctx.fillStyle="#040908";ctx.fillRect(0,0,880,530);ctx.fillStyle="#6d8880";
  for(const [x,y,r] of stars)ctx.fillRect(x,y,r,r);
  ctx.strokeStyle="#679caf";ctx.lineWidth=3;ctx.strokeRect(5,5,870,520);
  if(state){
    const alpha=Math.min(1,Math.max(0,(now-arrived)/50));
    const lerp=(old,v)=>old===undefined?v:old+(v-old)*alpha;
    state.rocks.forEach(([x,y],i)=>sprite(sheets[2+i],lerp(prior?.rocks[i][0],x),lerp(prior?.rocks[i][1],y),state.tick*.002*(i%2?1:-1)));
    for(const [x,y,ex,ey,i] of state.traces){ctx.strokeStyle=colors[i];ctx.lineWidth=2;ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(ex,ey);ctx.stroke();}
    state.ships.forEach(([x,y,a,hp,boost,flash,thrust],i)=>{
      if(!hp)return;
      const old=prior?.ships[i];
      x=lerp(old?.[0],x);y=lerp(old?.[1],y);
      a=i===seat && playing()?a+turn()*3.8*Math.min(.05,(now-arrived)/1000):lerp(old?.[2],a);
      const dx=Math.cos(a),dy=Math.sin(a);
      ctx.save();ctx.beginPath();ctx.rect(5,5,870,520);ctx.clip();
      if(thrust>0 || boost>220){ctx.strokeStyle=colors[i];ctx.lineWidth=4;ctx.beginPath();ctx.moveTo(x-14*dx,y-14*dy);ctx.lineTo(x-(boost>220?40:28)*dx,y-(boost>220?40:28)*dy);ctx.stroke();}
      sprite(sheets[i],x,y,a);
      if(flash){ctx.strokeStyle=colors[i];ctx.lineWidth=1;ctx.beginPath();ctx.arc(x,y,25,0,2*Math.PI);ctx.stroke();}
      if(i===seat){ctx.fillStyle=colors[i];ctx.fillRect(x+38*dx-1,y+38*dy-1,3,3);}
      ctx.restore();
    });
  }
  requestAnimationFrame(draw);
}
connect();requestAnimationFrame(draw);
