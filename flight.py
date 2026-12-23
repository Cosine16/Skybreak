"""独立飞行模拟，无窗口、声音或任务依赖。"""
import math
import pygame as pg

V = pg.Vector3
UP = V(0,1,0)
sin,cos = math.sin,math.cos


def axes(yaw, pitch):
    front = V(sin(yaw)*cos(pitch), sin(pitch), cos(yaw)*cos(pitch))
    right = V(cos(yaw), 0, -sin(yaw))
    return front, right, front.cross(right)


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


class Flight:
    def __init__(self):
        self.pos = V(0, 750, 0)
        self.yaw = self.pitch = self.bank = 0
        self.nose,self.wing,self.lift = axes(0,0)
        self.motion = self.nose.copy()
        self.burn = 0.
        self.rates = V()
        self.aoa = self.stall_time = 0.
        self.stalled = self.override = False
        self.speed = 230
        self.spin = 0.

    def fly(self, dt, keys):
        rudder, pull, boost = steer(keys)
        roll = int(keys[pg.K_e])-int(keys[pg.K_q])
        self.override = bool(keys[pg.K_c])
        if not self.override:
            self.spin = max(0,self.spin-3*dt)
        if self.override and not self.stalled:
            self.spin += abs(self.rates.z)*dt
        self.burn += (float(bool(boost))-self.burn)*(1-math.exp(-9*dt))
        # 机体坐标系逐轴旋转，跨过垂直姿态时也不依赖欧拉角积分。
        f,r,u = self.nose,self.wing,self.lift
        # 低速缺乏舵效，高速时限制转率。解析积分避免阻尼随帧率变化。
        control = min(1,max(.32,self.speed/190),max(.62,1-(self.speed-265)*.0026))
        if self.stalled:
            control *= .42
        if self.override and not self.stalled:
            control = max(.88,control)
        demand = V(roll*math.pi,rudder*.58,pull*(4.6 if self.override else 1.12))*control
        delta = V()
        for i in range(3):
            tau = .075 if demand[i] else .063
            decay = math.exp(-dt/tau)
            delta[i] = demand[i]*dt+(self.rates[i]-demand[i])*tau*(1-decay)
            self.rates[i] = demand[i]+(self.rates[i]-demand[i])*decay
            if abs(self.rates[i])<.00001:
                self.rates[i] = 0
        r = r.rotate_rad(-delta.x,f)
        u = f.cross(r)
        f = f.rotate_rad(delta.y,u)
        r = u.cross(f).normalize()
        if self.stalled:
            if f.y>-.63:
                f = rotate_toward(f,V(0,-1,0),dt*1.6)
        else:
            f = f.rotate_rad(-delta.z,r)
            cap = math.radians(180 if self.override else 14)
            error = math.acos(max(-1,min(1,f.dot(self.motion))))
            if error>cap:
                f = rotate_toward(f,self.motion,min(error-cap,dt*5))
        self.nose = f.normalize()
        self.lift = f.cross(r).normalize()
        self.wing = self.lift.cross(self.nose).normalize()
        # 速度方向滞后于机头，失速后下沉。松杆不自动滚平。
        desired = (f-UP*max(0,.55-.46*self.stall_time)).normalize() if self.stalled else f
        response = .22 if self.override and not self.stalled else 5
        self.motion = rotate_toward(self.motion,desired,self.motion.angle_to(desired)*math.pi/180*(1-math.exp(-response*dt)))
        self.aoa = math.atan2(-self.motion.dot(self.lift),self.motion.dot(f))
        yaw = math.atan2(f.x,f.z)
        self.yaw = yaw if abs(f.y)<.999999 else self.yaw
        self.pitch = math.asin(max(-1,min(1,f.y)))
        _,level,vertical = axes(self.yaw,self.pitch)
        self.bank = math.atan2(-self.wing.dot(vertical),self.wing.dot(level))
        drag = 165*sin(self.aoa)**2+14*abs(self.rates.y)+18*min(1,abs(self.rates.z))**2
        cruise = 230+150*boost-110*keys[pg.K_x]
        self.speed = max(52,self.speed+dt*((cruise-self.speed)*.95-drag-62*self.motion.y))
        if self.stalled:
            self.stall_time += dt
            if self.stall_time>.85 and not self.override and pull<=0 and self.speed>155 and abs(self.aoa)<.25:
                self.stalled = False
                self.spin = 0
        else:
            if self.spin>=6*math.pi:
                self.stall_time = 0
                self.stalled = True
        self.pos += self.motion*self.speed*dt
