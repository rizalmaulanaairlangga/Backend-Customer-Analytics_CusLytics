import io
import unittest
from openpyxl import load_workbook

from app.services.pdf_generator import EXCEL_REPORT_THEMES, generate_excel_report


class ExcelReportFormattingTests(unittest.TestCase):
    def test_all_report_types_have_distinct_primary_and_stripe_colors(self):
        expected_types = {
            "sales-summary",
            "product-performance",
            "customer-rfm",
            "kmeans-segmentation",
            "model-evaluation",
        }
        self.assertEqual(set(EXCEL_REPORT_THEMES.keys()), expected_types)

        primaries = [theme["primary"] for theme in EXCEL_REPORT_THEMES.values()]
        stripes = [theme["stripe"] for theme in EXCEL_REPORT_THEMES.values()]
        self.assertEqual(len(primaries), len(set(primaries)), "Primary colors must all be distinct")
        self.assertEqual(len(stripes), len(set(stripes)), "Stripe colors must all be distinct")

    def test_header_color_zebra_striping_and_column_widths_per_report_type(self):
        sample_rows = [
            {
                "StockCode": "85123A",
                "Description": "WHITE HANGING HEART T-LIGHT HOLDER",
                "SalesValue_GBP": 12540.5,
                "UnitsSold": 4200,
                "UniqueInvoices": 310,
            },
            {
                "StockCode": "22423",
                "Description": "REGENCY CAKESTAND 3 TIER",
                "SalesValue_GBP": 9820.0,
                "UnitsSold": 850,
                "UniqueInvoices": 215,
            },
            {
                "StockCode": "47566",
                "Description": "PARTY BUNTING",
                "SalesValue_GBP": 6430.75,
                "UnitsSold": 1400,
                "UniqueInvoices": 180,
            },
        ]

        for report_type, theme in EXCEL_REPORT_THEMES.items():
            with self.subTest(report_type=report_type):
                xlsx_bytes = generate_excel_report(
                    sample_rows,
                    sheet_name=report_type[:30],
                    report_type=report_type,
                    title=f"Report: {report_type}",
                )
                wb = load_workbook(io.BytesIO(xlsx_bytes))
                ws = wb.active

                # Row 1: Title, Row 4: Table Header, Row 5..7: Data
                self.assertEqual(ws.cell(row=1, column=1).value, f"Report: {report_type}")
                header_cell = ws.cell(row=4, column=1)
                self.assertEqual(header_cell.fill.fill_type, "solid")
                self.assertTrue(header_cell.fill.start_color.rgb.endswith(theme["primary"]))
                self.assertTrue(header_cell.font.bold)
                self.assertTrue(header_cell.font.color.rgb.endswith("FFFFFF"))

                # Alternating row colors (row 5 = white, row 6 = stripe, row 7 = white)
                row5_fill = ws.cell(row=5, column=1).fill.start_color.rgb
                row6_fill = ws.cell(row=6, column=1).fill.start_color.rgb
                row7_fill = ws.cell(row=7, column=1).fill.start_color.rgb
                self.assertTrue(row5_fill.endswith("FFFFFF"))
                self.assertTrue(row6_fill.endswith(theme["stripe"]))
                self.assertTrue(row7_fill.endswith("FFFFFF"))

                # Column widths fitted to content: Description (col B) wider than StockCode (col A)
                col_a_width = ws.column_dimensions["A"].width
                col_b_width = ws.column_dimensions["B"].width
                self.assertGreaterEqual(col_a_width, 12)
                self.assertGreater(col_b_width, col_a_width)
                self.assertGreaterEqual(col_b_width, len("WHITE HANGING HEART T-LIGHT HOLDER"))

                # Freeze panes and AutoFilter configured
                self.assertEqual(ws.freeze_panes, "A5")
                self.assertEqual(ws.auto_filter.ref, "A4:E7")

    def test_empty_data_produces_valid_xlsx(self):
        xlsx_bytes = generate_excel_report([], sheet_name="empty", report_type="sales-summary")
        wb = load_workbook(io.BytesIO(xlsx_bytes))
        ws = wb.active
        self.assertEqual(ws.cell(row=2, column=1).value, "No data available")


if __name__ == "__main__":
    unittest.main()
