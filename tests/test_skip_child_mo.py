from odoo import Command
from odoo.tests import Form, tagged

from odoo.addons.base.tests.common import BaseCommon


@tagged('post_install', '-at_install')
class TestSkipChildMO(BaseCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.warehouse = cls.env['stock.warehouse'].search([('company_id', '=', cls.env.company.id)], limit=1)
        cls.stock_location = cls.warehouse.lot_stock_id
        cls.uom_kg = cls.env.ref('uom.product_uom_kgm')
        cls.uom_gram = cls.env.ref('uom.product_uom_gram')
        route_mto = cls.warehouse.mto_pull_id.route_id
        route_mto.active = True
        route_manufacture = cls.warehouse.manufacture_pull_id.route_id

        cls.raw_foil, cls.cut_foil, cls.printed_foil = cls.env['product.product'].create([
            {'name': 'Raw foil', 'is_storable': True, 'uom_id': cls.uom_kg.id},
            {
                'name': 'Cut foil',
                'is_storable': True,
                'uom_id': cls.uom_kg.id,
                'route_ids': [Command.set((route_mto + route_manufacture).ids)],
            },
            {'name': 'Printed foil', 'is_storable': True, 'uom_id': cls.uom_kg.id},
        ])
        cls.env['mrp.bom'].create([
            {
                'product_tmpl_id': product.product_tmpl_id.id,
                'product_uom_id': cls.uom_kg.id,
                'product_qty': 1.0,
                'bom_line_ids': [Command.create({
                    'product_id': component.id,
                    'product_qty': 1.0,
                    'product_uom_id': cls.uom_kg.id,
                })],
            }
            for product, component in ((cls.cut_foil, cls.raw_foil), (cls.printed_foil, cls.cut_foil))
        ])

    @classmethod
    def get_default_groups(cls):
        return super().get_default_groups() + cls.env.ref('mrp.group_mrp_manager') + cls.env.ref('stock.group_stock_manager')

    @classmethod
    def _set_stock(cls, quantity, location=None):
        cls.env['stock.quant']._update_available_quantity(cls.cut_foil, location or cls.stock_location, quantity)

    @classmethod
    def _create_job(cls, quantity):
        form = Form(cls.env['mrp.production'])
        form.product_id = cls.printed_foil
        form.product_qty = quantity
        return form.save()

    def _child_jobs(self):
        return self.env['mrp.production'].search([('product_id', '=', self.cut_foil.id)])

    def assertUsesStock(self, job):
        self.assertEqual(job.move_raw_ids.procure_method, 'make_to_stock')
        self.assertFalse(job.move_raw_ids.move_orig_ids)

    def assertHasChildJob(self, job, quantity):
        self.assertEqual(job.move_raw_ids.procure_method, 'make_to_order')
        self.assertEqual(sum(job.move_raw_ids.move_orig_ids.production_id.mapped('product_qty')), quantity)

    def test_enough_stock(self):
        self._set_stock(100)
        job = self._create_job(100)
        job.action_confirm()
        self.assertUsesStock(job)
        self.assertFalse(self._child_jobs())
        self.assertEqual(job.move_raw_ids.quantity, 100)

    def test_one_unit_short(self):
        self._set_stock(99)
        job = self._create_job(100)
        job.action_confirm()
        self.assertHasChildJob(job, 100)

    def test_two_jobs_one_after_the_other(self):
        self._set_stock(100)
        first, second = self._create_job(100), self._create_job(100)
        first.action_confirm()
        second.action_confirm()
        self.assertUsesStock(first)
        self.assertHasChildJob(second, 100)

    def test_two_jobs_sharing_enough_stock(self):
        self._set_stock(200)
        first, second = self._create_job(100), self._create_job(100)
        first.action_confirm()
        second.action_confirm()
        self.assertUsesStock(first)
        self.assertUsesStock(second)

    def test_two_jobs_first_not_reserved(self):
        """ Stock promised to a confirmed job counts as taken before it is reserved. """
        self.warehouse.manu_type_id.reservation_method = 'manual'
        self._set_stock(100)
        first, second = self._create_job(100), self._create_job(100)
        first.action_confirm()
        self.assertEqual(first.move_raw_ids.quantity, 0)
        second.action_confirm()
        self.assertUsesStock(first)
        self.assertHasChildJob(second, 100)

    def test_two_jobs_confirmed_together(self):
        self._set_stock(150)
        jobs = self._create_job(100) + self._create_job(100)
        jobs.action_confirm()
        self.assertUsesStock(jobs[0])
        self.assertHasChildJob(jobs[1], 100)

    def test_job_waiting_for_its_child_leaves_stock_free(self):
        """ A job served by its own child job does not use up the stock. """
        self.warehouse.manu_type_id.reservation_method = 'manual'
        self._set_stock(60)
        first, second = self._create_job(100), self._create_job(60)
        first.action_confirm()
        second.action_confirm()
        self.assertHasChildJob(first, 100)
        self.assertUsesStock(second)

    def test_cancelled_job_gives_stock_back(self):
        self._set_stock(100)
        first, second = self._create_job(100), self._create_job(100)
        first.action_confirm()
        first.action_cancel()
        second.action_confirm()
        self.assertUsesStock(second)

    def test_unreserved_delivery_counts(self):
        self.warehouse.out_type_id.reservation_method = 'manual'
        self._set_stock(100)
        delivery = self.env['stock.picking'].create({
            'picking_type_id': self.warehouse.out_type_id.id,
            'location_id': self.stock_location.id,
            'location_dest_id': self.env.ref('stock.stock_location_customers').id,
            'move_ids': [Command.create({
                'product_id': self.cut_foil.id,
                'product_uom_qty': 1000,
                'product_uom': self.uom_gram.id,
                'location_id': self.stock_location.id,
                'location_dest_id': self.env.ref('stock.stock_location_customers').id,
            })],
        })
        delivery.action_confirm()
        self.assertEqual(delivery.move_ids.quantity, 0)
        fits, too_much = self._create_job(99), self._create_job(1)
        fits.action_confirm()
        too_much.action_confirm()
        self.assertUsesStock(fits)
        self.assertHasChildJob(too_much, 1)

    def test_stock_in_a_shelf(self):
        shelf = self.env['stock.location'].create({'name': 'Foil shelf', 'location_id': self.stock_location.id})
        self._set_stock(100, shelf)
        first, second = self._create_job(100), self._create_job(100)
        first.action_confirm()
        second.action_confirm()
        self.assertUsesStock(first)
        self.assertHasChildJob(second, 100)

    def test_edit_confirmed_job_keeps_own_stock(self):
        """ The check runs again when a confirmed job's quantity is edited: the
        stock this job already holds must still count as available to it. """
        self._set_stock(150)
        job = self._create_job(100)
        job.action_confirm()
        for quantity in (130, 90):
            job.move_raw_ids.product_uom_qty = quantity
            self.assertUsesStock(job)
            self.assertEqual(job.move_raw_ids.quantity, quantity)
        self.assertFalse(self._child_jobs())

    def test_edit_confirmed_job_above_stock(self):
        self._set_stock(100)
        job = self._create_job(100)
        job.action_confirm()
        job.move_raw_ids.product_uom_qty = 130
        self.assertHasChildJob(job, 30)
        self.assertEqual(job.move_raw_ids.quantity, 100)

    def test_component_in_grams(self):
        self.printed_foil.bom_ids.bom_line_ids.write({'product_qty': 1000, 'product_uom_id': self.uom_gram.id})
        self._set_stock(100)
        first, second = self._create_job(60), self._create_job(40.01)
        first.action_confirm()
        self.assertEqual(first.move_raw_ids.product_uom, self.uom_gram)
        self.assertEqual(first.move_raw_ids.product_uom_qty, 60000)
        second.action_confirm()
        self.assertUsesStock(first)
        self.assertEqual(second.move_raw_ids.procure_method, 'make_to_order')

    def test_component_in_grams_exact_fit(self):
        self.printed_foil.bom_ids.bom_line_ids.write({'product_qty': 1000, 'product_uom_id': self.uom_gram.id})
        self.warehouse.manu_type_id.reservation_method = 'manual'
        self._set_stock(100)
        first, second = self._create_job(60), self._create_job(40)
        first.action_confirm()
        second.action_confirm()
        self.assertUsesStock(first)
        self.assertUsesStock(second)
