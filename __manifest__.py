{
    "name": "Bentamar: Reportes Contables Chile",
    "version": "18.0.1.0.0",
    "summary": "Informes contables formato chileno + parámetros F29",
    "author": "Bentamar SPA",
    "website": "https://bentamar.cl",
    "license": "LGPL-3",
    "depends": [
        "base",
        "account",
        "om_account_accountant",  # si NO usas OdooMates, quita esta línea
    ],
    "data": [
        # Por ahora solo la vista de ajustes para no romper el frontend
        "views/res_config_settings_views.xml",
        # Luego re-agregamos, en este orden:
         "security/ir.model.access.csv",
         "data/paperformat.xml",
         'views/utm_value_views.xml',
        'views/f29_config_views.xml',
        'views/balance_board_views.xml',
        'views/f29_report_views.xml',
        'views/menu.xml',
        'views/account_move_view.xml',
         "report/report_actions.xml",
         "report/balance_pdf.xml",
    ],
    "application": False,
    "installable": True,
}
