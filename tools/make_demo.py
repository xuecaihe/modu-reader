"""Build the two-page original teaching PDF. Requires reportlab only at build time."""
from pathlib import Path
import math,json

from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor
from reportlab.pdfbase.pdfmetrics import stringWidth

folder=Path(__file__).resolve().parents[1]/"demo"
folder.mkdir(exist_ok=True)
w,h=560,746
c=canvas.Canvas(str(folder/"sample.pdf"),pagesize=(w,h),pageCompression=1,invariant=1)
c.setTitle("Sampling and Signal Reconstruction")
c.setAuthor("Modu | Illustrated reading example")
ink="#1B2635"
teal="#00665E"
muted="#526272"
line="#CCDBD9"
aqua="#007D70"
orange="#B1512C"
translations=[]
def add(en,zh):
    translations.append([en,zh])

def text(t,x,y,size=11,font="Times-Roman",color=ink,align="left"):
    c.setFont(font,size)
    c.setFillColor(HexColor(color))
    {"left":c.drawString,"center":c.drawCentredString,"right":c.drawRightString}[align](x,h-y,t)

def rule(y,x1=42,x2=518,color=line,lw=.7):
    c.setLineWidth(lw)
    c.setStrokeColor(HexColor(color))
    c.line(x1,h-y,x2,h-y)

def chrome(n,label):
    text("SIGNAL PROCESSING     /     READING SAMPLE",42,29,8.1,"Helvetica-Bold",teal)
    text(label,518,29,8.1,"Helvetica",muted,"right")
    rule(40)
    rule(706)
    text("MODU    /    ILLUSTRATIVE EXAMPLE",42,724,7.5,"Helvetica",muted)
    text(f"{n}   /   2",518,724,8,"Helvetica-Bold",teal,"right")

def para(en,zh,x,y,width,size=12.0,leading=16.1,font="Times-Roman",color=ink):
    add(en,zh)
    line=""
    lines=[]
    for word in en.split():
        if line and stringWidth(line+" "+word,font,size)>width:
            lines.append(line)
            line=""
        line=(line+" "+word).strip()
    if line:
        lines.append(line)
    o=c.beginText(x,h-y)
    o.setFont(font,size)
    o.setFillColor(HexColor(color))
    o.setLeading(leading)
    for t in lines:
        o.textLine(t)
    c.drawText(o)
    return y+len(lines)*leading

def head(en,zh,x,y,size=15):
    add(en,zh)
    text(en,x,y,size,"Times-Bold",ink)

def graph():
    x,y,r,b=42,245,518,435
    c.setLineWidth(.6)
    c.setStrokeColor(HexColor("#CFDCD9"))
    c.setFillColor(HexColor("#F8FBFA"))
    c.rect(x,h-b,r-x,b-y,stroke=1,fill=1)
    for index,(rate,color,sub) in enumerate([(12,aqua,"12 Hz"),(4,orange,"4 Hz")]):
        cy=y+56+index*78
        left=106
        right=493
        text(sub,57,cy+3,10,"Helvetica-Bold",color)
        rule(cy,left,right,"#D4DFDF",.65)
        for j in range(9):
            xx=left+(right-left)*j/8
            c.setStrokeColor(HexColor("#E2E9E7"))
            c.line(xx,h-cy-33,xx,h-cy+33)
        def loc(t):
            return left+(right-left)*t/2,h-cy+25*math.sin(6*math.pi*t+.32)
        curve=c.beginPath()
        curve.moveTo(*loc(0))
        for j in range(1,501):
            curve.lineTo(*loc(j/250))
        c.setStrokeColor(HexColor("#8AA09C"))
        c.setLineWidth(1.1)
        c.drawPath(curve)
        points=[loc(j/rate) for j in range(rate*2+1)]
        path=c.beginPath()
        path.moveTo(*points[0])
        for pair in points[1:]:
            path.lineTo(*pair)
        c.setLineWidth(1.35)
        c.setStrokeColor(HexColor(color))
        c.drawPath(path)
        for pair in points:
            c.setFillColor(HexColor(color))
            c.setStrokeColor(HexColor("#FFFFFF"))
            c.setLineWidth(.7)
            c.circle(*pair,2.85,fill=1,stroke=1)
    text("0",106,424,8,"Helvetica",muted,"center")
    text("1",299.5,424,8,"Helvetica",muted,"center")
    text("2 s",493,424,8,"Helvetica",muted,"center")

chrome(1,"01     /     SAMPLING")
en="Sampling and Signal Reconstruction"
add(en,"采样与信号重建")
text(en,42,83,27,"Times-Bold")
text("A simulated example",42,108,12,"Times-Italic",muted)
head("Abstract","摘要",42,145,15)
end=para(
    "A sampled signal may appear to oscillate more slowly than its source. We illustrate this effect by sampling a 3 Hz sinusoid at two different rates. The example separates the information lost during sampling from the visual impression created by connecting adjacent observations.",
    "采样所得信号的振荡频率有时看起来比原信号低。为说明这一现象，我们以两种不同的采样率对一个 3 Hz 的正弦信号进行采样。通过这个例子，我们可以区分采样造成的信息损失与连接相邻观测点所产生的视觉效果。",
    42,167,475,12.4,16.3)
assert end<245
graph()
para("Figure 1. The gray curve shows the original signal. Colored markers indicate the samples, and straight lines connect successive observations.",
     "图 1　灰色曲线表示原始信号，彩色圆点表示采样值，直线连接相邻的观测点。",42,454,474,10.6,13.7,"Times-Italic",muted)
head("1  Sampling rate","1　采样率",42,514)
end=para(
    "At 12 Hz, four observations are recorded during each cycle of the sinusoid. At 4 Hz, successive samples span three quarters of a cycle. The latter sequence is also consistent with a 1 Hz sinusoid of a different phase. This ambiguity is known as aliasing.",
    "当采样率为 12 Hz 时，正弦信号的每个周期内可记录四个观测值。当采样率为 4 Hz 时，相邻采样点相隔四分之三个周期。后一组样本也可能来自一个相位不同、频率为 1 Hz 的正弦信号。这种无法区分不同频率的现象称为混叠。",
    42,540,475,12.4,16.3)
end=para(
    "Adding points to the drawing after sampling does not recover the missing information. To distinguish the two frequencies, we need additional observations or prior knowledge about the frequency range of the source.",
    "采样之后，在图中补画更多的点并不能恢复已经丢失的信息。要区分这两种频率，还需要额外的观测数据，或事先了解原信号的频率范围。",
    42,end+10,475,12.4,16.3)
assert end<705
c.showPage()

chrome(2,"02     /     INTERPRETATION")
head("2  A controlled comparison","2　对照分析",42,81,15)
para("We use a synthetic signal to keep its frequency, phase and amplitude fixed. Only the interval between successive observations changes. The two rows in Figure 1 therefore describe the same physical signal.",
     "我们采用合成信号，使频率、相位和振幅保持不变，只改变相邻两次观测的时间间隔。因此，图 1 中的两排曲线描述的是同一个物理信号。",42,107,225,11.5,15.8)
text("x(t) = sin(6πt + 0.32)                 (1)",154,243,13,"Times-Italic",ink,"center")
para("Here, time is measured in seconds. The initial phase is chosen so that the first observation is not a zero crossing. Equation (1) defines the continuous signal before any observations are taken.",
     "这里，时间以秒为单位。选取初相位时，使第一个观测点避开过零点。式 (1) 定义了采样前的连续信号。",42,277,225,11.5,15.8)
head("2.1  Reading the samples","2.1　解读采样值",42,417,13.5)
end=para("When the sampling rate is 12 Hz, the sample interval is 1/12 s. At a rate of 4 Hz, the interval becomes 1/4 s. These intervals should not be confused with the period of the original signal, which remains 1/3 s.",
     "采样率为 12 Hz 时，采样间隔为 1/12 s。采样率降至 4 Hz 时，间隔变为 1/4 s。这些间隔与原信号的周期是不同的量，原信号的周期始终为 1/3 s。",42,442,225,11.5,15.8)
end=para("The apparent frequency depends on how the observations are interpreted. A smooth curve through the data is not sufficient evidence that the original waveform has been recovered.",
     "表观频率取决于如何解释观测数据。即使能够画出一条穿过所有数据点的平滑曲线，也不足以证明原始波形已被恢复。",42,end+12,225,11.5,15.8)
assert end<704
head("3  Interpretation","3　结果解读",293,81,15)
para("Table 1 lists the sampling intervals and the number of observations per cycle. These values follow from the chosen rates and do not represent experimental estimates.",
     "表 1 列出了采样间隔以及每个周期内的观测点数。这些数值由选定的采样率直接计算得出，并非实验估计值。",293,107,225,11.5,15.8)
para("Table 1. Sampling parameters for a 3 Hz signal.","表 1　3 Hz 信号的采样参数。",293,222,225,10.6,14,"Times-Italic",muted)
for offset,vals in enumerate([("Rate","Interval","Samples / cycle"),("12 Hz","1/12 s","4"),("4 Hz","1/4 s","4/3")]):
    for j,t in enumerate(vals):
        text(t,[298,359,428][j],251+offset*22,9,"Helvetica-Bold" if not offset else "Helvetica",teal if not offset else ink)
for yy in (234,259,305):
    rule(yy,293,517,muted)
end=para("For an ideal band-limited signal, a sampling rate greater than twice its highest frequency permits exact reconstruction from an infinite sequence of uniformly spaced, noise-free samples.",
     "对于理想的带限信号，当采样率高于信号最高频率的两倍时，可以利用无限长、均匀采样且不含噪声的样本序列精确重建原信号。",293,334,225,11.5,15.8)
head("4  Limitations","4　局限性",293,486,15)
end=para("This illustration uses a single sinusoid and exact observation times. Noise, timing errors and finite recording duration may change the apparent shape of the measured signal.",
     "本例只使用了一个正弦信号，并假设观测时刻完全准确。噪声、计时误差以及有限的记录时长都可能改变测得信号的表观波形。",293,513,225,11.5,15.8)
end=para("For these reasons, the drawing is a teaching example rather than a measurement of a particular instrument.",
     "因此，这幅图仅用于教学，未反映任何特定仪器的实测结果。",293,end+12,225,11.5,15.8)
assert end<704
c.save()
(folder/"sample.json").write_text(json.dumps(translations,ensure_ascii=False,indent=2),encoding="utf-8")
