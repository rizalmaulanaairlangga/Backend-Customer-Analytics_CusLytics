from typing import Dict, List, Optional

SUPPORTED_LANGUAGES = ("en", "id")
DEFAULT_LANGUAGE = "en"


def resolve_language(
    lang: Optional[str] = None,
    accept_language: Optional[str] = None,
) -> str:
    """Resolve 'id' or 'en' from explicit lang param or Accept-Language header."""
    for candidate in (lang, accept_language):
        if not candidate:
            continue
        for part in str(candidate).split(","):
            code = part.split(";")[0].strip().lower()
            if code.startswith("id"):
                return "id"
            if code.startswith("en"):
                return "en"
    return DEFAULT_LANGUAGE


REPORT_TEXTS: Dict[str, Dict[str, Dict[str, object]]] = {
    "sales-summary": {
        "en": {
            "title": "Monthly Sales Summary",
            "columns": ["Period", "Sales Value (£)", "Unique Invoices", "Units Sold"],
        },
        "id": {
            "title": "Ringkasan Penjualan Bulanan",
            "columns": ["Periode", "Nilai Penjualan (£)", "Jumlah Invoice", "Unit Terjual"],
        },
    },
    "product-performance": {
        "en": {
            "title": "Top Product Performance Ranking",
            "columns": ["StockCode", "Description", "Total Sales (£)", "Units Sold", "Unique Invoices"],
        },
        "id": {
            "title": "Peringkat Performa Produk Teratas",
            "columns": ["StockCode", "Deskripsi", "Total Penjualan (£)", "Unit Terjual", "Jumlah Invoice"],
        },
    },
    "customer-rfm": {
        "en": {
            "title": "Identified Customer RFM Profiles",
            "columns": ["Customer ID", "Recency (Days)", "Frequency (Invoices)", "Monetary (£)"],
        },
        "id": {
            "title": "Profil RFM Pelanggan Teridentifikasi",
            "columns": ["ID Pelanggan", "Recency (Hari)", "Frequency (Invoice)", "Monetary (£)"],
        },
    },
    "kmeans-segmentation": {
        "en": {
            "title": "K-Means Segmentation Evaluation ({experiment_id})",
            "columns": ["Cluster ID", "Customer Count", "Percentage (%)", "Mean Recency", "Mean Frequency", "Mean Monetary (£)"],
        },
        "id": {
            "title": "Evaluasi Segmentasi K-Means ({experiment_id})",
            "columns": ["ID Cluster", "Jumlah Pelanggan", "Persentase (%)", "Rata-rata Recency", "Rata-rata Frequency", "Rata-rata Monetary (£)"],
        },
    },
}


def get_report_metadata(report_type: str, lang: str, experiment_id: str = "N/A") -> Dict[str, object]:
    normalized = "kmeans-segmentation" if report_type in ("kmeans-segmentation", "model-evaluation") else report_type
    entry = REPORT_TEXTS.get(normalized, {})
    localized = entry.get(lang) or entry.get(DEFAULT_LANGUAGE) or {}
    title = str(localized.get("title", report_type)).format(experiment_id=experiment_id)
    columns: List[str] = list(localized.get("columns", []))  # type: ignore[arg-type]
    return {"title": title, "columns": columns}


MESSAGES: Dict[str, Dict[str, str]] = {
    "rfm_ready": {
        "en": "RFM features are ready for K-Means modeling.",
        "id": "Fitur RFM siap untuk pemodelan K-Means.",
    },
    "unsupported_report_type": {
        "en": "Report type '{report_type}' is not supported.",
        "id": "Tipe laporan '{report_type}' tidak didukung.",
    },
    "unsupported_format": {
        "en": "Format '{format}' is not supported. Choose csv, xlsx, or pdf.",
        "id": "Format '{format}' tidak didukung. Pilih csv, xlsx, atau pdf.",
    },
    "customer_not_found": {
        "en": "Customer '{customer_id}' was not found.",
        "id": "Pelanggan '{customer_id}' tidak ditemukan.",
    },
    "upload_too_large": {
        "en": "Uploaded file exceeds the supported dataset size.",
        "id": "File yang diunggah melebihi ukuran dataset yang didukung.",
    },
}


def get_message(key: str, lang: str, **kwargs: object) -> str:
    entry = MESSAGES.get(key, {})
    template = entry.get(lang) or entry.get(DEFAULT_LANGUAGE) or key
    return template.format(**kwargs) if kwargs else template
