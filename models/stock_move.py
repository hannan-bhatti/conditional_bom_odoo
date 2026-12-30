# -*- coding: utf-8 -*-
from collections import defaultdict

from odoo import models
from odoo.fields import Domain


class StockMove(models.Model):
    _inherit = 'stock.move'

    def _adjust_procure_method(self, picking_type_code=False):
        """Keep a manufacturing component "make to stock" instead of "make to
        order" when there is already enough free stock for it, so that
        confirming the Manufacturing Order does not spawn a child MO for a
        component that doesn't actually need to be produced right now.

        Free stock is what is on hand, minus what is reserved for other moves,
        minus what other confirmed moves will take but have not reserved yet.
        """
        res = super()._adjust_procure_method(picking_type_code=picking_type_code)
        components = self.filtered(
            lambda m: m.procure_method == 'make_to_order' and m.raw_material_production_id
        )
        if not components:
            return res
        # {product: [(location, quantity)]}, completed below with the moves of `self` that
        # are left to take from stock: orders confirmed together must share the same stock.
        promised = components._get_promised_stock(ignored_moves=self)
        for move in self:
            if move.state in ('done', 'cancel'):
                continue
            product = move.product_id
            required_qty = move.product_uom._compute_quantity(move.product_uom_qty, product.uom_id)
            # This method also runs on confirmed moves whose demand was edited: what the move
            # itself has reserved is not free, but it is available to that move.
            reserved_qty = move.product_uom._compute_quantity(move.quantity, product.uom_id)
            if move in components and move._is_component_manufactured():
                promised_qty = sum(
                    qty for location, qty in promised[product]
                    if location._child_of(move.location_id) or move.location_id._child_of(location)
                )
                free_qty = product.with_context(location=move.location_id.id).free_qty
                if product.uom_id.compare(free_qty + reserved_qty - promised_qty, required_qty) >= 0:
                    move.procure_method = 'make_to_stock'
            if move.procure_method == 'make_to_stock':
                promised[product].append((move.location_id, max(required_qty - reserved_qty, 0.0)))
        return res

    def _is_component_manufactured(self):
        """Whether the procurement of this "make to order" component would create a child MO."""
        self.ensure_one()
        # `rule_id` at this point is only the MTO pull rule (Stock -> Production).
        # The rule that will actually fulfill the procurement (and possibly create a
        # child MO) is resolved the same way `stock.rule.run()` will resolve it later.
        values = self._prepare_procurement_values()
        rule = self.env['stock.rule']._get_rule(self.product_id, self.location_id, values)
        return rule.action == 'manufacture'

    def _get_promised_stock(self, ignored_moves):
        """Return what other confirmed moves will take from the stock of the products of
        `self` without having reserved it yet, as `{product: [(location, quantity)]}`.
        The quantities are in the unit of measure of the product.
        """
        # A "make to order" move is served by its own child MO or receipt. It only takes from
        # stock once those are done, and its state is then "confirmed" if it is not reserved.
        domain = Domain([
            ('id', 'not in', ignored_moves.ids),
            ('product_id', 'in', self.product_id.ids),
        ]) & (
            Domain('state', '=', 'confirmed')
            | Domain([('state', '=', 'partially_available'), ('procure_method', '=', 'make_to_stock')])
        ) & (
            Domain('location_id', 'child_of', self.location_id.ids)
            | Domain('location_id', 'parent_of', self.location_id.ids)
        )
        promised = defaultdict(list)
        for product, location, uom, demand, reserved in self.env['stock.move']._read_group(
            domain,
            ['product_id', 'location_id', 'product_uom'],
            ['product_uom_qty:sum', 'quantity:sum'],
        ):
            promised[product].append((location, uom._compute_quantity(demand - reserved, product.uom_id)))
        return promised
