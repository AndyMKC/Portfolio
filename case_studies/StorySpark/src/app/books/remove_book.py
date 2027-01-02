import logging
import os

from google.cloud import bigquery
from fastapi import APIRouter, Depends
from app.models import CleanedISBN, isbn_from_path
from app.auth import get_current_user
from app.books.helpers.bigquery_client_helper import get_bigquery_client
from app.books.get_all_books import _set_mock_books, _mock_books_for_user, _is_dev_mode

router = APIRouter()
logger = logging.getLogger("app-log")


@router.delete("/books/{isbn}", response_model=None, operation_id="RemoveBook")
async def remove_book(
    isbn: CleanedISBN = Depends(isbn_from_path),
    current_user: dict = Depends(get_current_user)
):
    """
    Remove a book from the authenticated user's collection by its ISBN.
    """
    owner = current_user["email"]
    logger.info(f"RemoveBook called by user: {owner}, isbn: {isbn.isbn}")

    # DEV_MODE: remove from in-memory mock store
    if _is_dev_mode():
        logger.info("DEV_MODE: RemoveBook removing from mock store")
        books = _mock_books_for_user(owner)
        remaining = [b for b in books if b.isbn.isbn != isbn.isbn]
        _set_mock_books(owner, remaining)
        return

    bigquery_client_helper = get_bigquery_client()
    source_table_ref = f"{bigquery_client_helper.project_id}.{bigquery_client_helper.dataset_id}.{bigquery_client_helper.source_table_id}"

    transaction_script = f"""
    BEGIN TRANSACTION;

    DELETE FROM `{source_table_ref}`
    WHERE owner = @owner AND isbn = @isbn;

    COMMIT TRANSACTION;
    """

    job_config = bigquery.QueryJobConfig(
        query_parameters=[
            bigquery.ScalarQueryParameter("owner", "STRING", owner),
            bigquery.ScalarQueryParameter("isbn", "STRING", isbn.isbn)
        ]
    )

    try:
        query_job = bigquery_client_helper.client.query(transaction_script, job_config=job_config)
        query_job.result()
    except Exception:
        logger.exception("RemoveBook transaction failed and was rolled back")
        raise

    return
