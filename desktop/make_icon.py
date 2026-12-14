# 앱 아이콘(desktop/icon.png)을 다시 그리는 스크립트: python desktop/make_icon.py desktop/icon.png
# 보라색 그라디언트 + 잘린 재생 버튼(컷) + 자막 두 줄. CapCut 로고와 다른 독자 디자인.
from PIL import Image, ImageDraw, ImageFilter
import math, sys
S=1024; SS=4; W=S*SS
def lerp(a,b,t): return tuple(int(a[i]+(b[i]-a[i])*t) for i in range(3))
# diagonal gradient (top-left magenta-violet -> bottom-right deep indigo), drawn small then scaled
g=Image.new("RGB",(256,256))
c1=(196,64,255); c2=(122,34,232); c3=(52,10,150)
px=g.load()
for y in range(256):
    for x in range(256):
        t=(x*0.55+y*0.45)/255
        px[x,y]=lerp(c1,c2,t/0.5) if t<0.5 else lerp(c2,c3,(t-0.5)/0.5)
g=g.resize((W,W),Image.BICUBIC)
# soft highlight top-left
hl=Image.new("L",(256,256),0); d=ImageDraw.Draw(hl); d.ellipse((-60,-80,170,140),fill=70)
hl=hl.filter(ImageFilter.GaussianBlur(30)).resize((W,W),Image.BICUBIC)
g=Image.composite(Image.new("RGB",(W,W),(255,255,255)),g,hl)
# macOS-style squircle-ish rounded rect with margin (824 of 1024)
m=100*SS; r=185*SS
mask=Image.new("L",(W,W),0); ImageDraw.Draw(mask).rounded_rectangle((m,m,W-m,W-m),radius=r,fill=255)
out=Image.new("RGBA",(W,W),(0,0,0,0)); out.paste(g,(0,0),mask)
d=ImageDraw.Draw(out)
WHITE=(255,255,255,255)
k=SS
# play triangle (rounded via thick outline + fill)
cx,cy=512*k,430*k
tri=[(395*k,285*k),(395*k,575*k),(640*k,430*k)]
d.polygon(tri,fill=WHITE)
for a,b in zip(tri,tri[1:]+tri[:1]):
    d.line([a,b],fill=WHITE,width=46*k)
for p in tri: d.ellipse((p[0]-23*k,p[1]-23*k,p[0]+23*k,p[1]+23*k),fill=WHITE)
# cut slash: draw a gradient-colored gap across the triangle, then a white blade line beside it
def thick_line(p1,p2,w,fill):
    d.line([p1,p2],fill=fill,width=w)
    for p in (p1,p2): d.ellipse((p[0]-w//2,p[1]-w//2,p[0]+w//2,p[1]+w//2),fill=fill)
# gap colored like background middle
# cut = transparent gap through the triangle only (shows the gradient behind)
tmask=Image.new("L",(W,W),0); td=ImageDraw.Draw(tmask)
td.line([(440*k,660*k),(615*k,210*k)],fill=255,width=34*k)
tri_only=Image.new("L",(W,W),0); ImageDraw.Draw(tri_only).polygon([(340*k,230*k),(340*k,630*k),(700*k,430*k)],fill=255)
from PIL import ImageChops
gap=ImageChops.multiply(tmask,tri_only)
bg=Image.new("RGBA",(W,W)); bg.paste(g,(0,0))
out.paste(bg,(0,0),gap)
# caption bars
d.rounded_rectangle((300*k,680*k,724*k,738*k),radius=29*k,fill=WHITE)
d.rounded_rectangle((380*k,772*k,644*k,822*k),radius=25*k,fill=(255,255,255,190))
out=out.resize((S,S),Image.LANCZOS)
out.save(sys.argv[1])
