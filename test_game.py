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
assert len(g.enemies)==2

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
    assert g.stalled, (fps,g.stress)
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
    assert abs(angle)>.2 and angle==g.pitch
print("HOLD PASS")
