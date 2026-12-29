from xml.sax.saxutils import escape
from pathlib import Path

parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="1900" height="1390" viewBox="0 0 1900 1390">', '<rect width="1900" height="1390" fill="white"/>']

def line(x1, y1, x2, y2):
    parts.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#334155" stroke-width="2"/>')

def label(x, y, value, size=22, underline=False):
    decoration = ' text-decoration="underline"' if underline else ''
    parts.append(f'<text x="{x}" y="{y}" text-anchor="middle" dominant-baseline="middle" font-family="Arial, sans-serif" font-size="{size}" fill="#172033"{decoration}>{escape(value)}</text>')

def entity(x, y, name, attrs, side='left'):
    ax = 245 if side == 'left' else 1670
    offsets = {3: [-70, 0, 70], 4: [-90, -30, 30, 90]}[len(attrs)]
    for (attr, key), dy in zip(attrs, offsets):
        ay = y + dy
        line(ax + (160 if side == 'left' else -160), ay, x + (-90 if side == 'left' else 90), y)
        parts.append(f'<ellipse cx="{ax}" cy="{ay}" rx="160" ry="25" fill="#f0f9ff" stroke="#334155" stroke-width="2"/>')
        label(ax, ay, attr, 20, key)
    parts.append(f'<rect x="{x-90}" y="{y-30}" width="180" height="60" fill="#dbeafe" stroke="#334155" stroke-width="2"/>')
    label(x, y, name, 22)

def diamond(x, y, name):
    parts.append(f'<polygon points="{x},{y-46} {x+90},{y} {x},{y+46} {x-90},{y}" fill="#fef3c7" stroke="#334155" stroke-width="2"/>')
    label(x, y, name, 18)

def vertical(y1, y2, rel_y, name, top_card, bottom_card, top_total, bottom_total):
    for dx in ([-4, 4] if top_total else [0]):
        line(650+dx, y1+30, 650+dx, rel_y-46+abs(dx)*46/90)
    for dx in ([-4, 4] if bottom_total else [0]):
        line(650+dx, rel_y+46-abs(dx)*46/90, 650+dx, y2-30)
    diamond(650, rel_y, name)
    label(712, (y1+30+rel_y-46)/2, top_card, 18)
    label(712, (rel_y+46+y2-30)/2, bottom_card, 18)

label(950, 34, 'Bengaluru EV charging — Chen ER diagram', 29)
vertical(180, 500, 340, 'Contains', '1', 'M', False, True)
vertical(500, 820, 660, 'Assigned to', '1', 'M', False, True)
vertical(820, 1140, 980, 'Produces', '1', '1', False, True)
for dy in [-4, 4]:
    line(740, 820+dy, 940+abs(dy)*90/46, 820+dy)
line(1120, 820, 1310, 820)
diamond(1030, 820, 'Makes')
label(835, 797, 'M', 18)
label(1215, 797, '1', 18)
entity(650, 180, 'Station', [('station_id', True), ('name', False), ('locality', False), ('address', False)])
entity(650, 500, 'ChargingPoint', [('point_id', True), ('connector_type', False), ('power_kw', False), ('operational_status', False)])
entity(650, 820, 'Reservation', [('reservation_id', True), ('slot_start', False), ('status', False)])
entity(650, 1140, 'ChargingSession', [('session_id', True), ('start_time', False), ('end_time', False), ('energy_kwh', False)])
entity(1400, 820, 'EVUser', [('user_id', True), ('full_name', False), ('email', False)], 'right')
label(950, 1300, '1 = one · M = many · Double lines = total participation · Underlined attributes = primary keys', 20)
parts.append('</svg>')
Path(__file__).with_name('chen_er.svg').write_text('\n'.join(parts), encoding='utf-8')
