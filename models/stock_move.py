# -*- coding: utf-8 -*-
from odoo import models


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _adjust_procure_method(self, picking_type_code=False):
        """Keep a manufacturing component "make to stock" instead of "make to
        order" when there is already enough on-hand quantity for it, so that
        confirming the Manufacturing Order does not spawn a child MO for a
        component that doesn't actually need to be produced right now.
        """
        res = super()._adjust_procure_method(picking_type_code=picking_type_code)
        for move in self:
            if not (move.procure_method == 'make_to_order' and move.raw_material_production_id):
                continue
            # `move.rule_id` at this point is only the MTO pull rule (Stock -> Production).
            # The rule that will actually fulfill the procurement (and possibly create a
            # child MO) is resolved the same way `stock.rule.run()` will resolve it later.
            values = move._prepare_procurement_values()
            rule = self.env['stock.rule']._get_rule(move.product_id, move.location_id, values)
            if not rule or rule.action != 'manufacture':
                continue
            required_qty = move.product_uom._compute_quantity(move.product_uom_qty, move.product_id.uom_id)
            on_hand_qty = move.product_id.with_context(location=move.location_id.id).qty_available
            if move.product_id.uom_id.compare(on_hand_qty, required_qty) >= 0:
                move.procure_method = 'make_to_stock'
        return res
