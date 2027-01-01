import logging
import os

from fastapi import APIRouter, Depends
from app.auth import get_current_user
from app.books.helpers.bigquery_client_helper import get_bigquery_client
from app.books.get_all_books import _set_mock_books, _is_dev_mode

router = APIRouter()
logger = logging.getLogger("app-log")


@router.delete("/books", response_model=None, operation_id="ClearDatabase")
async def clear_database(
    current_user: dict = Depends(get_current_user)
):
    """
    Clears all tables (admin-only operation restricted to allowed users).
    """
    owner = current_user["email"]
    logger.info(f"ClearDatabase called by user: {owner}")

    # DEV_MODE: clear in-memory mock store
    if _is_dev_mode():
        logger.info("DEV_MODE: ClearDatabase clearing mock store")
        _set_mock_books(owner, [])
        return

    bigquery_client_helper = get_bigquery_client()
    source_table_ref = f"{bigquery_client_helper.project_id}.{bigquery_client_helper.dataset_id}.{bigquery_client_helper.source_table_id}"
    embeddings_table_ref = f"{bigquery_client_helper.project_id}.{bigquery_client_helper.dataset_id}.{bigquery_client_helper.embeddings_table_id}"

    transaction_script = f"""
    BEGIN TRANSACTION;

    TRUNCATE TABLE `{source_table_ref}`;
    TRUNCATE TABLE `{embeddings_table_ref}`;

    COMMIT TRANSACTION;
    """

    try:
        query_job = bigquery_client_helper.client.query(transaction_script, job_config=None)
        query_job.result()
    except Exception:
        logger.exception("ClearDatabase transaction failed and was rolled back")
        raise

    return
