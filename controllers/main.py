from odoo import http
from odoo.http import request, content_disposition
import io
import xlsxwriter
import logging
from datetime import datetime

_logger = logging.getLogger(__name__)

class BentamarReportsController(http.Controller):

    @http.route('/bentamar_cl_reports/f29/detail_xlsx', type='http', auth='user')
    def f29_detail_xlsx(self, report_id, code, **kwargs):
        try:
            report = request.env['cl.f29.report'].browse(int(report_id))
            if not report.exists():
                return request.not_found()
            
            records = report.get_detail_for_code(code)
            
            output = io.BytesIO()
            workbook = xlsxwriter.Workbook(output, {'in_memory': True})
            sheet = workbook.add_worksheet(f"Detalle {code}")
            
            header_format = workbook.add_format({'bold': True, 'bg_color': '#f0f0f0'})
            date_format = workbook.add_format({'num_format': 'dd/mm/yyyy'})
            money_format = workbook.add_format({'num_format': '#,##0'})
            
            # Detectar si son moves o lines
            is_move = records._name == 'account.move'
            
            headers = ['Fecha', 'Documento', 'Empresa', 'Referencia/Glosa']
            if is_move:
                headers += ['Monto Total', 'Estado']
            else:
                headers += ['Debe', 'Haber']
                
            for col, h in enumerate(headers):
                sheet.write(0, col, h, header_format)
                
            row = 1
            for rec in records:
                if is_move:
                    sheet.write(row, 0, rec.date, date_format)
                    sheet.write(row, 1, rec.name)
                    sheet.write(row, 2, rec.partner_id.name or '')
                    sheet.write(row, 3, rec.ref or '')
                    sheet.write(row, 4, rec.amount_total, money_format)
                    sheet.write(row, 5, rec.state)
                else: # account.move.line
                    sheet.write(row, 0, rec.date, date_format)
                    sheet.write(row, 1, rec.move_id.name)
                    sheet.write(row, 2, rec.partner_id.name or '')
                    sheet.write(row, 3, rec.name or '')
                    sheet.write(row, 4, rec.debit, money_format)
                    sheet.write(row, 5, rec.credit, money_format)
                row += 1
                
            workbook.close()
            output.seek(0)
            
            return request.make_response(
                output.getvalue(),
                headers=[
                    ('Content-Type', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
                    ('Content-Disposition', content_disposition(f'Detalle_F29_{code}.xlsx'))
                ]
            )
        except Exception as e:
            _logger.error(f"Error generando detalle F29: {str(e)}")
            return request.make_response("Error interno al generar el reporte.", status=500)

    @http.route('/bentamar_cl_reports/balance/detail_xlsx', type='http', auth='user')
    def balance_detail_xlsx(self, account_id=None, account_code=None, **kwargs):
        try:
            # Recuperar parámetros de filtro desde kwargs (query string)
            date_from = kwargs.get('date_from')
            date_to = kwargs.get('date_to')
            target_move = kwargs.get('target_move')
            company_id = kwargs.get('company_id')
            date_mode = kwargs.get('date_mode', 'range') # Default range si no viene
            
            # Validaciones básicas
            if not date_from or not date_to or not company_id:
                return request.make_response("Faltan parámetros requeridos (fechas o compañía).", status=400)

            # Crear wizard en memoria (TransientModel.new)
            # Esto evita el error de intentar leer un ID que no existe en DB ("NewId_XX")
            vals = {
                'date_from': date_from,
                'date_to': date_to,
                'target_move': target_move or 'posted',
                'company_id': int(company_id),
                'date_mode': date_mode,
            }
            # new() crea un registro en memoria, ideal para llamar métodos que usan 'self' sin persistir
            board = request.env['cl.balance.board'].new(vals)

            # 2. Validación y Obtención de Cuenta
            account = None
            if account_id:
                try:
                    aid = int(account_id)
                    if aid > 0:
                        account = request.env['account.account'].browse(aid)
                except ValueError:
                    pass
            elif account_code:
                 # Fallback por compatibilidad
                 account = request.env['account.account'].search([
                     ('code', '=', account_code), 
                     ('company_id', '=', board.company_id.id)
                 ], limit=1)
            
            # Si no hay cuenta válida, devolver Excel vacío con mensaje
            if not account or not account.exists():
                 output = io.BytesIO()
                 workbook = xlsxwriter.Workbook(output, {'in_memory': True})
                 sheet = workbook.add_worksheet("Info")
                 sheet.write(0, 0, "Esta línea es una agrupación o total, no posee movimientos directos para descargar.")
                 workbook.close()
                 output.seek(0)
                 return request.make_response(
                    output.getvalue(),
                    headers=[
                        ('Content-Type', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
                        ('Content-Disposition', content_disposition('Detalle_Agrupacion.xlsx'))
                    ]
                )

            # Logging solicitado
            _logger.info("Drilldown solicitado (Params) para cuenta: %s, fechas: %s - %s", 
                         account.name, board.date_from, board.date_to)

            # 3. Obtención de Query SQL
            # Llamamos al método en el objeto 'board' (in-memory) que tiene los datos correctos en self
            query, params = board.get_detail_sql(account.id)
            
            # 4. Ejecución SQL y Fetch
            request.env.cr.execute(query, params)
            
            # Fetchall seguro
            if hasattr(request.env.cr, 'dictfetchall'):
                result_rows = request.env.cr.fetchall()
            else:
                result_rows = request.env.cr.fetchall()
            
            _logger.info("Registros encontrados: %s", len(result_rows))

            # 5. Generación de Excel
            output = io.BytesIO()
            workbook = xlsxwriter.Workbook(output, {'in_memory': True})
            sheet = workbook.add_worksheet(str(account.code)[0:30]) # Excel limita nombre hoja a 31 chars
            
            header_format = workbook.add_format({'bold': True, 'bg_color': '#f0f0f0'})
            date_format = workbook.add_format({'num_format': 'dd/mm/yyyy'})
            money_format = workbook.add_format({'num_format': '#,##0'})
            
            headers = ['Fecha', 'Asiento', 'Empresa', 'Glosa', 'Debe', 'Haber']
            for col, h in enumerate(headers):
                sheet.write(0, col, h, header_format)
                
            row_idx = 1
            for row_data in result_rows:
                # Mapeo por índices según get_detail_sql:
                # 0: date, 1: move_name, 2: partner_name, 3: line_name, 4: debit, 5: credit
                
                # Manejo de None para writes que no son fechas/números
                date_val = row_data[0]
                move_name = row_data[1] or ''
                partner_name = row_data[2] or ''
                line_name = row_data[3] or ''
                debit_val = row_data[4] or 0.0
                credit_val = row_data[5] or 0.0

                sheet.write(row_idx, 0, date_val, date_format)
                sheet.write(row_idx, 1, move_name)
                sheet.write(row_idx, 2, partner_name)
                sheet.write(row_idx, 3, line_name)
                sheet.write(row_idx, 4, debit_val, money_format)
                sheet.write(row_idx, 5, credit_val, money_format)
                row_idx += 1
            
            workbook.close()
            output.seek(0)
            
            filename = f"Detalle_{account.code}.xlsx" if account.code else "Detalle_Cuenta.xlsx"
            
            return request.make_response(
                output.getvalue(),
                headers=[
                    ('Content-Type', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
                    ('Content-Disposition', content_disposition(filename))
                ]
            )

        except Exception as e:
            _logger.error(f"Error generando drill-down balance (params): {str(e)}", exc_info=True)
            return request.make_response(f"Ocurrió un error al generar el detalle: {str(e)}", status=500)
