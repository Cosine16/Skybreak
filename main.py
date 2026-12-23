"""裂空行动 · 海峡拦截"""
import math
from pathlib import Path
from fleet import Systems, Sortie, TYPES, GEAR, NAMES
import random
from dataclasses import dataclass, field
import pygame as pg
from flight import Flight, axes, rotate_toward

V = pg.Vector3
W, H, F = 1280, 720, 830
MINT, RED, WHITE = "#76ffce", "#ff755f", "#effaff"
UP = V(0, 1, 0)
sin, cos = math.sin, math.cos


@dataclass(eq=False)
class Bandit:
    pos: V
    yaw: float
    hp: int = 3
    timer: float = 6
    evade: float = 0
    recovery: float = 0
    side: int = 1
    ace: bool = False
    rank: int = 0
    mode: str = "PATROL"
    disengage: float = 0
    boss: bool = False
    ship: bool = False
    ciws: float = 1
    rail: float = 5
    mark: V = None


@dataclass
class Missile:
    pos: V
    target: Bandit | None
    life: float = 10
    direction: V | None = None
    speed: float = 0
    age: float = 0
    blind: float = 0
    passed: bool = False
    fusion: bool = False
    victim: object = None
    radar: bool = False
    checked: bool = False
    scrambled: bool = False
    trail: list = field(default_factory=list)


@dataclass
class Bullet:
    pos: V
    velocity: V
    life: float = 1.6
    age: float = 0

    def tail(self):
        return self.pos-self.velocity*min(.018,self.age)


MUZZLE = (1.55, .85, 6.8)


def gun_tip(pos, yaw, pitch, bank):
    f,r,u = axes(yaw,pitch)
    x,y,z = MUZZLE
    return pos+f*z+(r*cos(bank)-u*sin(bank))*x+(u*cos(bank)+r*sin(bank))*y


def contact(start, step, radius):
    # 相对运动线段与球体的首次接触时间，返回帧内比例
    a = step.length_squared()
    b = start.dot(step)
    c = start.length_squared()-radius**2
    if c <= 0:
        return 0
    disc = b*b-a*c
    if a and b<0 and disc>=0:
        t = (-b-math.sqrt(disc))/a
        if t<=1:
            return t
    return math.inf


def guide(m, start, end, dt):
    # 助推段结束后仅靠惯性滑行，转弯消耗额外速度。
    hostile = m.target is None
    delta = start-m.pos
    if delta.length_squared()<1:
        return "hit"
    sight = delta.normalize()
    if m.direction is None:
        m.direction = sight.copy()
    if not m.speed:
        m.speed = 410 if hostile else 830
    m.age += dt
    if m.scrambled:
        m.life = min(.65,m.life)
    m.life -= dt
    m.blind = m.blind+dt if m.direction.dot(sight)<.32 else 0
    prediction = delta+(end-start)/dt*min(.7,delta.length()/m.speed)*.65
    limit = (205 if hostile else 450)/max(250,m.speed)
    if not m.scrambled and m.blind==0 and prediction.length_squared()>.01:
        new = rotate_toward(m.direction,prediction.normalize(),limit*dt)
        load = (new-m.direction).length()/(limit*dt)
        m.direction = new
    else:
        load = 0
    thrust = (96 if hostile else 125) if m.age<1.65 else 0
    m.speed += (thrust-21-85*load**2)*dt
    step = m.direction*m.speed*dt
    if contact(m.pos-start,step-(end-start),14 if hostile else 24)<=1:
        return "hit"
    m.trail = [(pt,t) for pt,t in m.trail if m.age-t<.58]
    m.trail.append((m.pos.copy(),m.age))
    m.pos += step
    if m.blind>.32 or m.life<=0 or m.speed<185 or m.pos.y<0:
        return "miss"
    return "flight"


def warning_interval(m, pos, velocity):
    d = pos-m.pos
    distance = max(1,d.length())
    closing = (m.direction*m.speed-velocity).dot(d)/distance if m.direction else 0
    return max(.105,min(.82,distance/3100,distance/max(1,closing)*.19))


def defend(e, shots, dt):
    e.evade = max(0,e.evade-dt)
    e.recovery = max(0,e.recovery-dt)
    if e.recovery:
        return
    for m in shots:
        if m.target is not e or m.age<(.32,.22,.12)[e.rank] or m.direction is None:
            continue
        delta = e.pos-m.pos
        if delta.length() < (680 if e.ace else 900) and m.direction.dot(delta)>0:
            e.evade = 1.15
            e.recovery = 9
            e.side = 1 if axes(e.yaw,0)[1].dot(delta)>=0 else -1
            return


class Mission(Flight,Systems):
    def __init__(self,options=None):
        super().__init__()
        self.hp, self.wave = 100,0
        self.time = self.flare = self.flash = self.gun = 0
        self.evaded = self.warning = self.vapor = self.kick = 0.
        self.wakes = [[],[]]
        self.lag = V()
        self.zoom = 830.
        self.look = pg.Vector2()
        self.danger = 0
        self.practice = False
        self.trace = []
        self.peak = self.load = 0
        self.fusion_cd = self.heat = self.blast = self.laser = 0
        self.overheat = False
        self.radio = ""
        self.radio_time = 0
        self.equipment(options)
        self.support = 7
        self.tracer = 0
        self.assists = 0
        self.shots, self.enemies, self.sparks = [], [], []
        self.locks, self.bullets = {}, []
        self.confirm = self.charge = self.reload = self.beam = 0
        self.state = "READY"
        self.spawn()
        self.drill = False

    @classmethod
    def training(cls,score=None):
        g = cls()
        g.drill = True
        g.shield = 0
        g.gear -= {"PDS","SHIELD","EW"}
        g.allies.clear()
        g.state = "FLY"
        g.score = score or [0,0,0]
        g.enemies.clear()
        g.target = None
        g.pos.y = 1800
        g.shots = [Missile(g.pos-V(0,0,900),None,direction=g.nose.copy())]
        return g

    @classmethod
    def aerobatics(cls):
        g = cls()
        g.practice = True
        g.allies.clear()
        g.state = "FLY"
        g.pos.y = 2300
        g.enemies.clear()
        g.target = None
        return g

    def message(self,text):
        self.radio = text
        self.radio_time = 3.6
        sound("radio")

    def spawn(self):
        self.wave += 1
        kind = self.options.waves[self.wave-1]
        f, r, _ = axes(self.yaw, 0)
        for i, angle in enumerate([0,-.19,.19,-.86,1.16,2.3,-2.1,3.1,-1.45][:(min(5,self.wave+1) if kind==2 else 3+2*self.wave)]):
            dist = 2050+230*i
            p = self.pos + dist*(f*cos(angle)+r*sin(angle))
            p.y = max(400, self.pos.y+sin(angle*3)*350)
            self.enemies.append(Bandit(p, self.yaw+angle+2.45, timer=4+i*1.3,ace=i%3==1))
            pilot = self.enemies[-1]
            pilot.rank = 2 if pilot.ace else int(i%3==2)
            if kind==2 or (kind==1 and i%4==3):
                pilot.ship = True
                pilot.pos.y = 10
                pilot.hp = 10
                pilot.mode = "DDG"
                pilot.yaw = math.pi/2
            elif kind==3 or (self.wave==len(self.options.waves) and i==0):
                pilot.ace = True
                pilot.rank = 2
                pilot.boss = i==0
                pilot.hp = 12 if pilot.boss else 4
        self.target = self.enemies[0]
        self.radio = f"塔台  /  第 {self.wave} 波 · {TYPES[kind]}    清除全部目标"
        if any(e.boss for e in self.enemies):
            self.radio += "    王牌「白潮」出现"
        self.radio_time = 4
        if self.wave>1:
            sound("radio")

    def burst(self, p):
        for _ in range(36):
            self.sparks.append([p.copy(), V(*(random.uniform(-90,90) for _ in range(3))), .85])
        sound("boom")

    def hit(self, e, damage):
        e.hp -= damage
        if e.hp <= 0:
            self.confirm = .85
            self.burst(e.pos)
            self.enemies.remove(e)
            self.locks.pop(e,None)
            if self.target is e:
                self.target = None

    def weapons(self, dt, keys, f, r, previous):
        candidates = []
        for e in self.enemies:
            d = e.pos-self.pos
            if d.length()<3400 and d.dot(f)>.94*d.length() and not any(m.target is e for m in self.shots):
                candidates.append(e)
        candidates.sort(key=lambda e:(e is not self.target,e not in self.locks,e.pos.distance_to(self.pos)))
        self.locks = {e:min(1,self.locks.get(e,0)+dt*1.2) for e in candidates[:3]}

        ready = [e for e,l in self.locks.items() if l==1]
        self.rack = [max(0,t-dt) for t in self.rack]
        free = [i for i,t in enumerate(self.rack) if not t]
        if "MLAA" in self.gear and keys[pg.K_SPACE] and ready and free:
            for i,e in zip(free,ready):
                self.shots.append(Missile(self.pos+r*(i-1)*6,e,direction=f.copy()))
                self.locks.pop(e)
                self.rack[i] = 5.
            sound("launch")

        self.reload = max(0,self.reload-dt)
        self.beam = max(0,self.beam-dt)
        if "RAIL" in self.gear and keys[pg.K_k] and not self.reload:
            if not self.charge:
                sound("charge")
            self.charge += dt
            if self.charge >= 1-1e-8:
                self.charge, self.reload, self.beam = 0, 4, .32
                self.ray = self.pos+f*10, self.pos+f*6500
                sound("rail")
                for e in self.enemies[:]:
                    if contact(self.pos-e.pos,f*6500,65)<math.inf:
                        self.hit(e,3)
        elif self.charge:
            self.charge = 0
            stop_charge()

        # 弹丸和敌机在同一帧内都在移动，按最早碰撞结算
        for b in self.bullets[:]:
            step = b.velocity*dt
            first, victim = math.inf, None
            for e in self.enemies:
                t = contact(b.pos-previous[e],step-(e.pos-previous[e]),23)
                if t<first:
                    first, victim = t,e
            b.age += dt
            b.pos += step
            b.life -= dt
            if victim:
                self.hit(victim,1)
            if victim or b.life<=0:
                self.bullets.remove(b)
        if keys[pg.K_j] and not self.gun:
            self.gun = .065
            self.bullets.append(Bullet(gun_tip(self.pos,self.yaw,self.pitch,self.bank),f*1100))
            sound("gun")

    def illuminated(self,e):
        if e is None or self.target is not e or e not in self.enemies:
            return False
        d = e.pos-self.pos
        return d.length()<3400 and d.dot(self.nose)>.94*d.length()

    def explode(self,pt):
        self.blast_pos = pt.copy()
        self.blast = .65
        self.burst(pt)
        for e in self.enemies[:]:
            if e.pos.distance_to(pt)<=650:
                self.hit(e,6)

    def special(self,dt,keys):
        if "FUSION" in self.gear and keys[pg.K_h] and not self.fusion_cd and self.locks.get(self.target)==1 and self.illuminated(self.target):
            self.shots.append(Missile(self.pos.copy(),self.target,direction=self.nose.copy(),fusion=True))
            self.fusion_cd = 14
            sound("launch")
        firing = "LASER" in self.gear and keys[pg.K_l] and not self.overheat
        if firing:
            active = min(dt,3-self.heat)
            self.heat += active
            self.overheat = self.heat>=3-1e-8
            if not self.laser:
                sound("pulse")
            self.laser = 1
            ray = self.nose*3700
            hits = [(contact(self.pos-e.pos,ray,45),e) for e in self.enemies]
            t,victim = min(hits,key=lambda pair:pair[0],default=(math.inf,None))
            self.endpoint = self.pos+ray*min(1,t)
            if t<=1:
                self.hit(victim,2.1*active)
        else:
            self.laser = 0
            self.heat = max(0,self.heat-.75*dt)
            if not self.heat:
                self.overheat = False

    def escort(self,dt):
        ally = next((a for a in self.allies if not a.drone),None)
        if not ally:
            return
        self.support -= dt
        if self.enemies and self.support<=0:
            e = min(self.enemies,key=lambda e:e.pos.distance_to(ally.pos))
            if e.pos.distance_to(ally.pos)<2600:
                self.tracer = .17
                self.support = 6
                self.assists += 1
                self.aim = e.pos.copy()
                self.hit(e,1)
                if self.radio_time<=0:
                    self.message("雨燕二号  /  压制射击命中。")

    def feedback(self,dt):
        self.peak = max(self.peak,abs(math.degrees(self.aoa)))
        self.load += (min(1,abs(self.aoa)/1.8)-self.load)*(1-math.exp(-6*dt))
        if self.practice:
            self.trace = [(pt,t) for pt,t in self.trace if self.time-t<12]
            if not self.trace or self.time-self.trace[-1][1]>=.06:
                self.trace.append((self.pos.copy(),self.time))
        target = V(self.rates.x*.074,self.rates.y*2.4,max(-1.8,min(1.8,self.rates.z*.85)))
        self.lag = self.lag.lerp(target,1-math.exp(-10*dt))
        focal = 830-max(-90,min(150,self.speed-230))
        self.zoom += (focal-self.zoom)*(1-math.exp(-4*dt))
        intensity = min(1,max(0,(abs(self.aoa)-.18)/.46))
        if intensity>.62 and self.vapor<.62 and not self.kick:
            self.kick = .65
            sound("rush")
        self.kick = max(0,self.kick-dt)
        self.vapor += (intensity-self.vapor)*(1-math.exp(-15*dt))
        for side,trail in zip((-1,1),self.wakes):
            trail[:] = [(pt,age+dt) for pt,age in trail if age<.42]
            if self.vapor>.12:
                trail.append((self.pos+self.wing*side*8.8-self.nose*3.6,0))

    def update(self, dt, keys):
        self.time += dt
        for name in ("fusion_cd","blast","radio_time","tracer"):
            setattr(self,name,max(0,getattr(self,name)-dt))
        for name in ("evaded", "confirm", "flare", "gun", "flash"):
            setattr(self, name, max(0, getattr(self, name)-dt))
        before = self.pos.copy()
        self.fly(dt, keys)
        self.feedback(dt)
        f,r,u = self.nose,self.wing,self.lift
        self.pos.y = min(4500, self.pos.y)
        if self.pos.y <= 30:
            self.hp = 0
        self.tick_systems(dt,keys)
        previous = {e:e.pos.copy() for e in self.enemies}
        for e in self.enemies:
            victim = self.choose(e)
            if e.ship:
                self.ship_ai(e,dt,victim,Missile)
                continue
            delta = (victim.pos if victim else self.pos)-e.pos
            dist = delta.length()
            angle = math.atan2(delta.x, delta.z)-e.yaw
            defend(e,self.shots,dt)
            e.disengage = max(0,e.disengage-dt)
            if dist<420 and e.mode=="ATTACK":
                e.disengage = 2.3
            e.mode = ("BREAK" if e.evade else "EXTEND" if e.disengage else
                      "PATROL" if dist>4900 else "ATTACK" if dist<3000 else "INTERCEPT")
            if e.evade:
                e.yaw += e.side*dt*(2.7 if e.ace else 1.35)
            else:
                rate = (.46,.59,.73)[e.rank]
                if e.mode=="PATROL":
                    e.yaw += .1*dt
                    if dist>5300:
                        e.mode="INTERCEPT"
                if e.mode not in ("EXTEND","PATROL"):
                    e.yaw += max(-rate,min(rate,math.atan2(sin(angle),cos(angle))))*dt
            e.pos += axes(e.yaw, 0)[0]*dt*((310 if e.ace else 212) if e.evade else 172)
            e.pos.y += (delta.y*.16+32*sin(self.time+e.timer*.3))*dt
            e.timer -= dt
            if e.evade:
                e.pos.y = max(140,e.pos.y+dt*e.side*(150 if e.ace else 52))
            if e.mode=="ATTACK" and e.timer <= 0 and 800 < dist < 3000 and axes(e.yaw,0)[0].dot(delta)>.78*dist:
                self.shots.append(Missile(e.pos.copy(), None, direction=axes(e.yaw,0)[0],victim=victim,radar=e.ace))
                e.timer = 13-self.wave-e.rank

        if self.target is None and self.enemies:
            self.target = max(self.enemies, key=lambda e: f.dot(e.pos-self.pos)/max(.01,e.pos.distance_to(self.pos)))
        self.weapons(dt, keys, f, r, previous)
        self.special(dt,keys)
        if not self.drill and not self.practice:
            self.escort(dt)
        if keys[pg.K_f] and not self.flare and any(m.target is None and not m.victim for m in self.shots):
            self.flare = 5
            self.shots = [m for m in self.shots if m.target or m.victim]
            for side in (-1,1):
                for _ in range(10):
                    v = r*side*random.uniform(32,65)-f*20-u*15
                    self.sparks.append([self.pos+r*side*5-f*4,v,.52])
        for m in self.shots[:]:
            hostile = m.target is None
            if hostile and (m.victim and m.victim not in self.allies or self.protect(m)):
                self.shots.remove(m)
                continue
            if m.fusion and not self.illuminated(m.target):
                self.shots.remove(m)
                self.explode(m.pos)
                self.message("火控  /  照射中断，聚变弹自爆。")
                continue
            if not hostile and m.target not in self.enemies:
                self.shots.remove(m)
                continue
            old_relative = m.pos-before
            if m.victim:
                result = guide(m,m.victim.old,m.victim.pos,dt)
            else:
                result = guide(m,before if hostile else previous[m.target],
                               self.pos if hostile else m.target.pos,dt)
            if hostile and not m.victim and result!="hit" and not m.passed:
                relative = m.pos-self.pos
                step = relative-old_relative
                if old_relative.dot(step)<0<=relative.dot(step) and contact(old_relative,step,115)<=1:
                    sound("flyby")
                    m.passed = True
            if result=="flight":
                continue
            self.shots.remove(m)
            if m.fusion:
                self.explode(m.target.pos if result=="hit" else m.pos)
            elif result=="miss":
                if hostile and not m.victim:
                    self.evaded = 1.2
            elif hostile:
                self.damage(20,m.victim)
                sound("boom")
            else:
                self.hit(m.target,3)
        intervals = [warning_interval(m,self.pos,self.motion*self.speed)
                     for m in self.shots if m.target is None and not m.victim]
        if intervals:
            period = min(intervals)
            severity = 3 if period<.20 else 2 if period<.46 else 1
            if severity>self.danger:
                self.warning = 0
            self.danger = severity
            self.warning = min(period,self.warning)-dt
            if self.warning<=0:
                sound(("alert","alert","closing","urgent")[severity])
                self.warning = period
        else:
            self.danger = self.warning = 0
            if "alert" in sounds:
                pg.mixer.Channel(1).stop()
        for s in self.sparks:
            s[0] += s[1]*dt
            s[2] -= dt
        self.sparks = [s for s in self.sparks if s[2]>0]
        if self.drill:
            if self.hp<100 or not self.shots:
                self.score[2 if self.hp<100 else 1 if self.flare else 0] += 1
                self.state = "ROUND"
        elif self.hp <= 0:
            self.state = "LOST"
        elif not self.enemies and not self.practice:
            if self.wave == len(self.options.waves):
                self.state = "CLEAR"
                self.message("塔台  /  海峡安全，全队返航。")
            else:
                self.spawn()


def mixer_action(action):
    if pg.mixer.get_init():
        getattr(pg.mixer, action)()


def stop_charge():
    if "charge" in sounds:
        sounds["charge"].stop()


def sound(name):
    if name in ("alert","closing","urgent","rush","flyby") and name in sounds:
        pg.mixer.Channel({"rush":2,"flyby":3}.get(name,1)).play(sounds[name])
        return
    if name in ("charge","rail") and name in sounds:
        pg.mixer.Channel(0).play(sounds[name])
        return
    if name in sounds:
        sounds[name].play()


def init_audio():
    import array
    if not pg.mixer.get_init():
        return
    pg.mixer.set_num_channels(24)
    pg.mixer.set_reserved(7)
    rng = random.Random(7)
    for name,duration in [("charge",1),("rail",1.25)]:
        samples = array.array("h")
        for i in range(int(duration*44100)):
            t = i/44100
            if name=="charge":
                phase = math.tau*(155*t+260*t*t+340*t**3)
                wave = (sin(phase)+.5*sin(phase*1.015)+.32*sin(phase*2))*(.25+1.1*t)*(.78+.22*sin(32*t*t))
            else:
                wave = 2.4*sin(math.tau*(48*t+6*(1-math.exp(-22*t))))*math.exp(-3.6*t)
                wave += rng.uniform(-2,2)*math.exp(-13*t)+sin(8000*t)*math.exp(-8*t)
                # 短促爆裂瞬态与低频回响共用同一条发射音轨
                wave += (3*sin(1350*t)+rng.uniform(-4,4))*math.exp(-49*t)
                if t>.075:
                    wave += 1.6*sin(560*t)*math.exp(-18*(t-.075))
            samples.append(int(29000*math.tanh(.45*wave)))
        sounds[name] = pg.mixer.Sound(buffer=samples)
    for name, hz, duration in [("launch",650,.42),("boom",60,.55),("gun",120,.09),("alert",960,.085),("closing",1210,.11),("urgent",1460,.098),("flyby",870,.38),("rush",105,.58),("radio",680,.15),("pulse",1570,.24)]:
        samples = array.array("h")
        n = int(duration*44100)
        for i in range(n):
            wave = sin(6.283*hz*i/44100*(1-.4*i/n))
            if name in ("alert","closing","urgent"):
                wave = 2*sin(math.tau*hz*i/44100)*min(1,i/120)
            elif name=="flyby":
                wave = (2.6*wave+rng.uniform(-1.6,1.6))*min(1,i/(n*.12))
            elif name=="rush":
                wave = 1.7*wave+1.8*rng.uniform(-1,1)
            else:
                wave += rng.uniform(-.9,.9)
            samples.append(int(5500*wave*(1-i/n)))
        sounds[name] = pg.mixer.Sound(buffer=samples)


def start_music():
    if pg.mixer.get_init():
        pg.mixer.music.load(str(Path(__file__).with_name("bgm.mp3")))
        pg.mixer.music.set_volume(.42)
        pg.mixer.music.play(-1)


def soundtrack(g):
    if pg.mixer.get_init() and g.state!="FLY":
        pg.mixer.music.set_volume(.42)
    if not pg.mixer.get_init() or g.state!="FLY":
        return
    pg.mixer.music.set_volume(.24 if g.danger else .42)
    wind = pg.mixer.Channel(5)
    if g.load>.12:
        if not wind.get_busy():
            wind.play(sounds["rush"],loops=-1)
        wind.set_volume(g.load*.55)
    else:
        wind.stop()
    laser = pg.mixer.Channel(6)
    if g.laser:
        if not laser.get_busy():
            laser.play(sounds["pulse"],loops=-1)
        laser.set_volume(.35)
    else:
        laser.stop()


def label(msg, x, y, size=20, color=WHITE, center=False):
    if size not in fonts:
        fonts[size] = pg.font.Font(fontpath, size)
        fonts[size].set_bold(True)
    surf = fonts[size].render(msg, True, color)
    box=surf.get_rect(center=(x,y)) if center else surf.get_rect(topleft=(x,y))
    if color!= "#09263a":
        screen.blit(fonts[size].render(msg,True,"#273749"),box.move(1,2))
    screen.blit(surf,box)


def jet(pos, yaw, pitch, bank, enemy=False):
    f, r, u = axes(yaw,pitch)
    r, u = r*cos(bank)-u*sin(bank), u*cos(bank)+r*sin(bank)
    def point(x,y,z):
        return project(pos+(r*x+u*y+f*z)*(2 if enemy else 1))
    def face(color, *coords):
        pts = [point(*a) for a in coords]
        if all(pts):
            pg.draw.polygon(screen,color,pts)
    for s in (-1,1):
        def plate(color,*verts):
            face(color,*[(s*x,y,z) for x,y,z in verts])
        plate("#994338" if enemy else "#485569",(0,0,7),(9,0,-3),(9,0,-4),(1,0,-4))
        plate("#6c7989",(1,.1,5),(7,.1,-1.1),(5,.1,-2.3),(1,.1,-1))
        plate("#303d51",(2,0,-2),(8,0,-3.4),(8,0,-4),(2,0,-4))
        plate("#f4a04b",(7,0,-1),(7.4,0,-1.4),(7.4,0,-4),(7,0,-4))
        plate("#a7b1b9",(8.6,0,-2.6),(9,0,-3),(9,0,-4),(8.6,0,-4))
        plate("#354359",(.5,0,-2),(5,.2,-7),(5,0,-8),(1,0,-7))
        plate("#68788a",(1,.2,-3),(4.8,.2,-7),(2,.2,-6))
        plate("#8995a1",(0,0,11),(2.15,.2,-6),(0,1.6,-5))
        plate("#415064",(.8,1,2),(2.1,.4,-6),(1,1.25,-6))
        plate("#273448",(1,1,-2),(3.4,4.6,-6),(3.6,4.6,-7.5),(1.7,.6,-6))
        plate("#b0bdc6",(1,1,-2),(3.4,4.6,-6),(2.8,3.1,-6))
        plate("#f3a24d",(3.1,4,-5.4),(3.4,4.6,-6),(3.6,4.6,-7.5),(3.35,4,-7.3))
        if not enemy and f.dot(forward)>.35:
            for x in (4,6):
                a,b = point(s*x,-.42,-4.7),point(s*x,-.42,.8)
                pg.draw.line(screen,"#c6d0d6",a,b,5)
                pg.draw.line(screen,"#374255",(a[0]-5,a[1]),(a[0]+5,a[1]),3)
            a = point(s*1.1,.5,-6.3)
            for radius,color in [(28,"#202636"),(24,"#66717c"),(21,"#151b25"),(16,"#ad4821"),(12,"#ff862e"),(7,"#ffdd85")]:
                pg.draw.circle(screen,color,a,radius)
            for i in range(16):
                angle=i*math.pi/8
                pg.draw.circle(screen,"#feac51",(a[0]+14*cos(angle),a[1]+14*sin(angle)),2)
    face("#193a55",(0,1,7),(-.9,1.4,1),(0,2.1,0),(.9,1.4,1))


def draw_missile(m,player):
    d = m.direction or (m.target.pos if m.target else player)-m.pos
    if d.length_squared()<.01:
        return
    f = d.normalize()
    r = f.cross(UP)
    if r.length_squared()<.001:
        return
    r.normalize_ip()
    u = r.cross(f)
    def at(z,x=0,y=0):
        return project(m.pos+f*z+r*x+u*y)
    tip,tail = at(3),at(-3)
    if not tip or not tail:
        return
    width = max(2,min(14,int(480/max(1,(m.pos-camera).dot(forward)))))
    a = tail
    for i,(pt,time) in enumerate(reversed(m.trail)):
        b = project(pt)
        if not b:
            break
        fade = min(1,(m.age-time)/.58)
        if not i:
            pg.draw.line(screen,"#ffbd65",a,b,4)
        else:
            pg.draw.line(smoke,(207,219,230,int(175*(1-fade))),a,b,int(3+6*fade))
        a = b
    for axis in ((1,0),(-1,0),(0,1),(0,-1)):
        fin=at(-3,*axis)
        if fin:
            pg.draw.polygon(screen,"#293c52",[tail,fin,at(-1)])
    pg.draw.line(screen,"#495263",tail,tip,width+2)
    pg.draw.line(screen,"#e4e7ea",tail,tip,width)
    pg.draw.line(screen,"#e69732",at(1),tip,width)
    pg.draw.circle(screen,RED if not m.target else "#fff5c4",tail,max(3,width//2))


def project(p):
    d = p-camera
    z = d.dot(forward)
    if z < 1:
        return None
    return int(640+F*d.dot(right)/z), int(360-F*d.dot(up)/z)


def effects(g):
    if max(g.vapor,g.burn)<.015:
        return
    layer = pg.Surface((W,H),pg.SRCALPHA)
    for side,trail in zip((-1,1),g.wakes):
        if g.vapor>.05:
            prev = None
            for pt,age in reversed(trail):
                xy = project(pt)
                if not xy:
                    break
                if prev:
                    alpha = int(185*g.vapor*max(0,1-age/.42))
                    pg.draw.line(layer,(225,247,255,alpha),prev,xy,4)
                prev = xy
            for i in range(10):
                points = [project(g.pos+g.wing*side*x+g.lift*(.3+i*.07)+forward*z)
                          for x,z in [(1.3,4),(8-i*.38,-3),(2,-5-i*.35)]]
                pg.draw.polygon(layer,(215,240,255,int((28+i*9)*g.vapor)),points)
        if g.burn>.015:
            base = g.pos+g.wing*side*1.1+g.lift*.5-forward*6.3
            x,y = project(base)
            pulse = 1+.08*sin(g.time*54+side)+.04*sin(g.time*93)
            length = 12*g.burn*pulse
            end = project(base-forward*length)
            for radius in range(48,20,-4):
                pg.draw.circle(layer,(79,154,255,int((50-radius)*4*g.burn)),(x,y),radius)
            for width,fraction,color in [(19,1,(74,133,255)),(14,.82,(103,218,255)),(9,.62,(244,255,255))]:
                tip = (int(x+(end[0]-x)*fraction),int(y+(end[1]-y)*fraction))
                pg.draw.polygon(layer,(*color,int(245*g.burn)),[(x-width,y),(x+width,y),tip])
                pg.draw.circle(layer,(*color,int(245*g.burn)),(x,y),width)
    screen.blit(layer,(0,0))


def observe(g,keys,dt,mouse=(0,0)):
    if keys[pg.K_v]:
        g.look.update(math.pi,0)
    elif keys[pg.K_t] and g.target:
        d = g.target.pos-g.pos
        g.look.update(math.atan2(d.dot(g.wing),d.dot(g.nose)),
                      math.atan2(d.dot(g.lift),math.hypot(d.dot(g.wing),d.dot(g.nose))))
    elif keys[pg.K_LALT]:
        g.look.x += mouse[0]*.006
        g.look.y = max(-1.45,min(1.45,g.look.y-mouse[1]*.006))
    else:
        g.look.update(0,0)


def hangar(opts):
    veil = pg.Surface((W,H),pg.SRCALPHA)
    veil.fill((3,16,30,215))
    screen.blit(veil,(0,0))
    label("SKYBREAK     /     0.9.1    +     海峡拦截",116,46,18,MINT)
    label("出击准备",112,79,42)
    label("KING’S COURT     /     BGM",930,95,16,MINT)
    for x,w,title in [(114,490,"01    敌方编队"),(630,536,"02    机载系统")]:
        pg.draw.rect(screen,"#102b40",(x,158,w,353),border_radius=10)
        label(title,x+24,175,21,MINT)
        pg.draw.line(screen,"#385568",(x+23,216),(x+w-23,216))
    for i,value in enumerate([str(len(opts.waves))]+[TYPES[t] for t in opts.waves]):
        y = 235+42*i
        chosen = i==opts.selected
        if chosen:
            pg.draw.rect(screen,"#235064",(131,y-4,456,37),border_radius=5)
        label("总波次" if not i else f"第 0{i} 波",144,y,18)
        label(f"<   {value}   >" if chosen else value,450,y+12,19,MINT if chosen else WHITE,True)
    label("↑ ↓ 选择行     ← → 修改     最多 5 波",140,476,15,"#9ab8cc")
    for i,(name,gear) in enumerate(zip(NAMES,GEAR)):
        y=230+38*i
        enabled=gear in opts.gear
        label(str(i+1),659,y,18,MINT)
        label(name,707,y,18)
        label("ON" if enabled else "OFF",1064,y,17,MINT if enabled else "#8290a3")
    label("1–7 切换装备     J 机炮、F 干扰弹、G 无人机为标配",115,530,18)
    label("W/S 俯仰    Q/E 滚转    A/D 方向舵    C 大迎角    Shift 加速    Tab 换目标",115,566,16,"#b5c9da")
    label("F2 规避训练     F3 特技训练     F1 返回配置",115,628,18)
    pg.draw.rect(screen,MINT,(873,611,292,58),border_radius=6)
    label("ENTER     出击",1019,640,22,"#09263a",True)


def destroyer(e):
    def point(x,y,z):
        return project(e.pos+V(x,y,z))
    def face(color,*pts):
        coords=[point(*pt) for pt in pts]
        if all(coords):
            pg.draw.polygon(screen,color,coords)
    face("#283743",(-80,1,-11),(64,1,-11),(97,1,0),(66,-9,-10),(-76,-9,-10))
    face("#3b4957",(-80,1,11),(64,1,11),(97,1,0),(66,-9,10),(-76,-9,10))
    face("#86949e",(-80,1,-11),(64,1,-11),(97,1,0),(64,1,11),(-80,1,11))
    for x,w,h in [(-38,12,10),(-14,10,17),(12,11,22),(48,8,8)]:
        for z in (-8,8):
            face("#536678",(x-w,1,z),(x+w,1,z),(x+w*.7,h,z*.7),(x-w*.7,h,z*.7))
        face("#bac5c9",(x-w*.7,h,-5),(x+w*.7,h,-5),(x+w*.7,h,5),(x-w*.7,h,5))
    a,b=point(12,20,0),point(12,37,0)
    if a and b:
        pg.draw.line(screen,WHITE,a,b,2)
        pg.draw.circle(screen,RED,b,3)
    if e.mark is not None and a and project(e.mark):
        pg.draw.line(screen,"#ff8e79",a,project(e.mark),1)


def render(g):
    global camera, forward, right, up, F
    if g.state=="READY":
        screen.fill("#0b344d")
        hangar(g.options)
        return
    F = g.zoom
    forward,right,up = g.nose,g.wing,g.lift
    viewing = g.look.length_squared()>.00001
    if viewing:
        right = right.rotate_rad(g.look.x,up)
        forward = forward.rotate_rad(g.look.x,up).rotate_rad(-g.look.y,right)
    right = right.rotate_rad(g.lag.x,forward)
    up = forward.cross(right)
    shake = g.kick*.18+g.load*.09
    camera = (g.pos-forward*(32+4*g.burn+7*g.vapor+12*g.load)
              +up*(7+2*g.vapor+g.lag.z+shake*sin(81*g.time))+right*(g.lag.y+shake*sin(107*g.time)))
    # 世界竖直方向投影到相机平面，按高度带绘制倾斜地平线。
    screen.fill("#195479")
    slope = math.hypot(right.y,up.y)
    if slope<.001:
        if forward.y>0:
            screen.fill("#12498c")
    else:
        n = pg.Vector2(right.y,-up.y)/slope
        t = pg.Vector2(-n.y,n.x)*800
        center = pg.Vector2(640,360)
        offset = F*forward.y/slope
        for low in range(-750,750,6):
            if low+6+offset<0:
                continue
            a = center+n*max(low,-offset)
            b = center+n*(low+7)
            color = sky.get_at((0,max(0,min(1199,int(1199-(low+offset)*slope)))))
            pg.draw.polygon(screen,color,[a-t,a+t,b+t,b-t])
    view_bank = math.atan2(-right.y,up.y)
    for x,z,w,h in islands:
        p = project(V(x,0,z))
        if not p or not -400<p[0]<1680 or p[1]>1050:
            continue
        scale = F/max(100,(V(x,0,z)-camera).dot(forward))
        a,b = p
        l,t = int(w*scale),int(h*scale)
        center = pg.Vector2(a,b)
        side = pg.Vector2(cos(view_bank),-sin(view_bank))
        high = pg.Vector2(-sin(view_bank),-cos(view_bank))
        pg.draw.polygon(screen,"#548598",[center-side*l,center-side*l/3+high*t,center+side*l/3+high*t/2,center+side*l])
        pg.draw.line(screen,"#92c6cc",center-side*l,center+side*l,2)
    for x,z in ripples:
        p = project(V(g.pos.x+(x-g.pos.x)%10000-5000,0,g.pos.z+(z-g.pos.z)%10000-5000))
        if p and 0<p[0]<W and 0<p[1]<H:
            pg.draw.line(screen,"#4686a0",p,(p[0]+14*cos(view_bank),p[1]-14*sin(view_bank)))
    if not g.practice and not g.drill:
        for ally in g.allies:
            buddy = project(ally.pos)
            if buddy:
                jet(ally.pos,ally.yaw,0,0,True)
                label(("UAV " if ally.drone else "僚机 ")+str(ally.hp),buddy[0],buddy[1]-24,15,MINT,True)
                if g.tracer and not ally.drone and project(g.aim):
                    pg.draw.line(screen,MINT,buddy,project(g.aim),2)
    for shell in g.shells:
        a,b = project(shell.pos),project(shell.pos-shell.velocity*.03)
        if a and b:
            pg.draw.line(screen,"#ff9f56",a,b,3)
    for start,end,color,life in g.lines:
        a,b = project(start),project(end)
        if a and b:
            pg.draw.line(screen,color,a,b,6)
            pg.draw.line(screen,WHITE,a,b,2)
    if any(e.mark is not None for e in g.enemies):
        label("舰载轨道炮充能",640,214,19,RED,True)
    for e in g.enemies:
        p = project(e.pos)
        if p and 35<p[0]<1245 and 45<p[1]<675:
            if e.ship:
                destroyer(e)
            else:
                jet(e.pos,e.yaw,0,e.side*.95 if e.evade else 0,True)
            x,y = p
            selected = e is g.target
            progress = g.locks.get(e,0)
            lit = any(m.fusion and m.target is e for m in g.shots)
            c = "#ffabfa" if lit else "#ff933a" if progress==1 else "#fff44f"
            if lit:
                pg.draw.circle(screen,c,(x,y),27,2)
            pg.draw.polygon(screen,c,[(x+18*cos(i*math.pi/4),y+18*sin(i*math.pi/4)) for i in range(8)],2)
            rank = f"驱逐舰 {math.ceil(e.hp)}" if e.ship else "白潮" if e.boss else ("STD","ELITE","ACE")[e.rank]
            label(rank+("  "+e.mode if selected or e.evade else ""),x,y-45,14,c,True)
            label(f"{int(e.pos.distance_to(g.pos))} m",x,y+46,16,c,True)
            if progress:
                pg.draw.arc(screen,c,(x-32,y-32,64,64),0,6.283*progress,3)
        elif e is g.target:
            d = e.pos-g.pos
            a = math.atan2(-d.dot(up),d.dot(right))
            x,y = 640+530*cos(a),360+220*sin(a)
            label("◀" if d.dot(right)<0 else "▶",x,y,32,MINT,True)
    if g.shots:
        smoke.fill((0,0,0,0))
        for m in g.shots:
            draw_missile(m,g.pos)
        screen.blit(smoke,(0,0))
    for p,v,t in g.sparks:
        xy = project(p)
        if xy:
            pg.draw.circle(screen,"#ffb84f",xy,int(8*t)+1)
    jet(g.pos,g.yaw,g.pitch,g.bank)
    if not viewing:
        effects(g)
    tip = project(gun_tip(g.pos,g.yaw,g.pitch,g.bank))
    root = project(g.pos+g.nose*2+g.wing*1.55+g.lift*.85)
    pg.draw.line(screen,"#192b42",root,tip,6)
    pg.draw.circle(screen,"#bccfda",tip,3)
    if g.gun>.034:
        pg.draw.circle(screen,"#ff9140",tip,9)
        pg.draw.circle(screen,"#fffdda",tip,5)
    for b in g.bullets:
        a,z = project(b.pos),project(b.tail())
        if a and z:
            pg.draw.line(screen,"#ffb448",a,z,3)
            pg.draw.circle(screen,"#fffad2",a,3)
    if g.shimmer:
        bubble = pg.Surface((W,H),pg.SRCALPHA)
        pg.draw.ellipse(bubble,(72,198,255,int(g.shimmer*130)),(315,388,650,307))
        pg.draw.ellipse(bubble,(135,239,255,int(g.shimmer*590)),(315,388,650,307),4)
        screen.blit(bubble,(0,0))
    if g.laser and not viewing:
        end = project(g.endpoint)
        start = project(g.pos+g.nose*10)
        if start and end:
            for width,color in [(11,"#c92152"),(6,"#ff613c"),(2,"#fffacd")]:
                pg.draw.line(screen,color,start,end,width)
            pg.draw.circle(screen,"#ffbd77",end,6)
    if g.blast:
        center = project(g.blast_pos)
        if center:
            size = min(1700,int(F*650*(1-g.blast/.65)/max(10,(g.blast_pos-camera).dot(forward))))
            pg.draw.circle(screen,"#ffbe69",center,size,4)
            pg.draw.circle(screen,"#fff7cf",center,int(size*.76),2)
    if g.beam and not viewing:
        a,z = map(project,g.ray)
        if not a:
            a = project(g.pos+forward*10)
        if a and z:
            for width,color in [(42,"#276aff"),(22,"#38edff"),(10,WHITE)]:
                pg.draw.line(screen,color,a,z,max(1,int(width*g.beam/.32)))
            pg.draw.circle(screen,WHITE,a,int(g.beam*100))
            pg.draw.circle(screen,'#89faff',a,int(135-360*g.beam),3)
    if viewing:
        label("LOOK",640,155,16,WHITE,True)
    else:
        if g.charge:
            pg.draw.arc(screen,"#5cfaff",(596,316,88,88),0,math.tau*g.charge,5)
            pg.draw.circle(screen,"#92ffff",(640,475),int(28*g.charge))
        pg.draw.circle(screen,MINT,(640,360),16,2)
        pg.draw.circle(screen,MINT,(640,360),2)
        for s in (-1,1):
            pg.draw.line(screen,MINT,(640+s*21,360),(640+s*60,360),2)
    heading = math.degrees(g.yaw)%360
    for i in range(-20,21):
        x = 640+int((i-heading%1)*13)
        pg.draw.line(screen,WHITE,(x,64),(x,51 if (int(heading)+i)%5==0 else 58),2)
    label(f"[ {int(heading):03} ]",640,83,21,WHITE,True)
    if not g.drill and not g.practice:
        label(f"WAVE  {g.wave}/{len(g.options.waves)}    /    HOSTILES  {len(g.enemies)}",30,26,17)
    for x,title,value in [(375,"SPD",int(g.speed*3.6)),(905,"ALT",int(g.pos.y))]:
        label(title,x,395,18,WHITE,True)
        label(str(value),x,421,27,WHITE,True)
    mode = "STALL" if g.stalled else "OFF" if g.override else "ON"
    label(f"AOA {math.degrees(g.aoa):+.0f}°   LIM {mode}",375,455,15,RED if g.stalled else WHITE,True)
    if g.confirm:
        pg.draw.rect(screen,WHITE,(546,400,188,38),2)
        label("DESTROYED",640,418,22,WHITE,True)
    path = project(camera+g.motion*500)
    if path:
        pg.draw.circle(screen,"#ffe494",path,7,2)
    label(f"BANK {math.degrees(g.bank):+.0f}°   PITCH {math.degrees(g.pitch):+.0f}°",905,455,15,WHITE,True)
    if g.override and not g.stalled:
        label(f"AOA   {g.spin/math.tau:.1f} / 3",640,304,16,MINT,True)
    if g.stalled:
        label("失速   松开 C 和 W，按 Shift 加速",640,220,26,"#ffb54d",True)
    count = sum(l==1 for l in g.locks.values())
    rail = f"{g.reload:.1f}" if g.reload else f"{g.charge*100:.0f}%" if g.charge else "READY"
    for x,y,w,h in [(20,512,181,186),(1030,512,226,186)]:
        panel=pg.Surface((w,h),pg.SRCALPHA)
        panel.fill((9,17,28,115))
        screen.blit(panel,(x,y))
        pg.draw.rect(screen,"#adbdc8",(x,y,w,h),1)
    label("FLR   "+(f"{g.flare:.1f}" if g.flare else "READY"),1048,520,18)
    label(f"MLAA  {g.rack.count(0)}/3   锁 {count}" if "MLAA" in g.gear else "MLAA   OFF",1048,550,20,"#ffef85")
    if "MLAA" in g.gear:
        for i,t in enumerate(g.rack):
            x = 1048+i*65
            pg.draw.rect(screen,"#29495f",(x,582,58,24))
            pg.draw.rect(screen,MINT,(x,603,int(58*(1-t/5)),3))
            label(f"{t:.1f}" if t else "RDY",x+29,593,14,WHITE,True)
    if "RAIL" not in g.gear:
        rail="OFF"
    label("RAIL    "+rail,1048,616,19,"#99faff")
    label(f"HULL    {g.hp}",1048,652,20)
    pg.draw.rect(screen,WHITE,(1185,663,g.hp*.58,7))
    for radius in (40,80):
        pg.draw.circle(screen,"#4e969b",(110,606),radius,1)
    pg.draw.polygon(screen,MINT,[(110,598),(105,611),(115,611)])
    for e in g.enemies:
        d = e.pos-g.pos
        v = pg.Vector2(d.dot(axes(g.yaw,0)[1]),-d.dot(axes(g.yaw,0)[0]))/45
        if v.length()>76:
            v.scale_to_length(76)
        pg.draw.circle(screen,RED if e is g.target else WHITE,(110+v.x,606+v.y),5)
    if g.burn>.4:
        label("BOOST",375,485,17,"#8eeaff",True)
    if g.vapor>.28:
        label("HIGH AOA",640,245,22,"#ffda78",True)
    rf,rr,_ = axes(g.yaw,0)
    for m in g.shots:
        d = m.pos-g.pos
        v = pg.Vector2(d.dot(rr),-d.dot(rf))/45
        if v.length()>76:
            v.scale_to_length(76)
        center = pg.Vector2(110,606)+v
        heading = m.direction or rf
        a = pg.Vector2(heading.dot(rr),-heading.dot(rf))
        a = a.normalize() if a.length_squared()>.001 else pg.Vector2(0,-1)
        color = "#ff5039" if m.target is None else "#5cecff"
        pg.draw.line(screen,color,center-a*11,center,2)
        pg.draw.polygon(screen,color,[center+a*6,center-a.rotate(45)*6,center-a.rotate(-45)*6])
    incoming = [m for m in g.shots if m.target is None and not m.victim]
    if incoming:
        velocity = g.motion*g.speed
        threat = min(incoming,key=lambda m:(warning_interval(m,g.pos,velocity),m.pos.distance_to(g.pos)))
        grade = ("TRACK","TRACK","CLOSING","BREAK")[g.danger]
        delta = threat.pos-g.pos
        seeker = "RADAR" if threat.radar else "AUTO"
        label(f"{grade}   {seeker}   {int(delta.length())} m    /    {int(threat.speed)} m/s    [F] 干扰弹",640,122,23,RED if g.danger==3 else "#ffdb76",True)
        for m in incoming:
            d = m.pos-g.pos
            bearing = math.atan2(d.dot(right),d.dot(forward))
            a = pg.Vector2(sin(bearing),-cos(bearing))
            urgency = 1-warning_interval(m,g.pos,velocity)/.82
            size = 13+urgency*21
            tip = pg.Vector2(640,360)+a*(200-60*urgency)
            color = RED if urgency>.75 else "#ffae48" if urgency>.44 else "#fff197"
            pg.draw.polygon(screen,color,[tip,tip-a.rotate(24)*size,tip-a.rotate(-24)*size])
            if m is threat:
                label(str(int(d.length())),*(tip-a*(size+10)),15,color,True)
    elif g.evaded:
        label("MISSILE EVADED",640,122,22,MINT,True)
    if g.pos.y<200:
        label("低空警告   W 拉起",640,175,26,RED,True)
    if g.flash:
        pg.draw.rect(screen,RED,screen.get_rect(),12)
    if g.practice:
        label(f"F3 重置    峰值迎角 {g.peak:.1f}°    高度 {g.pos.y:.0f} m",640,24,18,WHITE,True)
        label("航迹  /  最近 12 秒",1140,255,16,WHITE,True)
        for pt,t in g.trace:
            dx,dz = pt.x-g.pos.x,pt.z-g.pos.z
            x = 1140+int((dx+dz)*.04)
            y = 340+int((g.pos.y-pt.y)*.05+(dx-dz)*.014)
            if 1010<x<1270 and 270<y<425:
                pg.draw.circle(screen,MINT,(x,y),2)
        pg.draw.circle(screen,WHITE,(1140,340),4)
    elif not g.drill:
        for ally in g.allies:
            d=ally.pos-g.pos
            v=pg.Vector2(d.dot(rr),-d.dot(rf))/45
            if v.length()>76:
                v.scale_to_length(76)
            pg.draw.circle(screen,MINT,pg.Vector2(110,606)+v,4)
        label(f"SHIELD   {int(g.shield):02d} / 50" if "SHIELD" in g.gear else "SHIELD   OFF",26,405,16,"#91e8ff")
        label("PDS   "+("OFF" if "PDS" not in g.gear else f"{g.pds:.1f}" if g.pds else "READY"),26,430,16)
        label("EW    "+("OFF" if "EW" not in g.gear else "偏转成功" if g.jam else "AUTO"),26,455,16,MINT)
        label("G   UAV    "+(f"{g.deploy:.1f}" if g.deploy else "READY"),26,480,16)
        if g.radio_time:
            label(g.radio,640,182,19,MINT,True)
        boss = next((e for e in g.enemies if e.boss),None)
        if boss:
            label(f"白潮    {max(0,boss.hp):.1f} / 12",1100,35,19,RED,True)
    active = any(m.fusion for m in g.shots)
    status = "保持照射" if active else f"{g.fusion_cd:.1f}" if g.fusion_cd else "LOCK" if g.locks.get(g.target)==1 else "搜索"
    label("H   FUSION   "+(status if "FUSION" in g.gear else "OFF"),1030,452,16,"#ffda8f")
    label("L   LASER    "+("OFF" if "LASER" not in g.gear else "冷却" if g.overheat else f"{g.heat/3:.0%}"),1030,480,16,RED if g.overheat else WHITE)
    if active:
        label("保持照射 · 不要切换目标",640,275,17,"#ffe884",True)
    if g.drill:
        label("规避训练    F2 再试    F1 主菜单",640,28,18,WHITE,True)
        label(f"机动 {g.score[0]}     干扰弹 {g.score[1]}     中弹或坠毁 {g.score[2]}",640,665,20,WHITE,True)
        if g.state=="ROUND":
            msg = "中弹或坠毁" if g.hp<100 else "干扰弹解围" if g.flare else "机动脱离"
            label(msg,640,235,40,WHITE,True)
            label("F2  同条件再试     F1  返回菜单",640,302,22,MINT,True)
            return
    if g.state != "FLY":
        panel = pg.Surface((W,H),pg.SRCALPHA)
        panel.fill((4,17,35,155))
        screen.blit(panel,(0,0))
        title = {"READY":"裂空行动","PAUSE":"暂停","CLEAR":"海峡安全","LOST":"任务失败"}[g.state]
        label("S K Y B R E A K    /    01    +    海峡拦截",640,120,20,MINT,True)
        label(title,640,205,68,WHITE,True)
        summary = f"任务用时  {g.time:.1f} 秒"
        if g.state=="CLEAR":
            summary = f"塔台  /  海峡安全，全队返航。  {g.time:.1f} 秒   僚机支援 {g.assists} 次"
        label(summary,640,289,22,WHITE,True)
        label("A/D  方向舵     Q/E  滚转     W/S  俯仰      Shift / B  加速      X  减速",640,375,21,WHITE,True)
        label("Tab  切换目标      空格  三锁齐射      J  机炮      K  电磁炮      F  干扰弹",640,418,21,WHITE,True)
        label("按住 C 解除迎角限制   /   K 蓄力 1 秒   /   右键也可放干扰弹",640,465,19,MINT,True)
        label("V  后视      T  观察目标      左 Alt + 鼠标  自由观察",640,503,17,WHITE,True)
        label("H  聚变弹     L  持续激光     F3  特技训练",640,333,18,MINT,True)
        pg.draw.rect(screen,MINT,(502,545,276,58),border_radius=5)
        label("ENTER   "+("继续" if g.state=="PAUSE" else "开始任务"),640,574,24,"#09263a",True)
        label("F2  规避训练      P  暂停      R  重开      Esc  退出",640,650,17,WHITE,True)


def main():
    global smoke,screen, fonts, sounds, sky, fontpath, islands, ripples
    pg.mixer.pre_init(44100,-16,1,256)
    pg.init()
    screen = pg.display.set_mode((W,H),pg.SCALED)
    smoke = pg.Surface((W,H),pg.SRCALPHA)
    pg.display.set_caption("SKYBREAK  /  裂空行动  v0.9.1")
    fonts, sounds = {}, {}
    fontpath = pg.font.match_font("microsoftyahei,simhei,simsun,notosanscjksc")
    init_audio()
    start_music()
    sky = pg.Surface((W,1200))
    for y in range(1200):
        pg.draw.line(sky,pg.Color("#12498c").lerp("#d3edf0",(y/1200)**3),(0,y),(W,y))
    rng = random.Random(42)
    islands = [(rng.randrange(-14000,14000),rng.randrange(-14000,14000),rng.randrange(250,850),rng.randrange(60,210)) for _ in range(95)]
    ripples = [(rng.randrange(10000),rng.randrange(10000)) for _ in range(850)]
    clock = pg.time.Clock()
    options = Sortie()
    game = Mission(options)
    pg.key.stop_text_input()
    while True:
        dt = min(clock.tick(60)/1000,.05)
        taps = set()
        mouse_delta = pg.mouse.get_rel()
        for event in pg.event.get():
            if event.type == pg.QUIT:
                return
            if event.type == pg.WINDOWFOCUSLOST:
                taps.clear()
                if game.state=="FLY":
                    game.state = "PAUSE"
                    mixer_action("pause")
            if event.type == pg.MOUSEBUTTONDOWN and event.button == 3:
                taps.add(pg.K_f)
            if event.type != pg.KEYDOWN:
                continue
            taps.add(event.key)
            k = event.key
            if game.state=="READY" and k in (pg.K_UP,pg.K_DOWN,pg.K_LEFT,pg.K_RIGHT,*range(pg.K_1,pg.K_7+1)):
                options.change(k)
                continue
            if k == pg.K_ESCAPE:
                return
            if k==pg.K_F3 or (game.practice and k==pg.K_r):
                mixer_action("stop")
                game = Mission.aerobatics()
                continue
            if k in (pg.K_F1,pg.K_F2) or (game.drill and k==pg.K_r):
                mixer_action("stop")
                game = Mission(options) if k==pg.K_F1 else Mission.training(game.score if game.drill else None)
                continue
            if k == pg.K_r or (k==pg.K_RETURN and game.state!="FLY"):
                if game.state!="PAUSE" or k==pg.K_r:
                    mixer_action("stop")
                    game = Mission(options)
                mixer_action("unpause")
                game.state = "FLY"
            elif k==pg.K_p and game.state in ("FLY","PAUSE"):
                game.state = "PAUSE" if game.state=="FLY" else "FLY"
                mixer_action("pause") if game.state=="PAUSE" else mixer_action("unpause")
            elif k==pg.K_TAB and game.target:
                game.target = game.enemies[(game.enemies.index(game.target)+1)%len(game.enemies)]
        if game.state=="FLY":
            from collections import defaultdict
            pressed = pg.key.get_pressed()
            keys = defaultdict(int)
            for name in ("a","d","q","e","t","v","LALT","w","s","LEFT","RIGHT","UP","DOWN","LSHIFT","RSHIFT","b","c","j","k","h","l","g","x","f","SPACE"):
                key = getattr(pg,"K_"+name)
                keys[key] = pressed[key] or key in taps
            keys[pg.K_f] |= pg.mouse.get_pressed()[2]
            game.update(dt,keys)
            observe(game,keys,dt,mouse_delta)
            if game.state!="FLY":
                mixer_action("stop")
            soundtrack(game)
        render(game)
        pg.display.flip()


sounds = {}
if __name__ == "__main__":
    main()
    pg.quit()
