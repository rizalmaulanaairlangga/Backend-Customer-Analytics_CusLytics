from typing import Optional
from fastapi import APIRouter, Response, HTTPException, Query, Depends, Header
from app.services.data_loader import DatasetManager
from app.services.experiment_store import ExperimentStore
from app.core.exceptions import DatasetNotReadyException
from app.core.i18n import get_message, get_report_metadata, resolve_language
from app.core.security import verify_admin_access
from app.core.guest import require_guest
from app.schemas.reports import ReportExportRequest
from app.services.pdf_generator import generate_csv_report, generate_excel_report, generate_pdf_report
from app.ml_engine.segmentation import execute_kmeans_pipeline

router = APIRouter(prefix="/reports", tags=["Reports"])

def _build_report_payload(
    report_type: str,
    experiment_id: Optional[str] = None,
    filters: Optional[dict] = None,
    lang: str = "en",
    guest_user_id: Optional[str] = None,
):
    """Prepare tabular data for CSV, Excel, or PDF export with applied filters."""
    if not DatasetManager.is_ready():
        raise DatasetNotReadyException()
        
    filters = filters or {}
    start_date = filters.get("startDate")
    end_date = filters.get("endDate")
    country = filters.get("country")
    ranking_metric = filters.get("rankingMetric", "salesValue")
        
    if report_type == "sales-summary":
        dash = DatasetManager.get_dashboard_data(
            start_date=start_date,
            end_date=end_date,
            country=country or "All Countries",
            interval="month"
        )
        trend = dash.get("trend", [])
        meta = get_report_metadata("sales-summary", lang)
        title = str(meta["title"])
        columns = list(meta["columns"])
        rows = [
            [p["period"], f"£{p['salesValue']:,.2f}", p["uniqueInvoices"], p["unitsSold"]]
            for p in trend
        ]
        export_data = [
            {
                "Period": p["period"],
                "SalesValue_GBP": p["salesValue"],
                "UniqueInvoices": p["uniqueInvoices"],
                "UnitsSold": p["unitsSold"]
            }
            for p in trend
        ]
        
    elif report_type == "product-performance":
        dash = DatasetManager.get_dashboard_data(
            start_date=start_date,
            end_date=end_date,
            country=country or "All Countries"
        )
        products = list(dash.get("products", []))
        if ranking_metric == "unitsSold":
            products.sort(key=lambda x: x.get("unitsSold", 0), reverse=True)
        elif ranking_metric == "uniqueInvoices":
            products.sort(key=lambda x: x.get("uniqueInvoices", 0), reverse=True)
        else:
            products.sort(key=lambda x: x.get("salesValue", 0), reverse=True)

        meta = get_report_metadata("product-performance", lang)
        title = str(meta["title"])
        columns = list(meta["columns"])
        rows = [
            [prod["productId"], prod["description"], f"£{prod['salesValue']:,.2f}", prod["unitsSold"], prod["uniqueInvoices"]]
            for prod in products
        ]
        export_data = [
            {
                "StockCode": prod["productId"],
                "Description": prod["description"],
                "SalesValue_GBP": prod["salesValue"],
                "UnitsSold": prod["unitsSold"],
                "UniqueInvoices": prod["uniqueInvoices"]
            }
            for prod in products
        ]
        
    elif report_type == "customer-rfm":
        rfm = DatasetManager.get_rfm_data()
        meta = get_report_metadata("customer-rfm", lang)
        title = str(meta["title"])
        columns = list(meta["columns"])
        rows = [
            [row["CustomerID"], row["Recency"], row["Frequency"], f"£{row['Monetary']:,.2f}"]
            for _, row in rfm.head(500).iterrows()  # First 500 rows for PDF
        ]
        export_data = rfm.to_dict(orient="records")
        
    elif report_type in ["kmeans-segmentation", "model-evaluation"]:
        exp_id = experiment_id or (ExperimentStore.get_latest_experiment_id(guest_user_id) if guest_user_id else None)
        if not exp_id:
            res = execute_kmeans_pipeline(
                DatasetManager.get_rfm_data(),
                k=4,
                random_seed=42,
                date_range=DatasetManager.get_date_range(),
                guest_user_id=guest_user_id,
            )
            eval_data = res["evaluation"]
        else:
            eval_data = ExperimentStore.get_evaluation(guest_user_id, exp_id) if guest_user_id else None
            if not eval_data:
                res = execute_kmeans_pipeline(
                    DatasetManager.get_rfm_data(),
                    k=4,
                    random_seed=42,
                    date_range=DatasetManager.get_date_range()
                )
                eval_data = res["evaluation"]
                
        clusters = eval_data.get("clusters", [])
        exp_label = str(eval_data['experiment'].get('id', 'N/A'))
        meta = get_report_metadata("kmeans-segmentation", lang, experiment_id=exp_label)
        title = str(meta["title"])
        columns = list(meta["columns"])
        rows = [
            [
                f"Cluster {c['clusterId']}",
                c["customerCount"],
                f"{c.get('percentage', 0)}%",
                c.get("profile", {}).get("recency", 0),
                c.get("profile", {}).get("frequency", 0),
                f"£{c.get('profile', {}).get('monetary', 0):,.2f}"
            ]
            for c in clusters
        ]
        export_data = [
            {
                "ClusterId": c["clusterId"],
                "CustomerCount": c["customerCount"],
                "Percentage": c.get("percentage"),
                "RecencyMean": c.get("profile", {}).get("recency"),
                "FrequencyMean": c.get("profile", {}).get("frequency"),
                "MonetaryMean": c.get("profile", {}).get("monetary")
            }
            for c in clusters
        ]
    else:
        raise HTTPException(status_code=400, detail=get_message("unsupported_report_type", lang, report_type=report_type))
        
    return title, columns, rows, export_data

@router.post("/export")
def export_report_post(
    payload: ReportExportRequest,
    lang: Optional[str] = Query(None, description="Response language (id/en)"),
    accept_language: Optional[str] = Header(None, alias="Accept-Language"),
    _: bool = Depends(verify_admin_access),
):
    """
    SRS FR-016: Export analytics and experiment results in CSV, XLSX, or PDF format.
    """
    resolved_lang = resolve_language(lang, accept_language)
    try:
        title, columns, rows, export_data = _build_report_payload(payload.reportType, payload.experimentId, payload.filters, lang=resolved_lang)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    fmt = payload.format.lower()
    
    if fmt == "csv":
        content = generate_csv_report(export_data)
        media_type = "text/csv"
        filename = f"{payload.reportType}.csv"
    elif fmt in ["xlsx", "excel"]:
        content = generate_excel_report(
            export_data,
            sheet_name=payload.reportType[:30],
            report_type=payload.reportType,
            title=title,
        )
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        filename = f"{payload.reportType}.xlsx"
    elif fmt == "pdf":
        content = generate_pdf_report(title, payload.reportType, columns, rows)
        media_type = "application/pdf"
        filename = f"{payload.reportType}.pdf"
    else:
        raise HTTPException(status_code=400, detail=get_message("unsupported_format", resolved_lang, format=payload.format))
        
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Access-Control-Expose-Headers": "Content-Disposition"
        }
    )

@router.get("/export")
def export_report_get(
    reportType: str = Query("sales-summary", description="Report type"),
    format: str = Query("csv", description="File format (csv/xlsx/pdf)"),
    experimentId: Optional[str] = Query(None, description="Experiment ID"),
    startDate: Optional[str] = Query(None, description="Filter start date"),
    endDate: Optional[str] = Query(None, description="Filter end date"),
    country: Optional[str] = Query(None, description="Filter country"),
    lang: Optional[str] = Query(None, description="Response language (id/en)"),
    accept_language: Optional[str] = Header(None, alias="Accept-Language"),
    _: bool = Depends(verify_admin_access)
):
    """GET endpoint for direct browser file downloads."""
    filters = {}
    if startDate:
        filters["startDate"] = startDate
    if endDate:
        filters["endDate"] = endDate
    if country:
        filters["country"] = country
    req = ReportExportRequest(reportType=reportType, format=format, experimentId=experimentId, filters=filters)
    return export_report_post(req, lang=lang, accept_language=accept_language, _=_)
