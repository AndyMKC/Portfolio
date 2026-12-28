import logging
import os

from fastapi import APIRouter, Depends
from app.models import Book, CleanedISBN
from app.books.helpers.bigquery_client_helper import get_bigquery_client
from google.cloud import bigquery
from app.auth import get_current_user

router = APIRouter()
logger = logging.getLogger("app-log")

# In-memory mock store for local DEV_MODE (persists for server process lifetime)
_mock_books: list[Book] = [
    Book(
        id="1",
        owner="dev@localhost",
        isbn=CleanedISBN(isbn="978-0-13-468599-2"),
        title="Mock Book 1",
        authors=["Mock Author"],
        last_read=None,
        created_at="2024-01-01T00:00:00",
    ),
    Book(
        id="2",
        owner="dev@localhost",
        isbn=CleanedISBN(isbn="978-0-596-52068-7"),
        title="Mock Book 2",
        authors=["Another Mock Author"],
        last_read="2024-02-01T00:00:00",
        created_at="2024-02-01T00:00:00",
    ),
]


def _is_dev_mode() -> bool:
    return os.environ.get("DEV_MODE", "").lower() in ("1", "true", "yes")


def _mock_books_for_user(owner: str) -> list[Book]:
    return [b for b in _mock_books if b.owner == owner]


def _set_mock_books(owner: str, books: list[Book]) -> None:
    global _mock_books
    # Keep books belonging to other users, replace this user's books
    _mock_books = [b for b in _mock_books if b.owner != owner] + books


@router.get("/books", response_model=list[Book], operation_id="GetAllBooks")
async def get_all_books(
    current_user: dict = Depends(get_current_user)
) -> list[Book]:
    """
    Retrieves all the books owned by the authenticated user.
    """
    owner = current_user["email"]
    logger.info(f"GetAllBooks called by user: {owner}")

    # DEV_MODE: Return mock data for local development without BigQuery
    if _is_dev_mode():
        logger.info("DEV_MODE: Returning mock book data")
        return _mock_books_for_user(owner)

    bigquery_client_helper = get_bigquery_client()
    table_id = f"{bigquery_client_helper.source_table_id}"
    table_ref = f"{bigquery_client_helper.project_id}.{bigquery_client_helper.dataset_id}.{table_id}"

    query = f"""
        SELECT
            *
        FROM
            `{table_ref}`
        WHERE
            owner = @owner
    """
    job_config = bigquery.QueryJobConfig(
        query_parameters=[
            bigquery.ScalarQueryParameter("owner", "STRING", owner)
        ]
    )

    try:
        query_job = bigquery_client_helper.client.query(query, job_config=job_config)
        rows = query_job.result()
        all_books = []
        for row in rows:
            book = Book(
                id=row['id'],
                owner=row['owner'],
                isbn=CleanedISBN(isbn=row['isbn']),
                title=row['title'],
                authors=row['authors'],
                last_read=row['last_read'],
                created_at=row['created_at']
            )
            all_books.append(book)

        return all_books
    except Exception:
        logger.exception("GetAllBooks failed")
        raise
