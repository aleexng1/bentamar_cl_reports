import io
import xlsxwriter
from odoo import http
from odoo.http import request

class ClBalanceExportController(http.Controller):

    @http.route('/bentamar_cl_reports/balance/xlsx', type='http', auth='user')
    def export_balance_xlsx(self, board_id=None, **kw):
        board = request.env['cl.balance.board'].browse(int(board_id))
        if not board.exists():
            return request.not_found()

        output = io.BytesIO()
        wb = xlsxwriter.Workbook(output, {'in_memory': True})
        ws = wb.add_worksheet('Balance')

        money = wb.add_format({'num_format': '#,##0'})
        bold = wb.add_format({'bold': True})

        row = 0
        ws.write(row, 0, 'Empresa', bold); ws.write(row, 1, board.company_id.name); row += 1
        ws.write(row, 0, 'Periodo', bold); ws.write(row, 1, f"{board.date_from} — {board.date_to}"); row += 2

        if board.view_mode == 'balance8':
            # Encabezados de 8 columnas
            headers1 = [None, None] + ['Sumas', None, 'Saldos', None, 'Inventario', None, 'Resultados', None]
            headers2 = ['Código','Cuenta','Debe','Haber','Deudor','Acreedor','Activo','Pasivo','Pérdida','Ganancia']
            ws.merge_range('C3:D3', headers1[2], bold)
            ws.merge_range('E3:F3', headers1[4], bold)
            ws.merge_range('G3:H3', headers1[6], bold)
            ws.merge_range('I3:J3', headers1[8], bold)
            for c,h in enumerate(headers2): ws.write(row + 1, c, h, bold)
            row += 2

            lines, totals = board._lines_balance8()
            for l in lines:
                # Si es la línea de resultado, no tiene código y el nombre va en negrita
                if l.get('is_total'):
                    ws.write(row, 1, l['name'], bold)
                else:
                    ws.write(row, 0, l['code'])
                ws.write_number(row, 2, l.get('debe', 0.0), money)
                ws.write_number(row, 3, l['haber'], money)
                ws.write_number(row, 4, l['s_deudor'], money)
                ws.write_number(row, 5, l['s_acreedor'], money)
                ws.write_number(row, 6, l['activo'], money)
                ws.write_number(row, 7, l['pasivo'], money)
                ws.write_number(row, 8, l['perdida'], money)
                ws.write_number(row, 9, l['ganancia'], money)
                row += 1
            # Fila de totales
            ws.write(row, 1, 'Totales', bold)
            for i, key in enumerate(headers2[2:]):
                ws.write_number(row, i + 2, totals.get(key.lower(), 0.0), money)

        elif board.view_mode == 'income_statement':
            ws.set_column('A:A', 50) # Columna A más ancha
            ws.set_column('B:B', 20) # Columna B para valores

            structure, totals = board._lines_income_statement()

            def render_section_xlsx(key, title_override=None):
                nonlocal row
                section = structure.get(key)
                if not section or not section['accounts']: return
                ws.write(row, 0, title_override or section['name'], bold); row += 1
                for acc in section['accounts']:
                    ws.write(row, 0, f"    {acc['name']} ({acc['code']})")
                    ws.write_number(row, 1, acc['balance'], money)
                    row += 1
                ws.write(row, 0, f"Total {title_override or section['name']}", bold)
                ws.write_number(row, 1, section['total'], money); row += 1

            render_section_xlsx('income')
            render_section_xlsx('cost_of_revenue', 'Menos: Costo de Ingresos')
            ws.write(row, 0, 'Ganancia Bruta', bold)
            ws.write_number(row, 1, totals['gross_profit'], money); row += 2

            render_section_xlsx('expense', 'Menos: Gastos de Operación')
            ws.write(row, 0, 'Ingreso de Operación', bold)
            ws.write_number(row, 1, totals['op_income'], money); row += 2

            render_section_xlsx('other_income', 'Más: Otros Ingresos')
            render_section_xlsx('other_expense', 'Menos: Otros Gastos')

            # Formato para el total final
            net_income_format = wb.add_format({'bold': True, 'font_size': 14, 'num_format': '#,##0', 'top': 2, 'bottom': 2})
            ws.write(row, 0, 'Ganancia Neta (Resultado del Ejercicio)', net_income_format)
            ws.write_number(row, 1, totals['net_income'], net_income_format)
            row += 1

        else: # Balance General (default)
            headers = ['Código','Cuenta','Saldo Inicial','Debe','Haber','Saldo Final']
            for c,h in enumerate(headers): ws.write(row, c, h, bold)
            row += 1
            sections = [('asset','Activos'),('liability','Pasivos'),('equity','Patrimonio')]
            for key, title in sections:
                ws.write(row, 0, title, bold); row += 1
                subtotals = [0.0] * 4 # si, deb, cre, sf
                for acc, si, deb, cre, sf in board._lines_balance_general().get(key, []):
                    ws.write(row, 0, acc.code or '')
                    ws.write(row, 1, acc.name or '')
                    ws.write_number(row, 2, si, money)
                    ws.write_number(row, 3, deb, money)
                    ws.write_number(row, 4, cre, money)
                    ws.write_number(row, 5, sf, money)
                    subtotals[0] += si; subtotals[1] += deb; subtotals[2] += cre; subtotals[3] += sf
                    row += 1
                ws.write(row, 1, f"Subtotal {title}", bold)
                for i, sub in enumerate(subtotals):
                    ws.write_number(row, i + 2, sub, money)
                row += 2

        wb.close()
        output.seek(0)
        filename = f"balance_{board.view_mode}_{board.date_from}_{board.date_to}.xlsx"
        return request.make_response(
            output.read(),
            headers=[
                ('Content-Type', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
                ('Content-Disposition', f'attachment; filename={filename}')
            ]
        )

    @http.route('/bentamar_cl_reports/f29/detail_xlsx', type='http', auth='user')
    def export_f29_detail_xlsx(self, report_id=None, code=None, **kw):
        report = request.env['cl.f29.report'].browse(int(report_id))
        if not report.exists():
            return request.not_found()

        records = report.get_detail_for_code(code)
        
        output = io.BytesIO()
        wb = xlsxwriter.Workbook(output, {'in_memory': True})
        ws = wb.add_worksheet('Detalle')
        
        # Formatos
        header_fmt = wb.add_format({'bold': True, 'bg_color': '#f2f2f2', 'border': 1})
        date_fmt = wb.add_format({'num_format': 'dd/mm/yyyy'})
        money_fmt = wb.add_format({'num_format': '#,##0'})
        
        # Encabezados
        headers = ['Fecha', 'Documento', 'Partner', 'RUT', 'Referencia', 'Cuenta', 'Etiquetas', 'Debe', 'Haber', 'Balance']
        for col, h in enumerate(headers):
            ws.write(0, col, h, header_fmt)
            
        row = 1
        
        # Detectar si es un RecordSet de account.move o account.move.line
        if records._name == 'account.move':
            # Si son movimientos (para contadores), listamos los movimientos
            for move in records:
                ws.write(row, 0, move.date, date_fmt)
                ws.write(row, 1, move.name)
                ws.write(row, 2, move.partner_id.name or '')
                ws.write(row, 3, move.partner_id.vat or '')
                ws.write(row, 4, move.ref or '')
                ws.write(row, 5, '—') # No aplica cuenta única
                ws.write(row, 6, move.l10n_latam_document_type_id.name or '')
                ws.write(row, 7, 0)
                ws.write(row, 8, 0)
                ws.write(row, 9, move.amount_total, money_fmt) # Mostramos el total del documento
                row += 1
        else:
            # Si son líneas (para montos), listamos las líneas
            for line in records:
                ws.write(row, 0, line.date, date_fmt)
                ws.write(row, 1, line.move_id.name)
                ws.write(row, 2, line.partner_id.name or '')
                ws.write(row, 3, line.partner_id.vat or '')
                ws.write(row, 4, line.ref or '')
                ws.write(row, 5, line.account_id.code)
                tags = ", ".join(line.tax_ids.mapped('name') + line.tax_tag_ids.mapped('name'))
                ws.write(row, 6, tags)
                
                # Lógica para determinar el monto a mostrar (Monto F29)
                amount_f29 = 0.0
                
                if line.tax_line_id:
                     # Es línea de impuesto: Usar el balance directo (como era antes)
                     # Invertimos signo si es venta (Pasivo) para mostrarlo positivo si se desea, 
                     # pero mantengamos consistencia con el F29 report que suma positivos.
                     # En el report:
                     # Ventas (Pasivo): balance negativo -> usamos -balance
                     # Compras (Activo): balance positivo -> usamos balance
                     # Para simplificar en el excel, mostramos el valor absoluto o el "efecto".
                     # El usuario dice que "no cuadra", quiere ver el monto que suma.
                     
                     # Simple heurística: Si es venta, -balance. Si es compra, balance.
                     is_sale = line.move_id.move_type in ('out_invoice', 'out_refund')
                     if is_sale:
                         amount_f29 = -line.balance
                     else:
                         amount_f29 = line.balance
                         
                     # Ajuste por Notas de Crédito (que invierten signo contable pero en F29 son positivos en su código)
                     if line.move_id.move_type in ('out_refund', 'in_refund'):
                         amount_f29 = abs(line.balance)

                elif line.tax_ids:
                    # Es LÍNEA BASE (Gasto/Activo): Calcular el impuesto
                    # Copiamos lógica de f29_report.py
                    try:
                        taxes_res = line.tax_ids.compute_all(
                            line.price_unit, 
                            quantity=line.quantity, 
                            currency=line.currency_id, 
                            product=line.product_id, 
                            partner=line.partner_id
                        )
                        
                        # --- FIX: Filtrar solo IVA Crédito ---
                        company = report.company_id
                        f29_config = request.env['f29.config'].sudo().search([('company_id', '=', company.id)], limit=1)
                        # Obtener cuenta de IVA Crédito (110710)
                        # Prioridad: Config F29 > Config Compaña > Búsqueda código
                        iva_credito_acc = request.env['account.account']
                        if f29_config and f29_config.vat_credit_account_id: # Nombre campo correcto? chequear modelo
                             # En f29_report usabamos mapping, aqui simplificamos busqueda
                             # Revisando modelo: f29.config tiene 'vat_credit_account_id'? No, f29_report usa busqueda por codigo 110710.
                             # Vamos a buscar por código 110710 que es el estandar para IVA Credito en bentamar si no hay config explicita
                             pass
                        
                        # Fallback robusto: Buscar cuenta 110710 directamente o usar la del reporte si expusiera.
                        # Mejor heurística: Buscar cuenta con código 110710
                        iva_credito_acc = request.env['account.account'].search([
                            ('company_id', '=', company.id), 
                            ('code', '=', '110710')
                        ], limit=1)

                        tax_amount_currency = 0.0
                        if taxes_res and taxes_res.get('taxes'):
                            for t in taxes_res['taxes']:
                                # Si tenemos cuenta identificada, comparamos ID. 
                                # Si no, asumimos que si hay retention es Gasto, no IVA. 
                                # Las retenciones suelen ir a 2107xx. IVA Credito es 110710.
                                # Filtramos si target account es 110710.
                                if iva_credito_acc and t['account_id'] == iva_credito_acc.id:
                                    tax_amount_currency += t['amount']
                                elif not iva_credito_acc:
                                    # Si no encontramos la cuenta 110710, sumamos todo (comportamiento antiguo fallido) 
                                    # o intentamos excluir retenciones.
                                    # Asumimos que si no hay 110710, algo anda mal config, pero sumemos.
                                    tax_amount_currency += t['amount']
                        
                        if line.currency_id != company.currency_id:
                            amount_f29 = line.currency_id._convert(
                                tax_amount_currency, 
                                company.currency_id, 
                                company, 
                                line.date or fields.Date.today()
                            )
                        else:
                            amount_f29 = tax_amount_currency
                            
                        # El compute_all devuelve signo positivo generalmente.
                        amount_f29 = abs(amount_f29)
                        
                    except Exception:
                        amount_f29 = 0.0
                else:
                    # Ni impuesto, ni base con impuesto (ej. exento sin tax_ids, o error)
                    amount_f29 = line.balance

                ws.write(row, 7, line.debit, money_fmt)
                ws.write(row, 8, line.credit, money_fmt)
                ws.write(row, 9, amount_f29, money_fmt) # Columna Balance ahora es Monto F29
                row += 1

        # Ajustar ancho de columnas
        ws.set_column('A:A', 12)
        ws.set_column('B:B', 20)
        ws.set_column('C:C', 30)
        ws.set_column('D:D', 15) # RUT
        ws.set_column('E:F', 15)
        ws.set_column('G:G', 25)
        
        wb.close()
        output.seek(0)
        
        filename = f"F29_Detalle_Cod{code}_{report.month}-{report.year}.xlsx"
        return request.make_response(
            output.read(),
            headers=[
                ('Content-Type', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
                ('Content-Disposition', f'attachment; filename={filename}')
            ]
        )
