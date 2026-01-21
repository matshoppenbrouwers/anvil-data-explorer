# Anvil Data Explorer

A drop-in data exploration module for any Anvil app. Browse tables, filter data, and explore analytics dashboards without writing custom code.
.

## Features

### Data Explorer (Table Browser)
- Browse all Anvil data tables dynamically
- Client-side filtering with header filters
- Sortable columns
- Pagination (10, 25, 50, 100 rows)
- Automatic column type detection (numbers, dates, text)

### Dashboard Explorer (Analytics)
- Dynamic slicer dropdowns based on table schema
- Summary cards with aggregated metrics
- Group-by functionality for breakdown tables
- Background task support for large tables (avoids 30s timeout)
- Auto-detection of:
  - Slicer columns (filters)
  - Numeric columns for aggregation
  - Appropriate aggregate functions (sum, avg, count)

## Installation

### 1. Copy Files

Copy the following folders into your Anvil project:

```
your-anvil-app/
├── client_code/
│   ├── DataExplorer/          # Copy from anvil-data-explorer/client_code/
│   ├── DashboardExplorer/     # Copy from anvil-data-explorer/client_code/
│   └── DataExplorerHome/      # Copy from anvil-data-explorer/client_code/
├── server_code/
│   ├── data_explorer_api.py   # Copy from anvil-data-explorer/server_code/
│   └── dashboard_api.py       # Copy from anvil-data-explorer/server_code/
└── config.py                  # Optional - copy if you want to exclude tables
```

### 2. Add Tabulator Dependency

The Data Explorer uses the Tabulator library for tables. Add it to your app:

1. Open your Anvil app in the editor
2. Go to **Settings** → **Dependencies**
3. Search for "Tabulator" and add it (or use dependency ID: `TGQCF3WT6FVL2EM2`)

### 3. Update Form Template (if needed)

The forms use `@theme:standard-page.html` as the HTML template. If your app uses a different template:

1. Edit each `form_template.yaml` file
2. Change the `html` property under `container` to match your app's template

### 4. Set Startup Form

To use DataExplorerHome as your app's landing page:

1. Go to **Settings** → **App** in the Anvil editor
2. Set **Startup Form** to `DataExplorerHome`

Or link to it from your existing navigation.

## Usage

### Basic Usage

Open `DataExplorerHome` to access both explorers:

```python
from anvil import open_form
open_form('DataExplorerHome')
```

Or navigate directly to a specific explorer:

```python
open_form('DataExplorer')      # Table browser
open_form('DashboardExplorer') # Analytics dashboard
```

### Configuration (Optional)

To exclude certain tables from the explorers, edit `config.py`:

```python
# Tables to hide from explorers
EXCLUDED_TABLES = {'_migrations', '_sessions', 'audit_log'}
```

If `config.py` doesn't exist or `EXCLUDED_TABLES` is empty, all tables are visible.

## How It Works

### Data Explorer

1. Dynamically discovers all tables via `app_tables`
2. Loads all rows for client-side filtering (Tabulator handles filtering/sorting)
3. Supports column-level header filters
4. Detects column types for appropriate formatting

### Dashboard Explorer

1. Infers schema from table structure using `list_columns()`
2. Auto-detects:
   - **Slicers**: Columns matching patterns like `fiscal_year`, `office`, `role`, `*_status`, `*_type`
   - **Aggregates**: Numeric columns with appropriate functions based on naming
   - **Group-by options**: Categorical columns suitable for grouping
3. Uses background tasks for large tables to avoid 30s timeout
4. Populates slicer dropdowns from loaded data

### Column Detection Patterns

| Column Pattern | Treatment |
|---------------|-----------|
| `*_id`, `*_email` | Excluded from aggregates |
| `fiscal_year`, `office`, `role` | Used as slicers and group-by options |
| `*_status`, `*_type`, `*_category` | Used as slicers |
| `*_percent`, `*margin`, `*rate` | Aggregated with `avg`, formatted as percent |
| `*_usd`, `*cost`, `*revenue`, `*amount` | Aggregated with `sum`, formatted as currency |
| `*_count` | Aggregated with `sum`, formatted as integer |
| Other numeric | Aggregated with `sum`, formatted as number |

## Customization

### Modify Slicer Detection

Edit `dashboard_api.py` and update these constants:

```python
SLICER_PATTERN_NAMES = {
    'fiscal_year', 'office', 'role', 'status', ...
}

SLICER_PATTERN_SUFFIXES = ('_type', '_status', '_category')
```

### Modify Aggregate Detection

Edit the `_infer_aggregate_config()` function in `dashboard_api.py` to change how columns are detected and aggregated.

### Change Navigation Target

The "Back" link in both explorers navigates to `DataExplorerHome`. To change this:

1. Edit `client_code/DataExplorer/__init__.py`
2. Edit `client_code/DashboardExplorer/__init__.py`
3. Update the `link_back_click` method to navigate to your preferred form

## Requirements

- Anvil (works with free and paid tiers)
- Tabulator dependency (free)
- Python 3.10+ syntax support (type hints)

## License

MIT License - Use freely in your own projects.
