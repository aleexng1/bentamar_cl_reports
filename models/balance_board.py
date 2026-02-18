from odoo import api, fields, models
from datetime import date
from odoo.exceptions import UserError


class ClBalanceBoard(models.TransientModel):
    _name = "cl.balance.board"
    _description = "Panel Balance (CL)"
    _transient_max_hours = 24

    @api.constrains("date_from", "date_to")
    def _check_dates(self):
        for rec in self:
            if rec.date_from and rec.date_to and rec.date_from > rec.date_to:
                raise UserError("La Fecha inicial no puede ser posterior a la Fecha final.")

    # Filtros
    company_id = fields.Many2one("res.company", required=True, default=lambda s: s.env.company)
    date_from = fields.Date(required=True, default=lambda self: date.today().replace(day=1),
                            help="Fecha inicial del análisis (incluida).")
    date_to = fields.Date(required=True, default=lambda self: date.today(),
                          help="Fecha final del análisis (incluida).")

    # NUEVO: modo de fecha
    date_mode = fields.Selection([
        ("range", "Rango de fechas (desde–hasta)"),
        ("to_date", "Acumulado hasta la fecha final"),
    ], default="range", required=True, string="Modo de fecha",
       help="• Rango: apertura < fecha inicial + movimientos entre fecha inicial y final.\n"
            "• Acumulado: saldo acumulado hasta la fecha final.")

    target_move = fields.Selection([("posted", "Asientos registrados"), ("all", "Todos")],
                                   default="posted", required=True)
    journal_ids = fields.Many2many("account.journal", string="Diarios")

    # NUEVO: filtro de cuentas
    account_ids = fields.Many2many("account.account", string="Cuentas contables")

    # NUEVO: filtro de partners
    filter_partner_ids = fields.Many2many("res.partner", string="Contactos")
    exclude_partners = fields.Boolean("Excluir seleccionados", default=False,
                                      help="Si se marca, se mostrarán todos los asientos EXCEPTO los relacionados con los contactos seleccionados.")

    view_mode = fields.Selection([
        ("balance_general", "Balance general"),
        ("balance8", "Balanza fiscal chilena (8 columnas)"),
        ("income_statement", "Estado de Resultados"),
    ], default="balance_general", required=True, string="Formato")

    html_table = fields.Html(string="Vista", compute="_compute_html_table", sanitize=False, store=False)


    # ————— Utilidades
    def _posted_domain_sql(self):
        return "m.state = 'posted'" if self.target_move == "posted" else "1=1"

    def _where_params(self, opening=False):
        where = ["l.company_id = %s"]
        params = [self.company_id.id]

        # Modo de fecha
        if self.date_mode == "to_date":
            if opening:
                # sin saldo inicial explícito: todo va al periodo acumulado
                return "0=1", []  # fuerza 0 para apertura
            else:
                where.append("l.date <= %s")
                params.append(self.date_to)
        else:
            # Rango clásico: apertura < date_from y periodo entre [date_from, date_to]
            if opening:
                where.append("l.date < %s")
                params.append(self.date_from)
            else:
                where += ["l.date >= %s", "l.date <= %s"]
                params += [self.date_from, self.date_to]

        # Diarios
        if self.journal_ids:
            where.append("l.journal_id IN %s")
            params.append(tuple(self.journal_ids.ids))

        # Cuentas (NUEVO)
        if self.account_ids:
            where.append("l.account_id IN %s")
            params.append(tuple(self.account_ids.ids))

        # Partners (NUEVO - Refinado a nivel Move + Jerarquía + Subconsulta SQL explícita)
        if self.filter_partner_ids:
            # Expandir selección para incluir sucursales/hijos
            all_partners = self.env['res.partner'].search([('id', 'child_of', self.filter_partner_ids.ids)])
            
            if self.exclude_partners:
                # Excluir: DOBLE VALIDACIÓN (Strict Exclusion)
                # Se excluye si el Partner del Asiento (m) está en la lista O si el Partner de la Línea (l) está en la lista.
                # Por tanto, para que una línea se muestre, debe cumplir AMBAS condiciones:
                # 1. (m.partner_id NO es X)
                # 2. (l.partner_id NO es X)
                
                # Condición 1: Move Partner
                where.append("(m.partner_id IS NULL OR m.partner_id NOT IN %s)")
                params.append(tuple(all_partners.ids))
                
                # Condición 2: Line Partner
                where.append("(l.partner_id IS NULL OR l.partner_id NOT IN %s)")
                params.append(tuple(all_partners.ids))
            else:
                # Solo estos: Usamos subconsulta o IN directo. IN directo a m.partner_id es seguro.
                # "AND m.partner_id IN ..."
                where.append("m.partner_id IN %s")
                params.append(tuple(all_partners.ids))

        # Estado
        where.append(self._posted_domain_sql())

        return " AND ".join(where), params


    def _opening_by_account(self):
        ws, ps = self._where_params(opening=True)
        # Si la condición WHERE es '0=1', no tiene sentido ejecutar la consulta.
        if ws == "0=1":
            return {}
        q = f"""
            SELECT l.account_id, COALESCE(SUM(l.debit-l.credit),0)
            FROM account_move_line l
            JOIN account_move m ON m.id=l.move_id
            WHERE {ws}
            GROUP BY l.account_id
        """
        self.env.cr.execute(q, ps)
        return dict(self.env.cr.fetchall())

    def _period_by_account(self):
        ws, ps = self._where_params(opening=False)
        q = f"""
            SELECT l.account_id, SUM(l.debit) AS debit, SUM(l.credit) AS credit
            FROM account_move_line l
            JOIN account_move m ON m.id=l.move_id
            WHERE {ws}
            GROUP BY l.account_id
        """
        self.env.cr.execute(q, ps)
        return {r[0]: (r[1] or 0.0, r[2] or 0.0) for r in self.env.cr.fetchall()}

    def _period_by_account(self):
        ws, ps = self._where_params(opening=False)
        q = f"""
            SELECT l.account_id, SUM(l.debit) AS debit, SUM(l.credit) AS credit
            FROM account_move_line l
            JOIN account_move m ON m.id=l.move_id
            WHERE {ws}
            GROUP BY l.account_id
        """
        self.env.cr.execute(q, ps)
        return {r[0]: (r[1] or 0.0, r[2] or 0.0) for r in self.env.cr.fetchall()}

    def get_detail_sql(self, account_id):
        """Devuelve (sql, params) para obtener el detalle de movimientos."""
        ws, ps = self._where_params(opening=False)
        
        # Filtro adicional por cuenta
        ws += " AND l.account_id = %s"
        ps.append(account_id)
        
        # Optimización: Seleccionar solo columnas necesarias evitar carga innecesaria
        q = f"""
            SELECT l.date, m.name, p.name, l.name, l.debit, l.credit
            FROM account_move_line l
            JOIN account_move m ON m.id=l.move_id
            LEFT JOIN res_partner p ON p.id=l.partner_id
            WHERE {ws}
            ORDER BY l.date, m.name
        """
        return q, ps

    def _classify_account_for_8_cols(self, account):
        """Clasifica una cuenta para el balance de 8 columnas."""
        # Usamos internal_group para Activo, Pasivo, Patrimonio
        group = getattr(account, "internal_group", "")
        if group in ('asset', 'liability', 'equity'):
            return 'inventario'

        # Usamos account_type para Ingresos/Gastos
        atype = getattr(account, "account_type", "") or ""
        if atype.startswith('income') or atype.startswith('expense'):
            return 'resultado'

        # Fallback: si no se puede clasificar, se trata como de inventario/balance
        return 'inventario'

    def _lines_balance8(self):
        opening = self._opening_by_account()
        period = self._period_by_account()
        Account = self.env["account.account"]
        ids = list(set(opening.keys()) | set(period.keys()))
        if not ids:
            return [], {} # Líneas y totales
        accs = {a.id: a for a in Account.browse(ids)}
        lines = []
        totals = {k: 0.0 for k in ['debe', 'haber', 's_deudor', 's_acreedor', 'activo', 'pasivo', 'perdida', 'ganancia']}

        for aid in sorted(ids, key=lambda x: accs[x].code or ""):
            acc = accs[aid]
            si = opening.get(aid, 0.0)
            deb, cre = period.get(aid, (0.0, 0.0))
            sf = si + (deb - cre)

            classification = self._classify_account_for_8_cols(acc)

            line = {
                "id": acc.id,
                "code": acc.code or "",
                "name": acc.name or "",
                "debe": deb,
                "haber": cre,
                "s_deudor": sf if sf > 0 else 0.0,
                "s_acreedor": -sf if sf < 0 else 0.0,
                "activo": sf if classification == 'inventario' and sf > 0 else 0.0,
                "pasivo": -sf if classification == 'inventario' and sf < 0 else 0.0,
                "perdida": sf if classification == 'resultado' and sf > 0 else 0.0,
                "ganancia": -sf if classification == 'resultado' and sf < 0 else 0.0,
            }
            lines.append(line)
            for k in totals:
                totals[k] += line.get(k, 0.0)

        # --- Añadir línea de Resultado del Ejercicio para cuadrar ---
        resultado_ejercicio = totals['ganancia'] - totals['perdida']
        resultado_line = {
            "code": "",
            "name": "Resultado del Ejercicio",
            "debe": 0.0, "haber": 0.0, "s_deudor": 0.0, "s_acreedor": 0.0,
            "activo": 0.0, "pasivo": 0.0, "perdida": 0.0, "ganancia": 0.0,
            "is_total": True, # flag para estilo
        }
        if resultado_ejercicio > 0: # Ganancia
            resultado_line['perdida'] = resultado_ejercicio
            resultado_line['pasivo'] = resultado_ejercicio
        elif resultado_ejercicio < 0: # Pérdida
            resultado_line['ganancia'] = -resultado_ejercicio
            resultado_line['activo'] = -resultado_ejercicio

        lines.append(resultado_line)

        # Recalcular totales finales
        for k in totals:
            totals[k] += resultado_line.get(k, 0.0)

        return lines, totals

    def _lines_balance_general(self):
        """Agrupa por grupo interno: asset/pasivo/equity. Siempre retorna dict."""
        buckets = {"asset": [], "liability": [], "equity": []}
        opening = self._opening_by_account()
        period = self._period_by_account()
        ids = list(set(opening.keys()) | set(period.keys()))
        if not ids:
            return buckets

        Account = self.env["account.account"]
        accs = {a.id: a for a in Account.browse(ids)}

        def detect_group(acc):
            grp = getattr(acc, "internal_group", False)
            if grp:
                return grp
            atype = getattr(acc, "account_type", "") or ""
            if atype.startswith("asset"): return "asset"
            if atype.startswith("liability"): return "liability"
            if atype.startswith("equity"): return "equity"
            return "asset"  # Fallback por defecto a Activos

        for aid in ids:
            acc = accs[aid]
            group = detect_group(acc)
            si = opening.get(aid, 0.0)
            deb, cre = period.get(aid, (0.0, 0.0))
            sf = si + (deb - cre)
            if group in buckets:
                buckets[group].append((acc, si, deb, cre, sf))

        for k in buckets:
            buckets[k].sort(key=lambda t: t[0].code or "")
        return buckets

    def _lines_income_statement(self):
        """Prepara los datos para el Estado de Resultados."""
        period = self._period_by_account()
        if not period:
            return {}, {}

        Account = self.env["account.account"]
        accs = {a.id: a for a in Account.browse(list(period.keys()))}

        # Mapeo de tipos de cuenta a secciones del EE.RR.
        # El orden es importante para la presentación.
        structure = {
            'income': {'name': 'Ingresos', 'sign': -1, 'accounts': []},
            'cost_of_revenue': {'name': 'Costo de Ingresos', 'sign': 1, 'accounts': []},
            'expense': {'name': 'Gastos de Administración y Ventas', 'sign': 1, 'accounts': []},
            'depreciation': {'name': 'Depreciación', 'sign': 1, 'accounts': []},
            'other_income': {'name': 'Otros Ingresos', 'sign': -1, 'accounts': []},
            'other_expense': {'name': 'Otros Gastos (no operacionales)', 'sign': 1, 'accounts': []},
            'income_tax': {'name': 'Impuesto a la Renta', 'sign': 1, 'accounts': []},
        }

        for aid, (deb, cre) in period.items():
            acc = accs.get(aid)
            if not acc: continue

            atype = getattr(acc, 'account_type', '')
            # --- Lógica de clasificación para EE.RR. ---
            if atype == 'expense_direct_cost':
                atype = 'cost_of_revenue'
            elif atype == 'income_other':
                atype = 'other_income'
            elif atype == 'expense_depreciation':
                atype = 'depreciation'
            # NOTA: Para 'other_expense' y 'income_tax', Odoo no tiene tipos estándar.
            # Se recomienda crear cuentas específicas y filtrarlas aquí por código o tag si es necesario,
            # o usar el tipo 'expense' y se agruparán en 'Gastos de Administración y Ventas'.
            elif atype == 'expense':
                atype = 'expense'

            if atype in structure:
                balance = deb - cre
            if atype in structure:
                balance = deb - cre
                structure[atype]['accounts'].append({
                    'id': acc.id,
                    'code': acc.code,
                    'name': acc.name,
                    'balance': balance * structure[atype]['sign']
                })

        # Calcular subtotales
        for key, section in structure.items():
            section['total'] = sum(a['balance'] for a in section['accounts'])

        # Cálculo correcto de subtotales
        income_total = structure['income']['total']
        cost_total = structure['cost_of_revenue']['total']
        gross_profit = income_total - cost_total
        op_income = gross_profit - structure['expense']['total'] - structure['depreciation']['total']
        pre_tax_income = op_income + structure['other_income']['total'] - structure['other_expense']['total']
        net_income = pre_tax_income - structure['income_tax']['total']
        
        totals = {'gross_profit': gross_profit, 'op_income': op_income, 
                  'pre_tax_income': pre_tax_income, 'net_income': net_income}
        return structure, totals

    # ————— Render HTML
    @api.depends("company_id", "date_from", "date_to", "target_move", "journal_ids", "view_mode", "date_mode", "account_ids")
    def _compute_html_table(self):
        for rec in self:
            if rec.view_mode == "balance8":
                lines, totals = rec._lines_balance8()
                rec.html_table = rec._render_html_balance8(lines, totals)
            elif rec.view_mode == "income_statement":
                structure, totals = rec._lines_income_statement()
                rec.html_table = rec._render_html_income_statement(structure, totals)
            else:
                buckets = rec._lines_balance_general()
                rec.html_table = rec._render_html_balance_general(buckets)


    def _render_html_balance8(self, lines, totals):
        fmt = self.env.company.currency_id
        def money(v):  # QWeb hace el formato, pero en HTML usamos str simple
            return f"{v:,.0f}".replace(",", ".")
        head = """
        <div class="o_form_sheet">
          <h3>Reporte: Balanza fiscal chilena (8 columnas)</h3>
          <p><b>Empresa:</b> %s &nbsp; | &nbsp; <b>Periodo:</b> %s — %s</p>
          <table class="table table-sm table-striped" style="font-size:12px;">
            <thead><tr>
              <th rowspan="2">Código</th><th rowspan="2">Cuenta</th>
              <th colspan="2" class="text-center">Sumas</th>
              <th colspan="2" class="text-center">Saldos</th>
              <th colspan="2" class="text-center">Inventario</th>
              <th colspan="2" class="text-center">Resultados</th>
            </tr><tr>
              <th class="text-end">Debe</th><th class="text-end">Haber</th>
              <th class="text-end">Deudor</th><th class="text-end">Acreedor</th>
              <th class="text-end">Activo</th><th class="text-end">Pasivo</th>
              <th class="text-end">Pérdida</th><th class="text-end">Ganancia</th>
            </tr></thead><tbody>""" % (self.company_id.name, self.date_from, self.date_to)
        body = "".join([
            f"<tr{' style=\"font-weight:bold;\"' if l.get('is_total') else ''}>"
            f"<td>{l['code']}</td><td>{l['name']}</td>"
            f"<td class='text-end'>{money(l['debe'])}</td>"
            f"<td class='text-end'>{money(l['haber'])}</td>"
            f"<td class='text-end'>{money(l['s_deudor'])}</td>"
            f"<td class='text-end'>{money(l['s_acreedor'])}</td>"
            f"<td class='text-end'>{money(l['activo'])}</td>"
            f"<td class='text-end'>{money(l['pasivo'])}</td>"
            f"<td class='text-end'>{money(l['perdida'])}</td>"
            f"<td class='text-end'>{money(l['ganancia'])}"
            f"{ (' <a href=\"/bentamar_cl_reports/balance/detail_xlsx?account_id=%s&date_from=%s&date_to=%s&target_move=%s&company_id=%s&date_mode=%s\" title=\"Descargar Detalle\"><i class=\"fa fa-download ms-1 text-muted\"></i></a>' % (l['id'], self.date_from, self.date_to, self.target_move, self.company_id.id, self.date_mode)) if l.get('id') and not l.get('is_total') else '' }"
            f"</td></tr>"
        for l in lines])
        foot = f"""
            </tbody><tfoot><tr style='font-weight:bold;'>
            <td colspan="2">Totales</td>
            <td class='text-end'>{money(totals['debe'])}</td><td class='text-end'>{money(totals['haber'])}</td>
            <td class='text-end'>{money(totals['s_deudor'])}</td><td class='text-end'>{money(totals['s_acreedor'])}</td>
            <td class='text-end'>{money(totals['activo'])}</td><td class='text-end'>{money(totals['pasivo'])}</td>
            <td class='text-end'>{money(totals['perdida'])}</td><td class='text-end'>{money(totals['ganancia'])}</td></tr></tfoot></table></div>"""
        return head + body + foot

    def _render_html_balance_general(self, buckets):
        def money(v): return f"{v:,.0f}".replace(",", ".")

        sections = [("asset", "Activos"), ("liability", "Pasivos"), ("equity", "Patrimonio")]
        html = [f"""
        <div class="o_form_sheet">
          <h3>Reporte: Balance general</h3>
          <p><b>Empresa:</b> {self.company_id.name} &nbsp; | &nbsp; <b>Periodo:</b> {self.date_from} — {self.date_to}</p>
          <table class="table table-sm table-striped" style="font-size:12px;">
            <thead><tr>
              <th>Código</th><th>Cuenta</th><th class="text-end">Saldo Inicial</th>
              <th class="text-end">Debe</th><th class="text-end">Haber</th><th class="text-end">Saldo Final</th>
            </tr></thead><tbody>"""]

        total_asset = total_liability = total_equity = 0.0
        for key, title in sections:
            html.append(f"<tr><td colspan='6'><b>{title}</b></td></tr>")
            subtotal_si = subtotal_deb = subtotal_cre = subtotal_sf = 0.0
            for acc, si, deb, cre, sf in buckets.get(key, []):
                subtotal_si += si
                subtotal_deb += deb
                subtotal_cre += cre
                subtotal_sf += sf
                html.append(f"<tr><td>{acc.code or ''}</td><td>{acc.name or ''}</td>"
                            f"<td class='text-end'>{money(si)}</td>"
                            f"<td class='text-end'>{money(deb)}</td>"
                            f"<td class='text-end'>{money(cre)}</td>"
                            f"<td class='text-end'>{money(sf)}"
                            f" <a href='/bentamar_cl_reports/balance/detail_xlsx?account_id={acc.id}&date_from={self.date_from}&date_to={self.date_to}&target_move={self.target_move}&company_id={self.company_id.id}&date_mode={self.date_mode}' title='Descargar Detalle'><i class='fa fa-download ms-1 text-muted'></i></a>"
                            f"</td></tr>")
            html.append(f"<tr><td></td><td><i>Subtotal {title}</i></td>"
                        f"<td class='text-end'><i>{money(subtotal_si)}</i></td>"
                        f"<td class='text-end'><i>{money(subtotal_deb)}</i></td>"
                        f"<td class='text-end'><i>{money(subtotal_cre)}</i></td>"
                        f"<td class='text-end'><i>{money(subtotal_sf)}</i></td></tr>")
            if key == "asset": total_asset = subtotal_sf
            if key == "liability": total_liability = subtotal_sf
            if key == "equity": total_equity = subtotal_sf
        html.append(f"<tr><td colspan='5'><b>Activos</b></td><td class='text-end'><b>{money(total_asset)}</b></td></tr>")
        html.append(f"<tr><td colspan='5'><b>Pasivos + Patrimonio</b></td><td class='text-end'><b>{money(total_liability + total_equity)}</b></td></tr>")
        html.append("</tbody></table></div>")
        return "".join(html)

    def _render_html_income_statement(self, structure, totals):
        def money(v): return f"{v:,.0f}".replace(",", ".")
        html = [f"""
        <div class="o_form_sheet">
          <h3>Reporte: Estado de Resultados</h3>
          <p><b>Empresa:</b> {self.company_id.name} &nbsp; | &nbsp; <b>Periodo:</b> {self.date_from} — {self.date_to}</p>
          <table class="table table-sm" style="font-size:12px; max-width: 800px;">
        """]

        def render_section(key, title_override=None):
            section = structure.get(key)
            if not section or not section['accounts']: return ""
            s_html = [f"<tr><td colspan='2'><b>{title_override or section['name']}</b></td></tr>"]
            for acc in section['accounts']:
                # Validar que tenga ID para mostrar el link
                link_html = ""
                if acc.get('id'):
                     link_html = f" <a href='/bentamar_cl_reports/balance/detail_xlsx?account_id={acc['id']}&date_from={self.date_from}&date_to={self.date_to}&target_move={self.target_move}&company_id={self.company_id.id}&date_mode={self.date_mode}' title='Descargar Detalle'><i class='fa fa-download ms-1 text-muted'></i></a>"
                
                s_html.append(f"<tr><td style='padding-left: 20px;'>{acc['name']} ({acc['code']})</td>"
                              f"<td class='text-end'>{money(acc['balance'])}"
                              f"{link_html}"
                              f"</td></tr>")
            s_html.append(f"<tr><td><b>Total {title_override or section['name']}</b></td><td class='text-end'><b>{money(section['total'])}</b></td></tr>")
            return "".join(s_html)
            return "".join(s_html)

        # Renderizar secciones en orden
        html.append(render_section('income'))
        html.append(render_section('cost_of_revenue', 'Menos: Costo de Ingresos'))
        html.append(f"<tr style='border-top: 1px solid black;'><td class='pt-3'><h4>Ganancia Bruta</h4></td><td class='text-end pt-3'><h4>{money(totals['gross_profit'])}</h4></td></tr>")
        
        html.append(render_section('expense', 'Menos: Gastos de Administración y Ventas'))
        html.append(render_section('depreciation', 'Menos: Depreciación'))
        html.append(f"<tr style='border-top: 1px solid black;'><td class='pt-3'><h4>Ingreso de Operación</h4></td><td class='text-end pt-3'><h4>{money(totals['op_income'])}</h4></td></tr>")

        html.append(render_section('other_income', 'Más: Otros Ingresos'))
        html.append(render_section('other_expense', 'Menos: Otros Gastos'))
        html.append(f"<tr style='border-top: 1px solid black;'><td class='pt-3'><h4>Resultado antes de Impuesto</h4></td><td class='text-end pt-3'><h4>{money(totals['pre_tax_income'])}</h4></td></tr>")

        html.append(render_section('income_tax', 'Menos: Impuesto a la Renta'))

        html.append(f"""
            <tr style='border-top: 2px solid black; border-bottom: 2px solid black;'>
                <td class='py-3'><h3>Ganancia Neta (Resultado del Ejercicio)</h3></td>
                <td class='text-end py-3'><h3>{money(totals['net_income'])}</h3></td>
            </tr>
        """)

        html.append("</table></div>")
        return "".join(html)


    # ————— Botones: PDF y XLSX
    def action_print_pdf(self):
        self.ensure_one()
        if self.view_mode == 'income_statement':
            report_action = self.env.ref("bentamar_cl_reports.action_report_cl_income_statement_pdf")
        else:
            report_action = self.env.ref("bentamar_cl_reports.action_report_cl_balance_board_pdf")
        return report_action.report_action(self)

    def action_export_xlsx(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_url",
            "url": f"/bentamar_cl_reports/balance/xlsx?board_id={self.id}",
            "target": "self",
        }
