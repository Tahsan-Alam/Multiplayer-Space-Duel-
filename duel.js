"use strict";

const Duel = (() => {
  const width = 1000, height = 520, dt = 1 / 60;
  function ship(x, angle) {
    return {x, y: height / 2, vx: 0, vy: 0, angle, hp: 100, gun: 0, boost: 0, flash: 0, impact: 0, thrust: 0};
  }
  function create() {
    const rocks = [[245,105,16,8,24],[460,165,-12,10,33],[570,380,13,-7,30],[800,410,-12,-8,22],[720,90,-8,14,19]];
    return {tick: 0, ships: [ship(145,0),ship(855,Math.PI)], shots: [], rocks: rocks.map(([x,y,vx,vy,r])=>({x,y,vx,vy,r})), result: null};
  }
  function bounds(obj, r, bounce) {
    for (const [axis, max, speed] of [["x",width,"vx"],["y",height,"vy"]]) {
      if (obj[axis] < r || obj[axis] > max-r) {
        obj[axis] = Math.max(r,Math.min(max-r,obj[axis]));
        obj[speed] *= -bounce;
      }
    }
  }
  function hit(ship, amount) {
    ship.hp = Math.max(0,ship.hp-amount);
    ship.flash = 12;
  }
  function move(world, s, input, owner) {
    for (const key of ["gun","boost","flash","impact"]) s[key] = Math.max(0,s[key]-1);
    s.angle += (input.turn || 0)*3.7*dt;
    const dx = Math.cos(s.angle), dy = Math.sin(s.angle);
    s.thrust = input.thrust || 0;
    const dash = input.boost && !s.boost;
    if (dash) s.boost = 240;
    const accel = s.thrust*300*dt + (dash ? 330 : 0);
    s.vx = s.vx*0.983 + dx*accel;
    s.vy = s.vy*0.983 + dy*accel;
    s.x += s.vx*dt;
    s.y += s.vy*dt;
    bounds(s,15,0.55);
    if (input.fire && !s.gun) {
      s.gun = 17;
      world.shots.push({owner,x:s.x+20*dx,y:s.y+20*dy,vx:540*dx,vy:540*dy,life:105});
    }
    for (const rock of world.rocks) {
      const sx = s.x-rock.x, sy = s.y-rock.y, dist = Math.hypot(sx,sy);
      if (dist >= rock.r+13) continue;
      const nx = dist ? sx/dist : 1, ny = dist ? sy/dist : 0;
      s.x = rock.x+nx*(rock.r+14);
      s.y = rock.y+ny*(rock.r+14);
      const approach = Math.min(0,(s.vx-rock.vx)*nx+(s.vy-rock.vy)*ny);
      s.vx -= 1.6*approach*nx;
      s.vy -= 1.6*approach*ny;
      if (!s.impact) { hit(s,8); s.impact = 45; }
    }
    bounds(s,15,0.55);
  }
  function pilot(w) {
    const [target,s] = w.ships;
    const distance = Math.hypot(target.x-s.x,target.y-s.y);
    const lead = distance/850;
    const aim = Math.atan2(target.y+target.vy*lead-s.y,target.x+target.vx*lead-s.x);
    const diff = Math.atan2(Math.sin(aim-s.angle),Math.cos(aim-s.angle));
    return {turn:Math.max(-1,Math.min(1,diff*2.6)), thrust:distance>320 ? 0.7 : distance<180 ? -0.6 : 0,
      fire:Math.abs(diff)<0.19 && w.tick%110<53, boost:false};
  }
  function step(w, inputs) {
    if (w.result !== null) return;
    w.tick++;
    for (const r of w.rocks) { r.x += r.vx*dt; r.y += r.vy*dt; bounds(r,r.r,1); }
    w.ships.forEach((s,i)=>move(w,s,inputs[i],i));
    w.shots = w.shots.filter(p=>{
      p.x += p.vx*dt; p.y += p.vy*dt;
      if (--p.life<=0 || p.x<0 || p.x>width || p.y<0 || p.y>height) return false;
      if (w.rocks.some(r=>Math.hypot(r.x-p.x,r.y-p.y)<r.r+2)) return false;
      const target = w.ships[1-p.owner];
      if (Math.hypot(target.x-p.x,target.y-p.y)>16) return true;
      hit(target,10); return false;
    });
    const [a,b] = w.ships;
    if (!a.hp || !b.hp || w.tick>=5400) w.result = a.hp===b.hp ? "draw" : a.hp>b.hp ? "player" : "cpu";
  }
  return {width,height,dt,create,pilot,step};
})();
if (typeof module !== "undefined") module.exports = Duel;
