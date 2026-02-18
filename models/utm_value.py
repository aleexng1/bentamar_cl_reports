# -*- coding: utf-8 -*-
from odoo import fields, models

class F29UtmValue(models.Model):
    _name = "f29.utm.value"
    _description = "Valor UTM (Unidad Tributaria Mensual)"
    _order = "date desc"
    _rec_name = "date"

    date = fields.Date("Fecha", required=True, help="Fecha del indicador (normalmente 1ro del mes).")
    amount = fields.Float("Valor UTM", required=True, digits=(10, 2))

    _sql_constraints = [
        ('uniq_date', 'unique(date)', 'Ya existe un valor de UTM para esta fecha.')
    ]
