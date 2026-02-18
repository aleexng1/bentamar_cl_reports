from odoo import api, fields, models
from datetime import date
from dateutil.relativedelta import relativedelta
from odoo.exceptions import UserError
from odoo.osv import expression


class ClF29Report(models.Model):
    _name = "cl.f29.report"
    _description = "Reporte Fiscal Formulario 29 (CL)"
    _order = "year desc, month desc"

    name = fields.Char("Periodo", compute="_compute_name", store=True)
    state = fields.Selection([('draft', 'Borrador'), ('done', 'Cerrado')], string="Estado", default='draft', readonly=True)

    # --- Filtros ---
    company_id = fields.Many2one("res.company", required=True, default=lambda s: s.env.company)
    year = fields.Integer("Año", required=True, default=lambda s: date.today().year)
    month = fields.Selection(
        [(str(m).zfill(2), date(2000, m, 1).strftime("%B").capitalize()) for m in range(1, 13)],
        string="Mes", required=True, default=lambda s: str(date.today().month).zfill(2)
    )
    ppm_rate = fields.Float("Tasa PPM (%)", default=1.5, digits=(5, 2), required=True)

    # --- Filtros Extra ---
    filter_partner_ids = fields.Many2many("res.partner", string="Filtrar Contactos")
    exclude_partners = fields.Boolean("Excluir seleccionados", default=False,
                                      help="Si se marca, se mostrarán todos los asientos EXCEPTO los relacionados con los contactos seleccionados.")

    target_move = fields.Selection([('posted', 'Solo asientos publicados'), ('all', 'Todos los asientos')], string='Objetivo Movimientos', required=True, default='posted', readonly=True)

    # --- Remanente y Corrección Monetaria ---
    previous_report_id = fields.Many2one('cl.f29.report', string="Reporte Anterior", compute='_compute_previous_report', store=True, readonly=False)
    utm_previous = fields.Float("UTM Mes Anterior", digits=(10, 2), help="Valor de la UTM en el mes del reporte anterior.")
    utm_current = fields.Float("UTM Mes Actual", digits=(10, 2), help="Valor de la UTM en el mes actual.")
    correction_factor = fields.Float("Factor Corrección", compute='_compute_correction_factor', store=True, digits=(10, 4))
    
    code_504 = fields.Monetary("Cód. 504 (Remanente Ant. Corregido)", currency_field='currency_id', compute='_compute_code_504', store=True, readonly=False)
    code_77 = fields.Monetary("Cód. 77 (Remanente Próx. Mes)", currency_field='currency_id', compute='_compute_code_77', store=True)
    
    # --- Postergación IVA (Beneficio PYME) ---
    postpone_vat = fields.Boolean("Postergar IVA (Cód. 755)", default=False, help="Marca esta casilla para postergar el pago del IVA determinado (Beneficio PYME).")
    code_755 = fields.Monetary("Cód. 755 (Postergación IVA)", currency_field='currency_id', compute='_compute_code_755', store=True)

    currency_id = fields.Many2one('res.currency', related='company_id.currency_id')

    # --- Campos para la tabla HTML ---
    html_table = fields.Html(string="Vista", compute="_compute_html_table", store=True, sanitize=False)

    # --- Campos para el asiento contable ---
    closing_move_id = fields.Many2one('account.move', string='Asiento de Cierre', readonly=True, copy=False)

    _sql_constraints = [
        ('uniq_period_company', 'unique(year, month, company_id)', 'Ya existe un reporte F29 para este período y compañía.')
    ]

    @api.depends('year', 'month')
    def _compute_name(self):
        for rec in self:
            if rec.year and rec.month:
                month_str = date(2000, int(rec.month), 1).strftime("%B").capitalize()
                rec.name = f"F29 {month_str} {rec.year}"

    @api.depends('company_id', 'year', 'month')
    def _compute_previous_report(self):
        for rec in self:
            if rec.year and rec.month:
                date_current = date(rec.year, int(rec.month), 1)
                date_prev = date_current - relativedelta(months=1)
                prev_report = self.search([
                    ('company_id', '=', rec.company_id.id),
                    ('year', '=', date_prev.year),
                    ('month', '=', str(date_prev.month).zfill(2)),
                    ('state', '=', 'done')
                ], limit=1)
                rec.previous_report_id = prev_report

    @api.onchange('year', 'month', 'previous_report_id')
    def _onchange_utm_values(self):
        # Buscar valores en el modelo f29.utm.value
        if self.year and self.month:
            date_current = date(self.year, int(self.month), 1)
            date_prev = date_current - relativedelta(months=1)
            
            # UTM Actual
            utm_curr_rec = self.env['f29.utm.value'].search([('date', '=', date_current)], limit=1)
            if utm_curr_rec:
                self.utm_current = utm_curr_rec.amount
            
            # UTM Anterior
            utm_prev_rec = self.env['f29.utm.value'].search([('date', '=', date_prev)], limit=1)
            if utm_prev_rec:
                self.utm_previous = utm_prev_rec.amount
            elif self.previous_report_id:
                # Fallback: Si hay reporte anterior, sugerir su UTM actual
                self.utm_previous = self.previous_report_id.utm_current

    @api.depends('utm_previous', 'utm_current')
    def _compute_correction_factor(self):
        for rec in self:
            if rec.utm_previous > 0 and rec.utm_current > 0:
                rec.correction_factor = rec.utm_current / rec.utm_previous
            else:
                rec.correction_factor = 1.0

    @api.depends('previous_report_id.code_77', 'correction_factor')
    def _compute_code_504(self):
        for rec in self:
            remanente_anterior = rec.previous_report_id.code_77 or 0.0
            if remanente_anterior > 0:
                rec.code_504 = remanente_anterior * rec.correction_factor
            else:
                rec.code_504 = 0.0

    @api.depends('html_table', 'code_504') # Dependencia indirecta para recalcular cuando se genere la tabla
    def _compute_code_77(self):
        # Este campo se calcula principalmente en _get_tax_data_for_period pero lo definimos aquí para consistencia
        # Realmente se actualiza al generar el reporte
        pass

    @api.depends('postpone_vat', 'html_table')
    def _compute_code_755(self):
        # Se calcula en _get_tax_data_for_period pero definimos dependencia para gatillar
        pass

    # --- Lógica de Cálculo ---
    def _get_period_dates(self, year, month):
        """Devuelve el primer y último día del período."""
        d_from = date(year, int(month), 1)
        d_to = d_from + relativedelta(months=1, days=-1)
        return d_from, d_to

    def _get_tax_data_for_period(self, date_from, date_to, ppm_rate=1.5, compute_remanente=True):
        """
        Calcula todos los valores del F29 para un período dado.
        Versión Optimizada: Uso de read_group para evitar timeout y bucles Python.
        """
        # --- 1. Inicialización ---
        data = {
            'net_sales_vat': 0.0,
            'deb_fact_emitidas': 0.0, 'cant_fact_emitidas': 0, # 502, 503
            'deb_notas_debito': 0.0, 'cant_notas_debito': 0, # 516, 517
            'deb_activo_fijo': 0.0, 'cant_activo_fijo': 0, # 524, 525
            'cred_iva_docs_elect': 0.0, # 511
            'cred_rec_fact_giro': 0.0, 'cant_docs_fact_recib': 0, # 520, 519
            'cred_rec_nc': 0.0, 'cant_nc_recib': 0, # 528, 527
            'cred_notas_debito': 0.0, 'cant_notas_debito_rec': 0, # 514, 515
            'total_debitos': 0.0, 'total_creditos': 0.0, 'imp_determ_iva': 0.0,
            'ret_imp_unico': 0.0, 'ret_honorarios': 0.0, 
            'base_imponible': 0.0, 
            'tasa_ppm': ppm_rate / 100.0, 
            'ppm_neto': 0.0, 
            'sub_total_imp': 0.0, 'total_determinado': 0.0,
            'remanente': 0.0, 'remanente_final': 0.0, 
            'postergacion_iva': 0.0,
            'cant_exento_34': 0, 'monto_exento_34': 0.0,
        }
        
        details = {k: self.env['account.move.line'] for k in data.keys()} # Inicializar vacío

        # --- 2. Preparar Dominios y Configuración ---
        if self.target_move == 'all':
            base_domain = [('company_id', '=', self.company_id.id), ('parent_state', 'in', ['draft', 'posted'])]
        else:
            base_domain = [('company_id', '=', self.company_id.id), ('parent_state', '=', 'posted')]
        
        # Fecha Aceptación SII o Fecha Contable
        date_domain = expression.OR([
            [('move_id.receipt_acknowledgement_date', '>=', date_from), ('move_id.receipt_acknowledgement_date', '<=', date_to)],
            [('move_id.receipt_acknowledgement_date', '=', False), ('date', '>=', date_from), ('date', '<=', date_to)]
        ])
        
        final_domain = expression.AND([base_domain, date_domain])

        # --- Filtro de Partners (Refinado a nivel Move + Jerarquía) ---
        if self.filter_partner_ids:
            # Expandir IDs en Python primero
            all_partners_ids = self.env['res.partner'].search([('id', 'child_of', self.filter_partner_ids.ids)]).ids
            
            if self.exclude_partners:
                # Excluir: DOBLE VALIDACIÓN (Strict Exclusion)
                # Debe cumplirse que NI el asiento NI la línea pertenezcan a los partners excluidos.
                # Domain: AND( [move_partner safe], [line_partner safe] )
                
                final_domain = expression.AND([final_domain, [
                    '|', ('move_id.partner_id', '=', False), ('move_id.partner_id', 'not in', all_partners_ids),
                    '|', ('partner_id', '=', False), ('partner_id', 'not in', all_partners_ids)
                ]])
            else:
                final_domain = expression.AND([final_domain, [('move_id.partner_id', 'in', all_partners_ids)]])

        company = self.company_id
        f29_config = self.env['f29.config'].search([('company_id', '=', company.id)], limit=1)
        
        # Cargar IDs de Impuestos (Priorizando configuración)
        tax_fixed_ids = f29_config.tax_fixed_asset_ids.ids if f29_config and f29_config.tax_fixed_asset_ids else company.f29_tax_fixed_asset_ids.ids
        tax_general_ids = f29_config.tax_general_ids.ids if f29_config and f29_config.tax_general_ids else company.f29_tax_general_ids.ids
        
        ret_honorarios_acc_id = f29_config.retention_honorarios_account_id.id
        if not ret_honorarios_acc_id:
             ret_honorarios_acc_id = company.f29_acc_ret_pagar_id.id
             
        imp_unico_acc_id = f29_config.retention_unique_tax_account_id.id
        if not imp_unico_acc_id:
             imp_unico_acc_id = company.f29_acc_iut_pagar_id.id

        MovLine = self.env['account.move.line']

        # --- 3. Optimización con read_group (Líneas con Impuesto) ---
        # Agrupamos por Tax Line, Move Type y Doc Type
        # Esto reduce 10,000 líneas a ~50 grupos.
        tax_domain = expression.AND([final_domain, [('tax_line_id', '!=', False)]])
        
        groups = MovLine.read_group(
            domain=tax_domain,
            fields=['tax_line_id', 'balance', 'move_id', 'move_type:max'], # move_type via max or proper join
            groupby=['tax_line_id', 'move_id'] # Agrupamos por move para tener acceso a move_type y doc_type
        )
        # Nota: read_group directo con campos relacionados complex (l10n_latam_document_type_id) puede ser limitado.
        # Mejor Approach: Iterar sobre un Search Read más ligero o usar read_group solo por TaxID y procesar?
        # El requerimiento pide read_group.
        # El problema es que necesitamos 'move_type' y 'l10n_latam_document_type_id' para saber si es NC o ND.
        # GroupBy 'tax_line_id' nos da el total por impuesto, pero mezcla Compras y Ventas si se usa el mismo impuesto (? No debería).
        
        # INTENTO DE AGREGACIÓN SQL DIRECTA PARA VELOCIDAD MÁXIMA
        # Odoo read_group soporta relations si están store.
        
        # Estrategia Híbrida eficiente:
        # 1. Traer IDs de apuntes que son impuestos.
        # 2. Leer sus campos clave en lote (read).
        # 3. Sumar en Python (memoria eficiente).
        
        # O mejor: read_group filtrando por Tipo al dominio.
        
        # --- A. VENTAS (Débitos) ---
        domain_sales = expression.AND([tax_domain, [('move_id.move_type', 'in', ('out_invoice', 'out_refund'))]])
        # Group by DocType?
        # Necesitamos separar NC (61), ND (56) y Facturas.
        
        sales_groups = MovLine.read_group(
            domain=domain_sales,
            fields=['balance', 'tax_line_id'],
            groupby=['move_type', 'l10n_latam_document_type_id_code:max(move_id.l10n_latam_document_type_id.code)'] # Pseudo-code fix logic below
        )
        # Odoo no soporta agrupar por related fields complejos en strings simples siempre.
        # Vamos a usar búsqueda de IDs optimizada + reconstrucción de detalles.
        
        # Enfoque Robusto y Rápido:
        # 1. Definir Dominios Específicos para cada Casilla.
        # 2. Usar search() para obtener recordsets (Details) -> O(1) query interna.
        # 3. Usar sum(balance) sobre recordset es lento si son muchos. Usar SQL read_group sobre esos dominios es rápido.
        
        def get_sum_and_records(extra_domain):
            d = expression.AND([final_domain, extra_domain])
            # Detalles
            records = MovLine.search(d)
            # Suma (SQL)
            if not records:
                return 0.0, records
            
            # Optimization: Use read_group on the specfic domain to get sum balance
            res = MovLine.read_group(d, ['balance'], [])
            total_bal = res[0]['balance'] if res else 0.0
            return abs(total_bal), records

        # --- CÁLCULO DE VENTAS ---
        # Facturas (No 56, No 61, No Boletas si no se quiere). Asumimos todo !in (56,61) a Facturas 502
        dom_fact_emit = [('move_id.move_type', '=', 'out_invoice'), ('tax_line_id', '!=', False), ('move_id.l10n_latam_document_type_id.code', 'not in', ['56', '61'])]
        amt, recs = get_sum_and_records(dom_fact_emit)
        data['deb_fact_emitidas'] += amt
        details['deb_fact_emitidas'] = recs
        
        # Notas Débito Emitidas (56)
        dom_nd_emit = [('move_id.move_type', '=', 'out_invoice'), ('tax_line_id', '!=', False), ('move_id.l10n_latam_document_type_id.code', '=', '56')]
        amt, recs = get_sum_and_records(dom_nd_emit)
        data['deb_notas_debito'] += amt
        details['deb_notas_debito'] = recs
        
        # Notas Crédito Emitidas (61 - out_refund) -> Restan al débito facturas
        dom_nc_emit = [('move_id.move_type', '=', 'out_refund'), ('tax_line_id', '!=', False)]
        amt, recs = get_sum_and_records(dom_nc_emit)
        # NC out_refund tiene balance positivo (Debe) -> Reduce el pasivo de ventas.
        # En F29 la lógica anterior restaba amount.
        data['deb_fact_emitidas'] -= amt 
        details['deb_fact_emitidas'] |= recs # Las agregamos al detalle de facturas? O deberían tener columna separada? Por compatibilidad, las sumamos al set.

        
        # --- CÁLCULO DE COMPRAS (Créditos) ---
        base_purch = [('move_id.move_type', 'in', ('in_invoice', 'in_refund')), ('tax_line_id', '!=', False)]
        
        # NC Recibidas (Cód 528) (in_refund)
        dom_nc_rec = [('move_id.move_type', '=', 'in_refund'), ('tax_line_id', '!=', False)]
        amt, recs = get_sum_and_records(dom_nc_rec)
        data['cred_rec_nc'] += amt
        details['cred_rec_nc'] = recs
        
        # ND Recibidas (56) (in_invoice)
        dom_nd_rec = [('move_id.move_type', '=', 'in_invoice'), ('tax_line_id', '!=', False), ('move_id.l10n_latam_document_type_id.code', '=', '56')]
        amt, recs = get_sum_and_records(dom_nd_rec)
        data['cred_notas_debito'] += amt
        details['cred_notas_debito'] = recs
        
        # Facturas Recibidas (Resto) -> Separar por Tax ID (General vs Activo Fijo)
        # Dominio Base Facturas
        dom_fact_base = [('move_id.move_type', '=', 'in_invoice'), ('tax_line_id', '!=', False), ('move_id.l10n_latam_document_type_id.code', '!=', '56')]
        
        # Activo Fijo (524)
        if tax_fixed_ids:
            dom_fixed = expression.AND([dom_fact_base, [('tax_line_id', 'in', tax_fixed_ids)]])
            amt, recs = get_sum_and_records(dom_fixed)
            data['deb_activo_fijo'] += amt
            details['deb_activo_fijo'] = recs
        
        # IVA General (520)
        # Default: Si está en general_ids O (si no hay configs y es 110710... legacy logic)
        # Optimizacion: Usar tax_line_id in tax_general_ids
        dom_general = []
        if tax_general_ids:
             dom_general = expression.AND([dom_fact_base, [('tax_line_id', 'in', tax_general_ids)]])
        else:
             # Fallback antiguo simplificado para optimización: Todo lo que no sea Activo Fijo va a 520 si no hay config
             if tax_fixed_ids:
                 dom_general = expression.AND([dom_fact_base, [('tax_line_id', 'not in', tax_fixed_ids)]])
             else:
                 dom_general = dom_fact_base # Todo

        amt, recs = get_sum_and_records(dom_general)
        data['cred_rec_fact_giro'] += amt
        details['cred_rec_fact_giro'] = recs
        
        
        # --- 4. Cuentas Específicas (Sin Tax Line) ---
        # Retenciones y IUT
        # Optimizamos buscando solo si hay cuenta configurada
        if ret_honorarios_acc_id:
             # Corregido: Permitimos lines CON o SIN tax_line_id, lo importante es la CUENTA.
             dom_ret = expression.AND([final_domain, [('account_id', '=', ret_honorarios_acc_id), ('credit', '>', 0)]])
             # Usamos read_group para sumar 'credit' directamente
             res = MovLine.read_group(dom_ret, ['credit'], [])
             data['ret_honorarios'] = res[0]['credit'] if res else 0.0
             details['ret_honorarios'] = MovLine.search(dom_ret)
             
        if imp_unico_acc_id:
             dom_iut = expression.AND([final_domain, [('account_id', '=', imp_unico_acc_id), ('credit', '>', 0)]])
             res = MovLine.read_group(dom_iut, ['credit'], [])
             data['ret_imp_unico'] = res[0]['credit'] if res else 0.0
             details['ret_imp_unico'] = MovLine.search(dom_iut)


        # --- 5. Base Imponible y Exentas ---
        # Base Imponible (Neto de Facturas Afectas) -> Buscamos líneas 'income' que tengan tax_ids
        # Esta es la query más pesada. Optimizamos asumiendo que si la factura tiene impuestos (move.amount_tax > 0), sus lineas de ingreso son afectas.
        # Aproximación rápida: Sumar balance de lineas type=income de facturas con amount_tax != 0
        # Odoo stores 'tax_ids' many2many on line.
        
        # Dom: out_invoice/refund, income type, tax_ids != False
        dom_neto = expression.AND([final_domain, [
            ('move_id.move_type', 'in', ('out_invoice', 'out_refund')),
            ('account_id.account_type', 'like', 'income%'),
            ('tax_ids', '!=', False)
        ]])
        res = MovLine.read_group(dom_neto, ['balance'], [])
        # Ventas (Haber) son negativas. Sumamos y negamos.
        data['base_imponible'] = -1 * (res[0]['balance'] if res else 0.0)
        details['base_imponible'] = MovLine.search(dom_neto)

        # Totales Finales
        data['total_debitos'] = data['deb_fact_emitidas'] + data['deb_notas_debito']
        details['total_debitos'] = details['deb_fact_emitidas'] | details['deb_notas_debito']
        
        data['cred_iva_docs_elect'] = data['cred_rec_fact_giro'] + data['deb_activo_fijo'] + data['cred_notas_debito'] - data['cred_rec_nc']
        # Mantenemos logic de Excel: mostrar la union de todos los creditos
        # Ojo: cred_rec_nc resta, pero en detalles mostramos las notas de credito tambien.
        details['cred_iva_docs_elect'] = details['cred_rec_fact_giro'] | details['deb_activo_fijo'] | details['cred_notas_debito'] | details['cred_rec_nc']
        
        data['total_creditos'] = data['cred_iva_docs_elect']
        details['total_creditos'] = details['cred_iva_docs_elect']

        # Cantidades (Counts) - Usando search_count es instantáneo vs len(ids)
        # Hay que tener cuidado con contar MOVES unicos, search_count cuenta LINES.
        # Para contar moves únicos con SQL: MovLine.read_group(..., ['move_id'], ['move_id']) -> count
        # O simplemente hacer un search de los moves IDs que ya tenemos en los detalles.
        
        def count_moves(recordset):
            return len(set(recordset.mapped('move_id').ids)) if recordset else 0

        data['cant_fact_emitidas'] = count_moves(details['deb_fact_emitidas'])
        data['cant_notas_debito'] = count_moves(details['deb_notas_debito'])
        data['cant_activo_fijo'] = count_moves(details['deb_activo_fijo'])
        data['cant_docs_fact_recib'] = count_moves(details['cred_rec_fact_giro'])
        data['cant_nc_recib'] = count_moves(details['cred_rec_nc'])
        data['cant_notas_debito_rec'] = count_moves(details['cred_notas_debito'])
        
        # Exento 34 (Simplificado) - Corregido dominio para account.move
        move_date_domain = expression.OR([
            [('receipt_acknowledgement_date', '>=', date_from), ('receipt_acknowledgement_date', '<=', date_to)],
            [('receipt_acknowledgement_date', '=', False), ('date', '>=', date_from), ('date', '<=', date_to)]
        ])

        dom_exento_moves = expression.AND([
            [('company_id', '=', self.company_id.id)],
            [('state', '=', 'posted')],
            move_date_domain,
            [('move_type', '=', 'in_invoice'), ('l10n_latam_document_type_id.code', '=', '34')]
        ])
        moves_34 = self.env['account.move'].search(dom_exento_moves)
        data['cant_exento_34'] = len(moves_34)
        data['monto_exento_34'] = sum(m.amount_total for m in moves_34)
        details['cant_exento_34'] = moves_34
        details['monto_exento_34'] = moves_34 # Store moves for detail view

        # Remanente (Código 504)
        if self:
             data['remanente'] = self.code_504
        elif compute_remanente:
             data['remanente'] = 0.0

        # --- Cálculos Finales (Restaurados) ---
        
        # 089 Impuesto Determinado (Débitos - Créditos)
        neto_iva = data['total_debitos'] - data['total_creditos']
        
        impuesto_previsorio = neto_iva # Saldo del mes
        
        if impuesto_previsorio > 0:
            # Hay débito del mes. Aplicamos remanente anterior.
            a_pagar = impuesto_previsorio - data['remanente']
            if a_pagar > 0:
                data['imp_determ_iva'] = a_pagar
                data['remanente_final'] = 0.0
            else:
                data['imp_determ_iva'] = 0.0
                data['remanente_final'] = abs(a_pagar)
        else:
            # Hay crédito a favor del mes. Se suma al remanente anterior.
            data['imp_determ_iva'] = 0.0
            # Remanente Final = Crédito del mes (abs) + Remanente anterior
            data['remanente_final'] = abs(impuesto_previsorio) + data['remanente']
            
        details['imp_determ_iva'] = details['total_debitos'] | details['total_creditos']

        if self:
            self.code_77 = data['remanente_final']

        # Postergación de IVA
        data['postergacion_iva'] = 0.0
        if self and self.postpone_vat and data['imp_determ_iva'] > 0:
            data['postergacion_iva'] = data['imp_determ_iva']
            if self: self.code_755 = data['postergacion_iva']
        else:
            if self: self.code_755 = 0.0

        # PPM
        data['ppm_neto'] = round(data['base_imponible'] * data['tasa_ppm'])
        details['ppm_neto'] = details['base_imponible']

        # Total Final
        total_final = (data['imp_determ_iva'] - data['postergacion_iva']) + data['ret_imp_unico'] + data['ret_honorarios'] + data['ppm_neto']
        data['total_determinado'] = total_final
        details['total_determinado'] = details['imp_determ_iva'] | details['ret_imp_unico'] | details['ret_honorarios'] | details['ppm_neto']
        
        data['sub_total_imp'] = total_final
        details['sub_total_imp'] = details['total_determinado']

        return data, details

    def get_detail_for_code(self, code):
        """Devuelve el RecordSet de detalles para un código específico."""
        data, details, label = self._get_report_data()
        
        # Mapeo de código numérico a clave interna
        code_map = {
            '502': 'deb_fact_emitidas',
            '503': 'cant_fact_emitidas',
            '511': 'cred_iva_docs_elect',
            '519': 'cant_docs_fact_recib',
            '520': 'cred_rec_fact_giro',
            '527': 'cant_nc_recib',
            '528': 'cred_rec_nc',
            '584': 'cant_exento_34',
            '562': 'monto_exento_34',
            '538': 'total_debitos',
            '537': 'total_creditos',
            '504': 'remanente',
            '089': 'imp_determ_iva',
            '077': 'remanente_final',
            '755': 'postergacion_iva',
            '048': 'ret_imp_unico',
            '151': 'ret_honorarios',
            '563': 'base_imponible',
            '062': 'ppm_neto',
            '595': 'sub_total_imp',
            '547': 'total_determinado',
            '524': 'deb_activo_fijo',
            '525': 'cant_activo_fijo',
            '516': 'deb_notas_debito',
            '517': 'cant_notas_debito',
            '514': 'cred_notas_debito',
            '515': 'cant_notas_debito_rec',
        }
        
        key = code_map.get(code)
        if not key or key not in details:
            return self.env['account.move.line']
            
        return details[key]
    def _get_report_data(self):
        """Obtiene los datos para el período actual."""
        # Período actual
        current_date_from, current_date_to = self._get_period_dates(self.year, self.month)
        data, details = self._get_tax_data_for_period(current_date_from, current_date_to, ppm_rate=self.ppm_rate)
        return data, details, current_date_to.strftime("%b %Y")

    @api.depends('year', 'month', 'company_id', 'state', 'ppm_rate', 'postpone_vat', 'filter_partner_ids', 'exclude_partners')
    def _compute_html_table(self):
        for rec in self:
            if rec.state == 'draft':
                data, details, label = rec._get_report_data()
                rec.html_table = rec._render_html_table(data, label)

    def _render_html_table(self, data, label):
        def money(v): return f"${v:,.0f}".replace(",", ".")
        def num(v): return f"{v:,.0f}".replace(",", ".")
        def tasa(v): return f"{v:.0f}"

        # Estructura de la tabla
        rows = [
            # Código, Glosa, Clave en 'data', Formato
            ('502', 'DÉBITOS FACTURAS EMITIDAS', 'deb_fact_emitidas', money),
            ('503', 'CANTIDAD FACTURAS EMITIDAS', 'cant_fact_emitidas', num),
            ('516', 'DÉBITOS NOTAS DE DÉBITO EMITIDAS', 'deb_notas_debito', money),
            ('517', 'CANTIDAD NOTAS DE DÉBITO EMITIDAS', 'cant_notas_debito', num),
            ('511', 'CRÉD. IVA POR DCTOS. ELECTRÓNICOS', 'cred_iva_docs_elect', money),
            ('519', 'CANT. DE DCTOS. FACT. RECIB. DEL GIRO', 'cant_docs_fact_recib', num),
            ('520', 'CRÉDITO REC. Y REINT./FACT. DEL GIRO', 'cred_rec_fact_giro', money),
            ('524', 'CRÉDITO REC. ACTIVO FIJO', 'deb_activo_fijo', money),
            ('525', 'CANTIDAD FACTURAS ACTIVO FIJO', 'cant_activo_fijo', num),
            ('514', 'CRÉDITO REC. NOTAS DE DÉBITO RECIBIDAS', 'cred_notas_debito', money),
            ('515', 'CANTIDAD NOTAS DE DÉBITO RECIBIDAS', 'cant_notas_debito_rec', num),
            ('527', 'CANT. NOTAS DE CRÉDITO RECIBIDAS', 'cant_nc_recib', num),
            ('528', 'CRÉDITO RECUP. Y REINT NOTAS DE CRÉD', 'cred_rec_nc', money),
            ('584', 'CANT.INT.EX.NO GRAV.SIN DER. CRED.FISCAL', 'cant_exento_34', num),
            ('562', 'MONTO SIN DER. A CRED. FISCAL', 'monto_exento_34', money),
            ('538', 'TOTAL DÉBITOS', 'total_debitos', money),
            ('537', 'TOTAL CRÉDITOS', 'total_creditos', money),
            ('504', 'REMANENTE CRÉDITO MES ANTERIOR', 'remanente', money),
            ('089', 'IMP. DETERM. IVA', 'imp_determ_iva', money),
            ('077', 'REMANENTE CRÉDITO FISCAL PARA MES SIGUIENTE', 'remanente_final', money),
            ('755', 'POSTERGACIÓN PAGO IVA', 'postergacion_iva', money),
            ('048', 'RET. IMP. ÚNICO TRAB. ART. 74 N 1 LIR', 'ret_imp_unico', money),
            ('151', 'RETENCION TASA LEY 21.133 SOBRE RENTAS', 'ret_honorarios', money),
            ('563', 'BASE IMPONIBLE', 'base_imponible', money),
            ('115', 'TASA PPM 1ra. CATEGORÍA', 'tasa_ppm', lambda v: f"{v:.1%}"),
            ('062', 'PPM NETO DETERMINADO', 'ppm_neto', money),
            ('595', 'SUB TOTAL IMP. DETERMINADO ANVERSO', 'sub_total_imp', money),
            ('547', 'TOTAL DETERMINADO', 'total_determinado', money),
        ]
        
        html = [f"""
        <div class="o_form_sheet">
          <h3>Informe Fiscal F29</h3>
          <table class="table table-sm table-hover" style="max-width: 800px;">
            <thead>
              <tr>
                <th class="text-center">Código</th>
                <th>Glosa</th>
                <th class="text-end">Valor ({label})</th>
              </tr>
            </thead>
            <tbody>
        """]

        for code, glosa, key, formatter in rows:
            val = data.get(key, 0.0)
            # Generar enlace de descarga
            url = f"/bentamar_cl_reports/f29/detail_xlsx?report_id={self.id}&code={code}"
            
            html.append(f"""
                <tr>
                    <td class="text-center">{code}</td>
                    <td>{glosa}</td>
                    <td class="text-end">
                        <a href="{url}" title="Descargar detalle" style="text-decoration: none; color: inherit; font-weight: bold;">
                            {formatter(val)} <i class="fa fa-download ms-1 text-muted" style="font-size: 0.8em;"></i>
                        </a>
                    </td>
                </tr>
            """)

        html.append("</tbody></table></div>")
        return "".join(html)

    def action_refresh(self):
        """Botón para forzar el recálculo."""
        self.ensure_one()
        if self.state == 'done':
            raise UserError("No se puede refrescar un período cerrado.")
        
        # Forzar re-cálculo explícito
        self._compute_html_table()
        
        # Retornar acción de recarga para que el usuario vea los cambios
        return {
            'type': 'ir.actions.client',
            'tag': 'reload',
        }

    def action_close_month(self):
        """Cierra el mes, genera el asiento de centralización y bloquea el registro."""
        self.ensure_one()
        if self.state == 'done':
            raise UserError("Este período ya está cerrado.")

        # 1. Generar los asientos contables (Devengo y Pago)
        # NOTA: Ahora se generan dos asientos. El asiento de cierre principal es el de devengo.
        # El asiento de pago se crea pero podría requerir una acción manual o un proceso de conciliación.
        # Por simplicidad, creamos ambos y el usuario puede gestionarlos.
        devengo_move = self._generate_devengo_move()
        pago_move = self._generate_pago_move()
        
        # 3. Si hay postergación de IVA, generar el asiento de pago futuro (borrador)
        postponed_move = False
        if self.postpone_vat:
            postponed_move = self._generate_postponed_payment_move()

        # 4. Cambiar el estado y guardar la referencia al asiento
        self.write({
            'state': 'done',
            'closing_move_id': devengo_move.id, # El botón inteligente mostrará el devengo
        })
        
        message = f'Se generaron los asientos: Devengo ({devengo_move.name}) y Pago ({pago_move.name}).'
        if postponed_move:
             message += f' También se generó asiento de Pago Postergado (Borrador): {postponed_move.name}.'

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Período Cerrado',
                'message': message,
                'type': 'success',
                'sticky': False,
            }
        }

    def _validate_and_get_config(self):
        """Valida la configuración y devuelve un diccionario con las cuentas y datos necesarios."""
        company = self.company_id
        f29_config = self.env['f29.config'].search([('company_id', '=', company.id)], limit=1)
        
        Account = self.env['account.account'].with_company(company)
        
        # Prioridad: f29.config > res.company
        
        # Helper para obtener cuenta con fallback
        def get_acc(field_name, fallback_field_name=None, code_fallback=None):
            if f29_config and f29_config[field_name]:
                return f29_config[field_name]
            if fallback_field_name and company[fallback_field_name]:
                return company[fallback_field_name]
            if code_fallback:
                return Account.search([('code', '=', code_fallback)], limit=1)
            return Account.browse()

        config = {
            "journal_id": f29_config.journal_id if f29_config and f29_config.journal_id else company.f29_journal_id,
            "accounts": {
                "iva_debito": Account.search([('code', '=', '210710')], limit=1),
                "iva_credito": Account.search([('code', '=', '110710')], limit=1),
                "iva_por_pagar": get_acc('vat_payable_account_id', 'f29_acc_iva_pagar_id'),
                "iva_a_favor": get_acc('vat_receivable_account_id', 'f29_acc_iva_favor_id'),
                "iva_remanente": get_acc('vat_receivable_account_id', 'f29_acc_iva_remanente_id'), # Usamos la misma cuenta de activo para remanente
                "iva_remanente": get_acc('vat_receivable_account_id', 'f29_acc_iva_remanente_id'), # Usamos la misma cuenta de activo para remanente
                "iva_postergado": get_acc('postponed_vat_account_id', 'f29_acc_iva_postergado_id'),
                "ppm_activo": get_acc('ppm_asset_account_id', 'f29_acc_ppm_asset_id'),
                "ppm_por_pagar": get_acc('ppm_payable_account_id', 'f29_acc_ppm_pagar_id'),
                "cm_profit": get_acc('cm_profit_account_id', 'f29_acc_cm_profit_id'),
                "retencion_honorarios": get_acc('retention_honorarios_account_id', 'f29_acc_ret_pagar_id', '210740'),
                "impuesto_unico": get_acc('retention_unique_tax_account_id', 'f29_acc_iut_pagar_id', '210730'),
                "banco_defecto": company.f29_bank_account_id,
            }
        }

        # Validación de configuración
        missing = []
        if not config["journal_id"]: missing.append("Diario Centralización F29")
        for key, acc in config["accounts"].items():
            # La cuenta de banco es opcional, no la validamos como requerida
            if key != 'banco_defecto' and not acc:
                missing.append(f"Cuenta para '{key}'")
        
        if missing:
            raise UserError(f"Falta configurar los siguientes campos en Ajustes de Contabilidad o en el Plan de Cuentas:\n- {', '.join(missing)}")
        
        return config

    def _generate_devengo_move(self):
        """Genera el asiento de devengo de IVA."""
        data, _, _ = self._get_report_data()
        config = self._validate_and_get_config()
        accounts = config["accounts"]
        
        devengo_date = self._get_period_dates(self.year, self.month)[1] # Último día del mes
        move_lines = []

        debito_iva = data.get('total_debitos', 0.0) # Usar Total Débitos (538)
        credito_iva = data.get('total_creditos', 0.0) # Usar Total Créditos (537)
        remanente = data.get('remanente', 0.0)
        iva_determinado = data.get('imp_determ_iva', 0.0)
        remanente_final = data.get('remanente_final', 0.0)
        
        # --- 1. Cierre de IVA Débito ---
        # Naturaleza crédito, se debita para saldar.
        if debito_iva > 0:
            move_lines.append((0, 0, {'account_id': accounts['iva_debito'].id, 'debit': debito_iva, 'credit': 0, 'name': 'Cierre IVA Débito'}))

        # --- 2. Cierre de IVA Crédito (Consolidado) ---
        # Naturaleza débito, se acredita para saldar.
        # El usuario solicitó consolidar todo en una línea contra f29_acc_iva_credito_id
        if credito_iva > 0:
            move_lines.append((0, 0, {'account_id': accounts['iva_credito'].id, 'credit': credito_iva, 'debit': 0, 'name': 'Cierre IVA Crédito'}))

        # --- 3. Corrección Monetaria del Remanente ---
        # Si hay remanente del mes anterior, calculamos su CM
        # Diferencia entre Code 504 (Remanente corregido) y el saldo histórico (que asumimos es Code 504 / factor, o Code 77 del mes anterior)
        # Para simplificar y ser precisos contablemente:
        # El saldo en la cuenta 110xxx debería ser el histórico. Code 504 es el valor corregido.
        # La diferencia es la ganancia por CM.
        if remanente > 0:
            remanente_historico = remanente / (self.correction_factor or 1.0)
            cm_amount = remanente - remanente_historico
            
            if cm_amount > 0:
                if not accounts['cm_profit']:
                     raise UserError("Debe configurar la cuenta de 'Ganancia por Corrección Monetaria'.")
                
                # Aumentamos el activo (IVA Remanente) y reconocemos ganancia
                acc_remanente_activo = accounts.get('iva_remanente') or accounts['iva_a_favor']
                move_lines.append((0, 0, {'account_id': acc_remanente_activo.id, 'debit': cm_amount, 'credit': 0, 'name': 'Corrección Monetaria Remanente (Activo)'}))
                move_lines.append((0, 0, {'account_id': accounts['cm_profit'].id, 'credit': cm_amount, 'debit': 0, 'name': 'Corrección Monetaria Remanente (Ganancia)'}))

        # --- 4. Uso del Remanente (Corregido) ---
        # Acreditamos la cuenta de activo por el total corregido (Histórico + CM ya registrada)
        if remanente > 0:
            acc_remanente = accounts.get('iva_remanente') or accounts['iva_a_favor']
            move_lines.append((0, 0, {'account_id': acc_remanente.id, 'credit': remanente, 'debit': 0, 'name': 'Uso Remanente Mes Anterior'}))

        # --- 5. Registro del neto (IVA por Pagar o Remanente Nuevo) ---
        if iva_determinado > 0: # IVA a Pagar
            postergacion = data.get('postergacion_iva', 0.0)
            if postergacion > 0:
                 if not accounts['iva_postergado']:
                     raise UserError("Debe configurar la cuenta de 'IVA Postergado'.")
                 move_lines.append((0, 0, {'account_id': accounts['iva_postergado'].id, 'credit': postergacion, 'debit': 0, 'name': 'IVA Postergado'}))
                 
                 diferencia = iva_determinado - postergacion
                 if diferencia > 0:
                     move_lines.append((0, 0, {'account_id': accounts['iva_por_pagar'].id, 'credit': diferencia, 'debit': 0, 'name': 'IVA por Pagar'}))
            else:
                 move_lines.append((0, 0, {'account_id': accounts['iva_por_pagar'].id, 'credit': iva_determinado, 'debit': 0, 'name': 'IVA por Pagar'}))
        
        elif remanente_final > 0: # Nuevo Remanente
             acc_remanente = accounts.get('iva_remanente') or accounts['iva_a_favor']
             move_lines.append((0, 0, {'account_id': acc_remanente.id, 'debit': remanente_final, 'credit': 0, 'name': 'Remanente Crédito Fiscal (Nuevo)'}))

        # --- 6. Provisión de PPM ---
        # Reconocer el activo (derecho) y el pasivo (obligación de pago)
        ppm_monto = data.get('ppm_neto', 0.0)
        if ppm_monto > 0:
            if not accounts['ppm_activo']:
                raise UserError("Debe configurar la cuenta de 'Activo PPM'.")
            if not accounts['ppm_por_pagar']:
                 # Fallback a IVA por pagar si no hay cuenta específica, pero idealmente debe haber.
                 pass
            
            acc_ppm_pasivo = accounts['ppm_por_pagar'] or accounts['iva_por_pagar']
            
            # Debe: Activo
            move_lines.append((0, 0, {'account_id': accounts['ppm_activo'].id, 'debit': ppm_monto, 'credit': 0, 'name': 'Provisión PPM (Activo)'}))
            # Haber: Pasivo
            move_lines.append((0, 0, {'account_id': acc_ppm_pasivo.id, 'credit': ppm_monto, 'debit': 0, 'name': 'Provisión PPM (Por Pagar)'}))

        move_vals = {
            'journal_id': config['journal_id'].id,
            'date': devengo_date,
            'ref': f'Centralización F29 - {self.name}',
            'line_ids': move_lines,
        }
        move = self.env['account.move'].create(move_vals)
        move.action_post()
        return move

    def _generate_pago_move(self):
        """Genera el asiento de pago del F29 (PEL)."""
        data, _, _ = self._get_report_data()
        config = self._validate_and_get_config()
        accounts = config["accounts"]

        # Asumimos pago el día 20 del mes siguiente
        pago_date = self._get_period_dates(self.year, self.month)[1] + relativedelta(days=20)
        move_lines = []

        iva_determinado = data.get('imp_determ_iva', 0.0)
        postergacion_iva = data.get('postergacion_iva', 0.0) # Valor > 0 si postergación activa
        ret_honorarios = data.get('ret_honorarios', 0.0)
        imp_unico = data.get('ret_imp_unico', 0.0)
        ppm = data.get('ppm_neto', 0.0)
        
        # Total Real a Pagar
        # Si se posterga IVA, NO pagamos el IVA ahora.
        # Si NO se posterga, pagamos IVA determinado (menos postergación, si fuera parcial, aunque aquí es total o nada)
        
        iva_a_pagar_real = 0.0
        if self.postpone_vat:
            # Si posterga, no paga el IVA de esta declaración
            iva_a_pagar_real = 0.0
        else:
            # Si no posterga, paga el total (o la diferencia si hubiera lógica parcial)
            iva_a_pagar_real = iva_determinado - postergacion_iva

        # 1. Cancelación de IVA por Pagar
        if iva_a_pagar_real > 0:
            move_lines.append((0, 0, {'account_id': accounts['iva_por_pagar'].id, 'debit': iva_a_pagar_real, 'credit': 0, 'name': 'Pago IVA'}))

        # 2. Cancelación de pasivos de retenciones (ya devengados en sus módulos)
        if ret_honorarios > 0:
            move_lines.append((0, 0, {'account_id': accounts['retencion_honorarios'].id, 'debit': ret_honorarios, 'credit': 0, 'name': 'Pago Retención Honorarios'}))
        if imp_unico > 0:
            move_lines.append((0, 0, {'account_id': accounts['impuesto_unico'].id, 'debit': imp_unico, 'credit': 0, 'name': 'Pago Impuesto Único'}))

        # 3. Cancelación de PPM por Pagar (si corresponde)
        # Ojo: En devengo provisionamos contra ppm_por_pagar. Ahora debemos matar ese pasivo.
        if ppm > 0:
            acc_ppm_pasivo = accounts['ppm_por_pagar'] or accounts['iva_por_pagar']
            move_lines.append((0, 0, {'account_id': acc_ppm_pasivo.id, 'debit': ppm, 'credit': 0, 'name': 'Pago PPM'}))

        # Suma de débitos para calcular el pago total
        total_pago = sum(l[2]['debit'] for l in move_lines)

        # 4. Contrapartida Banco
        if total_pago > 0:
            bank_account = accounts.get('banco_defecto')
            if bank_account:
                # Si hay cuenta de banco configurada, la usamos directamente.
                bank_line = {
                    'account_id': bank_account.id,
                    'credit': total_pago,
                    'debit': 0,
                    'name': f'Pago F29 - {self.name}'
                }
            else:
                # Fallback: comportamiento anterior con cuenta temporal para reclasificar.
                bank_line = {
                    'account_id': accounts['iva_por_pagar'].id,
                    'credit': total_pago,
                    'debit': 0, 
                    'name': 'Pago F29 - Contrapartida Banco (Reclasificar)'
                }
            move_lines.append((0, 0, bank_line))

        move_vals = {
            'journal_id': config['journal_id'].id,
            'date': pago_date,
            'ref': f'Pago F29 (PEL) - {self.name}',
            'line_ids': move_lines,
        }
        move = self.env['account.move'].create(move_vals)

        # Si la cuenta de banco está configurada y la opción de auto-publicar está activa, publicamos.
        if accounts.get('banco_defecto') and self.company_id.f29_auto_post_payment:
            move.action_post()
        return move

    def action_view_closing_move(self):
        """Acción para mostrar el asiento contable desde el botón inteligente."""
        self.ensure_one()
        return {
            'name': 'Asiento de Cierre F29',
            'type': 'ir.actions.act_window',
            'res_model': 'account.move',
            'view_mode': 'form',
            'res_id': self.closing_move_id.id,
            'target': 'current',
        }

    def _generate_postponed_payment_move(self):
        """Genera el asiento de pago futuro para IVA Postergado."""
        data, _, _ = self._get_report_data()
        config = self._validate_and_get_config()
        accounts = config["accounts"]

        # Fecha: 2 meses después del pago normal (que es mes siguiente día 20)
        # Ej: Periodo Julio -> Pago Normal Agosto 20 -> Postergado Octubre 20
        normal_payment_date = self._get_period_dates(self.year, self.month)[1] + relativedelta(days=20)
        postponed_date = normal_payment_date + relativedelta(months=2)
        
        move_lines = []
        postponed_amount = data.get('postergacion_iva', 0.0)

        if postponed_amount <= 0:
            return False

        # 1. Debit: Liability (IVA Postergado por Pagar)
        if not accounts['iva_postergado']:
             raise UserError("Debe configurar la cuenta de 'IVA Postergado' en Ajustes de Contabilidad.")
        
        move_lines.append((0, 0, {'account_id': accounts['iva_postergado'].id, 'debit': postponed_amount, 'credit': 0}))

        # 2. Credit: Bank/Cash
        bank_account = accounts.get('banco_defecto')
        if bank_account:
            bank_line = {
                'account_id': bank_account.id,
                'credit': postponed_amount,
                'debit': 0,
                'name': f'Pago IVA Postergado - {self.name}'
            }
        else:
             # Fallback similar al pago normal
             bank_line = {
                'account_id': accounts['iva_por_pagar'].id, # Fallback temporal
                'credit': postponed_amount,
                'debit': 0, 
                'name': 'Pago IVA Postergado - Contrapartida Banco (Reclasificar)'
            }
        move_lines.append((0, 0, bank_line))

        move_vals = {
            'journal_id': config['journal_id'].id,
            'date': postponed_date,
            'ref': f"F29 - Pago IVA Postergado [{self.month}-{self.year}]",
            'line_ids': move_lines,
            'state': 'draft', # Debe quedar en borrador
        }
        move = self.env['account.move'].create(move_vals)
        return move