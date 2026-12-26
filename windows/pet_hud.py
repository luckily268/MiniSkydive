"""Pet-only overlays. Both surfaces follow the native window's physical rect."""
import ctypes as ct
from functools import lru_cache
import math
import time

from PIL import Image, ImageDraw

if __package__:
    from .pet_bubbles import font, monitor_area
else:
    from pet_bubbles import font, monitor_area

MINT = "#91EFDB"
AMBER = "#FFD699"
INK = "#FAFBFF"
RED = "#FFADAE"


def place(rect, area, voice, task, gap):
    l, t, r, b = rect
    x, y, end, bottom = area
    w, h = voice
    tw, th = task
    center = (l + r) // 2
    ear = (r-l) // 5
    clamp = lambda n, low, high: max(low, min(n, high))
    right = center + ear + w <= end or center - x < end - center
    vx = clamp(center + ear if right else center-ear-w, x, end-w)
    vy = clamp(t + (b-t)//5 - h//2, y, bottom-h)
    tx = clamp(center-tw//2, x, end-tw)
    # The renderer leaves transparent space above the ears.
    crown = t + round((b-t)*.10)
    ty = min(crown, vy if h else crown) - th - gap
    if ty < y:
        ty = b + gap if b + gap + th <= bottom else y
        if ty == y and h:
            vy = clamp(max(vy, ty+th+gap), y, bottom-h)
    return (vx, vy), (tx, ty)


def caption(text, face, width):
    # Wrap backwards so that the newest words remain visible during dictation.
    rest = " ".join(text[-180:].split())
    rows = []
    for _ in range(2):
        if not rest:
            break
        lo, hi = 1, len(rest)
        while lo < hi:
            mid = (lo+hi+1)//2
            if face.getlength(rest[-mid:]) <= width:
                lo = mid
            else:
                hi = mid-1
        rows.insert(0, rest[-lo:])
        rest = rest[:-lo]
    if rest:
        while rows[0] and face.getlength("…" + rows[0]) > width:
            rows[0] = rows[0][1:]
        rows[0] = "…" + rows[0]
    if len(rows) == 2:
        line = "".join(rows)
        def cost(i):
            a, b = line[:i], line[i:]
            if b[0] in "，。？！、：；,.!?)]）”" or a[-1] in "（[“(":
                return math.inf
            left, right = face.getlength(a), face.getlength(b)
            if max(left, right) > width:
                return math.inf
            penalty = 0 if a[-1] in "，。？！、：；,.!? " else width * .52
            if a[-1].isascii() and b[0].isascii() and a[-1].isalnum() and b[0].isalnum():
                penalty += width
            return abs(left-right) + penalty
        split = min(range(1, len(line)), key=cost)
        if math.isfinite(cost(split)):
            rows = [line[:split].rstrip(), line[split:].lstrip()]
    return rows


@lru_cache(maxsize=32)
def glass_base(w, h, radius):
    # Cache the antialiased rim and translucent fill, never the live waveform.
    W, H = w*3, h*3
    frame = Image.new("RGBA", (W, H))
    pen = ImageDraw.Draw(frame)
    pen.rounded_rectangle((0, 3, W-1, H-1), radius*3, (51, 78, 111, 60))
    box = (1, 0, W-2, H-5)
    layer = Image.new("RGBA", frame.size)
    mask = Image.new("L", frame.size)
    ImageDraw.Draw(mask).rounded_rectangle(box, radius*3, 255)
    fill = ImageDraw.Draw(layer)
    for y in range(H):
        t = y/H
        alpha = round(215 + 12*t)
        fill.line((0,y,W,y), (round(36-17*t), round(40-17*t), round(52-20*t), alpha))
    frame.paste(layer, mask=mask)
    pen.rounded_rectangle(box, radius*3, outline=(255,255,255,86), width=3)
    return frame.resize((w,h), Image.Resampling.LANCZOS)


def glass(w,h,radius):
    frame = glass_base(w,h,radius).copy()
    return frame, ImageDraw.Draw(frame)


class Panel:
    def __init__(self, owner, action):
        import tkinter as tk
        if __package__:
            from .layered import Surface
        else:
            from layered import Surface
        win = self.win = tk.Toplevel(owner.root)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.geometry("1x1+0+0")
        self.surface = Surface(win)
        self.hover = False
        self.visible = False
        self.last = None
        self.width = 1
        user = ct.WinDLL("user32")
        hwnd = self.surface.hwnd
        user.SetWindowLongW(hwnd, -20, user.GetWindowLongW(hwnd, -20) | 0x08000080)
        user.SetWindowDisplayAffinity(hwnd, 0x11)
        win.bind("<Enter>", lambda e: setattr(self, "hover", True))
        win.bind("<Leave>", lambda e: setattr(self, "hover", False))
        win.bind("<ButtonRelease-1>", lambda e: action(e.x/self.width))
        win.bind("<Button-3>", lambda e: owner.open_panel())

    def show(self, frame, pos):
        if self.visible and self.last and self.last[0] is frame and self.last[1] == pos:
            return
        if not self.visible:
            self.win.deiconify()
            self.win.update_idletasks()
            self.visible = True
        self.width = frame.width
        self.surface.show(frame, *pos)
        self.last = frame, pos

    def hide(self):
        if self.visible:
            self.win.withdraw()
            self.last = None
            self.visible = self.hover = False


class PetHUD:
    def __init__(self, owner):
        self.owner = owner
        self.voice = self.task = None
        self.text = ""
        self.until = self.result_until = self.progress = 0
        self.result = ""
        self.last = time.monotonic()
        self.task_id = None
        self.controls = False
        self.width = 0
        self.caption_key = None
        self.rows = []

    def hide(self):
        for panel in (self.voice, self.task):
            if panel:
                panel.hide()
        self.text = self.result = ""
        self.rows = []
        self.caption_key = None
        self.progress = self.width = 0

    def transcript(self, text, final):
        self.text = text[-180:]
        self.until = time.monotonic() + (2 if final else 6)

    def finish(self, outcome):
        self.result = outcome
        self.result_until = time.monotonic() + (2 if outcome == "completed" else 5)

    def control(self, x):
        v = self.owner
        if self.controls and v.chat.active and self.task_id == v.chat.active.task and not v.plan.get("code"):
            if x >= 2/3:
                v.stop()
                return
            if x >= 1/3 and self.task_id and v.task_control:
                v.task_control("task.pause", {"task_id": self.task_id, "paused": not v.task_paused})
                return
        v.layout("任务")

    def wave_frame(self, now, dt):
        v = self.owner
        p = v.p
        face = font(p(14))
        if now >= self.until or not v.live:
            self.text = ""
        key = (self.text, v.scale)
        if self.caption_key != key:
            self.caption_key = key
            self.rows = caption(self.text, face, p(182)) if self.text else []
            self.target = p(58) + (math.ceil(max(map(face.getlength, self.rows))) + p(10) if self.rows else 0)
        rows = self.rows
        target = self.target
        self.width = self.width or p(58)
        self.width += (target - self.width) * (1 - math.exp(-dt*25))
        if abs(self.width-target) < 1:
            self.width = target
        height = p(58 if len(rows)>1 else 34)
        frame, pen = glass(max(target, round(self.width)), height, p(15))
        mid = height//2
        env = v.wave.envelope
        for i in range(7):
            level = env.sample(i/6) if now-env.last < .3 else 0
            amplitude = p(2 + 8*level + .8*math.sin(now*5+i))
            x = p(14+5*i)
            pen.rounded_rectangle((x-p(1),mid-amplitude,x+p(1),mid+amplitude),p(1), MINT)
        for i, line in enumerate(rows):
            pen.text((p(53), mid + p(21)*(i-(len(rows)-1)/2)), line, INK, font=face, anchor="lm")
        if self.width < target:
            # Reveal the newest words as the caption expands, without scaling the type.
            clip = round(self.width)
            short, _ = glass(clip, height, p(15))
            short.paste(frame.crop((0,0,p(48),height)), (0,0))
            if clip > p(61):
                short.paste(frame.crop((target-clip+p(50),0,target-p(10),height)), (p(50),0))
            frame = short
        k = self.progress
        scale = .65 + .35*(1-(1-k)**3) + .045*math.sin(k*math.pi)
        if k < 1:
            frame = frame.resize((round(frame.width*scale),round(height*scale)), Image.Resampling.LANCZOS)
            frame.putalpha(frame.getchannel("A").point(lambda a: round(a*k)))
        return frame

    def task_state(self, now):
        v = self.owner
        plan = v.plan
        self.task_id = v.chat.active.task if v.chat.active else None
        self.controls = False
        if not v.chat.active:
            if not self.result or now >= self.result_until:
                return None
            if self.result == "completed":
                return "已完成", MINT, 1
            if self.result in ("paused", "max_steps"):
                return "已暂停 · 查看任务", AMBER, 0, "pause"
            if self.result in ("cancelled", "stopped", "superseded"):
                return "已停止", INK, 0
            return "执行失败 · 查看详情", RED, 0
        self.result = ""
        if plan.get("code"):
            return "等待授权 · 查看请求", AMBER, 0
        if self.task and self.task.hover and self.task_id:
            self.controls = True
            return ("补充" if plan.get("task_id") else "详情") + ("|继续|" if v.task_paused else "|暂停|") + "停止", INK, -1
        if v.task_paused or v.hearing:
            return "等待补充" if v.hearing else "已暂停", AMBER, 0, "pause"
        steps = plan.get("steps") or []
        done = min(len(steps), max(0, plan.get("completed", 0)))
        if done < len(steps):
            return steps[done], INK, done/len(steps), "progress", f"{done+1}/{len(steps)}"
        return (plan.get("status") or v.chat.phase or "思考中") + "."*(1+int(now*3)%3), INK, None

    @staticmethod
    @lru_cache(maxsize=12)
    def task_frame(scale, text, color, fraction, symbol="", counter=""):
        # Render at double resolution for smooth type, icon strokes and corners.
        def p(n):
            return round(n * scale * 2)

        face = font(p(14))
        small = font(p(12))
        controls = fraction == -1
        progress = symbol == "progress"
        paused = symbol == "pause"
        text = text.splitlines()[0][:80] if text else ""
        icon = fraction == 1 or paused or progress
        pad = p(16)
        leading = p(23) if icon else 0
        trailing = p(13) + math.ceil(small.getlength(counter)) if counter else 0
        fixed = 2*pad + leading + trailing
        # Keep the hit area stable when hover reveals the three actions.
        limit = p(236)
        while len(text)>1 and face.getlength(text)>limit-fixed:
            text = text[:-2].rstrip()+"…"
        width = fixed + math.ceil(face.getlength(text))
        w = limit if controls else width + width%2
        h = p(38)
        frame, pen = glass(w, h, h//2)
        mid = h//2-1
        if controls:
            for i, label in enumerate(text.split("|")):
                pen.text(((i+.5)*w/3,mid), label, RED if i==2 else INK, font=face, anchor="mm")
                if i:
                    pen.line((i*w/3, h*.34, i*w/3, h*.66), (92,98,110,225), max(1,p(.6)))
        else:
            x = pad+p(7)
            r = p(7)
            box = (x-r,mid-r,x+r,mid+r)
            if fraction == 1:
                pen.ellipse(box, MINT)
                pen.line([(x-p(3.5),mid),(x-p(1),mid+p(2.5)),(x+p(4),mid-p(2.5))],
                         "#143832", max(2,p(1.7)),joint="curve")
            elif paused:
                for dx in (-2.6,2.6):
                    px = x+p(dx)
                    pen.rounded_rectangle((px-p(1.2),mid-p(5),px+p(1.2),mid+p(5)),p(1),AMBER)
            elif progress:
                pen.ellipse(box,outline="#697281",width=p(2))
                if fraction:
                    pen.arc(box,-90,-90+360*fraction,MINT,width=p(2))
                pen.text((w-pad,mid),counter,"#CFD6E2",font=small,anchor="rm")
            pen.text((pad+leading,mid),text,INK if icon else color,font=face,anchor="lm")
        return frame.resize((w//2,h//2),Image.Resampling.LANCZOS)

    def tick(self, rect, now):
        v = self.owner
        dt = max(0, min(.05, now-self.last))
        self.last = now
        if not rect:
            self.hide()
            return rect
        self.progress = max(0,min(1,self.progress + (1 if v.live else -1)*dt/.18))
        wave = self.wave_frame(now,dt) if self.progress else None
        status = self.task_state(now)
        bar = self.task_frame(v.scale,*status) if status else None
        if wave or bar:
            vp,tp = place(rect, monitor_area(tuple(rect)), wave.size if wave else (0,0),
                          bar.size if bar else (0,0), v.p(6))
        if wave:
            if not self.voice:
                self.voice = Panel(v,lambda x:v.close_wave())
            self.voice.show(wave,vp)
        elif self.voice:
            self.voice.hide()
            self.width = 0
        if bar:
            if not self.task:
                self.task = Panel(v,self.control)
            self.task.show(bar,tp)
            l,t,r,b = rect
            return l,min(t,tp[1]),r,max(b,tp[1]+bar.height)
        if self.task:
            self.task.hide()
        return rect
