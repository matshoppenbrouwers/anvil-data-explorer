"""Data Explorer API endpoints for Anvil.

This module provides Anvil-callable functions for browsing and exploring
data tables directly, without running full diagnostics calculations.

Note: For MVP, get_table_data() loads all matching rows into memory before
pagination. For tables with >1000 rows, consider implementing server-side
pagination with Anvil's search result slicing if performance becomes an issue.
"""

import anvil.server
import anvil.tables
from anvil.tables import app_tables
from typing import Any
from decimal import Decimal
import traceback


# Optional configuration import for excluded tables
try:
    from ..config import EXCLUDED_TABLES
except ImportError:
    EXCLUDED_TABLES: set[str] = set()


def _serialize_row(row) -> dict[str, Any]:
    """Convert an Anvil table row to a JSON-serializable dict.

    Anvil table rows are special objects - use dict(row) to convert first.
    """
    # Convert Anvil row to dict first (row.keys() doesn't exist on Anvil rows)
    row_dict = dict(row)
    result = {}
    for key, value in row_dict.items():
        if isinstance(value, Decimal):
            result[key] = float(value)
        elif hasattr(value, 'isoformat'):  # datetime
            result[key] = value.isoformat()
        elif value is None:
            result[key] = None
        else:
            result[key] = value
    return result


def _get_all_table_names() -> list[str]:
    """Get all table names from app_tables dynamically, excluding configured tables."""
    all_tables = sorted(list(app_tables))
    return [t for t in all_tables if t not in EXCLUDED_TABLES]


def _get_table(table_name: str):
    """Get an Anvil table by name dynamically."""
    if table_name in EXCLUDED_TABLES:
        return None
    return getattr(app_tables, table_name, None)


def _format_display_name(table_name: str) -> str:
    """Convert snake_case table name to Title Case display name."""
    return table_name.replace('_', ' ').title()


@anvil.server.callable
def get_available_tables() -> list[dict[str, Any]]:
    """Get list of all tables available for exploration.

    Dynamically discovers all tables in app_tables.

    Returns:
        List of dicts with table info: name, display_name
    """
    table_names = _get_all_table_names()
    return [
        {
            'name': name,
            'display_name': _format_display_name(name),
        }
        for name in table_names
    ]


@anvil.server.callable
def get_table_data(
    table_name: str,
    page: int = 0,
    page_size: int = 50,
    filters: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Get paginated data from a table.

    Args:
        table_name: Name of the table to query
        page: Page number (0-indexed)
        page_size: Number of rows per page
        filters: Optional dict of column_name: value filters

    Returns:
        Dict with:
        - rows: List of row dicts
        - total_count: Total number of rows (approximate)
        - page: Current page
        - page_size: Rows per page
        - columns: List of column names
    """
    table = _get_table(table_name)
    if table is None:
        return {
            'error': f'Table "{table_name}" not found',
            'rows': [],
            'total_count': 0,
            'page': page,
            'page_size': page_size,
            'columns': [],
        }

    try:
        # Build search query with filters
        search_kwargs = {}
        if filters:
            for col, val in filters.items():
                if val is not None and val != '':
                    search_kwargs[col] = val

        # Execute search
        if search_kwargs:
            all_rows = list(table.search(**search_kwargs))
        else:
            all_rows = list(table.search())

        total_count = len(all_rows)

        # Paginate
        start_idx = page * page_size
        end_idx = start_idx + page_size
        page_rows = all_rows[start_idx:end_idx]

        # Serialize rows
        rows = [_serialize_row(row) for row in page_rows]

        # Get column names from first row
        columns = list(rows[0].keys()) if rows else []

        return {
            'rows': rows,
            'total_count': total_count,
            'page': page,
            'page_size': page_size,
            'columns': columns,
        }

    except anvil.tables.TableError as e:
        print(f'Table error in get_table_data for {table_name}: {e}')
        print(traceback.format_exc())
        return {
            'error': f'Table error: {e}',
            'rows': [],
            'total_count': 0,
            'page': page,
            'page_size': page_size,
            'columns': [],
        }
    except TypeError as e:
        print(f'Type error in get_table_data for {table_name}: {e}')
        print(traceback.format_exc())
        return {
            'error': f'Data type error: {e}',
            'rows': [],
            'total_count': 0,
            'page': page,
            'page_size': page_size,
            'columns': [],
        }
    except ValueError as e:
        print(f'Value error in get_table_data for {table_name}: {e}')
        print(traceback.format_exc())
        return {
            'error': f'Invalid value: {e}',
            'rows': [],
            'total_count': 0,
            'page': page,
            'page_size': page_size,
            'columns': [],
        }


@anvil.server.callable
def get_tabulator_data(table_name: str) -> dict[str, Any]:
    """Get all data from a table for Tabulator client-side filtering.

    Tabulator performs filtering, sorting, and pagination on the client side,
    so we return all rows at once. For large tables (>5000 rows), consider
    implementing server-side filtering with Tabulator's Ajax features.

    Args:
        table_name: Name of the table to query

    Returns:
        Dict with:
        - rows: List of all row dicts
        - columns: List of column names
        - total_count: Total number of rows
    """
    table = _get_table(table_name)
    if table is None:
        return {
            'error': f'Table "{table_name}" not found',
            'rows': [],
            'columns': [],
            'total_count': 0,
        }

    try:
        # Get all rows (Tabulator handles client-side filtering)
        all_rows = list(table.search())

        # Serialize all rows
        rows = [_serialize_row(row) for row in all_rows]

        # Get column names from first row
        columns = list(rows[0].keys()) if rows else []

        return {
            'rows': rows,
            'columns': columns,
            'total_count': len(rows),
        }

    except anvil.tables.TableError as e:
        print(f'Table error in get_tabulator_data for {table_name}: {e}')
        print(traceback.format_exc())
        return {
            'error': f'Table error: {e}',
            'rows': [],
            'columns': [],
            'total_count': 0,
        }
    except TypeError as e:
        print(f'Type error in get_tabulator_data for {table_name}: {e}')
        print(traceback.format_exc())
        return {
            'error': f'Data type error: {e}',
            'rows': [],
            'columns': [],
            'total_count': 0,
        }
    except ValueError as e:
        print(f'Value error in get_tabulator_data for {table_name}: {e}')
        print(traceback.format_exc())
        return {
            'error': f'Invalid value: {e}',
            'rows': [],
            'columns': [],
            'total_count': 0,
        }


@anvil.server.callable
def get_table_columns(table_name: str) -> dict[str, Any]:
    """Get column information for a table.

    Args:
        table_name: Name of the table

    Returns:
        Dict with columns list and display_name
    """
    table = _get_table(table_name)
    if table is None:
        return {'error': f'Table "{table_name}" not found', 'columns': []}

    try:
        # Get one row to determine columns
        sample = list(table.search())[:1]
        if sample:
            columns = list(_serialize_row(sample[0]).keys())
        else:
            columns = []

        return {
            'columns': columns,
            'display_name': _format_display_name(table_name),
        }

    except anvil.tables.TableError as e:
        print(f'Table error in get_table_columns for {table_name}: {e}')
        print(traceback.format_exc())
        return {'error': f'Table error: {e}', 'columns': []}
    except TypeError as e:
        print(f'Type error in get_table_columns for {table_name}: {e}')
        print(traceback.format_exc())
        return {'error': f'Data type error: {e}', 'columns': []}
    except ValueError as e:
        print(f'Value error in get_table_columns for {table_name}: {e}')
        print(traceback.format_exc())
        return {'error': f'Invalid value: {e}', 'columns': []}
