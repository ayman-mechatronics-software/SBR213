# Executed by "odoo-bin shell" (see create_demo_database.ps1).
import os
import time

from odoo import SUPERUSER_ID

tz = os.environ.get('OEE_DEMO_TZ', 'Europe/Paris')
env.ref('base.user_admin').tz = tz
env = env(user=SUPERUSER_ID, context={'tz': tz, 'lang': 'en_US'})
started = time.time()
env['industrial.plant.demo']._load()
env.cr.commit()
print('SCENARIO LOADED:', env['mrp.production'].search_count([]), 'manufacturing orders,',
      env['industrial.work.order'].search_count([]), 'work orders,', env['oee.record'].search_count([]), 'OEE records in',
      round(time.time() - started), 's')
