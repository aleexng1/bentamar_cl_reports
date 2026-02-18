# -*- coding: utf-8 -*-
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    # Diario para centralización F29
    f29_journal_id = fields.Many2one(
        'account.journal',
        string='Diario Centralización F29',
        domain="[('type', 'in', ('general','sale','purchase','cash','bank')), ('company_id','=', id)]",
        help='Diario contable donde se registrará la centralización del Formulario 29.',
        ondelete='restrict',
    )

    # IVA
    f29_acc_iva_pagar_id = fields.Many2one(
        'account.account',
        string='IVA por Pagar',
        domain="[('company_id','=', id)]",
        help='Cuenta de IVA débito / por pagar.',
        ondelete='restrict',
    )
    f29_acc_iva_favor_id = fields.Many2one(  # campo esperado por las vistas
        'account.account',
        string='IVA a Favor',
        domain="[('company_id','=', id)]",
        help='Cuenta de crédito fiscal / saldo a favor.',
        ondelete='restrict',
    )
    f29_acc_iva_postergado_id = fields.Many2one(
        'account.account',
        string='IVA Postergado (Pasivo)',
        domain="[('company_id','=', id)]",
        help='Cuenta de pasivo para registrar el IVA postergado (Beneficio PYME).',
        ondelete='restrict',
    )

    # PPM (elige política: activo o pasivo; normalmente ACTIVO)
    f29_acc_ppm_activo_id = fields.Many2one(
        'account.account',
        string='Crédito PPM (Activo) - Deprecated',
        domain="[('company_id','=', id)]",
        help='Campo antiguo. Usar f29_acc_ppm_asset_id.',
        ondelete='restrict',
    )
    f29_acc_ppm_asset_id = fields.Many2one(
        'account.account',
        string='Cuenta Activo PPM',
        domain="[('company_id','=', id)]",
        help='Cuenta de activo (110xxx) para reconocer el derecho de PPM pagado.',
        ondelete='restrict',
    )
    f29_acc_ppm_pagar_id = fields.Many2one(
        'account.account',
        string='PPM por Pagar',
        domain="[('company_id','=', id)]",
        help='Cuenta de PPM reconocido como pasivo por pagar (si aplica tu política).',
        ondelete='restrict',
    )

    # Retenciones / IUT
    f29_acc_ret_pagar_id = fields.Many2one(
        'account.account',
        string='Retención 2ª Categoría por Pagar (Hon.)',
        domain="[('company_id','=', id)]",
        help='Cuenta para retenciones practicadas en boletas de honorarios.',
        ondelete='restrict',
    )
    f29_acc_iut_pagar_id = fields.Many2one(
        'account.account',
        string='Impuesto Único por Pagar (Nómina)',
        domain="[('company_id','=', id)]",
        help='Cuenta para el impuesto único de segunda categoría derivado de remuneraciones.',
        ondelete='restrict',
    )

    f29_acc_cm_profit_id = fields.Many2one(
        'account.account',
        string='Ganancia por Corrección Monetaria',
        domain="[('company_id','=', id)]",
        help='Cuenta de ingresos (Ganancia) para la corrección monetaria del remanente.',
        ondelete='restrict',
    )
    
    # --- Mapeo de Cuentas para Clasificación Avanzada ---
    f29_fixed_asset_account_ids = fields.Many2many(
        'account.account',
        string='Cuentas de Activo Fijo',
        domain="[('company_id','=', id)]",
        help='Cuentas contables que se considerarán como Activo Fijo para el F29 (Cód. 524/525).',
    )
    # Reutilizamos f29_acc_ret_pagar_id para Honorarios (Cód 151)
    # Reutilizamos f29_acc_iut_pagar_id para Impuesto Único (Cód 048)
    # Reutilizamos f29_acc_iva_postergado_id para Postergación (Cód 755)

    # ——— NUEVO: PPM como GASTO (lo pide la vista) ———
    f29_acc_ppm_gasto_id = fields.Many2one(
        'account.account',
        string='PPM como Gasto',
        domain="[('company_id','=', id)]",
        help='Cuenta para reconocer el PPM como gasto (si tu política lo considera gasto del período).',
        ondelete='restrict',
    )

    # --- NUEVO: Cuenta Bancaria para Pago F29 ---
    f29_bank_account_id = fields.Many2one(
        'account.account',
        string='Cuenta Bancaria por Defecto para Pago F29',
        domain="[('company_id','=', id), ('account_type', '=', 'asset_cash')]",
        help='Cuenta de banco o caja que se usará como contrapartida en el asiento de pago del F29.',
        ondelete='restrict',
    )
    f29_auto_post_payment = fields.Boolean(
        string='Publicar Asiento de Pago F29 Automáticamente',
        help='Si se marca, el asiento de pago del F29 se publicará automáticamente si la cuenta bancaria está configurada.',
        default=False,
    )
    
    # --- Mapeo de Impuestos para Clasificación ---
    f29_tax_fixed_asset_ids = fields.Many2many(
        'account.tax',
        'f29_res_company_fixed_asset_tax_rel',
        'company_id', 'tax_id',
        string='Impuestos de Activo Fijo',
        domain="[('company_id','=', id)]",
        help='Impuestos que se sumarán al Código 524 (IVA Activo Fijo).',
    )
    f29_tax_general_ids = fields.Many2many(
        'account.tax',
        'f29_res_company_general_tax_rel',
        'company_id', 'tax_id',
        string='Impuestos de IVA General',
        domain="[('company_id','=', id)]",
        help='Impuestos que se sumarán al Código 520 (IVA General).',
    )
