"""Molduras em relevo (metal velho dourado) desenhadas por código: curvas -> altura -> luz -> PNG para 9-slice.

Só para mudar a arte (o programa usa os PNG prontos): python tools/ui_art.py assets/ui"""
import math, sys
from PIL import Image, ImageDraw, ImageFilter, ImageChops, ImageOps
OUT=sys.argv[1]; K=2; SS=2; Z=K*SS          # arquivo em 2x, desenhado em 4x
PAL=[(0,(10,8,5)),(70,(44,35,20)),(118,(104,82,44)),(150,(150,120,66)),(190,(206,172,102)),(225,(246,222,158)),(255,(255,246,214))]
GREY=[(0,(8,8,8)),(70,(34,32,28)),(118,(78,73,62)),(150,(112,105,88)),(190,(158,148,122)),(225,(205,194,164)),(255,(238,230,205))]
def lut(p):
    o=[]
    for ch in range(3):
        for v in range(256):
            for (a,ca),(b,cb) in zip(p,p[1:]):
                if a<=v<=b: o.append(int(ca[ch]+(cb[ch]-ca[ch])*(v-a)/(b-a))); break
    return o
class Relief:
    def __init__(s,w,h): s.w,s.h=w*Z,h*Z; s.m=Image.new("L",(s.w,s.h),0); s.d=ImageDraw.Draw(s.m)
    def disc(s,x,y,r,v=255): s.d.ellipse([(x-r)*Z,(y-r)*Z,(x+r)*Z,(y+r)*Z],fill=v)
    def path(s,pts,w0,w1,mid=None):
        n=len(pts)
        for i,(x,y) in enumerate(pts):
            t=i/(n-1); w=w0+(w1-w0)*t if mid is None else (w0*(1-t)+w1*t)+mid*math.sin(math.pi*t)
            s.disc(x,y,max(.18,w/2))
    def line(s,x0,y0,x1,y1,w): s.d.line([x0*Z,y0*Z,x1*Z,y1*Z],fill=255,width=max(1,int(w*Z)))
    def poly(s,pts,v=255): s.d.polygon([(x*Z,y*Z) for x,y in pts],fill=v)
    def render(s,pal=PAL,deep=1.0,shadow=True):
        m=s.m; H=Image.new("L",m.size,0)
        hs=[ImageChops.multiply(m,m.filter(ImageFilter.GaussianBlur(r*Z))) for r in (.45,1.1,2.2)]
        H=ImageChops.blend(ImageChops.blend(hs[0],hs[1],.5),hs[2],.4)
        o=max(1,int(.42*Z)); up=ImageChops.offset(H,o,o); dn=ImageChops.offset(H,-o,-o)
        L=ImageChops.subtract(dn,up,.62/deep,132).filter(ImageFilter.GaussianBlur(.18*Z))
        L=ImageChops.invert(L)                       # luz de cima/esquerda
        noise=Image.effect_noise((m.size[0]//3+1,m.size[1]//3+1),9).resize(m.size,Image.BILINEAR)
        L=ImageChops.add(L,noise,1,-128)
        rgb=Image.merge("RGB",(L,L,L)).point(lut(pal))
        out=Image.new("RGBA",m.size,(0,0,0,0))
        if shadow:
            sh=ImageChops.offset(m,int(.5*Z),int(1.1*Z)).filter(ImageFilter.GaussianBlur(1.3*Z)).point(lambda v:min(255,int(v*1.15)))
            out.paste((0,0,0,255),(0,0),sh); out.putalpha(sh)
        top=rgb.convert("RGBA"); top.putalpha(m)
        out=Image.alpha_composite(out,top)
        return out.resize((m.size[0]//SS,m.size[1]//SS),Image.LANCZOS)
def bez(p0,p1,p2,p3,n=160):
    return [((1-t)**3*p0[0]+3*(1-t)**2*t*p1[0]+3*(1-t)*t*t*p2[0]+t**3*p3[0],(1-t)**3*p0[1]+3*(1-t)**2*t*p1[1]+3*(1-t)*t*t*p2[1]+t**3*p3[1]) for t in (i/(n-1) for i in range(n))]
def curl(x,y,ang,r,turns,sgn,n=260):
    """Voluta que começa em (x,y) na direção ang e se enrola."""
    cx,cy=x+r*math.cos(ang+sgn*math.pi/2),y+r*math.sin(ang+sgn*math.pi/2); a0=math.atan2(y-cy,x-cx); o=[]
    for i in range(n):
        t=i/(n-1); q=r*(1-t)**1.05+r*.10*t; a=a0+sgn*turns*2*math.pi*t; o.append((cx+q*math.cos(a),cy+q*math.sin(a)))
    return o
def leaf(R,x,y,ang,l,w,bend=.35):
    dx,dy=math.cos(ang),math.sin(ang); nx,ny=-dy,dx
    p=bez((x,y),(x+dx*l*.35+nx*l*bend*.4,y+dy*l*.35+ny*l*bend*.4),(x+dx*l*.75+nx*l*bend,y+dy*l*.75+ny*l*bend),(x+dx*l+nx*l*bend*.6,y+dy*l+ny*l*bend*.6),90)
    R.path(p,.5,.3,mid=w)
def scroll(R,T,s=1.0):
    """Ramo de arabesco ao longo de +x a partir da origem (com T = transformação do ponto)."""
    def P(pts): return [T(x*s,y*s) for x,y in pts]
    def lf(x,y,a,l,w,b=.35):
        q=[]; r0=Relief.__new__(Relief); r0.path=lambda p,a_,b_,mid=None: q.extend(p); leaf(r0,x,y,a,l,w,b); R.path(P(q),.5*s,.3*s,mid=w*s)
    a=bez((4,10),(20,4),(34,18),(50,11)); R.path(P(a),3.0*s,2.2*s)
    R.path(P(curl(50,11,-.35,8.5,1.35,1)),2.3*s,.9*s); 
    x,y=curl(50,11,-.35,8.5,1.35,1)[-1]; R.disc(*T(x*s,y*s),1.7*s)
    R.path(P(curl(24,10.5,.75,5.2,1.2,1)),1.8*s,.7*s); x,y=curl(24,10.5,.75,5.2,1.2,1)[-1]; R.disc(*T(x*s,y*s),1.2*s)
    b=bez((50,11),(62,4),(72,13),(86,7)); R.path(P(b),1.9*s,.5*s)
    lf(60,7.8,-.55,10,2.4,-.3); lf(66,8.6,.7,9,2.2,.3); lf(38,14,1.0,8,2.2,.35); lf(34,13,-.9,9,2.4,-.3); lf(14,8,-.5,8,2.0,-.2)
    lf(86,7,-.15,8,1.8,.1)
def corner(R,x,y,sx,sy,s=1.0):
    scroll(R,lambda u,v:(x+sx*u,y+sy*v),s); scroll(R,lambda u,v:(x+sx*v,y+sy*u),s)
    for a,l,w in ((math.pi/4,17,4.2),(math.pi/4-.42,14,3.2),(math.pi/4+.42,14,3.2)):
        dx,dy=math.cos(a),math.sin(a); R.path([(x+sx*(5+dx*l*t/60)*s,y+sy*(5+dy*l*t/60)*s) for t in range(61)],.6*s,.4*s,mid=w*s)
    R.disc(x+sx*6*s,y+sy*6*s,3.3*s)
def bgfill(w,h,c0,c1,mask=None):
    im=Image.new("RGB",(w*K,h*K)); d=ImageDraw.Draw(im)
    for i in range(h*K):
        t=i/(h*K-1); d.line([0,i,w*K,i],fill=tuple(int(a+(b-a)*t) for a,b in zip(c0,c1)))
    im=im.convert("RGBA"); 
    if mask is not None: im.putalpha(mask)
    return im
# ---- moldura grande (painel)
def panel(name,w,h,s,fill):
    R=Relief(w,h); m=9
    for o,t in ((m,2.6),(m+6,1.0)):
        for a in ((o,o,w-o,o),(o,h-o,w-o,h-o),(o,o,o,h-o),(w-o,o,w-o,h-o)): R.line(*a,t)
    for sx,sy,x,y in ((1,1,m-3,m-3),(-1,1,w-m+3,m-3),(1,-1,m-3,h-m+3),(-1,-1,w-m+3,h-m+3)): corner(R,x,y,sx,sy,s)
    R.render().save(f"{OUT}/{name}.png",optimize=True)
panel("panel",300,300,1.0,None)
# ---- cantos recortados (côncavos): espaços, botões, campos
def notch(w,h,o,r,n=16):
    p=[]
    for cx,cy,a0 in ((o,o,90),(w-o,o,180),(w-o,h-o,270),(o,h-o,360)):
        q=[(cx+r*math.cos(math.radians(a0-90*i/n)),cy+r*math.sin(math.radians(a0-90*i/n))) for i in range(n+1)]; p+=q
    return p
def pointed(w,h,o,c): return [(o,h/2),(o+c,o),(w-o-c,o),(w-o,h/2),(w-o-c,h-o),(o+c,h-o)]
def shape(name,w,h,pts,pts2,fill,pal=PAL,t=2.0,glow=None,beads=(),vines=None,deep=1.0):
    R=Relief(w,h)
    def ring(p,t):
        q=p+[p[0]]
        for a,b in zip(q,q[1:]): R.line(*a,*b,t); R.disc(*a,t/2)
    ring(pts,t); 
    if pts2: ring(pts2,.8)
    for x,y,r in beads: R.disc(x,y,r)
    if vines: vines(R)
    a=Image.new("L",(w*Z,h*Z),0); ImageDraw.Draw(a).polygon([(x*Z,y*Z) for x,y in pts],fill=255); a=a.resize((w*K,h*K),Image.LANCZOS)
    im=bgfill(w,h,*fill)
    if glow:
        g=Image.new("L",(w*K,h*K),0); gx,gy,gr,ge=glow[1]; ImageDraw.Draw(g).ellipse([(gx-gr)*K,(gy-ge)*K,(gx+gr)*K,(gy+ge)*K],fill=glow[2]); g=g.filter(ImageFilter.GaussianBlur(glow[3]*K)); im.paste(glow[0]+(255,),(0,0),g)
    im.putalpha(a); Image.alpha_composite(im,R.render(pal,deep)).save(f"{OUT}/{name}.png")
def cbeads(w,h,o,r): return [(x,y,r) for x,y in ((o,o),(w-o,o),(o,h-o),(w-o,h-o))]
def slotv(w,h):
    def f(R):
        for sx,sy,x,y in ((1,1,0,0),(-1,1,w,0),(1,-1,0,h),(-1,-1,w,h)):
            for T in (lambda u,v:(x+sx*u,y+sy*v),lambda u,v:(x+sx*v,y+sy*u)):
                R.path([T(*q) for q in curl(12,3.6,.15,4.6,1.05,1)],1.6,.6); R.path([T(*q) for q in bez((12,3.6),(18,2.2),(22,4.5),(29,3.4))],1.7,.4)
    return f
for nm,fill,pal,gl in (("slot",((30,26,21),(9,8,6)),GREY,None),("slot_on",((40,24,10),(20,12,6)),PAL,((196,104,28),(50,56,34,30),150,16))):
    shape(nm,100,100,notch(100,100,4,9),notch(100,100,8.5,8.5),fill,pal,1.9,gl,cbeads(100,100,5.5,2.6),slotv(100,100))
def btnv(w,h):
    def f(R):
        for sx,x in ((1,0),(-1,w)):
            for sy,y in ((1,0),(-1,h)):
                T=lambda u,v:(x+sx*u,y+sy*v); R.path([T(*q) for q in curl(15,4.2,.1,4.2,1.05,1)],1.5,.6); R.path([T(*q) for q in bez((15,4.2),(22,2.4),(28,5),(38,3.6))],1.6,.4)
    return f
shape("btn",160,48,notch(160,48,3.5,8),notch(160,48,7.5,7.5),((13,12,9),(44,34,16)),PAL,1.7,((150,112,48),(80,50,52,9),110,8),cbeads(160,48,4.8,2.2),btnv(160,48))
def hot(R):
    w,h=220,56
    for sx,x in ((1,0),(-1,w)):
        for sy in (1,-1):
            T=lambda u,v:(x+sx*u,h/2+sy*v); R.path([T(*q) for q in bez((4,0),(10,8),(17,14),(27,23.6))],2.0,1.2); R.path([T(*q) for q in curl(27,20,-.2,5,1.1,-1)],1.7,.6); leaf_pts=bez((9,2),(16,4),(21,9),(24,15)); R.path([T(*q) for q in leaf_pts],.5,.4,mid=2.6)
        R.disc(x+sx*4.5,h/2,3)
shape("hot",220,56,pointed(220,56,3.5,25),pointed(220,56,8,23),((58,18,8),(120,44,14)),PAL,2.0,((226,120,34),(110,58,74,13),170,12),(),hot)
shape("field",120,44,notch(120,44,2.5,6),None,((9,8,6),(17,14,10)),GREY,1.3,None,cbeads(120,44,3.4,1.5))
shape("row",200,60,notch(200,60,2.5,7),None,((33,28,22),(20,17,13)),GREY,1.2,None,cbeads(200,60,3.6,1.6))
shape("row_on",200,60,notch(200,60,2.5,7),notch(200,60,6,7),((60,36,14),(30,18,8)),PAL,1.6,((190,104,30),(100,62,70,12),140,12),cbeads(200,60,3.8,2.2))
shape("nav_on",180,46,pointed(180,46,3,17),pointed(180,46,6.5,16),((44,28,12),(72,40,14)),PAL,1.5,((200,112,34),(90,48,60,10),130,10),((3.8,23,2.4),(176.2,23,2.4)))
# ---- plaquinha dourada com arabescos (título)
w,h=520,84; R=Relief(w,h); cx,cy=w/2,46
pl=[(cx-118,cy),(cx-108,cy-19),(cx+108,cy-19),(cx+118,cy),(cx+108,cy+19),(cx-108,cy+19)]
for a,b in zip(pl,pl[1:]+pl[:1]): R.line(*a,*b,3); R.disc(*a,1.8)
for sg in (1,-1):
    scroll(R,lambda u,v:(cx+sg*(114+u),cy-9+v),1.45)
    R.path([(cx+sg*(112+x),cy+y) for x,y in bez((0,8),(20,24),(48,16),(66,24))],2.4,.6); R.path([(cx+sg*(112+x),cy+y) for x,y in curl(30,18,-.3,6,1.1,-1)],1.8,.6)
    R.path([(cx+sg*x,cy+y) for x,y in bez((6,-22),(20,-38),(40,-20),(60,-24))],2.8,.7); R.path([(cx+sg*x,cy+y) for x,y in curl(22,-29,-.2,5.4,1.15,1)],1.8,.6)
    R.path([(cx+sg*x,cy+y) for x,y in bez((3,-24),(6,-34),(14,-38),(20,-41))],.6,.3,mid=4)
R.path([(cx,cy-20-22*t/80) for t in range(81)],1,.4,mid=6)
im=Image.new("RGBA",(w*K,h*K),(0,0,0,0)); g=Image.new("L",(w*K,h*K),0); ImageDraw.Draw(g).polygon([(x*K,y*K) for x,y in pl],fill=255)
gold=Image.new("RGB",(w*K,h*K),(132,102,38)); rad=Image.new("L",(w*K,h*K),0); ImageDraw.Draw(rad).ellipse([(cx-96)*K,(cy-19)*K,(cx+96)*K,(cy+15)*K],fill=235); gold.paste((246,226,150),(0,0),rad.filter(ImageFilter.GaussianBlur(12*K)))
n=Image.effect_noise((w*K//2,h*K//2),22).resize((w*K,h*K),Image.BICUBIC).filter(ImageFilter.GaussianBlur(1)); gold=ImageChops.multiply(gold,Image.merge("RGB",[n.point(lambda v:min(255,150+int(v*.8)))]*3))
im.paste(gold,(0,0),g); Image.alpha_composite(im,R.render()).save(f"{OUT}/plaque.png")
# ---- emblema do menu, divisória, anel da nota, caixinha de marcar
w,h=176,96; R=Relief(w,h); cx=w/2
for sg in (1,-1):
    scroll(R,lambda u,v:(cx+sg*(13+u*.9),26+v*.9),.86); 
    for i,(a,l) in enumerate(((-.5,30),(-.15,34),(.2,30),(.55,24))):
        R.path([(cx+sg*(14+math.cos(a)*l*t/70),36+math.sin(a)*l*t/70+4*math.sin(math.pi*t/70)) for t in range(71)],.8,.4,mid=4)
    R.path([(cx+sg*x,y) for x,y in bez((2,64),(16,82),(40,66),(66,76))],2.2,.5); R.path([(cx+sg*x,y) for x,y in curl(20,72,.1,5.4,1.1,-1)],1.7,.6)
gem=[(cx,8),(cx+17,32),(cx,62),(cx-17,32)]
for a,b in zip(gem,gem[1:]+gem[:1]): R.line(*a,*b,3.2); R.disc(*a,2.2)
im=Image.new("RGBA",(w*K,h*K),(0,0,0,0)); d=ImageDraw.Draw(im)
for p,c in (((gem[0],(cx,32),gem[3]),(214,70,44)),((gem[0],gem[1],(cx,32)),(150,32,24)),((gem[3],(cx,32),gem[2]),(120,22,18)),(((cx,32),gem[1],gem[2]),(74,12,12))): d.polygon([(x*K,y*K) for x,y in p],fill=c+(255,))
Image.alpha_composite(im,R.render()).save(f"{OUT}/emblem.png")
w,h=420,22; R=Relief(w,h); cx=w/2
for sg in (1,-1):
    R.path([(cx+sg*(40+t),11) for t in range(166)],1.5,.3); R.path([(cx+sg*x,11+y) for x,y in bez((8,0),(16,-9),(28,7),(42,0))],2.0,1.3); R.path([(cx+sg*x,11+y) for x,y in curl(20,-2,.5,4,1.1,1)],1.4,.5)
R.poly([(cx,4),(cx+7,11),(cx,18),(cx-7,11)]); R.render().save(f"{OUT}/divider.png")
def socket(name,pal,on):
    w=28; R=Relief(w,w); 
    for r,t in ((11.5,2.6),): R.d.ellipse([(14-r)*Z,(14-r)*Z,(14+r)*Z,(14+r)*Z],outline=255,width=int(t*Z))
    for a in range(4): R.disc(14+11.4*math.cos(a*math.pi/2+math.pi/4),14+11.4*math.sin(a*math.pi/2+math.pi/4),2)
    im=Image.new("RGBA",(w*K,w*K),(0,0,0,0)); d=ImageDraw.Draw(im); d.ellipse([4*K,4*K,24*K,24*K],fill=(8,7,5,255))
    if on:
        g=Image.new("L",im.size,0); ImageDraw.Draw(g).ellipse([8*K,8*K,20*K,20*K],fill=255); g=g.filter(ImageFilter.GaussianBlur(1.2*K)); im.paste((222,128,36,255),(0,0),g); g2=Image.new("L",im.size,0); ImageDraw.Draw(g2).ellipse([10*K,9*K,15*K,14*K],fill=230); im.paste((255,232,170,255),(0,0),g2.filter(ImageFilter.GaussianBlur(1.3*K)))
    Image.alpha_composite(im,R.render(pal)).save(f"{OUT}/{name}.png")
socket("sock",GREY,0); socket("sock_on",PAL,1)
# ---- fundo: pedra escura com arcos góticos bem de leve
w,h=1920,1080; n=ImageChops.blend(Image.effect_noise((w//6,h//6),44).resize((w,h),Image.BICUBIC),Image.effect_noise((w,h),22),.35)
bg=Image.merge("RGB",[n.point(lambda v,b=b:int(b*(.62+v/255*.72))) for b in (25,22,18)])
R2=Image.new("L",(w,h),0); d=ImageDraw.Draw(R2)
for x in range(0,w+117,116):
    for r in (0,7):
        d.arc([x-116+r,h-250+r,x+116-r,h+20-r],270,360,fill=60 if r else 90,width=2); d.arc([x+r,h-250+r,x+232-r,h+20-r],180,270,fill=60 if r else 90,width=2)
    d.line([x,h-116,x,h],fill=90,width=3); d.ellipse([x+36,h-176,x+80,h-132],outline=70,width=2)
hl=ImageChops.offset(R2,-1,-1); bg.paste((86,76,58),(0,0),hl.point(lambda v:v//2)); bg.paste((0,0,0),(0,0),ImageChops.offset(R2,1,1))
v=Image.new("L",(w,h),0); ImageDraw.Draw(v).ellipse([-200,-260,w+200,h+160],fill=255); v=v.filter(ImageFilter.GaussianBlur(170)); bg=Image.composite(bg,ImageChops.multiply(bg,Image.new("RGB",(w,h),(105,105,105))),v); bg.save(f"{OUT}/bg.jpg",quality=88)
