# Executed by "odoo-bin shell" (see create_demo_database.ps1).
import os

tz = os.environ.get('OEE_DEMO_TZ', 'Europe/Paris')
admin = env.ref('base.user_admin')
admin.tz = tz
env = env(user=admin.id, context={'tz': tz})
env['oee.demo.loader']._load()
env.cr.commit()
print('SCENARIO LOADED:', env['oee.record'].search_count([]), 'OEE records,', env['oee.alert'].search_count([]), 'alerts')
