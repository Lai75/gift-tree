"""第 3 步: 压成网页贴图。python pack.py <渲染目录> <网页目录>"""
import sys
from PIL import Image
src, dst = sys.argv[1:3]
def save(im, n, q): im.save(f'{dst}/{n}.webp', quality=q, method=6)
lit = lambda p: Image.merge('RGB', [Image.open(f'{src}/{p}{i}.png').convert('L') for i in range(3)])
save(Image.open(src + '/base.png'), 'city', 88); l = lit('lit'); save(l.resize((l.width // 2, l.height // 2), Image.LANCZOS), 'city-lit', 82)
save(Image.open(src + '/near.png'), 'near', 86); save(lit('nlit'), 'near-lit', 80); save(Image.open(src + '/wet.png').convert('L'), 'near-wet', 75)
