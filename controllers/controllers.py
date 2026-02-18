# -*- coding: utf-8 -*-
# from odoo import http


# class BentamarClReports(http.Controller):
#     @http.route('/bentamar_cl_reports/bentamar_cl_reports', auth='public')
#     def index(self, **kw):
#         return "Hello, world"

#     @http.route('/bentamar_cl_reports/bentamar_cl_reports/objects', auth='public')
#     def list(self, **kw):
#         return http.request.render('bentamar_cl_reports.listing', {
#             'root': '/bentamar_cl_reports/bentamar_cl_reports',
#             'objects': http.request.env['bentamar_cl_reports.bentamar_cl_reports'].search([]),
#         })

#     @http.route('/bentamar_cl_reports/bentamar_cl_reports/objects/<model("bentamar_cl_reports.bentamar_cl_reports"):obj>', auth='public')
#     def object(self, obj, **kw):
#         return http.request.render('bentamar_cl_reports.object', {
#             'object': obj
#         })

