"""Life OS cards: draws live numbers on the owner's templates."""
import io, os, calendar
from PIL import Image, ImageDraw, ImageFont
H=os.path.dirname(os.path.abspath(__file__)); SK="ghostAppElite_V3_StandardBlue"
INK=(28,12,80); P=(124,58,237)
SUBJECTS={"Physics":("Physics",),"Chemistry":("Chemistry",),"Combined Maths":("Pure","Applied"),"Summary":("Physics","Chemistry","Pure","Applied")}
def goal(D): return float(D.get("monthGoalH") or 100)
def hours(D,y,m,subs=None):
    mo=(D.get(SK) or {}).get(f"{y}-{m-1}") or {}; out=[]
    for d in range(1,calendar.monthrange(y,m)[1]+1):
        day=mo.get(str(d)) or {}
        out.append(sum(float(h) for k in ("SelfStudy","Classes") for s,h in (day.get(k) or {}).items() if isinstance(h,(int,float)) and (not subs or s in subs)))
    return out
def _open(n):
    im=Image.open(os.path.join(H,n)).convert("RGB"); return im,ImageDraw.Draw(im)
def _t(dr,xy,s,size,fill=INK,a="lm"): dr.text(xy,s,font=ImageFont.truetype(os.path.join(H,"bold.ttf"),size),fill=fill,anchor=a)
def _clear(im,dr,box): dr.rectangle(box,fill=im.getpixel((box[2],box[1])))
def _jpg(im):
    b=io.BytesIO(); im.save(b,"JPEG",quality=92); b.seek(0); return b
def countdown(D,t,ex,days):
    im,dr=_open("count_bg.png")
    for box in ((890,226,1032,266),(322,378,938,722),(370,818,890,874),(270,988,400,1044),(590,988,790,1044),(955,988,1120,1044)): _clear(im,dr,box)
    mm=f"{t.year}-{t.month:02}"
    strikes=sum(d.startswith(mm) for v in ((D.get("_life") or {}).get("strikes") or {}).values() for d in v.get("days",[]))
    _t(dr,(897,246),t.strftime("%b %Y"),27); _t(dr,(630,550),str(days),400 if days<100 else 300 if days<1000 else 230,(27,20,48),"mm")
    _t(dr,(627,846),f"to A/L {ex.year}  •  {ex:%d %b %Y}",42,(72,54,140),"mm")
    _t(dr,(275,1014),str(strikes),50); _t(dr,(597,1014),f"{goal(D):g}h",50)
    _t(dr,(962,1014),f"{round(sum(hours(D,t.year,t.month))*100/goal(D))}%",50)
    return _jpg(im)
def subject(D,name,t):
    im,dr=_open("subject_bg.png"); vals=hours(D,t.year,t.month,SUBJECTS[name]); past=vals[:t.day]
    total=sum(past); got=[v for v in past if v]
    for box in ((590,66,740,102),(182,174,560,224),(192,292,395,334),(538,292,750,337),(904,292,1105,334),(1258,292,1470,334),
                (143,408,720,442),(140,728,1475,757),(140,871,330,913),(167,918,345,945),(618,872,1000,913),(618,916,1000,946)): _clear(im,dr,box)
    if name!="Physics":
        dr.rounded_rectangle((61,169,148,252),18,fill=P); _t(dr,(104,211),{"Chemistry":"Ch","Combined Maths":"∑","Summary":"All"}[name],40,"white","mm")
    _t(dr,(599,84),t.strftime("%b %Y"),24); _t(dr,(185,200),name,44)
    for x,s in ((195,f"{total:g} h"),(541,f"{total/t.day:.1f} h/day"),(907,f"{max(past):g} h"),(1262,f"{min(got) if got else 0:g} h")): _t(dr,(x,313),s,34)
    _t(dr,(147,425),"Daily Study Hours – "+t.strftime("%B %Y"),24)
    pts=[(158+i*42.4,716-min(v,24)/24*255) for i,v in enumerate(past)]
    if got and len(pts)>1: dr.line(pts,fill=P,width=4)
    for (x,y),v in zip(pts,past):
        if v: dr.ellipse((x-6,y-6,x+6,y+6),fill=P)
    for i in range(len(vals)): _t(dr,(158+i*42.4,743),str(i+1),18,(90,70,160),"mm")
    g=goal(D)*(1 if name=="Summary" else 1/3); pct=total*100/g
    py,pm=(t.year,t.month-1) if t.month>1 else (t.year-1,12)
    diff=total-sum(hours(D,py,pm,SUBJECTS[name])[:t.day])
    _t(dr,(143,891),f"{pct:.0f}%",38); _t(dr,(169,931),f"{diff:+g}h vs last month",17,(80,50,150))
    if total: dr.arc((355,825,461,931),-90,-90+min(pct,100)*3.6,fill=P,width=13)
    exp=g*t.day/len(vals)
    status="Not Enough Data" if not total else "On Track" if total>=exp else "Behind Target"
    _t(dr,(623,892),status,34); _t(dr,(623,931),"Start studying to see your performance!" if not total else f"Target by today: {exp:.0f}h",18,(80,50,150))
    return _jpg(im)
