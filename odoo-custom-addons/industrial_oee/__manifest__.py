# -*- coding: utf-8 -*-
{
    'name': 'SBR213 Performance (OEE)',
    'version': '17.0.2.1.1',
    'summary': 'OEE/TRS engine, loss analysis, MTBF/MTTR and automatic maintenance alerts',
    'description': """
Computes the real OEE (Availability x Performance x Quality) of each work center
from standard Odoo work orders, productivity logs, calendars and scrap orders,
derives MTBF, MTTR and a reliability-based preventive interval, and turns
under-performance into maintenance requests.
    """,
    'category': 'Manufacturing/Manufacturing',
    'author': 'SBR213 - Industrial Engineering & Mechatronics student project',
    'license': 'LGPL-3',
    'depends': ['sale_management', 'sale_stock', 'sale_mrp', 'stock', 'mrp', 'maintenance'],
    'data': [
        'security/oee_security.xml',
        'security/ir.model.access.csv',
        'data/productivity_loss_data.xml',
        'data/ir_sequence_data.xml',
        'data/ir_cron_data.xml',
        'data/signup_data.xml',
        'views/industrial_line_views.xml',
        'views/oee_record_views.xml',
        'views/oee_alert_views.xml',
        'views/mrp_workcenter_views.xml',
        'views/mrp_routing_views.xml',
        'views/maintenance_views.xml',
        'wizard/oee_compute_wizard_views.xml',
        'wizard/oee_validation_views.xml',
        'wizard/oee_stop_wizard_views.xml',
        'wizard/oee_demo_wizard_views.xml',
        'views/menus.xml',
    ],
    'demo': ['demo/demo.xml'],
    'assets': {
        'web.assets_backend': [
            'industrial_oee/static/src/design/design.scss',
            'industrial_oee/static/src/design/theme.js',
            'industrial_oee/static/src/design/components.js',
            'industrial_oee/static/src/design/components.xml',
            'industrial_oee/static/src/dashboard/oee_dashboard.js',
            'industrial_oee/static/src/dashboard/oee_dashboard.xml',
            'industrial_oee/static/src/dashboard/oee_dashboard.scss',
        ],
    },
    'installable': True,
    'application': True,
}
