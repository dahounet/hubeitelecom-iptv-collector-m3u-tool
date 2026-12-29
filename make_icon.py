# -*- coding: utf-8 -*-
"""生成程序图标 app.ico（本地绘制，无外部依赖）。
主题：深蓝科技风 + 电视/播放 + 信号波纹，呼应 IPTV 频道采集。
"""
import os
from PIL import Image, ImageDraw, ImageFilter

SUPER = 4          # 超采样倍数
S = 512 * SUPER    # 画布边长（先大后缩，边缘平滑）

def hexc(h, a=255):
    h = h.lstrip('#')
    return tuple(int(h[i:i+2], 16) for i in (0, 2, 4)) + (a,)

def rounded_mask(size, radius):
    m = Image.new('L', (size, size), 0)
    d = ImageDraw.Draw(m)
    d.rounded_rectangle([0, 0, size-1, size-1], radius=radius, fill=255)
    return m

def main():
    img = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # ---- 背景：深蓝圆角方形 + 斜向渐变 ----
    pad = int(0.03 * S)
    radius = int(0.22 * S)
    top = hexc('#1b3a6b')
    bottom = hexc('#0d1b34')
    inner = S - 2*pad
    grad = Image.new('RGBA', (inner, inner), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    for y in range(inner):
        t = y / max(1, inner-1)
        c = tuple(int(top[i]*(1-t) + bottom[i]*t) for i in range(4))
        gd.line([(0, y), (inner, y)], fill=c)
    mask = rounded_mask(inner, radius)
    img.paste(grad, (pad, pad), mask)

    # 高光：左上柔和光晕
    glow = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    gl = ImageDraw.Draw(glow)
    gl.ellipse([int(0.05*S), int(-0.15*S), int(0.85*S), int(0.6*S)], fill=hexc('#5b8cff', 46))
    glow = glow.filter(ImageFilter.GaussianBlur(int(0.08*S)))
    img = Image.alpha_composite(img, glow)
    d = ImageDraw.Draw(img)

    # 内描边
    d.rounded_rectangle([pad, pad, S-pad-1, S-pad-1], radius=radius,
                        outline=hexc('#7ba3ff', 150), width=max(1, int(0.008*S)))

    # ---- 主体：电视/屏幕轮廓 ----
    tl, tr = int(0.16*S), int(0.20*S)
    br, bb = int(0.84*S), int(0.66*S)
    screen_r = int(0.06*S)
    d.rounded_rectangle([tl, tr, br, bb], radius=screen_r,
                        fill=hexc('#0a1428', 235), outline=hexc('#8fb4ff', 255),
                        width=max(1, int(0.018*S)))

    # 屏幕内：播放三角（青绿 -> 呼应 success 色）
    cx, cy = (tl+br)//2, (tr+bb)//2
    tri_w = int(0.20*S)
    tri_h = int(0.23*S)
    p1 = (cx - int(tri_w*0.28), cy - tri_h//2)
    p2 = (cx - int(tri_w*0.28), cy + tri_h//2)
    p3 = (cx + int(tri_w*0.62), cy)
    d.polygon([p1, p2, p3], fill=hexc('#2dd4a7', 255))

    # ---- 底部：频道列表三条线 ----
    ly0 = int(0.74*S)
    line_h = max(1, int(0.026*S))
    gap = int(0.085*S)
    for i, w in enumerate((0.40, 0.32, 0.24)):
        y = ly0 + i*gap
        x0 = int(0.16*S)
        x1 = x0 + int(w*S)
        col = hexc('#5b8cff', 255) if i == 0 else hexc('#7ba3ff', 210-i*40)
        d.rounded_rectangle([x0, y, x1, y+line_h], radius=line_h//2, fill=col)
    # 右侧信号点
    for i in range(3):
        x = int((0.70 + i*0.06)*S)
        d.ellipse([x, ly0+gap, x+line_h*2, ly0+gap+line_h*2], fill=hexc('#2dd4a7', 220-i*50))

    # 缩放抗锯齿
    img = img.resize((512, 512), Image.LANCZOS)

    out_dir = os.path.dirname(os.path.abspath(__file__))
    png_path = os.path.join(out_dir, 'app_icon.png')
    img.save(png_path)

    ico_path = os.path.join(out_dir, 'app.ico')
    sizes = [(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)]
    img.save(ico_path, format='ICO', sizes=sizes)
    print('PNG:', png_path)
    print('ICO:', ico_path)
    print('ICO sizes:', sizes)

if __name__ == '__main__':
    main()
