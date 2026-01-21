"""Dashboard API endpoints for schema-driven data exploration.

Provides Anvil-callable functions for the DashboardExplorer form:
- Dynamic slicers (filter dropdowns) based on table schema
- Server-side aggregation for summary cards
- Group-by functionality for breakdown tables
- Filtered detail data for Tabulator display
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


# =============================================================================
# Auto-detection patterns for slicer and aggregate column inference
# =============================================================================

# Patterns for columns to exclude from aggregates (identifiers, not metrics)
EXCLUDE_AGGREGATE_PATTERNS = ('_id', '_email', '_at')
EXCLUDE_AGGREGATE_EXACT = {'id', 'row_id', 'created_at', 'updated_at'}

# Patterns for columns likely to be good slicers (filters)
SLICER_PATTERN_SUFFIXES = ('_type', '_status', '_category')
SLICER_PATTERN_NAMES = {
    'fiscal_year', 'office', 'role', 'status', 'phase', 'sheet',
    'category', 'expense_type', 'currency', 'type', 'region', 'department',
}

# Columns to never use as slicers (free text, long values)
SLICER_BLACKLIST = {'description', 'notes', 'comments', 'details', 'body', 'content'}


def _is_good_slicer(col_name: str, col_type: str, distinct_count: int) -> bool:
    """Detect if column should be a slicer (filter dropdown).

    Args:
        col_name: Column name
        col_type: Column type ('string', 'numeric', etc.)
        distinct_count: Number of distinct values in column

    Returns:
        True if column should be a slicer
    """
    # Only string/categorical columns make good slicers
    if col_type != 'categorical':
        return False

    # Skip ID-like columns
    if col_name.endswith('_id') or col_name.endswith('_email'):
        return False

    # Skip blacklisted columns
    if col_name in SLICER_BLACKLIST:
        return False

    # Check if matches known slicer patterns
    if col_name in SLICER_PATTERN_NAMES:
        return True
    if any(col_name.endswith(suffix) for suffix in SLICER_PATTERN_SUFFIXES):
        return True

    # Default: use if low cardinality (< 50 distinct values)
    return distinct_count < 50


def _should_exclude_from_aggregates(col_name: str) -> bool:
    """Detect if column should be excluded from aggregates."""
    if col_name in EXCLUDE_AGGREGATE_EXACT:
        return True
    return any(col_name.endswith(p) for p in EXCLUDE_AGGREGATE_PATTERNS)


def _get_table(table_name: str):
    """Get an Anvil table by name dynamically."""
    if table_name in EXCLUDED_TABLES:
        return None
    return getattr(app_tables, table_name, None)


def _get_all_table_names() -> list[str]:
    """Get all table names from app_tables dynamically, excluding configured tables."""
    all_tables = sorted(list(app_tables))
    return [t for t in all_tables if t not in EXCLUDED_TABLES]


def _format_display_name(table_name: str) -> str:
    """Convert snake_case table name to Title Case display name."""
    return table_name.replace('_', ' ').title()


def _format_column_label(column_name: str) -> str:
    """Convert snake_case column name to readable label."""
    # Handle common suffixes
    name = column_name
    if name.endswith('_usd'):
        name = name[:-4] + ' (USD)'
    elif name.endswith('_percent'):
        name = name[:-8] + ' %'
    return name.replace('_', ' ').title()


def _infer_aggregate_config(column_name: str, col_type: str) -> dict | None:
    """Infer aggregate configuration for a numeric column."""
    if col_type != 'numeric':
        return None
    if _should_exclude_from_aggregates(column_name):
        return None

    # Determine function and format based on column name patterns
    name_lower = column_name.lower()

    if 'percent' in name_lower or 'margin' in name_lower or 'rate' in name_lower:
        return {
            'column': column_name,
            'func': 'avg',
            'label': _format_column_label(column_name),
            'format': 'percent',
        }
    elif 'count' in name_lower:
        return {
            'column': column_name,
            'func': 'sum',
            'label': _format_column_label(column_name),
            'format': 'integer',
        }
    elif 'days' in name_lower:
        return {
            'column': column_name,
            'func': 'sum',
            'label': _format_column_label(column_name),
            'format': 'number',
        }
    elif 'usd' in name_lower or 'cost' in name_lower or 'revenue' in name_lower or 'amount' in name_lower:
        return {
            'column': column_name,
            'func': 'sum',
            'label': _format_column_label(column_name),
            'format': 'currency',
        }
    else:
        # Default: sum with number format
        return {
            'column': column_name,
            'func': 'sum',
            'label': _format_column_label(column_name),
            'format': 'number',
        }


def _anvil_type_to_category(anvil_type: str) -> str:
    """Map Anvil column type to our category (numeric, categorical, date, etc.)."""
    anvil_type_lower = str(anvil_type).lower()
    if 'number' in anvil_type_lower or 'int' in anvil_type_lower or 'float' in anvil_type_lower:
        return 'numeric'
    if 'date' in anvil_type_lower or 'time' in anvil_type_lower:
        return 'date'
    if 'bool' in anvil_type_lower:
        return 'boolean'
    # text, string, etc. are categorical
    return 'categorical'


def _infer_schema_from_table(table_name: str) -> dict[str, Any] | None:
    """Dynamically infer dashboard schema from table structure.

    Uses list_columns() to get schema without loading any data.
    - Slicers: columns that match known filter patterns or have low cardinality
    - Aggregates: numeric columns with appropriate functions
    - Group-by options: categorical columns suitable for grouping

    Returns:
        Schema dict or None if table is inaccessible
    """
    table = _get_table(table_name)
    if table is None:
        return None

    try:
        # Use list_columns() - no data fetched, just schema metadata
        columns = table.list_columns()

        if not columns:
            return {
                'display_name': _format_display_name(table_name),
                'description': f'Data from {_format_display_name(table_name)}',
                'slicers': [],
                'aggregates': [],
                'group_by_options': [],
                'default_group_by': None,
            }

        # Analyze columns from schema
        slicers = []
        aggregates = []
        group_by_options = []

        for col_info in columns:
            column_name = col_info.get('name', '')
            anvil_type = col_info.get('type', 'string')
            col_type = _anvil_type_to_category(anvil_type)

            # Check if this should be a slicer using pattern matching
            # Note: For full auto-detection, we'd need to scan data for distinct counts
            # Here we use pattern-based detection which is faster
            if col_type == 'categorical' and not _should_exclude_from_aggregates(column_name):
                if column_name in SLICER_PATTERN_NAMES or any(
                    column_name.endswith(suffix) for suffix in SLICER_PATTERN_SUFFIXES
                ):
                    slicers.append({
                        'column': column_name,
                        'label': _format_column_label(column_name),
                        'type': 'categorical',
                    })
                    # Categorical slicers can also be group-by options
                    group_by_options.append(column_name)
                # Also include fiscal_year as numeric slicer if present
                elif column_name == 'fiscal_year':
                    slicers.append({
                        'column': column_name,
                        'label': _format_column_label(column_name),
                        'type': 'numeric',
                    })
                    group_by_options.append(column_name)

            # Check if this should be an aggregate
            agg_config = _infer_aggregate_config(column_name, col_type)
            if agg_config:
                aggregates.append(agg_config)

        # Limit aggregates to most useful ones (max 6)
        aggregates = aggregates[:6]

        # Determine default group-by
        default_group_by = None
        if 'office' in group_by_options:
            default_group_by = 'office'
        elif 'role' in group_by_options:
            default_group_by = 'role'
        elif group_by_options:
            default_group_by = group_by_options[0]

        return {
            'display_name': _format_display_name(table_name),
            'description': f'Data from {_format_display_name(table_name)}',
            'slicers': slicers,
            'aggregates': aggregates,
            'group_by_options': group_by_options,
            'default_group_by': default_group_by,
        }

    except anvil.tables.TableError as e:
        print(f'Dashboard: TableError inferring schema for "{table_name}": {e}')
        return None
    except Exception as e:
        print(f'Dashboard: Error inferring schema for "{table_name}": {type(e).__name__}: {e}')
        return None


def _serialize_value(value: Any) -> Any:
    """Convert a value to JSON-serializable format."""
    if isinstance(value, Decimal):
        return float(value)
    elif hasattr(value, 'isoformat'):
        return value.isoformat()
    elif value is None:
        return None
    else:
        return value


def _serialize_row(row) -> dict[str, Any]:
    """Convert an Anvil table row to a JSON-serializable dict."""
    row_dict = dict(row)
    return {key: _serialize_value(value) for key, value in row_dict.items()}


def _compute_aggregates(rows: list[dict], aggregates: list[dict]) -> dict[str, Any]:
    """Compute aggregate values from a list of row dicts.

    Args:
        rows: List of serialized row dictionaries
        aggregates: List of aggregate definitions from schema

    Returns:
        Dict mapping aggregate labels to computed values
    """
    result = {}
    for agg in aggregates:
        col = agg['column']
        func = agg['func']
        fmt = agg.get('format', 'number')

        # Extract non-null values for this column
        values = [r.get(col) for r in rows if r.get(col) is not None]

        # Compute aggregate
        if func == 'sum':
            computed = sum(values) if values else 0
        elif func == 'avg':
            computed = sum(values) / len(values) if values else 0
        elif func == 'count':
            computed = len(values)
        elif func == 'count_distinct':
            computed = len(set(values))
        elif func == 'min':
            computed = min(values) if values else None
        elif func == 'max':
            computed = max(values) if values else None
        else:
            computed = None

        result[agg['label']] = {
            'value': computed,
            'format': fmt,
        }

    return result


def _filter_rows(rows: list[dict], filters: dict[str, Any]) -> list[dict]:
    """Filter rows based on slicer values.

    Args:
        rows: List of serialized row dictionaries
        filters: Dict of column -> value filters (None means no filter)

    Returns:
        Filtered list of rows
    """
    if not filters:
        return rows

    filtered = []
    for row in rows:
        match = True
        for col, val in filters.items():
            if val is not None and val != '' and val != 'All':
                if row.get(col) != val:
                    match = False
                    break
        if match:
            filtered.append(row)

    return filtered


def _group_rows(
    rows: list[dict],
    group_by: str,
    aggregates: list[dict],
) -> list[dict]:
    """Group rows by a column and compute aggregates per group.

    Args:
        rows: List of serialized row dictionaries
        group_by: Column name to group by
        aggregates: List of aggregate definitions from schema

    Returns:
        List of dicts, each with group_value and aggregate values
    """
    # Group rows by the group_by column
    groups: dict[Any, list[dict]] = {}
    for row in rows:
        key = row.get(group_by, '(blank)')
        if key is None:
            key = '(blank)'
        if key not in groups:
            groups[key] = []
        groups[key].append(row)

    # Compute aggregates for each group
    result = []
    for group_value, group_rows in sorted(groups.items(), key=lambda x: str(x[0])):
        group_aggs = _compute_aggregates(group_rows, aggregates)
        result.append({
            'group_value': group_value,
            'group_by': group_by,
            'row_count': len(group_rows),
            **{label: data['value'] for label, data in group_aggs.items()},
        })

    return result


@anvil.server.callable
def get_dashboard_tables() -> list[dict]:
    """Get list of tables available for dashboard exploration.

    Returns names only - schema is fetched when table is selected.
    Dynamically discovers all tables (respects EXCLUDED_TABLES config).

    Returns:
        List of dicts with name, display_name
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
def get_dashboard_schema(table_name: str) -> dict[str, Any]:
    """Get schema config for a table (dynamically inferred).

    Args:
        table_name: Name of the table

    Returns:
        Schema dict with slicers, aggregates, group_by_options, default_group_by
    """
    if table_name in EXCLUDED_TABLES:
        return {'error': f'Table not available for dashboard: {table_name}'}

    schema = _infer_schema_from_table(table_name)
    if schema is None:
        return {'error': f'Could not infer schema for table: {table_name}'}

    return schema


@anvil.server.callable
def get_slicer_values(table_name: str, column: str) -> list[Any]:
    """Get distinct values for a slicer dropdown.

    Args:
        table_name: Name of the table
        column: Column name to get distinct values for

    Returns:
        Sorted list of distinct values
    """
    if table_name in EXCLUDED_TABLES:
        return []

    table = _get_table(table_name)
    if table is None:
        return []

    try:
        all_rows = list(table.search())
        values = set()
        for row in all_rows:
            row_dict = dict(row)
            val = row_dict.get(column)
            if val is not None:
                values.add(_serialize_value(val))

        # Sort values (handle mixed types gracefully)
        try:
            return sorted(values)
        except TypeError:
            return sorted(values, key=str)

    except anvil.tables.TableError as e:
        print(f'Table error in get_slicer_values: {e}')
        print(traceback.format_exc())
        return []


@anvil.server.callable
def get_dashboard_data(
    table_name: str,
    filters: dict[str, Any] | None = None,
    group_by: str | None = None,
) -> dict[str, Any]:
    """Get filtered and aggregated data for dashboard.

    Args:
        table_name: Name of the table
        filters: Dict of column -> value filters from slicers
        group_by: Column to group by (or None for no grouping)

    Returns:
        Dict with:
        - summary: Overall aggregates for summary cards
        - grouped: List of group-level aggregates (if group_by set)
        - rows: Filtered detail rows for Tabulator
        - row_count: Number of filtered rows
        - error: Error message if any
    """
    if table_name in EXCLUDED_TABLES:
        return {
            'error': f'Table not available for dashboard: {table_name}',
            'summary': {},
            'grouped': [],
            'rows': [],
            'row_count': 0,
        }

    schema = _infer_schema_from_table(table_name)
    if schema is None:
        return {
            'error': f'Could not infer schema for table: {table_name}',
            'summary': {},
            'grouped': [],
            'rows': [],
            'row_count': 0,
        }

    table = _get_table(table_name)
    if table is None:
        return {
            'error': f'Table not found: {table_name}',
            'summary': {},
            'grouped': [],
            'rows': [],
            'row_count': 0,
        }

    try:
        # Fetch all rows and serialize
        all_rows = [_serialize_row(row) for row in table.search()]

        # Apply filters
        filtered_rows = _filter_rows(all_rows, filters or {})

        # Compute overall aggregates
        summary = _compute_aggregates(filtered_rows, schema['aggregates'])

        # Compute grouped aggregates if group_by specified
        grouped = []
        if group_by and group_by in schema['group_by_options']:
            grouped = _group_rows(filtered_rows, group_by, schema['aggregates'])

        return {
            'summary': summary,
            'grouped': grouped,
            'rows': filtered_rows,
            'row_count': len(filtered_rows),
        }

    except anvil.tables.TableError as e:
        print(f'Table error in get_dashboard_data: {e}')
        print(traceback.format_exc())
        return {
            'error': f'Table error: {e}',
            'summary': {},
            'grouped': [],
            'rows': [],
            'row_count': 0,
        }
    except TypeError as e:
        print(f'Type error in get_dashboard_data: {e}')
        print(traceback.format_exc())
        return {
            'error': f'Data type error: {e}',
            'summary': {},
            'grouped': [],
            'rows': [],
            'row_count': 0,
        }
    except ValueError as e:
        print(f'Value error in get_dashboard_data: {e}')
        print(traceback.format_exc())
        return {
            'error': f'Invalid value: {e}',
            'summary': {},
            'grouped': [],
            'rows': [],
            'row_count': 0,
        }


# =============================================================================
# Background Task versions for large tables (avoid 30s timeout)
# =============================================================================

@anvil.server.background_task
def _load_dashboard_data_task(
    table_name: str,
    filters: dict[str, Any] | None = None,
    group_by: str | None = None,
):
    """Background task to load dashboard data for large tables.

    Updates task_state with progress and final result.
    """
    anvil.server.task_state['status'] = 'loading'
    anvil.server.task_state['progress'] = 0

    if table_name in EXCLUDED_TABLES:
        anvil.server.task_state['status'] = 'error'
        anvil.server.task_state['result'] = {
            'error': f'Table not available for dashboard: {table_name}',
            'summary': {},
            'grouped': [],
            'rows': [],
            'row_count': 0,
        }
        return

    schema = _infer_schema_from_table(table_name)
    if schema is None:
        anvil.server.task_state['status'] = 'error'
        anvil.server.task_state['result'] = {
            'error': f'Could not infer schema for table: {table_name}',
            'summary': {},
            'grouped': [],
            'rows': [],
            'row_count': 0,
        }
        return

    table = _get_table(table_name)
    if table is None:
        anvil.server.task_state['status'] = 'error'
        anvil.server.task_state['result'] = {
            'error': f'Table not found: {table_name}',
            'summary': {},
            'grouped': [],
            'rows': [],
            'row_count': 0,
        }
        return

    try:
        anvil.server.task_state['status'] = 'fetching'
        anvil.server.task_state['progress'] = 10
        print(f'Background task: Starting fetch for {table_name}')

        # Fetch rows with progress updates and row limit for performance
        MAX_ROWS = 5000  # Limit rows to prevent memory/timeout issues
        all_rows = []
        row_count = 0

        for row in table.search():
            all_rows.append(_serialize_row(row))
            row_count += 1

            # Update progress every 500 rows
            if row_count % 500 == 0:
                # Progress: 10-50% during fetch
                fetch_progress = min(10 + (row_count / 100), 50)
                anvil.server.task_state['progress'] = int(fetch_progress)
                print(f'Background task: Fetched {row_count} rows...')

            # Stop if we hit the limit
            if row_count >= MAX_ROWS:
                print(f'Background task: Hit row limit of {MAX_ROWS}')
                anvil.server.task_state['row_limit_hit'] = True
                break

        print(f'Background task: Fetch complete, {len(all_rows)} rows')
        anvil.server.task_state['progress'] = 50

        # Apply filters
        anvil.server.task_state['status'] = 'filtering'
        filtered_rows = _filter_rows(all_rows, filters or {})
        anvil.server.task_state['progress'] = 70

        # Compute overall aggregates
        anvil.server.task_state['status'] = 'aggregating'
        summary = _compute_aggregates(filtered_rows, schema['aggregates'])
        anvil.server.task_state['progress'] = 85

        # Compute grouped aggregates if group_by specified
        grouped = []
        if group_by and group_by in schema['group_by_options']:
            grouped = _group_rows(filtered_rows, group_by, schema['aggregates'])

        anvil.server.task_state['progress'] = 100
        anvil.server.task_state['status'] = 'complete'
        print(f'Background task: Complete. {len(filtered_rows)} rows after filtering')
        anvil.server.task_state['result'] = {
            'summary': summary,
            'grouped': grouped,
            'rows': filtered_rows,
            'row_count': len(filtered_rows),
            'row_limit_hit': anvil.server.task_state.get('row_limit_hit', False),
        }

    except Exception as e:
        print(f'Background task error for {table_name}: {type(e).__name__}: {e}')
        print(traceback.format_exc())
        anvil.server.task_state['status'] = 'error'
        anvil.server.task_state['result'] = {
            'error': f'{type(e).__name__}: {e}',
            'summary': {},
            'grouped': [],
            'rows': [],
            'row_count': 0,
        }


@anvil.server.callable
def start_dashboard_data_load(
    table_name: str,
    filters: dict[str, Any] | None = None,
    group_by: str | None = None,
):
    """Start loading dashboard data as a background task.

    Returns:
        Task object that can be used to check status and get results
    """
    task = anvil.server.launch_background_task(
        '_load_dashboard_data_task',
        table_name,
        filters,
        group_by,
    )
    return task


@anvil.server.callable
def get_dashboard_task_status(task):
    """Get status and result of a dashboard data loading task.

    Args:
        task: Task object from start_dashboard_data_load()

    Returns:
        Dict with status, progress, and result (if complete)
    """
    try:
        state = task.get_state() or {}
        is_complete = task.is_completed()

        print(f'Task status check: is_complete={is_complete}, status={state.get("status")}, progress={state.get("progress")}')

        result_data = state.get('result') if is_complete else None
        if result_data:
            print(f'Task result: {result_data.get("row_count")} rows')

        return {
            'is_complete': is_complete,
            'status': state.get('status', 'unknown'),
            'progress': state.get('progress', 0),
            'result': result_data,
        }
    except Exception as e:
        print(f'Task status error: {type(e).__name__}: {e}')
        return {
            'is_complete': True,
            'status': 'error',
            'progress': 0,
            'result': {'error': f'Task error: {e}', 'summary': {}, 'grouped': [], 'rows': [], 'row_count': 0},
        }
