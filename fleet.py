"""Skybreak battle options, friendly aircraft and defensive effects."""
import math
import random
from dataclasses import dataclass, field
import pygame as pg
from flight import axes, V, UP

TYPES = ("空战","海空混编","驱逐舰队","王牌编队")
GEAR = ("MLAA","RAIL","FUSION","LASER","PDS","SHIELD","EW")
NAMES = ("空格  MLAA","K  轨道炮","H  聚变弹","L  激光","激光防御","电子护盾","电子战")


@dataclass
class Sortie:
    waves: list = field(default_factory=lambda:[0,1,1])
    gear: set = field(default_factory=lambda:set(GEAR))
    selected: int = 0

    def change(self,key):
        if key in (pg.K_UP,pg.K_DOWN):
            self.selected = (self.selected+(1 if key==pg.K_DOWN else -1))%(1+len(self.waves))
        if key in (pg.K_LEFT,pg.K_RIGHT):
            sign = 1 if key==pg.K_RIGHT else -1
            if self.selected:
                i = self.selected-1
                self.waves[i] = (self.waves[i]+sign)%len(TYPES)
            elif sign>0 and len(self.waves)<5:
                self.waves.append(1)
            elif sign<0 and len(self.waves)>1:
                self.waves.pop()
        if pg.K_1<=key<=pg.K_7:
            self.gear.symmetric_difference_update({GEAR[key-pg.K_1]})


@dataclass(eq=False)
class Ally:
    pos: V
    hp: int
    drone: bool = False
    yaw: float = 0
    age: float = 0
    old: V = None


@dataclass
class Shell:
    pos: V
    velocity: V
    life: float = 1.65


class Systems:
    def equipment(self,options):
        self.options = options or Sortie()
        self.gear = self.options.gear.copy()
        self.rack = [0.,0.,0.]
        self.shield = 50 if "SHIELD" in self.gear else 0
        self.recharge = self.shimmer = self.pds = self.jam = self.deploy = 0
        self.allies = [Ally(self.pos+V(-160,35,130),100)]
        self.shells = []
        self.lines = []
        self.drone_down = False

    def damage(self,amount,ally=None):
        if ally is not None:
            ally.hp -= amount
            return
        self.recharge = 5
        blocked = min(self.shield,amount)
        if blocked:
            self.shimmer = .42
        self.shield -= blocked
        if amount>blocked:
            self.flash = .28
            self.hp = max(0,self.hp-math.ceil(amount-blocked))

    def tick_systems(self,dt,keys):
        for name in ("recharge","shimmer","pds","jam","deploy"):
            setattr(self,name,max(0,getattr(self,name)-dt))
        if not self.recharge and "SHIELD" in self.gear:
            self.shield = min(50,self.shield+6*dt)
        self.lines = [(a,b,c,t-dt) for a,b,c,t in self.lines if t>dt]
        self.allies = [a for a in self.allies if a.hp>0 and (not a.drone or a.age<22)]
        if keys[pg.K_g] and not self.drone_down and not self.deploy:
            self.deploy = 18
            self.allies.extend(Ally(self.pos+self.wing*i*15,35,True) for i in (-1,1))
            self.message("无人机组  /  两机离架，开始诱敌。")
        self.drone_down = keys[pg.K_g]
        for i,a in enumerate(self.allies):
            a.old = a.pos.copy()
            a.age += dt
            if not self.enemies:
                continue
            target = min(self.enemies,key=lambda e:a.pos.distance_to(e.pos))
            offset = V(280*math.sin(a.age+i*3),135 if target.ship else 0,280*math.cos(a.age+i*3))
            d = target.pos+offset-a.pos
            a.yaw = math.atan2(d.x,d.z)
            a.pos += d*(min(1,(340 if a.drone else 275)*dt/max(.01,d.length())))
        for shell in self.shells[:]:
            step = shell.velocity*dt
            shell.life -= dt
            for a in [*self.allies,None]:
                d = (a.pos if a else self.pos)-shell.pos
                t = min(1,max(0,d.dot(step)/max(.01,step.length_squared())))
                if (d-step*t).length()<20:
                    self.damage(3,a)
                    shell.life = 0
                    break
            shell.pos += step
            if shell.life<=0:
                self.shells.remove(shell)

    def choose(self,e):
        # 诱饵优先，部分敌人始终追击玩家。
        i = self.enemies.index(e)
        drones = [a for a in self.allies if a.drone and e.pos.distance_to(a.pos)<4200]
        if drones and i%3!=2:
            return drones[i%len(drones)]
        if (i%3==1 or e.ship) and self.allies:
            a = min(self.allies,key=lambda a:a.pos.distance_to(e.pos))
            if e.pos.distance_to(a.pos)<e.pos.distance_to(self.pos)+250:
                return a
        return None

    def protect(self,m):
        if m.victim or m.target or self.drill:
            return False
        d = m.pos-self.pos
        if not m.radar and not m.checked and d.length()<1150 and "EW" in self.gear:
            m.checked = True
            if random.random()<.38:
                m.scrambled = True
                self.jam = 1.4
                m.direction = (m.direction or self.nose).rotate(85,UP)
        if "PDS" in self.gear and not self.pds and d.length()<620 and d.dot(self.nose)>=0:
            self.pds = 2.4
            self.lines.append((self.pos+self.lift*2,m.pos.copy(),"#87ffff",.16))
            self.burst(m.pos)
            return True
        return False

    def ship_ai(self,e,dt,victim,missile):
        e.pos.x += dt*14
        e.timer -= dt
        e.ciws -= dt
        e.rail -= dt
        aim = victim.pos if victim else self.pos
        origin = e.pos+UP*12
        d = aim-origin
        if e.timer<=0 and 1<d.length()<4300:
            self.shots.append(missile(origin,None,direction=d.normalize(),victim=victim,radar=True))
            e.timer = 8
        if e.ciws<=0 and d.length()<1450:
            e.ciws = .125
            speed = (victim.pos-victim.old)/dt if victim else self.motion*self.speed
            lead = d+speed*d.length()/1100
            if lead.length_squared():
                self.shells.append(Shell(origin,lead.normalize()*1100))
        if e.rail<=1.3 and e.mark is None and d.length()<5000:
            e.mark = aim.copy()
            e.rail = 1.3
        if e.rail<=0 and e.mark is not None:
            delta = e.mark-origin
            ray = delta.normalize()*5500 if delta.length_squared() else UP*5500
            self.lines.append((origin,origin+ray,"#ff6092",.35))
            for a in [*self.allies,None]:
                off = (a.pos if a else self.pos)-origin
                if 0<off.dot(ray)<ray.length_squared() and off.cross(ray).length()<65*ray.length():
                    self.damage(32,a)
            e.mark = None
            e.rail = 10
