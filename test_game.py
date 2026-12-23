from collections import defaultdict
import main as m
p = m.pg
V = m.V

def keys(*codes):
    return defaultdict(int,dict.fromkeys(codes,1))

g = m.Mission()
for i in range(60):
    g.update(1/60,keys(p.K_SPACE))
assert len(set(x.target for x in g.shots))==3
for i in range(150):
    g.update(1/60,keys())
assert len(g.enemies)==3 and any(e.ace and e.recovery>0 for e in g.enemies)

g = m.Mission()
e = m.Bandit(V(0,750,560),0)
g.enemies = [e]
def step(*codes):
    g.weapons(1/60,keys(*codes),V(0,0,1),V(1,0,0),{e:e.pos.copy()})

step(p.K_j)
for i in range(28):
    step()
assert e.hp==3
step()
assert e.hp==2 and not g.bullets
assert m.contact(V(-50,0,0),V(100,0,0),1)==.49
step(p.K_k)
step()
assert not g.charge
for i in range(59):
    step(p.K_k)
assert not g.beam
step(p.K_k)
assert g.beam and not g.enemies

for shift in (p.K_LSHIFT,p.K_RSHIFT,p.K_b):
    for h,v,sign in [(p.K_a,p.K_s,-1),(p.K_d,p.K_w,1)]:
        g=m.Mission()
        g.update(.05,keys(shift,h,v))
        assert g.speed>230 and g.yaw*sign>0 and g.pitch*sign>0

g=m.Mission()
for count in (5,7,9):
    assert len(g.enemies)==count
    g.enemies.clear()
    g.target=None
    g.update(.02,keys())
assert g.state=="CLEAR"

original=m.render
frames=0
def test_render(g):
    global frames
    original(g)
    if not frames:
        for key,scan in [(p.K_RETURN,p.KSCAN_RETURN),(p.K_LSHIFT,p.KSCAN_LSHIFT),(p.K_w,p.KSCAN_W),(p.K_a,p.KSCAN_A),(p.K_k,p.KSCAN_K)]:
            p.event.post(p.event.Event(p.KEYDOWN,key=key,scancode=scan))
    else:
        assert g.pitch>0 and g.yaw<0 and g.speed>230 and g.charge
        assert abs(m.sounds["charge"].get_length()-1)<.001
        p.event.post(p.event.Event(p.QUIT))
    frames+=1
m.render=test_render
m.main()
print("PASS")

for fps in (30,60,120):
    g=m.Mission()
    for _ in range(fps):
        g.fly(1/fps,keys(p.K_w))
        assert abs(g.aoa)<.245 and not g.stalled
    g=m.Mission()
    for _ in range(fps):
        g.fly(1/fps,keys(p.K_w,p.K_c))
    assert not g.stalled
    for i in range(5*fps):
        g.fly(1/fps,keys(p.K_w,p.K_c))
        if g.stalled:break
    assert g.stalled and g.spin>=6*m.math.pi
    for _ in range(3*fps):
        g.fly(1/fps,keys(p.K_LSHIFT))
    assert not g.stalled and g.speed>230

g=m.Mission()
ref=m.Mission()
g.shots.append(m.Missile(V(0,750,1200),None))
for i in range(60):
    g.update(1/60,keys(p.K_f,p.K_d,p.K_w,p.K_LSHIFT,p.K_j))
    ref.update(1/60,keys(p.K_d,p.K_w,p.K_LSHIFT))
    assert g.pos==ref.pos and g.pitch==ref.pitch and g.yaw==ref.yaw
    if g.bullets[-1].age==0:
        b=g.bullets[-1]
        assert b.tail()==b.pos==m.gun_tip(g.pos,g.yaw,g.pitch,g.bank)
assert g.flare>0 and not g.shots
print("FLIGHT PASS")

for direction in (p.K_w,p.K_s):
    g=m.Mission()
    for _ in range(20):
        g.fly(1/60,keys(direction))
    angle=g.pitch
    for _ in range(120):
        g.fly(1/60,keys())
    assert .2<abs(angle)<abs(g.pitch)<.48 and not g.rates.z
print("HOLD PASS")

def pursuit(fps, action):
    sim=m.Mission()
    shot=m.Missile(sim.pos-V(0,0,900),None)
    for i in range(fps*11):
        inputs=keys()
        if action=="break":
            if i<fps//2:
                inputs[p.K_e]=1
            elif i<fps*2:
                inputs[p.K_w]=1
        if action=="boost":
            inputs[p.K_LSHIFT]=1
        old=sim.pos.copy()
        sim.fly(1/fps,inputs)
        result=m.guide(shot,old,sim.pos,1/fps)
        if result!="flight":
            return result,shot.speed


for fps in (30,60,120):
    assert pursuit(fps,"straight")[0]=="hit"
    result,speed=pursuit(fps,"break")
    assert result=="miss" and speed<400
    assert pursuit(fps,"boost")[0]=="miss"
    sim=m.Mission()
    for i in range(fps):
        sim.fly(1/fps,keys(p.K_e))
    for i in range(fps):
        sim.fly(1/fps,keys())
    assert sim.lift.y<-.998
    sim.fly(1/fps,keys(p.K_w))
    assert sim.nose.y<0
    for i in range(8*fps):
        sim.fly(1/fps,keys(p.K_w))
        assert abs(sim.nose.dot(sim.wing))<1e-6
        assert abs(sim.lift.length()-1)<1e-6
        if i%fps==0:
            original(sim)
print("ROLL / EVASION PASS")

for ace in (False,True):
    g=m.Mission()
    e=m.Bandit(V(0,750,1800),0,ace=ace)
    g.enemies=[e]
    g.target=e
    g.shots=[m.Missile(g.pos.copy(),e)]
    for i in range(240):
        g.update(1/60,keys())
        if not g.shots:
            break
    assert e.recovery>0 and bool(e.hp)==ace

g=m.Mission()
m1=m.Missile(g.pos+V(0,0,2400),None,direction=V(0,0,-1),speed=480)
far=m.warning_interval(m1,g.pos,g.motion*g.speed)
m1.pos.z=360
assert m.warning_interval(m1,g.pos,g.motion*g.speed)<far
g.gear.discard("PDS")
g.gear.discard("EW")
g.shots=[m1]
g.update(1/60,keys())
assert g.warning>0
g.update(1/60,keys(p.K_f))
assert not g.warning
for _ in range(15):
    g.update(1/60,keys(p.K_c,p.K_w,p.K_LSHIFT))
assert g.burn>.8 and g.vapor>.5 and g.kick>0
original(g)
print("DEFENSE / WARNING / EFFECTS PASS")


from flight import Flight
def run_flight(speed, key, count):
    a=Flight()
    a.speed=speed
    for _ in range(count):
        a.fly(1/60,keys(key))
    return a

slow,mid,fast=[run_flight(v,p.K_w,5) for v in (100,230,380)]
assert slow.pitch<mid.pitch and fast.pitch<mid.pitch
dive=run_flight(230,p.K_s,35)
climb=run_flight(230,p.K_w,35)
for _ in range(60):
    dive.fly(1/60,keys())
    climb.fly(1/60,keys())
assert dive.speed>230>climb.speed
for key in (p.K_d,p.K_e,p.K_w):
    a=run_flight(230,key,10)
    initial=a.rates.length()
    a.fly(1/60,keys())
    assert 0<a.rates.length()<initial
    for _ in range(100):
        a.fly(1/60,keys())
    assert a.rates.length()==0

g=m.Mission()
sim=Flight()
for _ in range(35):
    inputs=keys(p.K_e,p.K_LSHIFT)
    sim.fly(1/60,inputs)
    g.update(1/60,inputs)
    original(g)
assert sim.pos==g.pos and 0<g.lag.x<.3 and g.zoom<830
for key in (p.K_v,p.K_t,p.K_LALT):
    pos=g.pos.copy()
    m.observe(g,keys(key),.016,(200,35))
    original(g)
    assert g.look.length() and g.pos==pos
g.target=None
m.observe(g,keys(p.K_t),.016)
assert not g.look.length()
for _ in range(180):
    g.update(1/60,keys(p.K_x))
assert g.zoom>830 and g.lag.length()<.001

score=[0,0,0]
for mode in ("straight","flare","turn"):
    g=m.Mission.training(score)
    for i in range(700):
        inputs=keys()
        if mode=="flare":
            inputs[p.K_f]=1
        if mode=="turn":
            if i<30: inputs[p.K_e]=1
            elif i<120: inputs[p.K_w]=1
        g.update(1/60,inputs)
        if i%30==0: original(g)
        if g.state=="ROUND":
            original(g)
            break
    assert g.state=="ROUND"
assert score==[1,1,1],score

events=[]
saved_sound=m.sound
m.sound=events.append
g=m.Mission()
g.gear.discard("PDS")
g.gear.discard("EW")
g.shots=[m.Missile(g.pos+V(70,0,180),None,direction=-g.nose)]
for i in range(45):
    g.update(1/60,keys())
    original(g)
assert events.count("flyby")==1 and g.hp==100,events
assert "urgent" in events and not g.danger
m.sound=saved_sound
print("CAMERA / ENERGY / TRAINING / FLYBY PASS")
turn=Flight()
for i in range(100):
    turn.fly(1/60,keys(p.K_e) if i<30 else keys(p.K_w))
assert turn.speed<220
g=m.Mission()
near=m.Missile(g.pos+V(0,0,-570),None,direction=-g.nose,speed=460)
closing=m.Missile(g.pos+V(0,0,650),None,direction=-g.nose,speed=530)
g.gear.discard("EW")
g.shots=[near,closing]
g.update(1/60,keys())
assert g.danger==3
original(g)
g.update(1/60,keys(p.K_f))
assert not g.danger
print("TURN / MULTIPLE THREATS PASS")

for fps in (30,60,120):
    g=m.Mission.aerobatics()
    for i in range(fps):
        g.update(1/fps,keys(p.K_c,p.K_w))
        if i%10==0:original(g)
    print("PEAK",fps,g.peak)
    assert g.peak>150 and not g.stalled and g.trace
    for i in range(fps*4):
        g.update(1/fps,keys(p.K_LSHIFT))
    assert not g.stalled and g.load<.1
    g.update(1/fps,keys(p.K_j,p.K_d))
    assert g.bullets and g.rates.y>0

g=m.Mission()
g.state="FLY"
for i in range(60):
    g.update(1/60,keys(p.K_h))
assert any(s.fusion for s in g.shots)
g.target=g.enemies[1]
g.update(1/60,keys())
assert g.blast and not any(s.fusion for s in g.shots)
original(g)
g=m.Mission()
g.state="FLY"
for i in range(220):
    g.update(1/60,keys(p.K_h))
    if g.blast:break
assert g.blast and len(g.enemies)<5
print("FUSION",len(g.enemies))
g=m.Mission()
g.enemies=[m.Bandit(g.pos+g.nose*x,0) for x in (500,900,1600)]
g.explode(g.enemies[0].pos)
assert len(g.enemies)==1
for _ in range(60): g.special(1/60,keys(p.K_l))
assert .8<g.enemies[0].hp<1
for _ in range(130): g.special(1/60,keys(p.K_l))
assert g.overheat and not g.laser and not g.enemies
for _ in range(250): g.special(1/60,keys())
assert not g.overheat

g=m.Mission()
g.state="FLY"
g.support=0
g.update(.016,keys())
assert g.assists==1 and all(e in g.enemies for e in g.locks)
for wave in range(1,4):
    m.soundtrack(g)
    assert p.mixer.music.get_busy()
    original(g)
    if wave==3:
        boss=next(e for e in g.enemies if e.boss)
        g.hit(boss,6)
        assert boss.hp==6
    for e in g.enemies[:]:g.hit(e,12)
    g.update(.016,keys())
assert g.state=="CLEAR"
m.soundtrack(g)
original(g)
assert p.mixer.music.get_busy()
print("V0.9 PASS")

g=m.Mission()
e=g.enemies[0]
for distance,mode in [(5000,"PATROL"),(3500,"INTERCEPT"),(1200,"ATTACK"),(300,"EXTEND")]:
    e.pos=g.pos+V(0,0,distance)
    g.update(.016,keys())
    assert e.mode==mode
e.disengage=.001
e.pos=g.pos+V(0,0,1350)
g.update(.016,keys())
assert e.mode=="ATTACK"
e.evade=.2
g.update(.016,keys())
assert e.mode=="BREAK"
e.evade=0
g.update(.016,keys())
assert e.mode=="ATTACK"
for age,expected in ((.13,[False,False,True]),(.25,[False,True,True]),(.34,[True]*3)):
    states=[]
    for rank in range(3):
        e=m.Bandit(V(0,0,500),0,rank=rank)
        m.defend(e,[m.Missile(V(),e,direction=V(0,0,1),age=age)],.01)
        states.append(bool(e.evade))
    assert states==expected
print("AI CYCLE PASS")

from unittest.mock import patch
from fleet import Sortie, Shell
cfg=Sortie()
cfg.change(p.K_LEFT)
cfg.change(p.K_DOWN)
cfg.change(p.K_RIGHT)
cfg.change(p.K_1)
assert cfg.waves==[1,1] and "MLAA" not in cfg.gear
g=m.Mission(cfg)
assert any(e.ship for e in g.enemies)
for i in range(65):g.update(1/60,keys(p.K_SPACE))
assert not g.shots

g=m.Mission()
a,b,c=g.enemies[:3]
g.locks={a:1,b:1}
g.weapons(.01,keys(p.K_SPACE),g.nose,g.wing,{})
assert g.rack==[5,5,0] and len(g.shots)==2
g.locks={c:1}
g.weapons(.01,keys(p.K_SPACE),g.nose,g.wing,{})
assert len(g.shots)==3 and g.rack[-1]==5

g=m.Mission()
def hostile(z,radar=False):
    return m.Missile(g.pos+V(0,0,z),None,direction=-g.nose,radar=radar)
assert not g.protect(hostile(-200,True))
assert g.protect(hostile(200,True))
assert not g.protect(hostile(200,True))
with patch("fleet.random.random",return_value=0):
    auto=hostile(800)
    radar=hostile(800,True)
    g.protect(auto)
    g.protect(radar)
    assert auto.scrambled and not radar.scrambled
g.damage(20)
assert g.shield==30 and g.hp==100
g.shells=[Shell(g.pos+V(0,0,25),V(0,0,-1000))]
g.tick_systems(.02,keys())
assert g.shield==27
for _ in range(550):g.tick_systems(.02,keys())
assert g.shield==50
g.damage(60)
assert g.hp==90 and g.shield==0

g=m.Mission()
g.update(.02,keys(p.K_g))
assert len(g.allies)==3 and g.choose(g.enemies[0]).drone
assert g.allies[0].pos.distance_to(g.enemies[0].pos)<g.allies[0].old.distance_to(g.enemies[0].pos)
e=g.enemies[0]
e.timer=0
e.yaw=m.math.pi
g.update(.02,keys())
assert any(s.victim and s.victim.drone for s in g.shots)
g.state="FLY"
original(g)
g=m.Mission(Sortie([2]))
g.state="FLY"
assert all(e.ship for e in g.enemies)
e=g.enemies[0]
e.pos=V(0,10,620)
e.timer=e.ciws=e.rail=0
g.ship_ai(e,.016,None,m.Missile)
assert g.shots[0].radar and g.shells and e.mark is not None
e.rail=0
g.ship_ai(e,.016,None,m.Missile)
assert g.shield==18 and e.mark is None
original(g)
for i in range(550):
    g.update(1/60,keys(p.K_g) if i==30 else keys())
    if i%20==0:original(g)
assert p.mixer.music.get_busy()
print("SORTIE / RACK / DEFENSE / DRONES / DDG / MUSIC PASS")
