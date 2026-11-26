"""Space Duel. Run with Python 3.9+ and Tk."""
import math
import random
import sys
import time
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from fractions import Fraction

W, H = 880, 530
TOP = 68
WALL = 5
SHIP_CLEARANCE = 32
STEP = 1 / 60
MINT, AMBER, DIM = "#80eaff", "#ffb45c", "#91a5c4"
TAU = math.tau
RANKS = ("CADET", "ACE", "VETERAN")

def wall_distance(x, y, dx, dy):
    """Distance to the first arena wall along a unit ray."""
    reach = math.inf
    for pos, direction, limit in ((x, dx, W), (y, dy, H)):
        if direction > 0:
            reach = min(reach, (limit-WALL-pos)/direction)
        elif direction < 0:
            reach = min(reach, (WALL-pos)/direction)
    return reach


def wall_contact(pos, speed, limit, margin, bounce):
    if pos <= margin:
        return margin, -speed*bounce if speed < 0 else speed
    if pos >= limit-margin:
        return limit-margin, -speed*bounce if speed > 0 else speed
    return pos, speed


@dataclass
class Body:
    x: float
    y: float
    vx: float = 0
    vy: float = 0

    def drift(self):
        self.x += self.vx * STEP
        self.y += self.vy * STEP

    def contain(self, radius=0, bounce=0):
        margin = WALL + radius
        self.x, self.vx = wall_contact(self.x,self.vx,W,margin,bounce)
        self.y, self.vy = wall_contact(self.y,self.vy,H,margin,bounce)

    def displacement(self, other):
        return self.x-other.x, self.y-other.y


@dataclass
class Ship(Body):
    angle: float = 0
    hp: int = 100
    gun: int = 0
    boost: int = 0
    impact: int = 0
    flash: int = 0
    thrust: float = 0


@dataclass
class Rock(Body):
    radius: int = 24



@dataclass
class Trace:
    x: float
    y: float
    end_x: float
    end_y: float
    owner: int
    expires: int


def ray_entry(x, y, dx, dy, cx, cy, radius):
    """Distance to the first point on a circle along a unit ray."""
    rx, ry = cx-x, cy-y
    along = rx*dx + ry*dy
    across = rx*dy - ry*dx
    chord_sq = radius*radius - across*across
    if chord_sq < 0:
        return math.inf
    half = math.sqrt(chord_sq)
    return max(0, along-half) if along+half >= 0 else math.inf


class Duel:
    def __init__(self, seed=1, rank=0):
        self.rank = rank
        rng = random.Random(seed)
        self.ships = [Ship(245, H/2), Ship(635, H/2, angle=math.pi)]
        self.rocks = []
        for x, y, radius in [(140,100,30),(390,140,40),(680,90,23),(500,405,36),(250,425,22)]:
            self.rocks.append(Rock(x,y,rng.uniform(-18,18),rng.uniform(-18,18),radius))
        self.traces = []
        self.sparks = []
        self.tick = 0
        self.result = None
        self.rng = rng

    def burst(self, body, color, count):
        for _ in range(count):
            a = self.rng.random()*TAU
            v = self.rng.uniform(28,160)
            self.sparks.append((Body(body.x,body.y,v*math.cos(a),v*math.sin(a)),self.rng.randint(9,30),color))

    def damage(self, ship, amount, color):
        ship.hp = max(0, ship.hp-amount)
        ship.flash = 12
        self.burst(ship,color,32 if not ship.hp else 8)

    def pilot(self):
        target, cpu = self.ships
        dx, dy = target.displacement(cpu)
        distance = math.hypot(dx,dy)
        cycle = self.tick % (185 - 25*self.rank)
        bearing = math.atan2(dy, dx)
        # Break across the player's aim between attack runs.
        attacking = cycle < 55 + 10*self.rank
        side = 1 if (self.tick//300)%2 else -1
        aim = bearing if attacking else bearing + side*(1.15 if distance>200 else 2.1)
        obstacle = min(self.rocks, key=lambda r: math.hypot(*cpu.displacement(r))-r.radius, default=None)
        if obstacle:
            rx, ry = cpu.displacement(obstacle)
            if math.hypot(rx, ry) < obstacle.radius+54:
                aim = math.atan2(ry, rx)
                attacking = False
        # Check the projected flight path before committing to a pass.
        look_x = min(W-WALL, max(WALL, cpu.x + .25*cpu.vx))
        look_y = min(H-WALL, max(WALL, cpu.y + .25*cpu.vy))
        if wall_distance(look_x,look_y,math.cos(aim),math.sin(aim)) < SHIP_CLEARANCE+45:
            aim = math.atan2(H/2-cpu.y,W/2-cpu.x)
            attacking = False
        error = math.remainder(aim-cpu.angle,TAU)
        turn = max(-1,min(1,error*(1.9+.5*self.rank)))
        fire = attacking and abs(error)<.16 and self.tick>90
        return turn, .32 if attacking else .85, fire, False

    def fire(self, owner):
        ship = self.ships[owner]
        target = self.ships[1-owner]
        dx, dy = math.cos(ship.angle), math.sin(ship.angle)
        # Resolve from the hull so a rock touching the nose still blocks fire.
        reach = min(540, wall_distance(ship.x,ship.y,dx,dy))
        hit = None
        for body, radius in [(r,r.radius) for r in self.rocks] + [(target,19)]:
            distance = ray_entry(ship.x,ship.y,dx,dy,body.x,body.y,radius)
            if distance < reach:
                reach, hit = distance, body
        end_x, end_y = ship.x+reach*dx, ship.y+reach*dy
        muzzle = min(18,reach)
        self.traces.append(Trace(ship.x+muzzle*dx,ship.y+muzzle*dy,end_x,end_y,owner,self.tick+6))
        if hit is target:
            self.damage(target,10,(AMBER,MINT)[owner])
        elif hit is not None:
            self.burst(Body(end_x,end_y),DIM,5)

    def step(self, controls, rival_controls=None):
        if self.result is not None:
            return
        self.tick += 1
        for rock in self.rocks:
            rock.drift()
            rock.contain(rock.radius, bounce=1)
        self.sparks = [(p,life-1,c) for p,life,c in self.sparks if life>1]
        for p,_,_ in self.sparks:
            p.drift()
            p.contain()
        self.traces = [t for t in self.traces if t.expires > self.tick]
        firing = []
        for i,(turn,thrust,fire,boost) in enumerate((controls,self.pilot() if rival_controls is None else rival_controls)):
            s = self.ships[i]
            s.gun = max(0,s.gun-1)
            s.boost = max(0,s.boost-1)
            s.impact = max(0,s.impact-1)
            s.flash = max(0,s.flash-1)
            s.angle += turn*3.8*STEP
            s.thrust = thrust
            dx,dy = math.cos(s.angle), math.sin(s.angle)
            impulse = thrust*5
            if boost and not s.boost:
                s.boost, impulse = 240, impulse+325
            s.vx = s.vx*.985 + dx*impulse
            s.vy = s.vy*.985 + dy*impulse
            s.drift()
            s.contain(SHIP_CLEARANCE)
            for r in self.rocks:
                rx,ry = s.displacement(r)
                dist = math.hypot(rx,ry)
                if dist >= r.radius+11:
                    continue
                nx,ny = (rx/dist,ry/dist) if dist else (1,0)
                s.x,s.y = r.x+nx*(r.radius+12),r.y+ny*(r.radius+12)
                speed = min(0,(s.vx-r.vx)*nx+(s.vy-r.vy)*ny)
                s.vx -= 1.65*speed*nx
                s.vy -= 1.65*speed*ny
                if not s.impact:
                    self.damage(s,8,(MINT,AMBER)[i])
                    s.impact = 45
            s.contain(SHIP_CLEARANCE)
            if fire and not s.gun:
                s.gun = 17
                firing.append(i)
        for owner in firing:
            self.fire(owner)
        a,b = (s.hp for s in self.ships)
        if min(a,b)==0 or self.tick>=5400:
            self.result = "DRAW" if a==b else "PLAYER WINS" if a>b else "CPU WINS"


class Arcade:
    def __init__(self, root):
        from arcade_audio import ArcadeAudio
        self.audio = ArcadeAudio()
        self.root = root
        root.title("Space Duel")
        root.configure(bg="#030706")
        self.c = tk.Canvas(root,width=W,height=H+TOP+46,bg="#030706",highlightthickness=0)
        self.c.pack(fill="both",expand=True)
        root.minsize(580,425)
        self.frames = {}
        self.scaled_frames = {}
        self.sprite_scale = (1,1)
        assets = Path(__file__).resolve().parent / "assets"
        for name in ["interceptor","raider"] + [f"rock{i}" for i in range(5)]:
            sheet = tk.PhotoImage(master=root,file=assets/(name+".png"))
            cell = sheet.width()//8
            frames = []
            for y in range(0,sheet.height(),cell):
                for x in range(0,sheet.width(),cell):
                    frame = tk.PhotoImage(master=root,width=cell,height=cell)
                    root.tk.call(str(frame),"copy",str(sheet),"-from",x,y,x+cell,y+cell)
                    frames.append(frame)
            self.frames[name] = frames
        self.scale = 1.0
        self.mode = "title"
        self.rank = 0
        self.round = 1
        self.wins = [0,0]
        self.world = Duel()
        self.keys = set()
        self.stamp = time.perf_counter()
        self.lag = 0
        self.frame = 0
        rng = random.Random(77)
        self.stars = [(rng.randrange(W),rng.randrange(H),rng.choice(("#335246","#4b695e","#789486"))) for _ in range(115)]
        root.bind("<KeyPress>",self.press)
        root.bind("<KeyRelease>",lambda e:self.keys.discard(e.keysym.lower()))
        root.bind("<FocusOut>",self.blur)
        self.c.bind("<Button-1>",self.click)
        self.update()

    def click(self, event):
        # Canvas hit-testing uses the final, scaled screen coordinates.
        for item in reversed(self.c.find_overlapping(event.x,event.y,event.x,event.y)):
            tags = self.c.gettags(item)
            if "action" in tags:
                self.activate()
                return
            if "rank" in tags and self.mode=="title":
                self.select_rank(int(next(tag[5:] for tag in tags if tag.startswith("rank-"))))
                return

    def select_rank(self, index):
        self.rank = index
        self.world.rank = index

    def activate(self):
        if self.mode=="over":
            self.round += 1
            self.world = Duel(self.round, self.rank)
        if self.mode in ("title","over","paused"):
            self.audio.play("start")
            self.mode = "playing"
            self.lag = 0
            self.stamp = time.perf_counter()

    def press(self,e):
        key = e.keysym.lower()
        if key in self.keys:
            return
        self.keys.add(key)
        if key in ("1","2","3") and self.mode=="title":
            self.select_rank(int(key)-1)
        elif key in ("left","right") and self.mode=="title":
            self.select_rank((self.rank+(1 if key=="right" else -1)) % len(RANKS))
        elif key=="m":
            self.audio.toggle()
        elif key=="return":
            self.activate()
        elif key in ("p","escape"):
            if self.mode=="playing":
                self.mode="paused"
            elif self.mode=="paused":
                self.activate()

    def blur(self,_):
        self.keys.clear()
        if self.mode=="playing":
            self.mode="paused"

    def controls(self):
        k = self.keys
        return (bool(k & {"d","right"})-bool(k & {"a","left"}),
                bool(k & {"w","up"})-.65*bool(k & {"s","down"}),
                "space" in k, bool(k & {"shift_l","shift_r"}))

    def text(self,x,y,text,size,color=MINT,anchor="center",tags=()):
        self.c.create_text(x,y,text=text,font=("Courier New",-max(1,round(size*self.scale)),"bold"),
                           fill=color,anchor=anchor,tags=("frame",*tags))

    def button(self,x,y,width,label,selected,tags):
        self.c.create_rectangle(x-width/2,y-14,x+width/2,y+14,fill="#193140" if selected else "#101b29",
                                outline=MINT if selected else "#394f65",tags=("frame",*tags))
        self.text(x,y,label,15,MINT if selected else DIM,tags=tags)

    def line(self,points,color,width=1):
        self.c.create_line(*points,fill=color,width=width,tags="frame")

    def sprite(self,name,x,y,angle):
        frames = self.frames[name]
        index = round(angle*len(frames)/TAU) % len(frames)
        frame = frames[index]
        zoom, sample = self.sprite_scale
        if zoom != sample:
            key = (name,index)
            if key not in self.scaled_frames:
                image = tk.PhotoImage(master=self.root)
                self.root.tk.call(str(image),"copy",str(frame),"-zoom",zoom,zoom,"-subsample",sample,sample)
                self.scaled_frames[key] = image
            frame = self.scaled_frames[key]
        self.c.create_image(x,TOP+y,image=frame,tags="frame")

    def draw_ship(self,s,i):
        if not s.hp:
            return
        dx,dy = math.cos(s.angle),math.sin(s.angle)
        if s.thrust>0 or s.boost>220:
            length = (40 if s.boost>220 else 27)+self.frame%6
            length = min(length,wall_distance(s.x,s.y,-dx,-dy))
            self.line([(s.x-14*dx,TOP+s.y-14*dy),(s.x-length*dx,TOP+s.y-length*dy)],(MINT,AMBER)[i],4)
        if i==0 and self.mode=="playing":
            # A short nose sight shows the exact hitscan heading.
            reach = wall_distance(s.x,s.y,dx,dy)
            if reach > 40:
                self.line([(s.x+35*dx,TOP+s.y+35*dy),(s.x+40*dx,TOP+s.y+40*dy)],MINT,2)
        self.sprite(("interceptor","raider")[i],s.x,s.y,s.angle)
        if s.flash:
            self.c.create_oval(s.x-25,TOP+s.y-25,s.x+25,TOP+s.y+25,outline=(MINT,AMBER)[i],tags="frame")

    def draw_trace(self,t):
        pts = [(t.x,TOP+t.y),(t.end_x,TOP+t.end_y)]
        bright = t.expires-self.world.tick>=4
        self.line(pts,("#1d6b8a","#ae5433")[t.owner],5 if bright else 2)
        if bright:
            self.line(pts,("#d0fbff","#ffebc7")[t.owner],2)

    def draw(self):
        c,w = self.c,self.world
        c.delete("frame")
        scale = min(c.winfo_width()/W,c.winfo_height()/(H+TOP+46))
        # Cache one size of rotated sprites; canvas.scale moves image anchors only.
        self.scale = scale if c.winfo_width()>1 else 1.0
        ratio = Fraction(max(.125,self.scale)).limit_denominator(8)
        sprite_scale = (ratio.numerator,ratio.denominator)
        if self.sprite_scale != sprite_scale:
            self.scaled_frames.clear()
            self.sprite_scale = sprite_scale
        for x,y,color in self.stars:
            self.line([(x,TOP+y),(x+1,TOP+y)],color)
        for i,r in enumerate(w.rocks):
            a = (w.tick+self.frame*(self.mode=="title"))*.002*(1 if i%2 else -1)
            self.sprite(f"rock{i}",r.x,r.y,a)
        for trace in w.traces:
            self.draw_trace(trace)
        for i,s in enumerate(w.ships):
            self.draw_ship(s,i)
        for p,life,color in w.sparks:
            self.line([(p.x,TOP+p.y),(p.x-p.vx*.025,TOP+p.y-p.vy*.025)],color)
        for y,h in [(0,TOP),(TOP+H,46)]:
            c.create_rectangle(0,y,W,y+h,fill="#040a07",outline="",tags="frame")
        c.create_rectangle(WALL,TOP+WALL,W-WALL,TOP+H-WALL,
                           outline="#679caf",width=3,tags="frame")
        for i,(label,x,color) in enumerate([("YOU",20,MINT),("CPU",W-178,AMBER)]):
            self.text(x,18,f"{label}   {w.ships[i].hp} HP",19,color,"w")
            for n in range(10):
                c.create_rectangle(x+n*14,37,x+n*14+10,45,fill=color if n*10<w.ships[i].hp else "#23332b",outline="",tags="frame")
            self.text(x,56,f"WINS {self.wins[i]:02}",12,DIM,"w")
        seconds = (5400-w.tick+59)//60
        self.text(W/2,19,"ROUND %02d"%self.round,14,DIM)
        self.text(W/2,43,f"{seconds//60}:{seconds%60:02d}",25)
        self.text(17,TOP+H+23,f"A/D TURN  W/S THRUST  SPACE FIRE  SHIFT BOOST  ESC PAUSE  M SOUND {'ON' if self.audio.enabled else 'OFF'}",14,DIM,"w")
        charge=w.ships[0].boost
        self.text(W-17,TOP+H+23,"BOOST "+(str(math.ceil(charge/60))+"s" if charge else "RDY"),15,AMBER,"e")
        if self.mode=="title":
            mid = TOP + H/2
            c.create_rectangle(140,mid-132,W-140,mid+132,fill="#080e1a",outline="#446280",tags="frame")
            self.text(W/2,mid-109,"S O L O   A R C A D E",14,DIM)
            self.text(W/2,mid-57,"SPACE DUEL",51,"#a4ffcf")
            self.text(W/2,mid-3,"Choose your rival",16,DIM)
            for i,name in enumerate(RANKS):
                self.button(W/2+(i-1)*145,mid+31,134,f"{i+1}  {name}",i==self.rank,("rank",f"rank-{i}"))
            self.button(W/2,mid+92,225,"ENTER   LAUNCH DUEL",True,("action",))
        elif self.mode!="playing":
            mid=TOP+H/2
            c.create_rectangle(205,mid-97,675,mid+97,fill="#080e1a",outline="#446280",tags="frame")
            self.text(W/2,mid-70,f"ROUND {self.round:02}   /   {RANKS[self.rank]}",14,DIM)
            paused = self.mode=="paused"
            title = "PAUSED" if paused else w.result
            self.text(W/2,mid-28,title,44,AMBER if title=="CPU WINS" else MINT)
            if paused:
                detail = "Flight and clock paused"
            else:
                reason = "Time expired" if w.tick>=5400 else "Hull destroyed"
                detail = f"{reason}   /   YOU {w.ships[0].hp} HP   CPU {w.ships[1].hp} HP"
            self.text(W/2,mid+15,detail,15,DIM)
            self.button(W/2,mid+63,240,"ENTER   RESUME" if paused else "ENTER   REMATCH",True,("action",))
        width,height = c.winfo_width(),c.winfo_height()
        if width>1 and height>1:
            scale=min(width/W,height/(H+TOP+46))
            c.scale("frame",0,0,scale,scale)
            c.move("frame",(width-W*scale)/2,(height-(H+TOP+46)*scale)/2)

    def update(self):
        now=time.perf_counter()
        if self.mode=="playing":
            self.lag+=min(.1,now-self.stamp)
            while self.lag>=STEP and self.mode=="playing":
                hull = [s.hp for s in self.world.ships]
                self.world.step(self.controls())
                if self.world.result:
                    self.audio.play({"PLAYER WINS":"win","CPU WINS":"loss","DRAW":"draw"}[self.world.result])
                elif any(s.hp < hp for s,hp in zip(self.world.ships,hull)):
                    self.audio.play("hit")
                elif self.world.ships[0].boost == 240:
                    self.audio.play("boost")
                elif any(t.expires == self.world.tick+6 for t in self.world.traces):
                    self.audio.play("fire")
                self.lag-=STEP
                if self.world.result:
                    self.mode="over"
                    if self.world.result!="DRAW":
                        winner = 0 if self.world.result=="PLAYER WINS" else 1
                        self.wins[winner]+=1
        self.stamp=now
        self.frame+=1
        self.draw()
        self.root.after(16,self.update)


if __name__=="__main__":
    if sys.platform=="win32":
        # Render at native resolution on scaled Windows desktops.
        import ctypes
        ctypes.windll.user32.SetProcessDPIAware()
    root=tk.Tk()
    Arcade(root)
    root.mainloop()
