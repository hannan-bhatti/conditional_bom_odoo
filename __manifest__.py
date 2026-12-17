# -*- coding: utf-8 -*-
{
    "name": "MRP Skip Child MO When Component In Stock",
    "version": "19.0.1.0.0",
    "summary": "Do not auto-create a child Manufacturing Order for a component if it is already available on hand",
    "description": """
When a Manufacturing Order is confirmed, Odoo normally creates a child Manufacturing Order
for any raw material component that is itself manufactured (via a route combining
Manufacture + Replenish on Order/MTO).

This module checks, at confirmation time, whether the component already has enough on-hand
quantity in its source location to fully cover what the Manufacturing Order needs. If it
does, the component move is kept as "make to stock" and no child Manufacturing Order is
created; the existing stock is consumed/reserved instead. If the on-hand quantity does not
fully cover the required quantity, standard Odoo behavior is unchanged and a child
Manufacturing Order is created as usual.
    """,
    "category": "Manufacturing",
    "author": "Azentra Consulting",
    "website": "https://azentraconsulting.vercel.app",
    "depends": ["mrp"],
    "data": [],
    "installable": True,
    "auto_install": False,
    "application": False,
    "license": "LGPL-3",
}
