from ._anvil_designer import DataExplorerTemplate
from anvil import *
import anvil.server


class DataExplorer(DataExplorerTemplate):
    """Data Explorer form for browsing Anvil data tables.

    Uses Tabulator for:
    - Dynamic table selection
    - Column filtering (header filters)
    - Sorting (click column headers)
    - Client-side pagination
    """

    def __init__(self, **properties):
        self.init_components(**properties)

        # Bind event handlers
        self.dd_table.add_event_handler('change', self.dd_table_change)
        self.link_back.add_event_handler('click', self.link_back_click)

        # State
        self.current_table = None

        # Load available tables
        self.load_available_tables()

    def load_available_tables(self):
        """Load list of tables into dropdown."""
        try:
            tables = anvil.server.call('get_available_tables')
            self.dd_table.items = [
                (t['display_name'], t['name'])
                for t in tables
            ]
        except anvil.server.AppOfflineError as e:
            self.lbl_status.text = f'Server offline: {e}'
        except anvil.server.TimeoutError as e:
            self.lbl_status.text = f'Request timed out: {e}'
        except anvil.server.SerializationError as e:
            self.lbl_status.text = f'Data error: {e}'
        except anvil.server.AnvilWrappedError as e:
            self.lbl_status.text = f'Server error: {e}'

    def dd_table_change(self, **event_args):
        """Handle table selection change."""
        table_name = self.dd_table.selected_value
        if not table_name:
            self.clear_tabulator()
            return

        self.current_table = table_name
        self.lbl_status.text = 'Loading data...'

        try:
            # Get table info
            info = anvil.server.call('get_table_columns', table_name)
            if info.get('error'):
                self.lbl_status.text = f'Error: {info["error"]}'
                return

            columns = info.get('columns', [])
            key_columns = info.get('key_columns', [])
            self.lbl_table_desc.text = f'Key columns: {", ".join(key_columns)}' if key_columns else ''

            # Get all data for this table (Tabulator handles client-side filtering)
            result = anvil.server.call('get_tabulator_data', table_name)
            if result.get('error'):
                self.lbl_status.text = f'Error: {result["error"]}'
                return

            rows = result.get('rows', [])

            # Configure Tabulator columns with filters
            tabulator_columns = self._build_columns(columns, rows)

            # Configure Tabulator options
            self.tabulator.options = {
                'layout': 'fitColumns',
                'pagination': True,
                'paginationSize': 25,
                'paginationSizeSelector': [10, 25, 50, 100],
                'movableColumns': True,
                'resizableColumns': True,
                'headerSort': True,
                'initialSort': [],
                'height': '100%',
            }

            # Set columns and data
            self.tabulator.columns = tabulator_columns
            self.tabulator.data = rows

            # Update status
            self.lbl_status.text = f'{len(rows)} rows loaded'

        except anvil.server.AppOfflineError as e:
            self.lbl_status.text = f'Server offline: {e}'
        except anvil.server.TimeoutError as e:
            self.lbl_status.text = f'Request timed out: {e}'
        except anvil.server.AnvilWrappedError as e:
            self.lbl_status.text = f'Server error: {e}'

    def _build_columns(self, columns, sample_rows):
        """Build Tabulator column definitions with appropriate filters.

        Args:
            columns: List of column names
            sample_rows: Sample data to infer column types

        Returns:
            List of Tabulator column definitions
        """
        tabulator_columns = []

        # Infer column types from sample data
        sample = sample_rows[0] if sample_rows else {}

        for col in columns:
            col_def = {
                'title': col.replace('_', ' ').title(),
                'field': col,
                'headerFilter': True,
                'headerFilterPlaceholder': 'Filter...',
            }

            # Infer type and set appropriate filter/formatter
            sample_value = sample.get(col)

            # Set column width based on content type (pattern-based)
            if col.endswith('_id') or col.endswith('_email'):
                col_def['width'] = 180
            elif col.endswith('_name') or col == 'description':
                col_def['width'] = 200
            elif isinstance(sample_value, (int, float)):
                col_def['width'] = 120
            elif col.endswith('_date') or col == 'date' or col == 'month':
                col_def['width'] = 100
            else:
                col_def['width'] = 150

            if isinstance(sample_value, (int, float)):
                col_def['sorter'] = 'number'
                col_def['headerFilter'] = 'number'
                col_def['headerFilterFunc'] = '>='
                col_def['headerFilterPlaceholder'] = 'Min value...'
                # Format numbers nicely
                if isinstance(sample_value, float):
                    col_def['formatter'] = 'money'
                    col_def['formatterParams'] = {
                        'precision': 2,
                        'thousand': ',',
                        'symbol': '',
                    }
            elif col.endswith('_date') or col == 'date' or 'date' in col.lower():
                col_def['sorter'] = 'date'
                col_def['headerFilter'] = 'input'
            elif col.endswith('_email') or col == 'email' or 'email' in col.lower():
                col_def['headerFilter'] = 'input'
                col_def['headerFilterFunc'] = 'like'
            else:
                col_def['headerFilter'] = 'input'
                col_def['headerFilterFunc'] = 'like'

            tabulator_columns.append(col_def)

        return tabulator_columns

    def clear_tabulator(self):
        """Clear the Tabulator display."""
        self.current_table = None
        self.tabulator.data = []
        self.tabulator.columns = []
        self.lbl_table_desc.text = ''
        self.lbl_status.text = 'Select a table to view data'

    def link_back_click(self, **event_args):
        """Navigate back to landing page."""
        open_form('DataExplorerHome')
