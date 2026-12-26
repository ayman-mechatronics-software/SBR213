{
    'name': 'SBR213 Plant View',
    'version': '17.0.1.1.0',
    'category': 'Manufacturing/Manufacturing',
    'summary': 'Plant view of the machine states, what-if estimate and gateway for machine readings',
    'author': 'SBR213 - Industrial Engineering & Mechatronics student project',
    'license': 'LGPL-3',
    'depends': ['industrial_control'],
    'data': ['security/twin_security.xml', 'views/twin_views.xml'],
    'assets': {'web.assets_backend': ['industrial_twin/static/src/**/*']},
    'installable': True,
}
