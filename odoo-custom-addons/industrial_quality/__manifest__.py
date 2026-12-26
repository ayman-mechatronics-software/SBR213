{
    'name': 'SBR213 Quality',
    'version': '17.0.1.1.0',
    'category': 'Manufacturing/Quality',
    'summary': 'Control points, inspections, non-conformities and corrective actions linked to the OEE',
    'author': 'SBR213 - Industrial Engineering & Mechatronics student project',
    'license': 'LGPL-3',
    'depends': ['industrial_eam'],
    'data': [
        'security/quality_security.xml',
        'security/ir.model.access.csv',
        'data/quality_data.xml',
        'views/quality_views.xml',
        'views/menus.xml',
    ],
    'installable': True,
}
