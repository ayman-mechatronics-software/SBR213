from datetime import timedelta

from psycopg2 import IntegrityError

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

MAX_READINGS = 500


class IndustrialGateway(models.AbstractModel):
    """Entry point of machine data, called through the standard Odoo external API.

    The acquisition side (PLC, MQTT broker, simulator) stays outside the ERP: it
    only needs an Odoo user with the gateway role and its API key.
    """
    _name = 'industrial.gateway'
    _description = 'Machine Data Gateway'

    @api.model
    def push_readings(self, readings, source='gateway'):
        """readings: [{'code': point code, 'value': number, 'date': 'YYYY-MM-DD HH:MM:SS' in UTC, optional}]

        Each reading is accepted or refused on its own; a repeated reading (same
        point, same date) is counted as a duplicate, so a gateway may safely retry.
        """
        if not self.env.user.has_group('industrial_twin.group_gateway'):
            raise AccessError(_("This user has no gateway role."))
        if source not in ('gateway', 'simulation'):
            raise UserError(_("Unknown source: %s", source))
        if not isinstance(readings, list) or len(readings) > MAX_READINGS:
            raise UserError(_("Send a list of at most %d readings.", MAX_READINGS))
        return self.sudo()._store(readings, source)

    @api.model
    def _store(self, readings, source):
        points = {point.code: point for point in self.env['industrial.measurement.point'].search(
            [('company_id', 'in', (False, self.env.company.id))])}
        Reading = self.env['industrial.reading'].with_context(skip_evaluation=True)
        accepted, duplicates, rejected, changed = 0, 0, [], self.env['industrial.measurement.point']
        for item in readings:
            code = item.get('code') if isinstance(item, dict) else None
            try:
                if code not in points:
                    raise ValidationError(_("unknown measurement point"))
                value = float(item['value'])
                if value != value:
                    raise ValueError
                date = fields.Datetime.to_datetime(item.get('date')) or fields.Datetime.now().replace(microsecond=0)
                if Reading.search_count([('point_id', '=', points[code].id), ('date', '=', date)], limit=1):
                    duplicates += 1
                    continue
                with self.env.cr.savepoint():
                    Reading.create({'point_id': points[code].id, 'value': value, 'date': date, 'source': source}).flush_recordset()
            except IntegrityError:
                duplicates += 1
            except (KeyError, TypeError, ValueError):
                rejected.append({'code': code, 'reason': _("invalid value or date")})
            except ValidationError as error:
                rejected.append({'code': code, 'reason': str(error)})
            else:
                accepted += 1
                changed |= points[code]
        changed._evaluate()
        return {'accepted': accepted, 'duplicates': duplicates, 'rejected': rejected}
