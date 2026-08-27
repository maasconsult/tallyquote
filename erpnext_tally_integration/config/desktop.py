from frappe import _


def get_data():
    return [
        {
            "module_name": "Tally Integration",
            "type": "module",
            "label": _("Tally Integration"),
            "icon": "octicon octicon-sync",
            "color": "blue",
            "description": _("ERPNext and TallyPrime synchronization"),
        }
    ]

