"""Validate the .bpmn files and draw them as SVG from their own diagram layout.

The script only reads the BPMN files, so the SVG shows exactly what they contain.
Exit code 1 if a rule is broken. Standard library only.
"""
import sys
import textwrap
import xml.etree.ElementTree as ET
from collections import defaultdict
from html import escape
from pathlib import Path

B = '{http://www.omg.org/spec/BPMN/20100524/MODEL}'
BDI = '{http://www.omg.org/spec/BPMN/20100524/DI}'
DC = '{http://www.omg.org/spec/DD/20100524/DC}'
DI = '{http://www.omg.org/spec/DD/20100524/DI}'
TASKS = {'task', 'userTask', 'serviceTask', 'subProcess'}
EVENTS = {'startEvent', 'endEvent', 'boundaryEvent'}
GATEWAYS = {'exclusiveGateway', 'parallelGateway'}


def local(element):
    return element.tag.split('}')[1]


def validate(root):
    errors = []
    ids = [e.get('id') for e in root.iter() if e.get('id')]
    errors += [f'duplicate id {i}' for i in set(ids) if ids.count(i) > 1]
    elements = {e.get('id'): e for e in root.iter() if e.get('id') and e.tag.startswith(B)}
    process = root.find(f'{B}process')
    nodes = {e.get('id'): e for e in process if local(e) in TASKS | EVENTS | GATEWAYS}
    flows = process.findall(f'{B}sequenceFlow')
    out, into = defaultdict(list), defaultdict(list)
    for flow in flows:
        a, b = flow.get('sourceRef'), flow.get('targetRef')
        if a not in nodes or b not in nodes:
            errors.append(f'{flow.get("id")}: unknown source or target')
        out[a].append(flow)
        into[b].append(flow)
    for ref, node in nodes.items():
        kind = local(node)
        if kind == 'startEvent' and (into[ref] or not out[ref]):
            errors.append(f'{ref}: a start event needs outgoing flows only')
        elif kind == 'endEvent' and (out[ref] or not into[ref]):
            errors.append(f'{ref}: an end event needs incoming flows only')
        elif kind == 'boundaryEvent' and (node.get('attachedToRef') not in nodes or into[ref] or not out[ref]):
            errors.append(f'{ref}: a boundary event must be attached and have outgoing flows only')
        elif kind not in EVENTS and not (into[ref] and out[ref]):
            errors.append(f'{ref}: not connected on both sides')
        if kind in TASKS and len(out[ref]) > 1:
            errors.append(f'{ref}: implicit split, use a gateway')
        if kind == 'exclusiveGateway' and len(out[ref]) > 1:
            if not node.get('name') or any(not f.get('name') for f in out[ref]):
                errors.append(f'{ref}: a decision needs a question and named branches')
        declared = [e.text for e in node.findall(f'{B}incoming')], [e.text for e in node.findall(f'{B}outgoing')]
        if declared != ([f.get('id') for f in into[ref]], [f.get('id') for f in out[ref]]):
            errors.append(f'{ref}: incoming/outgoing lists do not match the flows')
    # Reachability from the start events, and to the end events
    for kind, links, end in (('startEvent', out, 'targetRef'), ('endEvent', into, 'sourceRef')):
        kinds = {kind, 'boundaryEvent'} if kind == 'startEvent' else {kind}
        seen, stack = set(), [r for r, n in nodes.items() if local(n) in kinds]
        while stack:
            ref = stack.pop()
            if ref not in seen:
                seen.add(ref)
                stack += [f.get(end) for f in links[ref]]
        errors += [f'{r}: no path with a {kind}' for r in set(nodes) - seen]
    # Lanes: each node in exactly one
    members = [e.text for e in root.iter(f'{B}flowNodeRef')]
    if sorted(members) != sorted(nodes):
        errors.append('lanes do not contain every node exactly once')
    # Message flows must link two different pools
    white = next(p.get('id') for p in root.iter(f'{B}participant') if p.get('processRef'))
    pool_of = lambda ref: white if ref in nodes else ref
    for message in root.iter(f'{B}messageFlow'):
        a, b = message.get('sourceRef'), message.get('targetRef')
        if a not in elements or b not in elements or pool_of(a) == pool_of(b):
            errors.append(f'{message.get("id")}: a message flow must link two pools')
    # Diagram layout: one shape or edge per element, inside its lane
    drawn = {e.get('bpmnElement') for e in root.iter() if e.tag in (f'{BDI}BPMNShape', f'{BDI}BPMNEdge')}
    expected = {i for i, e in elements.items() if local(e) in TASKS | EVENTS | GATEWAYS | {
        'participant', 'lane', 'sequenceFlow', 'messageFlow', 'dataObjectReference', 'dataStoreReference',
        'dataInputAssociation', 'dataOutputAssociation'}}
    errors += [f'{r}: missing or orphan drawing' for r in expected ^ drawn]
    boxes = {s.get('bpmnElement'): [float(s.find(f'{DC}Bounds').get(k)) for k in ('x', 'y', 'width', 'height')]
             for s in root.iter(f'{BDI}BPMNShape')}
    for lane in root.iter(f'{B}lane'):
        X, Y, W, H = boxes[lane.get('id')]
        for ref in (e.text for e in lane.findall(f'{B}flowNodeRef')):
            x, y, w, h = boxes[ref]
            if not (X <= x and Y <= y and x + w <= X + W and y + h <= Y + H):
                errors.append(f'{ref}: drawn outside its lane')
    shapes = [(r, boxes[r]) for r in boxes if r in nodes or local(elements[r]).startswith('data')]
    for i, (r1, (x, y, w, h)) in enumerate(shapes):
        for r2, (x2, y2, w2, h2) in shapes[i + 1:]:
            if r1 == elements[r2].get('attachedToRef') or r2 == elements[r1].get('attachedToRef'):
                continue
            if x < x2 + w2 and x2 < x + w and y < y2 + h2 and y2 < y + h:
                errors.append(f'{r1} and {r2} overlap')
    decisions = sum(local(n) == 'exclusiveGateway' and len(out[r]) > 1 for r, n in nodes.items())
    return errors, f'{len(nodes)} nodes, {len(flows)} sequence flows, {decisions} decisions, ' \
                   f'{len(list(root.iter(f"{B}messageFlow")))} message flows'


def text(content, x, y, width, size=12, anchor='middle', middle=False, extra=''):
    lines = textwrap.wrap(content, max(int(width / (size * 0.54)), 4))
    top = y - (len(lines) - 1) * size * 0.6 + size * 0.35 if middle else y + size
    return ''.join(f'<text x="{x}" y="{top + i * size * 1.2:.1f}" font-size="{size}" text-anchor="{anchor}" {extra}>'
                   f'{escape(line)}</text>' for i, line in enumerate(lines))


def render(root, path):
    elements = {e.get('id'): e for e in root.iter() if e.get('id') and e.tag.startswith(B)}
    back, front, right, bottom = [], [], 0, 0
    for shape in root.iter(f'{BDI}BPMNShape'):
        e = elements[shape.get('bpmnElement')]
        kind, name = local(e), e.get('name') or ''
        x, y, w, h = (float(shape.find(f'{DC}Bounds').get(k)) for k in ('x', 'y', 'width', 'height'))
        cx, cy = x + w / 2, y + h / 2
        right, bottom = max(right, x + w), max(bottom, y + h)
        if kind in ('participant', 'lane'):
            black_box = kind == 'participant' and not e.get('processRef')
            back.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{"#eef2f7" if black_box else "#fff"}" stroke="#444" stroke-width="1.3"/>')
            if black_box:
                back.append(text(name, cx, cy, w, 14, middle=True, extra='font-weight="600"'))
            else:
                back.append(f'<path d="M{x + 30} {y}v{h}" stroke="#444" stroke-width="1"/>')
                back.append(f'<g transform="rotate(-90 {x + 15} {cy})">{text(name, x + 15, cy, h * 1.3, 13, middle=True, extra=chr(102) + "ont-weight=" + chr(34) + "600" + chr(34))}</g>')
            continue
        if kind in TASKS:
            service = kind == 'serviceTask'
            front.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="9" fill="{"#e3effc" if service else "#fff"}" stroke="#1f3a5f" stroke-width="1.6"/>')
            front.append(text(name, cx, cy + (4 if kind != 'subProcess' else -4), w - 12, 12, middle=True))
            if service:
                front.append(f'<circle cx="{x + 13}" cy="{y + 12}" r="4.5" fill="none" stroke="#1f3a5f" stroke-width="3" stroke-dasharray="2 1.5"/>')
            elif kind == 'userTask':
                front.append(f'<circle cx="{x + 13}" cy="{y + 9}" r="3" fill="none" stroke="#1f3a5f"/><path d="M{x + 7} {y + 19}q0 -6 6 -6t6 6z" fill="none" stroke="#1f3a5f"/>')
            else:
                front.append(f'<rect x="{cx - 7}" y="{y + h - 15}" width="14" height="14" fill="#fff" stroke="#1f3a5f"/><path d="M{cx - 4} {y + h - 8}h8M{cx} {y + h - 12}v8" stroke="#1f3a5f"/>')
        elif kind in EVENTS:
            width = 3.5 if kind == 'endEvent' else 1.6
            front.append(f'<circle cx="{cx}" cy="{cy}" r="{w / 2}" fill="#fff" stroke="#1f3a5f" stroke-width="{width}"/>')
            if kind == 'boundaryEvent':
                front[-1] = front[-1].replace('/>', ' stroke-dasharray="5 3"/>')
                front.append(f'<circle cx="{cx}" cy="{cy}" r="{w / 2 - 3.5}" fill="none" stroke="#1f3a5f" stroke-width="1.3" stroke-dasharray="5 3"/>')
            if e.find(f'{B}messageEventDefinition') is not None:
                fill, line = ('#1f3a5f', '#fff') if kind == 'endEvent' else ('#fff', '#1f3a5f')
                front.append(f'<rect x="{cx - 9}" y="{cy - 6}" width="18" height="12" fill="{fill}" stroke="#1f3a5f"/><path d="M{cx - 9} {cy - 6}l9 7l9 -7" fill="none" stroke="{line}"/>')
            if e.find(f'{B}timerEventDefinition') is not None:
                front.append(f'<circle cx="{cx}" cy="{cy}" r="10" fill="none" stroke="#1f3a5f"/><path d="M{cx} {cy - 7}v7l5 2" fill="none" stroke="#1f3a5f"/>')
        elif kind in GATEWAYS:
            front.append(f'<path d="M{cx} {y}L{x + w} {cy}L{cx} {y + h}L{x} {cy}Z" fill="#fff6dd" stroke="#1f3a5f" stroke-width="1.6"/>')
            mark = 'M-7 -7L7 7M7 -7L-7 7' if kind == 'exclusiveGateway' else 'M0 -11V11M-11 0H11'
            front.append(f'<path transform="translate({cx} {cy})" d="{mark}" stroke="#1f3a5f" stroke-width="3"/>')
        elif kind == 'dataObjectReference':
            front.append(f'<path d="M{x} {y}h{w - 10}l10 10v{h - 10}h{-w}zM{x + w - 10} {y}v10h10" fill="#fff" stroke="#555" stroke-width="1.3"/>')
        elif kind == 'dataStoreReference':
            front.append(f'<path d="M{x} {y + 7}v{h - 14}a{w / 2} 7 0 0 0 {w} 0v{14 - h}a{w / 2} 7 0 0 0 {-w} 0a{w / 2} 7 0 0 0 {w} 0" fill="#fff" stroke="#555" stroke-width="1.3"/>')
        label = shape.find(f'{BDI}BPMNLabel/{DC}Bounds')
        if label is not None and name:
            lx, ly, lw = (float(label.get(k)) for k in ('x', 'y', 'width'))
            front.append(text(name, lx + lw / 2, ly, lw + 10, 11, extra='class="halo"'))
    lines = []
    for edge in root.iter(f'{BDI}BPMNEdge'):
        e = elements[edge.get('bpmnElement')]
        points = ' '.join(f'{p.get("x")},{p.get("y")}' for p in edge.findall(f'{DI}waypoint'))
        style = {'sequenceFlow': 'stroke="#1f3a5f" stroke-width="1.5" marker-end="url(#seq)"',
                 'messageFlow': 'stroke="#b3541e" stroke-width="1.5" stroke-dasharray="8 5" marker-start="url(#dot)" marker-end="url(#msg)"',
                 }.get(local(e), 'stroke="#666" stroke-width="1.2" stroke-dasharray="2 4" marker-end="url(#ass)"')
        lines.append(f'<polyline points="{points}" fill="none" {style}/>')
        label = edge.find(f'{BDI}BPMNLabel/{DC}Bounds')
        if label is not None and e.get('name'):
            lx, ly, lw = (float(label.get(k)) for k in ('x', 'y', 'width'))
            front.append(text(e.get('name'), lx, ly, lw + 10, 11, 'start', extra='class="halo" font-style="italic"'))
    W, H = right + 40, bottom + 40
    path.write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:.0f} {H:.0f}" width="{W:.0f}" height="{H:.0f}" '
        'font-family="Segoe UI, Arial, sans-serif" fill="#1b1b1b"><defs>'
        '<marker id="seq" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="#1f3a5f"/></marker>'
        '<marker id="msg" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path d="M0 0L10 5L0 10z" fill="#fff" stroke="#b3541e"/></marker>'
        '<marker id="dot" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="6" markerHeight="6"><circle cx="5" cy="5" r="4" fill="#fff" stroke="#b3541e"/></marker>'
        '<marker id="ass" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path d="M0 0L10 5L0 10" fill="none" stroke="#666"/></marker>'
        '<style>.halo{paint-order:stroke;stroke:#fff;stroke-width:4px;stroke-linejoin:round}</style></defs>'
        f'<rect width="100%" height="100%" fill="#fff"/>{"".join(back)}{"".join(lines)}{"".join(front)}</svg>',
        encoding='utf-8')


if __name__ == '__main__':
    failed = False
    for source in sorted(Path(__file__).resolve().parent.glob('*.bpmn')):
        tree = ET.parse(source).getroot()
        problems, summary = validate(tree)
        render(tree, source.with_suffix('.svg'))
        print(f'{source.name}: {"INVALID" if problems else "valid"} ({summary})')
        for problem in problems:
            print('  -', problem)
        failed |= bool(problems)
    sys.exit(failed)
