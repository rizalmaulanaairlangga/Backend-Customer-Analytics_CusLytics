import io
import datetime
import math
from typing import List, Dict, Any, Optional
import pandas as pd
from jinja2 import Environment, FileSystemLoader
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from xhtml2pdf import pisa
from pathlib import Path

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
jinja_env = Environment(loader=FileSystemLoader(str(TEMPLATES_DIR)))

# Primary header & soft zebra-stripe colors aligned with frontend report type cards
# (model-evaluation adjusted from #5B52D6 to #7344C8 so it differs from product-performance)
EXCEL_REPORT_THEMES: Dict[str, Dict[str, str]] = {
    "sales-summary": {"primary": "0F7C7A", "stripe": "EEF7F6"},
    "product-performance": {"primary": "5B52D6", "stripe": "F1F0FB"},
    "customer-rfm": {"primary": "5F7A8C", "stripe": "F1F4F6"},
    "kmeans-segmentation": {"primary": "17633F", "stripe": "ECF5F0"},
    "model-evaluation": {"primary": "7344C8", "stripe": "F3EFFB"},
}
DEFAULT_EXCEL_THEME = EXCEL_REPORT_THEMES["sales-summary"]

_CURRENCY_COLUMNS = {"SalesValue_GBP", "Monetary", "MonetaryMean"}
_PERCENT_COLUMNS = {"Percentage"}
_ID_COLUMNS = {"CustomerID", "StockCode", "ClusterId", "Period"}


def _get_excel_theme(report_type: Optional[str]) -> Dict[str, str]:
    """Return primary and stripe hex colors for the given report type."""
    if report_type and report_type in EXCEL_REPORT_THEMES:
        return EXCEL_REPORT_THEMES[report_type]
    return DEFAULT_EXCEL_THEME


def _infer_number_format(col_name: str, series: pd.Series) -> Optional[str]:
    """Choose an appropriate Excel number format based on column name and values."""
    if col_name in _CURRENCY_COLUMNS or "GBP" in col_name or "Monetary" in col_name:
        return "£#,##0.00"
    if col_name in _PERCENT_COLUMNS or "Percent" in col_name:
        return '0.00"%"'
    if col_name in _ID_COLUMNS:
        return None
    if pd.api.types.is_integer_dtype(series):
        return "#,##0"
    if pd.api.types.is_float_dtype(series):
        non_null = series.dropna()
        if not non_null.empty and (non_null % 1 == 0).all():
            return "#,##0"
        return "#,##0.00"
    return None


def _formatted_display_length(val: Any, num_format: Optional[str]) -> int:
    """Estimate rendered character width for auto-sizing columns."""
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return 0
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        if num_format == "£#,##0.00":
            return len(f"£{val:,.2f}")
        if num_format == '0.00"%"':
            return len(f"{val:.2f}%")
        if num_format == "#,##0":
            return len(f"{int(round(val)):,}")
        if num_format == "#,##0.00":
            return len(f"{val:,.2f}")
    text = str(val)
    return max((len(line) for line in text.splitlines()), default=0)


def generate_csv_report(data: List[Dict[str, Any]]) -> bytes:
    """Convert a list of dicts into UTF-8 CSV bytes."""
    df = pd.DataFrame(data)
    output = io.StringIO()
    df.to_csv(output, index=False, encoding="utf-8")
    return output.getvalue().encode("utf-8")


def generate_excel_report(
    data: List[Dict[str, Any]],
    sheet_name: str = "Sheet1",
    report_type: Optional[str] = None,
    title: Optional[str] = None,
) -> bytes:
    """Convert a list of dicts into styled XLSX (Excel) bytes."""
    df = pd.DataFrame(data)
    theme = _get_excel_theme(report_type)
    primary_hex = theme["primary"]
    stripe_hex = theme["stripe"]

    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        if df.empty and len(df.columns) == 0:
            pd.DataFrame({"Notice": ["No data available"]}).to_excel(
                writer, index=False, sheet_name=sheet_name
            )
            ws = writer.sheets[sheet_name]
            ws.column_dimensions["A"].width = 24
        else:
            has_title = bool(title)
            header_row = 4 if has_title else 1
            data_start_row = header_row + 1

            df.to_excel(
                writer,
                index=False,
                sheet_name=sheet_name,
                startrow=header_row - 1,
            )
            ws = writer.sheets[sheet_name]
            ws.views.sheetView[0].showGridLines = True

            num_cols = len(df.columns)
            num_rows = len(df)
            last_col_letter = get_column_letter(num_cols)
            last_row = header_row + num_rows

            thin_border_side = Side(style="thin", color="E2DED5")
            header_bottom_side = Side(style="medium", color=primary_hex)
            cell_border = Border(
                left=thin_border_side,
                right=thin_border_side,
                top=thin_border_side,
                bottom=thin_border_side,
            )
            header_border = Border(
                left=Side(style="thin", color=primary_hex),
                right=Side(style="thin", color=primary_hex),
                top=Side(style="thin", color=primary_hex),
                bottom=header_bottom_side,
            )

            # Optional title & metadata banner above the table
            if has_title:
                if num_cols > 1:
                    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=num_cols)
                    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=num_cols)

                title_cell = ws.cell(row=1, column=1, value=title)
                title_cell.font = Font(name="Calibri", size=14, bold=True, color=primary_hex)
                title_cell.alignment = Alignment(horizontal="left", vertical="center")
                ws.row_dimensions[1].height = 26

                generated_at = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                meta_cell = ws.cell(
                    row=2,
                    column=1,
                    value=f"CusLytics Report  |  Generated: {generated_at}  |  Total Entries: {num_rows:,}",
                )
                meta_cell.font = Font(name="Calibri", size=9.5, italic=True, color="5B6470")
                meta_cell.alignment = Alignment(horizontal="left", vertical="center")
                ws.row_dimensions[2].height = 18
                ws.row_dimensions[3].height = 8

            # Style table header row
            header_fill = PatternFill(start_color=primary_hex, end_color=primary_hex, fill_type="solid")
            header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
            ws.row_dimensions[header_row].height = 26

            col_formats: Dict[int, Optional[str]] = {}
            col_max_lens: Dict[int, int] = {}

            for col_idx, col_name in enumerate(df.columns, start=1):
                col_name_str = str(col_name)
                cell = ws.cell(row=header_row, column=col_idx)
                cell.fill = header_fill
                cell.font = header_font
                cell.border = header_border

                num_fmt = _infer_number_format(col_name_str, df[col_name])
                col_formats[col_idx] = num_fmt
                align_h = "right" if num_fmt else "left"
                cell.alignment = Alignment(horizontal=align_h, vertical="center")
                # +3 accounts for AutoFilter dropdown button in header
                col_max_lens[col_idx] = len(col_name_str) + 3

            # Style data rows with alternating zebra striping
            even_fill = PatternFill(start_color=stripe_hex, end_color=stripe_hex, fill_type="solid")
            odd_fill = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")
            data_font = Font(name="Calibri", size=10.5, color="1B2128")

            for row_offset in range(num_rows):
                excel_row = data_start_row + row_offset
                ws.row_dimensions[excel_row].height = 20
                row_fill = even_fill if row_offset % 2 == 1 else odd_fill

                for col_idx in range(1, num_cols + 1):
                    cell = ws.cell(row=excel_row, column=col_idx)
                    num_fmt = col_formats[col_idx]
                    cell.fill = row_fill
                    cell.font = data_font
                    cell.border = cell_border
                    if num_fmt:
                        cell.number_format = num_fmt
                        cell.alignment = Alignment(horizontal="right", vertical="center")
                    else:
                        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=False)

                    val_len = _formatted_display_length(cell.value, num_fmt)
                    if val_len > col_max_lens[col_idx]:
                        col_max_lens[col_idx] = val_len

            # Fit column widths to content with sensible min/max bounds
            for col_idx in range(1, num_cols + 1):
                col_letter = get_column_letter(col_idx)
                fitted_width = min(max(col_max_lens[col_idx] + 3, 12), 52)
                ws.column_dimensions[col_letter].width = fitted_width

            # Freeze header row and enable AutoFilter
            ws.freeze_panes = f"A{data_start_row}"
            ws.auto_filter.ref = f"A{header_row}:{last_col_letter}{last_row}"

    output.seek(0)
    return output.getvalue()

def generate_pdf_report(
    title: str,
    report_type: str,
    columns: List[str],
    rows: List[List[Any]]
) -> bytes:
    """Render tabular data into a formatted PDF document using xhtml2pdf."""
    template = jinja_env.get_template("report_template.html")
    html_content = template.render(
        title=title,
        report_type=report_type,
        columns=columns,
        rows=rows,
        total_entries=len(rows),
        generated_at=datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    )
    
    pdf_buffer = io.BytesIO()
    pisa_status = pisa.CreatePDF(html_content, dest=pdf_buffer)
    if pisa_status.err:
        raise RuntimeError("Failed to render PDF from HTML template.")
    pdf_buffer.seek(0)
    return pdf_buffer.getvalue()
