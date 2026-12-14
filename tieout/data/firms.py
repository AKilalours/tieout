"""Two fictional brokerages. Outputs must follow the firm's template, not a house style."""

FIRMS = {
    "hudson_ridge": {
        "name": "Hudson Ridge Advisors",
        "colors": {"primary": "1F3A5F", "accent": "C8A24A", "text": "222222"},
        "font": "Georgia",
        "workbook_tabs": ["Summary", "Rent Roll", "Operating Statement", "Pro Forma", "Sensitivity"],
        "slides": ["cover", "highlights", "property", "rent_roll", "financials", "comps",
                   "pricing", "contact"],
        "number_style": "accounting",
    },
    "kestrel_vine": {
        "name": "Kestrel and Vine Capital",
        "colors": {"primary": "2E5E4E", "accent": "E07A5F", "text": "1B1B1B"},
        "font": "Arial",
        "workbook_tabs": ["Deal", "Units", "T12", "Underwriting", "Returns"],
        "slides": ["cover", "property", "financials", "rent_roll", "comps", "pricing",
                   "highlights", "contact"],
        "number_style": "plain",
    },
}
