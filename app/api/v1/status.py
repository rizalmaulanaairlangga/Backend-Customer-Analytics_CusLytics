from fastapi import APIRouter

from app.config import settings
from app.services.data_loader import DatasetManager

router = APIRouter(tags=["Status"])


@router.get("/status")
def get_status():
    required_files = (
        ("cleaned_transactions.csv", settings.DATA_PATH),
        ("customer_rfm_transactions.csv", settings.CUSTOMER_RFM_TRANSACTIONS_PATH),
        ("customer_rfm.csv", settings.CUSTOMER_RFM_PATH),
        ("sales_transactions.csv", settings.SALES_DATA_PATH),
    )
    files = [
        {"name": name, "available": DatasetManager.resolve_dataset_path(path).is_file()}
        for name, path in required_files
    ]
    missing_files = [file["name"] for file in files if not file["available"]]

    return {
        "status": "ready" if not missing_files else "missing_data",
        "ready": not missing_files,
        "files": files,
        "missingFiles": missing_files,
        "message": (
            "All required CSV files are available."
            if not missing_files
            else (
                "Get the missing CSV file(s) and place them in the backend "
                f"data/ directory: {', '.join(missing_files)}."
            )
        ),
    }
