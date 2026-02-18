from odoo import models, fields, api

class AccountMove(models.Model):
    _inherit = 'account.move'

    receipt_acknowledgement_date = fields.Date(
        string="Fecha Acuse de Recibo",
        help="Fecha en que se aceptó la factura (acuse de recibo). Determina el periodo del F29 si es diferente a la fecha de emisión."
    )

    @api.onchange('invoice_date')
    def _onchange_invoice_date_for_receipt(self):
        if self.invoice_date and not self.receipt_acknowledgement_date:
            self.receipt_acknowledgement_date = self.invoice_date
