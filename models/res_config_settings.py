# -*- coding: utf-8 -*-
from odoo import models, fields

class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    # Diario de centralización F29
    f29_journal_id = fields.Many2one(
        'account.journal',
        string='Diario Centralización F29',
        related='company_id.f29_journal_id',
        readonly=False,
    )

    # IVA
    f29_acc_iva_pagar_id = fields.Many2one(
        'account.account',
        string='IVA por Pagar',
        related='company_id.f29_acc_iva_pagar_id',
        readonly=False,
    )
    f29_acc_iva_favor_id = fields.Many2one(
        'account.account',
        string='IVA a Favor',
        related='company_id.f29_acc_iva_favor_id',
        readonly=False,
    )
    f29_acc_iva_postergado_id = fields.Many2one(
        'account.account',
        string='IVA Postergado (Pasivo)',
        related='company_id.f29_acc_iva_postergado_id',
        readonly=False,
    )

    # PPM
    f29_acc_ppm_activo_id = fields.Many2one(
        'account.account',
        string='Crédito PPM (Activo) - Deprecated',
        related='company_id.f29_acc_ppm_activo_id',
        readonly=False,
    )
    f29_acc_ppm_asset_id = fields.Many2one(
        'account.account',
        string='Cuenta Activo PPM',
        related='company_id.f29_acc_ppm_asset_id',
        readonly=False,
    )
    f29_acc_ppm_pagar_id = fields.Many2one(
        'account.account',
        string='PPM por Pagar',
        related='company_id.f29_acc_ppm_pagar_id',
        readonly=False,
    )
    # NUEVO: PPM como gasto (para que no vuelva a fallar la vista)
    f29_acc_ppm_gasto_id = fields.Many2one(
        'account.account',
        string='PPM como Gasto',
        related='company_id.f29_acc_ppm_gasto_id',
        readonly=False,
    )

    # Retenciones / IUT
    f29_acc_ret_pagar_id = fields.Many2one(
        'account.account',
        string='Retención 2ª Categoría por Pagar (Honorarios)',
        related='company_id.f29_acc_ret_pagar_id',
        readonly=False,
    )
    f29_acc_iut_pagar_id = fields.Many2one(
        'account.account',
        string='Impuesto Único por Pagar (Nómina)',
        related='company_id.f29_acc_iut_pagar_id',
        readonly=False,
    )
    
    f29_acc_cm_profit_id = fields.Many2one(
        'account.account',
        string='Ganancia por Corrección Monetaria',
        related='company_id.f29_acc_cm_profit_id',
        readonly=False,
    )
    
    # --- Mapeo de Cuentas Avanzado ---
    f29_fixed_asset_account_ids = fields.Many2many(
        'account.account',
        string='Cuentas de Activo Fijo',
        related='company_id.f29_fixed_asset_account_ids',
        readonly=False,
    )

    # --- NUEVO: Cuenta Bancaria y Auto-Post ---
    f29_bank_account_id = fields.Many2one(
        'account.account',
        string='Cuenta Bancaria por Defecto para Pago F29',
        related='company_id.f29_bank_account_id',
        readonly=False,
    )
    f29_auto_post_payment = fields.Boolean(
        string='Publicar Asiento de Pago F29 Automáticamente',
        related='company_id.f29_auto_post_payment',
        readonly=False,
    )

    f29_tax_fixed_asset_ids = fields.Many2many(
        'account.tax',
        string='Impuestos de Activo Fijo',
        related='company_id.f29_tax_fixed_asset_ids',
        readonly=False,
    )
    f29_tax_general_ids = fields.Many2many(
        'account.tax',
        string='Impuestos de IVA General',
        related='company_id.f29_tax_general_ids',
        readonly=False,
    )
