"""Generate the two BPMN 2.0 source files (semantic model + diagram layout).

Usage: python bpmn/build_bpmn.py      Standard library only.
"""
import xml.etree.ElementTree as ET
from pathlib import Path

NS = {
    'bpmn': 'http://www.omg.org/spec/BPMN/20100524/MODEL',
    'bpmndi': 'http://www.omg.org/spec/BPMN/20100524/DI',
    'dc': 'http://www.omg.org/spec/DD/20100524/DC',
    'di': 'http://www.omg.org/spec/DD/20100524/DI',
}
for prefix, uri in NS.items():
    ET.register_namespace(prefix, uri)
SIZES = {'task': (130, 80), 'event': (36, 36), 'gateway': (50, 50), 'data': (36, 50), 'store': (60, 50)}


def q(name):
    prefix, local = name.split(':')
    return f'{{{NS[prefix]}}}{local}'


class Diagram:
    def __init__(self, key, name):
        self.root = ET.Element(q('bpmn:definitions'), {
            'id': f'Definitions_{key}', 'targetNamespace': 'http://industrial-oee/bpmn', 'name': name})
        self.collab = ET.SubElement(self.root, q('bpmn:collaboration'), {'id': f'Collaboration_{key}'})
        self.process = ET.SubElement(self.root, q('bpmn:process'), {
            'id': f'Process_{key}', 'name': name, 'isExecutable': 'false'})
        self.laneset = ET.SubElement(self.process, q('bpmn:laneSet'), {'id': f'LaneSet_{key}'})
        diagram = ET.SubElement(self.root, q('bpmndi:BPMNDiagram'), {'id': f'Diagram_{key}', 'name': name})
        self.plane = ET.SubElement(diagram, q('bpmndi:BPMNPlane'), {
            'id': f'Plane_{key}', 'bpmnElement': f'Collaboration_{key}'})
        self.key, self.box, self.nodes, self.lanes = key, {}, {}, {}
        self.flows, self.messages = [], []

    # -- shapes ------------------------------------------------------------
    def shape(self, ref, x, y, w, h, label=None, **attrs):
        self.box[ref] = (x, y, w, h)
        shape = ET.SubElement(self.plane, q('bpmndi:BPMNShape'), {'id': f'{ref}_di', 'bpmnElement': ref, **attrs})
        ET.SubElement(shape, q('dc:Bounds'), dict(x=str(x), y=str(y), width=str(w), height=str(h)))
        if label:
            holder = ET.SubElement(shape, q('bpmndi:BPMNLabel'))
            ET.SubElement(holder, q('dc:Bounds'), dict(zip(('x', 'y', 'width', 'height'), map(str, label))))

    def pool(self, ref, name, x, y, w, h, process=False):
        attrs = {'id': ref, 'name': name}
        if process:
            attrs['processRef'] = f'Process_{self.key}'
        ET.SubElement(self.collab, q('bpmn:participant'), attrs)
        self.shape(ref, x, y, w, h, isHorizontal='true')

    def lane(self, ref, name, x, y, w, h):
        self.lanes[ref] = ET.SubElement(self.laneset, q('bpmn:lane'), {'id': ref, 'name': name})
        self.shape(ref, x, y, w, h, isHorizontal='true')

    def node(self, ref, tag, name, lane, cx, cy, definition=None, label=None, **attrs):
        """Flow node centred on (cx, cy)."""
        family = 'event' if tag.endswith('Event') else 'gateway' if tag.endswith('Gateway') else 'task'
        element = ET.SubElement(self.process, q(f'bpmn:{tag}'), {'id': ref, 'name': name, **attrs})
        if definition:
            element.set('_def', definition)
        if tag == 'boundaryEvent':
            element.set('cancelActivity', 'false')   # non-interrupting
        ET.SubElement(self.lanes[lane], q('bpmn:flowNodeRef')).text = ref
        w, h = SIZES[family]
        extra = {}
        if tag == 'exclusiveGateway':
            extra['isMarkerVisible'] = 'true'
        if tag == 'subProcess':
            extra['isExpanded'] = 'false'
        if family != 'task' and label is None and name:
            label = (cx - 60, cy + h // 2 + 4, 120, 28)
        self.shape(ref, cx - w // 2, cy - h // 2, w, h, label if family != 'task' else None, **extra)
        self.nodes[ref] = element

    def data(self, ref, name, cx, cy, store=False, label_above=False):
        if store:
            ET.SubElement(self.process, q('bpmn:dataStoreReference'), {'id': ref, 'name': name})
        else:
            ET.SubElement(self.process, q('bpmn:dataObjectReference'),
                          {'id': ref, 'name': name, 'dataObjectRef': f'{ref}_obj'})
            ET.SubElement(self.process, q('bpmn:dataObject'), {'id': f'{ref}_obj'})
        w, h = SIZES['store' if store else 'data']
        self.shape(ref, cx - w // 2, cy - h // 2, w, h, (cx - 65, cy - h // 2 - 19 if label_above else cy + h // 2 + 3, 130, 16 if label_above else 28))

    # -- edges -------------------------------------------------------------
    def port(self, ref, side):
        x, y, w, h = self.box[ref]
        return {'l': (x, y + h // 2), 'r': (x + w, y + h // 2),
                't': (x + w // 2, y), 'b': (x + w // 2, y + h)}[side]

    def edge(self, ref, points, label=None):
        edge = ET.SubElement(self.plane, q('bpmndi:BPMNEdge'), {'id': f'{ref}_di', 'bpmnElement': ref})
        for x, y in points:
            ET.SubElement(edge, q('di:waypoint'), {'x': str(x), 'y': str(y)})
        if label:
            holder = ET.SubElement(edge, q('bpmndi:BPMNLabel'))
            ET.SubElement(holder, q('dc:Bounds'), dict(zip(('x', 'y', 'width', 'height'), map(str, label))))

    def route(self, a, b, sides, via=()):
        return [self.port(a, sides[0]), *via, self.port(b, sides[1])]

    def flow(self, a, b, sides='rl', via=(), name=None, label=None):
        ref = f'Flow_{a}_{b}'
        attrs = {'id': ref, 'sourceRef': a, 'targetRef': b}
        if name:
            attrs['name'] = name
        self.flows.append((attrs, a, b))
        points = self.route(a, b, sides, via)
        if name and not label:
            (x0, y0), (x1, y1) = points[0], points[1]
            label = (x0 + 4, y0 - 18, 90, 16) if y0 == y1 else (x0 + 6, y0 + (4 if y1 > y0 else -20), 110, 16)
        self.edge(ref, points, label)

    def message(self, a, b, name, points, label):
        ref = f'Message_{a}_{b}'
        ET.SubElement(self.collab, q('bpmn:messageFlow'), {'id': ref, 'name': name, 'sourceRef': a, 'targetRef': b})
        self.edge(ref, points, label)

    def write_data(self, task, data, sides, via=()):
        ref = f'DataOut_{task}_{data}'
        assoc = ET.SubElement(self.nodes[task], q('bpmn:dataOutputAssociation'), {'id': ref})
        ET.SubElement(assoc, q('bpmn:targetRef')).text = data
        self.edge(ref, self.route(task, data, sides, via))

    def read_data(self, data, task, sides, via=()):
        ref, node = f'DataIn_{data}_{task}', self.nodes[task]
        prop = f'{task}_input'
        if node.find(q('bpmn:property')) is None:
            ET.SubElement(node, q('bpmn:property'), {'id': prop, 'name': '__targetRef_placeholder'})
        assoc = ET.SubElement(node, q('bpmn:dataInputAssociation'), {'id': ref})
        ET.SubElement(assoc, q('bpmn:sourceRef')).text = data
        ET.SubElement(assoc, q('bpmn:targetRef')).text = prop
        self.edge(ref, self.route(data, task, sides, via))

    # -- output ------------------------------------------------------------
    def save(self, path):
        for attrs, a, b in self.flows:
            ET.SubElement(self.process, q('bpmn:sequenceFlow'), attrs)
        order = ['incoming', 'outgoing', 'property', 'dataInputAssociation', 'dataOutputAssociation']
        for ref, node in self.nodes.items():
            for attrs, a, b in self.flows:
                if b == ref:
                    ET.SubElement(node, q('bpmn:incoming')).text = attrs['id']
                if a == ref:
                    ET.SubElement(node, q('bpmn:outgoing')).text = attrs['id']
            node[:] = sorted(node, key=lambda child: order.index(child.tag.split('}')[1]))
            definition = node.attrib.pop('_def', None)
            if definition:
                ET.SubElement(node, q(f'bpmn:{definition}EventDefinition'), {'id': f'{ref}_def'})
                if definition == 'timer':
                    cycle = ET.SubElement(node[-1], q('bpmn:timeCycle'))
                    cycle.text = 'R/P1D'
        ET.indent(self.root)
        ET.ElementTree(self.root).write(path, encoding='UTF-8', xml_declaration=True)
        print('written', path.name)


def diagram_a():
    d = Diagram('A', 'Order to Delivery - main operational process')
    d.pool('Customer', 'Customer', 40, 0, 1660, 50)
    d.pool('Plant', 'Manufacturing company (Odoo 17)', 40, 90, 1660, 750, process=True)
    d.lane('Sales', 'Sales', 70, 90, 1630, 210)
    d.lane('Logistics', 'Inventory', 70, 300, 1630, 190)
    d.lane('Production', 'Manufacturing and quality', 70, 490, 1630, 350)
    d.pool('Analytics', 'Industrial analytics and maintenance decision (Diagram B)', 40, 900, 1660, 60)

    d.node('Start', 'startEvent', 'Order received', 'Sales', 150, 225, 'message')
    d.node('CreateSO', 'userTask', 'Create sale order', 'Sales', 260, 225)
    d.node('ConfirmSO', 'userTask', 'Confirm sale order', 'Sales', 430, 225)
    d.node('InStock', 'exclusiveGateway', 'Finished goods in stock?', 'Sales', 600, 225, label=(630, 232, 150, 16))
    d.node('GenerateMO', 'serviceTask', 'Generate manufacturing order', 'Production', 430, 580)
    d.node('Material', 'exclusiveGateway', 'Raw material available?', 'Logistics', 580, 380, label=(520, 325, 120, 28))
    d.node('Procure', 'subProcess', 'Replenish raw material', 'Logistics', 730, 380)
    d.node('Reserve', 'serviceTask', 'Reserve components', 'Logistics', 900, 380)
    d.node('Execute', 'subProcess', 'Execute work orders', 'Production', 900, 580)
    d.node('LogTime', 'userTask', 'Log run time and machine stops', 'Production', 1060, 580)
    d.node('Inspect', 'userTask', 'Inspect parts at control points', 'Production', 1220, 580)
    d.node('Conform', 'exclusiveGateway', 'Parts conform?', 'Production', 1350, 580, label=(1290, 527, 120, 16))
    d.node('Scrap', 'userTask', 'Non-conformity: scrap or rework', 'Production', 1350, 700)
    d.node('Merge', 'exclusiveGateway', '', 'Production', 1450, 580)
    d.node('CloseMO', 'userTask', 'Close manufacturing order', 'Production', 1580, 580)
    d.node('Deliver', 'userTask', 'Validate delivery', 'Logistics', 1580, 380)
    d.node('End', 'endEvent', 'Order delivered', 'Sales', 1580, 225, 'message', label=(1602, 217, 95, 16))
    d.node('ServiceDue', 'boundaryEvent', 'Maintenance work order received', 'Production', 857, 620, 'message',
           label=(880, 637, 110, 28), attachedToRef='Execute')
    d.node('Release', 'userTask', 'Release machine for maintenance', 'Production', 730, 740)
    d.node('Released', 'endEvent', 'Machine released', 'Production', 560, 740)

    d.data('SO', 'Sale order (sale.order)', 600, 130)
    d.data('Logs', 'Time logs, quantities, defects', 1060, 745)
    d.data('Stock', 'Stock (stock.quant)', 1190, 375, store=True, label_above=True)

    d.flow('Start', 'CreateSO')
    d.flow('CreateSO', 'ConfirmSO')
    d.flow('ConfirmSO', 'InStock')
    d.flow('InStock', 'Deliver', 'rl', via=((1460, 225), (1460, 380)), name='Yes')
    d.flow('InStock', 'GenerateMO', 'bt', via=((600, 312), (430, 312)), name='No')
    d.flow('GenerateMO', 'Material', 'rl', via=((520, 580), (520, 380)))
    d.flow('Material', 'Procure', name='No')
    d.flow('Procure', 'Reserve')
    d.flow('Material', 'Reserve', 'bb', via=((580, 455), (900, 455)), name='Yes', label=(620, 438, 40, 16))
    d.flow('Reserve', 'Execute', 'rt', via=((985, 380), (985, 505), (900, 505)))
    d.flow('Execute', 'LogTime')
    d.flow('LogTime', 'Inspect')
    d.flow('Inspect', 'Conform')
    d.flow('Conform', 'Merge', name='Yes')
    d.flow('Conform', 'Scrap', 'bt', name='No')
    d.flow('Scrap', 'Merge', 'rb', via=((1450, 700),))
    d.flow('Merge', 'CloseMO')
    d.flow('CloseMO', 'Deliver', 'tb')
    d.flow('Deliver', 'End', 'tb')
    d.flow('ServiceDue', 'Release', 'br', via=((857, 740),))
    d.flow('Release', 'Released', 'lr')

    d.write_data('ConfirmSO', 'SO', 'tl', via=((430, 130),))
    d.write_data('LogTime', 'Logs', 'bt')
    d.write_data('Scrap', 'Logs', 'br', via=((1350, 770), (1110, 770), (1110, 745)))
    d.read_data('Stock', 'Reserve', 'lr', via=((1000, 375), (1000, 380)))
    d.write_data('CloseMO', 'Stock', 'tb', via=((1580, 510), (1190, 510)))

    d.message('Customer', 'Start', 'Purchase order', [(150, 50), (150, 207)], (158, 62, 100, 16))
    d.message('End', 'Customer', 'Goods and delivery slip', [(1580, 207), (1580, 50)], (1588, 58, 100, 28))
    d.message('LogTime', 'Analytics', 'Production events, breakdowns, readings', [(1110, 620), (1110, 660), (1150, 660), (1150, 900)],
              (1158, 865, 230, 16))
    d.message('Analytics', 'ServiceDue', 'Maintenance work order', [(820, 900), (820, 620), (839, 620)], (828, 870, 150, 16))
    return d


def diagram_b():
    d = Diagram('B', 'Industrial analytics and maintenance decision')
    d.pool('Operations', 'Order to Delivery (Diagram A)', 40, 40, 2130, 60)
    d.pool('Decision', 'Industrial analytics and maintenance (custom modules)', 40, 150, 2130, 930, process=True)
    d.lane('Engine', 'Analytics engine (automatic)', 70, 150, 2100, 420)
    d.lane('Engineer', 'Plant managers', 70, 570, 2100, 180)
    d.lane('Maintenance', 'Maintenance team', 70, 750, 2100, 180)
    d.lane('Stores', 'Spare parts store', 70, 930, 2100, 150)

    d.node('Daily', 'startEvent', 'Every day', 'Engine', 150, 230, 'timer')
    d.node('Request', 'userTask', 'Run analysis from Odoo', 'Engineer', 280, 660)
    d.node('Manual', 'startEvent', 'Analysis needed', 'Engineer', 155, 660)
    d.node('Begin', 'exclusiveGateway', '', 'Engine', 280, 230)
    d.node('Collect', 'serviceTask', 'Collect production data', 'Engine', 400, 230)
    d.node('Compute', 'serviceTask', 'Compute A, P, Q and OEE per shift', 'Engine', 580, 230)
    d.node('Reliability', 'serviceTask', 'Compute reliability, failure risk and trends', 'Engine', 760, 230)
    d.node('Split', 'parallelGateway', '', 'Engine', 890, 230)
    d.node('LowOEE', 'exclusiveGateway', 'Rolling OEE < threshold?', 'Engine', 1000, 230, label=(940, 172, 120, 28))
    d.node('Due', 'exclusiveGateway', 'Preventive service due?', 'Engine', 1000, 460, label=(940, 400, 120, 28))
    d.node('OeeAlert', 'serviceTask', 'Raise OEE alert on dominant loss', 'Engine', 1160, 230)
    d.node('PmAlert', 'serviceTask', 'Raise preventive alert', 'Engine', 1160, 460)
    d.node('Cause', 'exclusiveGateway', 'Dominant loss?', 'Engine', 1300, 230, label=(1240, 180, 105, 16))
    d.node('Join', 'exclusiveGateway', '', 'Engine', 1300, 460)
    d.node('Event', 'startEvent', 'Breakdown or condition plan triggered', 'Engine', 1300, 540, 'message', label=(1170, 526, 108, 28))
    d.node('CreateWO', 'serviceTask', 'Open work order', 'Engine', 1470, 460)
    d.node('OkOee', 'endEvent', 'OEE accepted', 'Engine', 1000, 340)
    d.node('OkPm', 'endEvent', 'No service due', 'Engine', 1000, 540, label=(1022, 532, 100, 16))
    d.node('Review', 'userTask', 'Review control center and recommendations', 'Engineer', 890, 660)
    d.node('Reviewed', 'endEvent', 'Priorities set', 'Engineer', 1040, 660)
    d.node('FixProcess', 'userTask', 'Correct process settings', 'Engineer', 1660, 660)
    d.node('Plan', 'userTask', 'Plan order, reserve spare parts', 'Maintenance', 1470, 840)
    d.node('Parts', 'exclusiveGateway', 'Parts available?', 'Maintenance', 1610, 840, label=(1550, 790, 120, 16))
    d.node('Buy', 'subProcess', 'Replenish spare parts', 'Stores', 1610, 1010)
    d.node('Ready', 'exclusiveGateway', '', 'Maintenance', 1720, 840)
    d.node('Repair', 'userTask', 'Repair, test and record the cause', 'Maintenance', 1850, 840)
    d.node('CloseWO', 'userTask', 'Close order: parts, time, restart', 'Maintenance', 2030, 840)
    d.node('Resolve', 'serviceTask', 'Resolve alert, recalculate OEE', 'Engine', 2080, 460)
    d.node('Done', 'endEvent', 'Alert resolved', 'Engine', 2080, 340, label=(2020, 288, 120, 16))

    d.data('Records', 'OEE records (oee.record)', 670, 360)
    d.data('Alert', 'Alert (oee.alert)', 1160, 345)
    d.data('WO', 'Work order', 1300, 660, label_above=True)
    d.data('SpareStock', 'Stock (stock.quant)', 1850, 1000, store=True)

    d.flow('Daily', 'Begin')
    d.flow('Manual', 'Request')
    d.flow('Request', 'Begin', 'tb')
    d.flow('Begin', 'Collect')
    d.flow('Collect', 'Compute')
    d.flow('Compute', 'Reliability')
    d.flow('Reliability', 'Split')
    d.flow('Split', 'LowOEE')
    d.flow('Split', 'Due', 'bl', via=((890, 460),))
    d.flow('Split', 'Review', 'bt')
    d.flow('LowOEE', 'OeeAlert', name='Yes')
    d.flow('LowOEE', 'OkOee', 'bt', name='No', label=(975, 262, 22, 16))
    d.flow('Due', 'PmAlert', name='Yes')
    d.flow('Due', 'OkPm', 'bt', name='No', label=(975, 490, 22, 16))
    d.flow('OeeAlert', 'Cause')
    d.flow('Cause', 'Join', 'bt', name='Availability or performance', label=(1210, 290, 84, 28))
    d.flow('Cause', 'FixProcess', 'rt', via=((1660, 230),), name='Quality', label=(1400, 212, 60, 16))
    d.flow('PmAlert', 'Join')
    d.flow('Event', 'Join', 'tb')
    d.flow('Join', 'CreateWO')
    d.flow('CreateWO', 'Plan', 'bt')
    d.flow('Plan', 'Parts')
    d.flow('Parts', 'Ready', name='Yes')
    d.flow('Parts', 'Buy', 'bt', name='No')
    d.flow('Buy', 'Ready', 'rb', via=((1720, 1010),))
    d.flow('Ready', 'Repair')
    d.flow('Repair', 'CloseWO')
    d.flow('CloseWO', 'Resolve', 'tb', via=((2030, 540), (2080, 540)))
    d.flow('FixProcess', 'Resolve', 'rl', via=((1960, 660), (1960, 460)))
    d.flow('Resolve', 'Done', 'tb')
    d.flow('Review', 'Reviewed')

    d.write_data('Compute', 'Records', 'bl', via=((580, 360),))
    d.read_data('Records', 'Review', 'rt', via=((860, 360), (860, 600), (890, 600)))
    d.write_data('OeeAlert', 'Alert', 'bt')
    d.write_data('CreateWO', 'WO', 'br', via=((1470, 600), (1390, 600), (1390, 660)))
    d.read_data('WO', 'Plan', 'bl', via=((1300, 840),))
    d.write_data('CloseWO', 'SpareStock', 'br', via=((2030, 1000),))

    d.message('Operations', 'Collect', 'Production events', [(400, 100), (400, 190)], (408, 115, 120, 16))
    d.message('Operations', 'Event', 'Breakdown report, sensor value', [(1370, 100), (1370, 540), (1318, 540)], (1190, 115, 175, 16))
    d.message('CreateWO', 'Operations', 'Maintenance work order', [(1510, 420), (1510, 100)], (1518, 115, 150, 16))
    return d


if __name__ == '__main__':
    folder = Path(__file__).resolve().parent
    diagram_a().save(folder / 'A_order_to_delivery.bpmn')
    diagram_b().save(folder / 'B_oee_maintenance_decision.bpmn')
