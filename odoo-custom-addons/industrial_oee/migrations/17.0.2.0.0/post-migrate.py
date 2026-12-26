def migrate(cr, version):
    """Give the active alerts of version 1 the key used by the event engine."""
    cr.execute("""
        UPDATE oee_alert SET rule_key = CASE WHEN alert_type = 'reliability' THEN 'reliability:' ELSE 'oee:' END
                                        || workcenter_id
         WHERE rule_key IS NULL AND workcenter_id IS NOT NULL
           AND id IN (SELECT MAX(id) FROM oee_alert WHERE state != 'done'
                       GROUP BY workcenter_id, alert_type = 'reliability')""")
    cr.execute("UPDATE oee_alert SET resolved_at = resolved_date WHERE resolved_at IS NULL AND resolved_date IS NOT NULL")
