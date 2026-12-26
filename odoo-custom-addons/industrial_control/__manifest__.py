{
    'name': 'SBR213 Control Center',
    'version': '17.0.1.1.0',
    'category': 'Manufacturing/Manufacturing',
    'summary': 'Management dashboards, reliability analysis, failure prediction and explained recommendations',
    'author': 'SBR213 - Industrial Engineering & Mechatronics student project',
    'license': 'LGPL-3',
    'depends': ['industrial_quality'],
    'data': [
        'security/control_security.xml',
        'security/ir.model.access.csv',
        'data/ir_cron_data.xml',
        'views/analysis_views.xml',
        'views/menus.xml',
    ],
    'assets': {
        'web.assets_backend': ['industrial_control/static/src/**/*'],
    },
    'installable': True,
}
