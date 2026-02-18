# -*- coding: utf-8 -*-
from odoo import fields, models, api

class F29Config(models.Model):
    _name = "f29.config"
    _description = "Parámetros F29"
    _rec_name = "company_id"

    company_id = fields.Many2one(
        'res.company', 
        string='Compañía', 
        required=True, 
        default=lambda self: self.env.company,
        index=True
    )
    
    # --- Configuración General ---
    journal_id = fields.Many2one(
        'account.journal',
        string='Diario Centralización F29',
        domain="[('type', 'in', ('general','sale','purchase','cash','bank')), ('company_id','=', company_id)]",
        check_company=True,
        help='Diario contable donde se registrará la centralización del Formulario 29.',
    )

    # --- Cuentas de IVA ---
    vat_payable_account_id = fields.Many2one(
        'account.account',
        string='Cuenta IVA por Pagar (Cód. 089)',
        domain="[('deprecated','=',False)]",
        check_company=True,
        help='Cuenta de pasivo para el IVA a pagar.',
    )
    
    vat_receivable_account_id = fields.Many2one(
        'account.account',
        string='Cuenta IVA a Favor / Remanente (Cód. 77)',
        domain="[('deprecated','=',False)]",
        check_company=True,
        help='Cuenta de activo para el remanente de crédito fiscal.',
    )
    
    postponed_vat_account_id = fields.Many2one(
        'account.account',
        string='Cuenta IVA Postergado (Cód. 755)',
        domain="[('deprecated','=',False)]",
        check_company=True,
        help='Cuenta de pasivo donde se registra el IVA postergado.',
    )

    # --- Cuentas de PPM ---
    ppm_account_id = fields.Many2one(
        'account.account',
        string='Cuenta PPM Activo (Pagado) - Deprecated',
        domain="[('deprecated','=',False)]",
        check_company=True,
        help='Campo antiguo.',
    )
    ppm_asset_account_id = fields.Many2one(
        'account.account',
        string='Cuenta Activo PPM',
        domain="[('deprecated','=',False)]",
        check_company=True,
        help='Cuenta de activo (110xxx) para reconocer el derecho de PPM pagado.',
    )
    
    ppm_payable_account_id = fields.Many2one(
        'account.account',
        string='Cuenta PPM por Pagar',
        domain="[('deprecated','=',False)]",
        check_company=True,
        help='Cuenta de pasivo para la obligación mensual de PPM.',
    )

    # --- Retenciones ---
    retention_honorarios_account_id = fields.Many2one(
        'account.account',
        string='Cuenta Retención Honorarios (Cód. 151)',
        domain="[('deprecated','=',False)]",
        check_company=True,
        help='Cuenta para retenciones practicadas en boletas de honorarios.',
    )
    
    retention_unique_tax_account_id = fields.Many2one(
        'account.account',
        string='Cuenta Impuesto Único (Cód. 048)',
        domain="[('deprecated','=',False)]",
        check_company=True,
        help='Cuenta para el impuesto único de segunda categoría derivado de remuneraciones.',
    )

    cm_profit_account_id = fields.Many2one(
        'account.account',
        string='Ganancia por Corrección Monetaria',
        domain="[('deprecated','=',False)]",
        check_company=True,
        help='Cuenta de ingresos para la corrección monetaria.',
    )
    
    # --- Clasificación ---
    fixed_asset_account_ids = fields.Many2many(
        'account.account',
        string='Cuentas de Activo Fijo',
        domain="[('deprecated','=',False)]",
        check_company=True,
        help='Cuentas contables que se considerarán como Activo Fijo para el F29 (Cód. 524/525).',
    )
    
    tax_fixed_asset_ids = fields.Many2many(
        'account.tax',
        'f29_config_tax_fixed_asset_rel',
        'config_id', 'tax_id',
        string='Impuestos de Activo Fijo',
        domain="[('company_id','=', company_id)]",
        check_company=True,
        help='Impuestos que se sumarán al Código 524 (IVA Activo Fijo). Prioriza sobre Ajustes.',
    )
    tax_general_ids = fields.Many2many(
        'account.tax',
        'f29_config_tax_general_rel',
        'config_id', 'tax_id',
        string='Impuestos de IVA General',
        domain="[('company_id','=', company_id)]",
        check_company=True,
        help='Impuestos que se sumarán al Código 520 (IVA General). Prioriza sobre Ajustes.',
    )

    _sql_constraints = [
        ('uniq_company', 'unique(company_id)', 'Ya existe una configuración para esta compañía.')
    ]
