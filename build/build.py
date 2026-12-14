# Rebuild public/index.html and the beta page from build/page.html + build/mnfont.py
import pathlib
R=pathlib.Path(__file__).resolve().parent.parent
t=(R/'build/page.html').read_text(encoding='utf-8')
py=(R/'build/mnfont.py').read_text(encoding='utf-8')
assert '</script' not in py.lower()
main=t.replace('__PYSRC__',py).replace('__BETA__','false')
beta=t.replace('__PYSRC__',py).replace('__BETA__','true')
beta=beta.replace('<meta charset="utf-8">\n','<meta charset="utf-8">\n<meta name="robots" content="noindex, nofollow">\n',1)
(R/'public/index.html').write_text(main,encoding='utf-8')
(R/'public/beta-4d8df18f/index.html').write_text(beta,encoding='utf-8')
