"""裂空行动 · 海峡拦截"""
import math
import random
from dataclasses import dataclass, field
import pygame as pg

V = pg.Vector3
W, H, F = 1280, 720, 830
MINT, RED, WHITE = "#76ffce", "#ff755f", "#effaff"
UP = V(0, 1, 0)
sin, cos = math.sin, math.cos


def axes(yaw, pitch):
    front = V(sin(yaw)*cos(pitch), sin(pitch), cos(yaw)*cos(pitch))
    right = V(cos(yaw), 0, -sin(yaw))
    return front, right, front.cross(right)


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


@dataclass
class Missile:
    pos: V
    target: Bandit | None
    life: float = 10
    direction: V | None = None
    speed: float = 0
    age: float = 0
    blind: float = 0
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


def steer(keys):
    horizontal = int(keys[pg.K_d] or keys[pg.K_RIGHT])-int(keys[pg.K_a] or keys[pg.K_LEFT])
    vertical = int(keys[pg.K_w] or keys[pg.K_UP])-int(keys[pg.K_s] or keys[pg.K_DOWN])
    boost = keys[pg.K_LSHIFT] or keys[pg.K_RSHIFT] or keys[pg.K_b]
    return horizontal, vertical, boost


def rotate_toward(start, goal, limit):
    axis = start.cross(goal)
    angle = math.atan2(axis.length(),start.dot(goal))
    if angle <= limit:
        return goal.copy()
    if axis.length_squared()<1e-12:
        axis = start.cross(UP if abs(start.y)<.9 else V(1,0,0))
    return start.rotate_rad(limit, axis.normalize())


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
    m.life -= dt
    m.blind = m.blind+dt if m.direction.dot(sight)<.32 else 0
    prediction = delta+(end-start)/dt*min(.7,delta.length()/m.speed)*.65
    limit = (205 if hostile else 450)/max(250,m.speed)
    if m.blind==0 and prediction.length_squared()>.01:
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
    m.trail = m.trail[-9:]+[m.pos.copy()]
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
        if m.target is not e or m.age<.15 or m.direction is None:
            continue
        delta = e.pos-m.pos
        if delta.length() < (680 if e.ace else 900) and m.direction.dot(delta)>0:
            e.evade = 1.15
            e.recovery = 9
            e.side = 1 if axes(e.yaw,0)[1].dot(delta)>=0 else -1
            return


class Mission:
    def __init__(self):
        self.pos = V(0, 750, 0)
        self.yaw = self.pitch = self.bank = self.cool = 0
        self.time = self.flare = self.flash = self.gun = 0
        self.nose,self.wing,self.lift = axes(0,0)
        self.motion = self.nose.copy()
        self.evaded = 0
        self.warning = self.burn = self.vapor = self.kick = 0.
        self.wakes = [[],[]]
        self.aoa = self.stress = self.stall_time = 0.
        self.stalled = self.override = False
        self.speed, self.hp, self.wave = 230, 100, 0
        self.shots, self.enemies, self.sparks = [], [], []
        self.locks, self.bullets = {}, []
        self.confirm = self.charge = self.reload = self.beam = 0
        self.state = "READY"
        self.spawn()

    def spawn(self):
        self.wave += 1
        f, r, _ = axes(self.yaw, 0)
        for i, angle in enumerate([0,-.19,.19,-.86,1.16,2.3,-2.1,3.1,-1.45][:3+2*self.wave]):
            dist = 2050+230*i
            p = self.pos + dist*(f*cos(angle)+r*sin(angle))
            p.y = max(400, self.pos.y+sin(angle*3)*350)
            self.enemies.append(Bandit(p, self.yaw+angle+2.45, timer=4+i*1.3,ace=i%3==1))
        self.target = self.enemies[0]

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
        if keys[pg.K_SPACE] and ready and not self.cool:
            for i,e in enumerate(ready):
                self.shots.append(Missile(self.pos+r*(i-1)*6,e,direction=f.copy()))
                self.locks.pop(e)
            self.cool = 5
            sound("launch")

        self.reload = max(0,self.reload-dt)
        self.beam = max(0,self.beam-dt)
        if keys[pg.K_k] and not self.reload:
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

    def fly(self, dt, keys):
        rudder, pull, boost = steer(keys)
        roll = int(keys[pg.K_e])-int(keys[pg.K_q])
        self.override = bool(keys[pg.K_c])
        self.burn += (float(bool(boost))-self.burn)*(1-math.exp(-9*dt))
        # 机体坐标系逐轴旋转，跨过垂直姿态时也不依赖欧拉角积分。
        f,r,u = self.nose,self.wing,self.lift
        control = .42 if self.stalled else 1
        r = r.rotate_rad(-roll*math.pi*dt*control,f)
        u = f.cross(r)
        f = f.rotate_rad(rudder*.58*dt*control,u)
        r = u.cross(f).normalize()
        if self.stalled:
            if f.y>-.63:
                f = rotate_toward(f,V(0,-1,0),dt*1.6)
        else:
            f = f.rotate_rad(-pull*(4.6 if self.override else 1.12)*dt,r)
            cap = math.radians(58 if self.override else 14)
            error = math.acos(max(-1,min(1,f.dot(self.motion))))
            if error>cap:
                f = rotate_toward(f,self.motion,min(error-cap,dt*5))
        self.nose = f.normalize()
        self.lift = f.cross(r).normalize()
        self.wing = self.lift.cross(self.nose).normalize()
        # 速度方向滞后于机头，失速后下沉。松杆不自动滚平。
        desired = (f-UP*.55).normalize() if self.stalled else f
        response = 1.15 if self.override and not self.stalled else 5
        self.motion = self.motion.lerp(desired,1-math.exp(-response*dt)).normalize()
        self.aoa = math.atan2(-self.motion.dot(self.lift),self.motion.dot(f))
        yaw = math.atan2(f.x,f.z)
        self.yaw = yaw if abs(f.y)<.999999 else self.yaw
        self.pitch = math.asin(max(-1,min(1,f.y)))
        _,level,vertical = axes(self.yaw,self.pitch)
        self.bank = math.atan2(-self.wing.dot(vertical),self.wing.dot(level))
        drag = 235*sin(self.aoa)**2+12*abs(rudder)+5*abs(roll)
        cruise = 230+150*boost-110*keys[pg.K_x]
        self.speed = max(52,self.speed+dt*((cruise-self.speed)*.95-drag-32*self.motion.y))
        if self.stalled:
            self.stall_time += dt
            if self.stall_time>.85 and not self.override and pull<=0 and self.speed>155 and abs(self.aoa)<.25:
                self.stalled = False
                self.stress = 0
        else:
            unsafe = abs(self.aoa)>.48 or (self.override and self.speed<145 and abs(pull))
            self.stress = max(0,self.stress+dt*(1 if unsafe else -2))
            if self.stress>.32:
                self.stall_time = 0
                self.stalled = True
        self.pos += self.motion*self.speed*dt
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
        for name in ("evaded", "confirm", "cool", "flare", "gun", "flash"):
            setattr(self, name, max(0, getattr(self, name)-dt))
        before = self.pos.copy()
        self.fly(dt, keys)
        f,r,u = self.nose,self.wing,self.lift
        self.pos.y = min(4500, self.pos.y)
        if self.pos.y <= 30:
            self.hp = 0
        previous = {e:e.pos.copy() for e in self.enemies}
        for e in self.enemies:
            delta = self.pos-e.pos
            dist = delta.length()
            angle = math.atan2(delta.x, delta.z)-e.yaw
            defend(e,self.shots,dt)
            if e.evade:
                e.yaw += e.side*dt*(2.7 if e.ace else 1.35)
            else:
                e.yaw += max(-.46, min(.46, math.atan2(sin(angle), cos(angle))))*dt
            e.pos += axes(e.yaw, 0)[0]*dt*((310 if e.ace else 212) if e.evade else 172)
            e.pos.y += (delta.y*.16+32*sin(self.time+e.timer*.3))*dt
            e.timer -= dt
            if e.evade:
                e.pos.y = max(140,e.pos.y+dt*e.side*(150 if e.ace else 52))
            if not e.evade and e.timer <= 0 and 800 < dist < 3000 and axes(e.yaw,0)[0].dot(delta)>.78*dist:
                self.shots.append(Missile(e.pos.copy(), None, direction=axes(e.yaw,0)[0]))
                e.timer = 13-self.wave

        if self.target is None and self.enemies:
            self.target = max(self.enemies, key=lambda e: f.dot((e.pos-self.pos).normalize()))
        self.weapons(dt, keys, f, r, previous)
        if keys[pg.K_f] and not self.flare and any(m.target is None for m in self.shots):
            self.flare = 5
            self.shots = [m for m in self.shots if m.target]
            for side in (-1,1):
                for _ in range(10):
                    v = r*side*random.uniform(32,65)-f*20-u*15
                    self.sparks.append([self.pos+r*side*5-f*4,v,.52])
        for m in self.shots[:]:
            hostile = m.target is None
            if not hostile and m.target not in self.enemies:
                self.shots.remove(m)
                continue
            result = guide(m,before if hostile else previous[m.target],
                           self.pos if hostile else m.target.pos,dt)
            if result=="flight":
                continue
            self.shots.remove(m)
            if result=="miss":
                if hostile:
                    self.evaded = 1.2
            elif hostile:
                self.hp = max(0,self.hp-20)
                self.flash = .35
                sound("boom")
            else:
                self.hit(m.target,3)
        intervals = [warning_interval(m,self.pos,self.motion*self.speed)
                     for m in self.shots if m.target is None]
        if intervals:
            period = min(intervals)
            self.warning = min(period,self.warning)-dt
            if self.warning<=0:
                sound("urgent" if period<.26 else "alert")
                self.warning = period
        else:
            self.warning = 0
            if "alert" in sounds:
                pg.mixer.Channel(1).stop()
        for s in self.sparks:
            s[0] += s[1]*dt
            s[2] -= dt
        self.sparks = [s for s in self.sparks if s[2]>0]
        if self.hp <= 0:
            self.state = "LOST"
        elif not self.enemies:
            if self.wave == 3:
                self.state = "CLEAR"
            else:
                self.spawn()


def mixer_action(action):
    if pg.mixer.get_init():
        getattr(pg.mixer, action)()


def stop_charge():
    if "charge" in sounds:
        sounds["charge"].stop()


def sound(name):
    if name in ("alert","urgent","rush") and name in sounds:
        pg.mixer.Channel(2 if name=="rush" else 1).play(sounds[name])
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
    pg.mixer.set_reserved(3)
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
    for name, hz, duration in [("launch",650,.42),("boom",60,.55),("gun",120,.09),("alert",960,.085),("urgent",1460,.078),("rush",105,.58)]:
        samples = array.array("h")
        n = int(duration*44100)
        for i in range(n):
            wave = sin(6.283*hz*i/44100*(1-.4*i/n))
            if name in ("alert","urgent"):
                wave = 2*sin(math.tau*hz*i/44100)*min(1,i/120)
            elif name=="rush":
                wave = 1.7*wave+1.8*rng.uniform(-1,1)
            else:
                wave += rng.uniform(-.9,.9)
            samples.append(int(5500*wave*(1-i/n)))
        sounds[name] = pg.mixer.Sound(buffer=samples)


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
        if not enemy:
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
    for i,pt in enumerate(reversed(m.trail)):
        b = project(pt)
        if not b:
            break
        pg.draw.line(screen,"#ffbd65" if not i else "#b5c6d2",a,b,max(1,4-i//2))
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
                points = [project(g.pos+right*side*x+up*(.3+i*.07)+forward*z)
                          for x,z in [(1.3,4),(8-i*.38,-3),(2,-5-i*.35)]]
                pg.draw.polygon(layer,(215,240,255,int((28+i*9)*g.vapor)),points)
        if g.burn>.015:
            base = g.pos+right*side*1.1+up*.5-forward*6.3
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


def render(g):
    global camera, forward, right, up
    forward,right,up = g.nose,g.wing,g.lift
    shake = g.kick*.18
    camera = (g.pos-forward*(32+4*g.burn+7*g.vapor)
              +up*(7+2*g.vapor+shake*sin(81*g.time))+right*shake*sin(107*g.time))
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
    for x,z,w,h in islands:
        p = project(V(x,0,z))
        if not p or not -400<p[0]<1680 or p[1]>1050:
            continue
        scale = F/max(100,(V(x,0,z)-camera).dot(forward))
        a,b = p
        l,t = int(w*scale),int(h*scale)
        center = pg.Vector2(a,b)
        side = pg.Vector2(cos(g.bank),-sin(g.bank))
        high = pg.Vector2(-sin(g.bank),-cos(g.bank))
        pg.draw.polygon(screen,"#548598",[center-side*l,center-side*l/3+high*t,center+side*l/3+high*t/2,center+side*l])
        pg.draw.line(screen,"#92c6cc",center-side*l,center+side*l,2)
    for x,z in ripples:
        p = project(V(g.pos.x+(x-g.pos.x)%10000-5000,0,g.pos.z+(z-g.pos.z)%10000-5000))
        if p and 0<p[0]<W and 0<p[1]<H:
            pg.draw.line(screen,"#4686a0",p,(p[0]+14*cos(g.bank),p[1]-14*sin(g.bank)))
    for e in g.enemies:
        p = project(e.pos)
        if p and 35<p[0]<1245 and 45<p[1]<675:
            jet(e.pos,e.yaw,0,e.side*.95 if e.evade else 0,True)
            x,y = p
            selected = e is g.target
            progress = g.locks.get(e,0)
            c = "#ff933a" if progress==1 else "#fff44f"
            pg.draw.polygon(screen,c,[(x+18*cos(i*math.pi/4),y+18*sin(i*math.pi/4)) for i in range(8)],2)
            if selected or e.evade:
                label("BREAK" if e.evade else "PRIORITY",x,y-32,14,c,True)
            label(f"{int(e.pos.distance_to(g.pos))} m",x,y+38,16,c,True)
            if progress:
                pg.draw.arc(screen,c,(x-32,y-32,64,64),0,6.283*progress,3)
        elif e is g.target:
            d = e.pos-g.pos
            a = math.atan2(-d.dot(up),d.dot(right))
            x,y = 640+530*cos(a),360+220*sin(a)
            label("◀" if d.dot(right)<0 else "▶",x,y,32,MINT,True)
    for m in g.shots:
        draw_missile(m,g.pos)
    for p,v,t in g.sparks:
        xy = project(p)
        if xy:
            pg.draw.circle(screen,"#ffb84f",xy,int(8*t)+1)
    jet(g.pos,g.yaw,g.pitch,g.bank)
    effects(g)
    tip = project(gun_tip(g.pos,g.yaw,g.pitch,g.bank))
    root = project(g.pos+forward*2+right*1.55+up*.85)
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
    if g.beam:
        a,z = map(project,g.ray)
        if not a:
            a = project(g.pos+forward*10)
        if a and z:
            for width,color in [(42,"#276aff"),(22,"#38edff"),(10,WHITE)]:
                pg.draw.line(screen,color,a,z,max(1,int(width*g.beam/.32)))
            pg.draw.circle(screen,WHITE,a,int(g.beam*100))
            pg.draw.circle(screen,'#89faff',a,int(135-360*g.beam),3)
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
    label(f"WAVE  0{g.wave}    /    HOSTILES  {len(g.enemies)}",30,26,17)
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
    label(f"MLAA   {count}/3",1048,547,28,"#ffef85")
    label(f"RACK   {g.cool:.1f}" if g.cool else "RACK   READY",1048,588,16)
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
    incoming = [m for m in g.shots if m.target is None]
    if incoming:
        threat = min(incoming,key=lambda m:m.pos.distance_to(g.pos))
        delta = threat.pos-g.pos
        label(f"MISSILE   {int(delta.length())} m    /    {int(threat.speed)} m/s    [F] 干扰弹",640,122,23,"#ffdb76",True)
        for m in incoming:
            d = m.pos-g.pos
            bearing = math.atan2(d.dot(right),d.dot(forward))
            a = pg.Vector2(sin(bearing),-cos(bearing))
            tip = pg.Vector2(640,360)+a*155
            pg.draw.polygon(screen,RED,[tip,tip-a.rotate(24)*18,tip-a.rotate(-24)*18])
    elif g.evaded:
        label("MISSILE EVADED",640,122,22,MINT,True)
    if g.pos.y<200:
        label("低空警告   W 拉起",640,175,26,RED,True)
    if g.flash:
        pg.draw.rect(screen,RED,screen.get_rect(),12)
    if g.state != "FLY":
        panel = pg.Surface((W,H),pg.SRCALPHA)
        panel.fill((4,17,35,155))
        screen.blit(panel,(0,0))
        title = {"READY":"裂空行动","PAUSE":"暂停","CLEAR":"海峡安全","LOST":"任务失败"}[g.state]
        label("S K Y B R E A K    /    01    +    海峡拦截",640,120,20,MINT,True)
        label(title,640,205,68,WHITE,True)
        label("击落三批共 21 架敌机，保护海峡" if g.state=="READY" else f"任务用时  {g.time:.1f} 秒",640,289,24,WHITE,True)
        label("A/D  方向舵     Q/E  滚转     W/S  俯仰      Shift / B  加速      X  减速",640,375,21,WHITE,True)
        label("Tab  切换目标      空格  三锁齐射      J  机炮      K  电磁炮      F  干扰弹",640,418,21,WHITE,True)
        label("按住 C 解除迎角限制   /   K 蓄力 1 秒   /   右键也可放干扰弹",640,465,19,MINT,True)
        pg.draw.rect(screen,MINT,(502,545,276,58),border_radius=5)
        label("ENTER   "+("继续" if g.state=="PAUSE" else "开始任务"),640,574,24,"#09263a",True)
        label("P  暂停      R  重开      Esc  退出",640,650,17,WHITE,True)


def main():
    global screen, fonts, sounds, sky, fontpath, islands, ripples
    pg.mixer.pre_init(44100,-16,1,256)
    pg.init()
    screen = pg.display.set_mode((W,H),pg.SCALED)
    pg.display.set_caption("SKYBREAK  /  裂空行动")
    fonts, sounds = {}, {}
    fontpath = pg.font.match_font("microsoftyahei,simhei,simsun,notosanscjksc")
    init_audio()
    sky = pg.Surface((W,1200))
    for y in range(1200):
        pg.draw.line(sky,pg.Color("#12498c").lerp("#d3edf0",(y/1200)**3),(0,y),(W,y))
    rng = random.Random(42)
    islands = [(rng.randrange(-14000,14000),rng.randrange(-14000,14000),rng.randrange(250,850),rng.randrange(60,210)) for _ in range(95)]
    ripples = [(rng.randrange(10000),rng.randrange(10000)) for _ in range(850)]
    clock = pg.time.Clock()
    game = Mission()
    pg.key.stop_text_input()
    while True:
        dt = min(clock.tick(60)/1000,.05)
        taps = set()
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
            if k == pg.K_ESCAPE:
                return
            if k == pg.K_r or (k==pg.K_RETURN and game.state!="FLY"):
                if game.state!="PAUSE" or k==pg.K_r:
                    mixer_action("stop")
                    game = Mission()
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
            for name in ("a","d","q","e","w","s","LEFT","RIGHT","UP","DOWN","LSHIFT","RSHIFT","b","c","j","k","x","f","SPACE"):
                key = getattr(pg,"K_"+name)
                keys[key] = pressed[key] or key in taps
            keys[pg.K_f] |= pg.mouse.get_pressed()[2]
            game.update(dt,keys)
            if game.state!="FLY":
                mixer_action("stop")
        render(game)
        pg.display.flip()


sounds = {}
if __name__ == "__main__":
    main()
    pg.quit()
