#!/usr/bin/env python3
"""把「浮城」的场景原图做成编辑器用的背景包 standalone/desk-scenes.json。

    python3 tools/build_scenes.py <场景文件夹>

场景文件夹里要有 hall.webp、hall-d.webp 这样成对的图（带 -d 的是昼）。
每处场景出两张图：
- scene：铺在最底下的整张背景，宽 2560。
- glass：窗里透出来的样子。背景压暗、糊开、染成玻璃色以后存成一张很小的图，
  浏览器只要把它放大铺进窗里，不用实时模糊，慢电脑也不费力。
更新器只认几种文本和 PNG，所以图片以 base64 收在一个 JSON 里，由 web_assets.py 取出来给页面。
"""
import base64
import io
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

SCENES = ('hall', 'city', 'port', 'gate', 'rain')
ROOT = Path(__file__).resolve().parent.parent
# 窗的底色和浓度：夜里是烟灰，白天是白瓷
TINT = {'night': ((17, 20, 24), .74), 'day': ((246, 250, 253), .70)}


def webp(image, **options):
    out = io.BytesIO()
    image.save(out, 'WEBP', method=6, **options)
    return base64.b64encode(out.getvalue()).decode('ascii')


def grade(pixels, mode):
    """和 desk-shell.css 里 #desk-world::after 那层压暗保持一致，窗里透出来的才和窗外接得上。"""
    y = np.linspace(0, 1, pixels.shape[0])[:, None, None]
    if mode == 'night':
        dark = np.interp(y, [0, .26, .70, 1], [.56, .22, .22, .50])
        return pixels * (1 - dark) + np.array([7, 9, 12]) * dark
    light = np.interp(y, [0, .22, .70, 1], [.30, 0, 0, .22])
    return pixels * (1 - light) + np.array([238, 245, 250]) * light


def glass(image, mode):
    small = np.asarray(image.resize((480, 270), Image.LANCZOS), dtype=float)
    small = grade(small, mode)
    soft = Image.fromarray(small.clip(0, 255).astype('uint8')).filter(ImageFilter.GaussianBlur(11))
    soft = np.asarray(soft, dtype=float)
    luma = soft @ np.array([.299, .587, .114])
    soft = luma[..., None] + (soft - luma[..., None]) * 1.45
    color, amount = TINT[mode]
    mixed = soft * (1 - amount) + np.array(color) * amount
    # 八位颜色在大片渐变上会一档一档的，撒一点噪点把台阶打散
    noise = np.random.default_rng(7).uniform(-.5, .5, mixed.shape[:2])[..., None]
    return Image.fromarray((mixed + noise).round().clip(0, 255).astype('uint8')).resize((320, 180), Image.LANCZOS)


def main():
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if not source or not source.is_dir():
        sys.exit(__doc__)
    pack = {}
    for name in SCENES:
        for mode, suffix in (('night', ''), ('day', '-d')):
            image = Image.open(source / f'{name}{suffix}.webp').convert('RGB')
            wide = image.resize((2560, round(image.height * 2560 / image.width)), Image.LANCZOS)
            pack[f'{name}-{mode}'] = {'scene': webp(wide, quality=80), 'glass': webp(glass(image, mode), quality=97)}
    out = ROOT / 'standalone' / 'desk-scenes.json'
    out.write_text(json.dumps(pack, separators=(',', ':')), encoding='utf-8')
    print(out, round(out.stat().st_size / 1024), 'KB')


if __name__ == '__main__':
    main()
