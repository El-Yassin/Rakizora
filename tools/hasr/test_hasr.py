#!/usr/bin/env python3
"""Self-test for hasr.py on a synthetic drawing (no real project data).
Run: python3 tools/hasr/test_hasr.py   (needs ezdxf, shapely, openpyxl)"""
import json, os, subprocess, sys, tempfile
import ezdxf

here = os.path.dirname(os.path.abspath(__file__))
tmp = tempfile.mkdtemp(prefix='hasr_')
d = ezdxf.new('R2010'); m = d.modelspace()
for n in ('HASR-WALL', 'HASR-PLAN', 'HASR-OPEN'): d.layers.add(n)
def rect(x, y, w, h, layer):
    m.add_lwpolyline([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], close=True, dxfattribs={'layer': layer})
rect(0, 0, 20, 10, 'HASR-WALL'); m.add_text('الواجهة الأمامية', dxfattribs={'layer': 'HASR-WALL', 'height': .4}).set_placement((1, 8))
rect(20, 0, 5, 12, 'HASR-WALL')                                   # unnamed piece touching it
for i in range(4): rect(2 + 4 * i, 4, 1.5, 1.2, 'HASR-OPEN')      # 4 windows
rect(9, 0, 2, 2.5, 'HASR-OPEN'); m.add_text('باب', dxfattribs={'layer': 'HASR-OPEN', 'height': .3}).set_placement((9.2, 1))
w = m.add_lwpolyline([(30, 0), (40, 0), (40, 6), (30, 6)], close=True, dxfattribs={'layer': 'HASR-WALL'})
m.add_text('الواجهة الجانبية', dxfattribs={'layer': 'HASR-WALL', 'height': .4}).set_placement((31, 4))
m.add_hatch(color=1).paths.add_polyline_path([(32, 1), (34, 1), (34, 2.1), (32, 2.1)])  # SOLID -> opening 2.2
rect(0, -60, 40, 25, 'HASR-PLAN'); m.add_text('السور ارتفاع 250 سم وجهين بوابة 4', dxfattribs={'layer': 'HASR-PLAN', 'height': 1}).set_placement((2, -50))
m.add_linear_dim(base=(10, -2), p1=(0, 0), p2=(20, 0)).render()
src = os.path.join(tmp, 'synth.dxf'); d.saveas(src)

def run(*extra):
    r = subprocess.run([sys.executable, os.path.join(here, 'hasr.py'), src, '--out', tmp, *extra], capture_output=True, text=True)
    print(r.stdout); assert r.returncode == 0, r.stderr
    return json.load(open(os.path.join(tmp, 'synth_report.json'), encoding='utf-8'))

ok = 0
rep = run('--target', '1000')
exp = {'الواجهة الأمامية': 260 - (4 * 1.8 + 5), 'الواجهة الجانبية': 60 - 2.2, 'السور': (130 - 4) * 2.5 * 2}
for k, v in exp.items():
    assert abs(rep['elements'][k]['net'] - v) < 1e-6, (k, rep['elements'][k], v); ok += 1
assert abs(rep['total'] - sum(exp.values())) < 1e-6; ok += 1
assert rep['match'] and abs(rep['hatch_total'] - rep['total']) < 1e-3; ok += 1
assert rep['dims_restyled'] == 1; ok += 1
rep = run('--target', '1000', '--adjust', 'السور')
assert abs(rep['total'] - 1000) < 0.005 and rep['adjusted']['name'] == 'السور'; ok += 1
d2 = ezdxf.readfile(os.path.join(tmp, 'synth_hasr.dxf'))
assert d2.header['$DWGCODEPAGE'] == 'ANSI_1256'; ok += 1
assert any('c178' in t.text for t in d2.modelspace().query('MTEXT')); ok += 1
print(f'hasr self-test: {ok} checks passed ({tmp})')
