from odoo import _, api, fields, models


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    is_spare_part = fields.Boolean('Spare Part')


class ProductProduct(models.Model):
    _inherit = 'product.product'

    equipment_part_ids = fields.One2many('industrial.equipment.part', 'product_id', 'Used On')
    is_critical_part = fields.Boolean(compute='_compute_spare_figures', search='_search_is_critical_part')
    spare_min_qty = fields.Float('Minimum Stock', compute='_compute_spare_figures')
    spare_free_qty = fields.Float('Available Now', compute='_compute_spare_figures')
    spare_state = fields.Selection([('ok', 'Available'), ('low', 'Below Minimum'), ('out', 'Out of Stock')],
                                   compute='_compute_spare_figures', string='Stock Status')
    spare_consumed_12m = fields.Float('Used in 12 Months', compute='_compute_spare_figures')

    @api.depends_context('company', 'warehouse')
    def _compute_spare_figures(self):
        # sudo: technicians see availability without any right on the inventory application.
        products = self.sudo()
        minimum = dict(products.env['stock.warehouse.orderpoint']._read_group(
            [('product_id', 'in', self.ids), ('company_id', '=', self.env.company.id)],
            ['product_id'], ['product_min_qty:sum']))
        used = dict(products.env['industrial.work.part']._read_group(
            [('product_id', 'in', self.ids), ('state', '=', 'done'),
             ('order_id.finished_at', '>=', fields.Datetime.subtract(fields.Datetime.now(), years=1))],
            ['product_id'], ['consumed_qty:sum']))
        critical = {product.id for [product] in products.env['industrial.equipment.part']._read_group(
            [('product_id', 'in', self.ids), ('is_critical', '=', True)], ['product_id'])}
        for product, visible in zip(products, self):
            visible.spare_min_qty = minimum.get(product, 0.0)
            visible.spare_free_qty = product.free_qty
            visible.spare_consumed_12m = used.get(product, 0.0)
            visible.is_critical_part = product.id in critical
            visible.spare_state = 'out' if product.free_qty <= 0 else (
                'low' if product.free_qty < visible.spare_min_qty else 'ok')

    def _search_is_critical_part(self, operator, value):
        if operator not in ('=', '!=') or not isinstance(value, bool):
            raise NotImplementedError(_("Unsupported search."))
        lines = self.env['industrial.equipment.part'].sudo().search([('is_critical', '=', True)])
        return [('id', 'in' if (operator == '=') == value else 'not in', lines.product_id.ids)]


class IndustrialEquipmentPart(models.Model):
    """Bill of spare parts of a machine."""
    _name = 'industrial.equipment.part'
    _description = 'Equipment Spare Part'
    _order = 'is_critical desc, id'

    equipment_id = fields.Many2one('maintenance.equipment', required=True, ondelete='cascade', index=True)
    product_id = fields.Many2one('product.product', 'Spare Part', required=True, index=True,
                                 domain=[('is_spare_part', '=', True)])
    quantity = fields.Float('Installed Quantity', default=1.0)
    position = fields.Char(help="Where the part is mounted.")
    is_critical = fields.Boolean('Critical', help="The machine cannot run without this part: a shortage raises an alert.")
    spare_free_qty = fields.Float(related='product_id.spare_free_qty')
    spare_min_qty = fields.Float(related='product_id.spare_min_qty')
    spare_state = fields.Selection(related='product_id.spare_state')

    _sql_constraints = [
        ('part_unique', 'UNIQUE(equipment_id, product_id)', 'This part is already listed on the equipment.'),
        ('quantity_positive', 'CHECK(quantity > 0)', 'The installed quantity must be positive.')]


class StockWarehouse(models.Model):
    _inherit = 'stock.warehouse'

    def _get_maintenance_picking_type(self):
        """Operation type issuing spare parts to maintenance, created on first use."""
        self.ensure_one()
        warehouse = self.sudo()
        PickingType = warehouse.env['stock.picking.type']
        picking_type = PickingType.search([('warehouse_id', '=', warehouse.id), ('sequence_code', '=', 'MNT')], limit=1)
        if not picking_type:
            location = warehouse.env['stock.location'].create({
                'name': _("Maintenance Consumption"), 'usage': 'inventory',
                'company_id': warehouse.company_id.id,
                'location_id': warehouse.env.ref('stock.stock_location_locations_virtual').id})
            picking_type = PickingType.create({
                'name': _("Maintenance Parts"), 'code': 'internal', 'sequence_code': 'MNT',
                'warehouse_id': warehouse.id, 'company_id': warehouse.company_id.id,
                'default_location_src_id': warehouse.lot_stock_id.id, 'default_location_dest_id': location.id})
        return picking_type
