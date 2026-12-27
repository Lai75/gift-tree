"""把渲染结果压成网页用的贴图: python pack.py <渲染目录> <网页目录>"""
import sys
from PIL import Image
src, dst = sys.argv[1:3]
Image.open(src + '/base.png').save(dst + '/city.webp', quality=88, method=6)
lit = Image.merge('RGB', [Image.open(f'{src}/lit{i}.png').convert('L') for i in range(3)])
lit.resize((lit.width // 2, lit.height // 2), Image.LANCZOS).save(dst + '/city-lit.webp', quality=82, method=6)
