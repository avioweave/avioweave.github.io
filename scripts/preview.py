#!/usr/bin/env python3
"""Make img/social-preview.jpg (1280 x 640, for the repo's GitHub social preview) and
img/social-preview-640.jpg (README banner and og:image) from the thumbnails in img/.

    python3 scripts/preview.py    # needs Pillow; run after scripts/update.py
"""
import json
import os

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS = ['/System/Library/Fonts/Supplemental/Arial Bold.ttf', '/Library/Fonts/Arial Bold.ttf',
         '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf']


def font(size):
    for f in FONTS:
        if os.path.exists(f):
            return ImageFont.truetype(f, size)
    return ImageFont.load_default(size)


def main():
    data = json.load(open(os.path.join(ROOT, 'repos.json'), encoding='utf-8'))
    thumbs = [os.path.join(ROOT, r['image']) for r in data['repos'] if r.get('image')]
    W, H, TOP, PAD = 1280, 640, 150, 8
    cols = 5
    rows = max(1, -(-len(thumbs) // cols))
    cw = (W - PAD * (cols + 1)) // cols
    ch = cw // 2
    while TOP + rows * (ch + PAD) + PAD > H:  # shrink to fit when the family grows
        cw -= 10
        ch = cw // 2
    im = Image.new('RGB', (W, H), (0, 9, 34))
    d = ImageDraw.Draw(im)
    icon = os.path.join(ROOT, 'brand', 'icon-192.png')
    tx = 40
    if os.path.exists(icon):
        with Image.open(icon) as ic:
            im.paste(ic.convert('RGB').resize((112, 112), Image.LANCZOS), (40, 22))
        tx = 172
    d.text((tx, 28), 'AvioWeave', font=font(72), fill=(232, 236, 242))
    d.text((tx + 4, 112), f'{len(thumbs)} small open-source pieces for flight simulation in the browser',
           font=font(26), fill=(154, 166, 182))
    x0 = (W - (cols * cw + (cols - 1) * PAD)) // 2
    for i, t in enumerate(thumbs):
        r, c = divmod(i, cols)
        with Image.open(t) as th:
            im.paste(th.convert('RGB').resize((cw, ch), Image.LANCZOS), (x0 + c * (cw + PAD), TOP + PAD + r * (ch + PAD)))
    im.save(os.path.join(ROOT, 'img', 'social-preview.jpg'), 'JPEG', quality=85, optimize=True, progressive=True)
    im.resize((640, 320), Image.LANCZOS).save(os.path.join(ROOT, 'img', 'social-preview-640.jpg'), 'JPEG',
                                              quality=85, optimize=True, progressive=True)
    print('img/social-preview.jpg, img/social-preview-640.jpg')


if __name__ == '__main__':
    main()
