from ._anvil_designer import DashboardExplorerTemplate
from anvil import *
import anvil.server


class DashboardExplorer(DashboardExplorerTemplate):
    """Schema-driven dashboard for exploring data tables.

    Features:
    - Dynamic slicers (filter dropdowns) based on table schema
    - Summary cards showing key aggregates
    - Group-by functionality for breakdown tables
    - Detail table with Tabulator for row-level exploration
    """

    # Formatting functions for different value types
    FORMAT_FUNCS = {
        'currency': lambda v: f'${v:,.0f}' if v is not None else '-',
        'number': lambda v: f'{v:,.1f}' if v is not None else '-',
        'integer': lambda v: f'{v:,}' if v is not None else '-',
        'percent': lambda v: f'{v:.1f}%' if v is not None else '-',
    }

    def __init__(self, **properties):
        self.init_components(**properties)

        # Bind event handlers
        self.dd_table.add_event_handler('change', self.dd_table_change)
        self.dd_groupby.add_event_handler('change', self.dd_groupby_change)
        self.link_back.add_event_handler('click', self.link_back_click)

        # State
        self.current_table = None
        self.current_schema = None
        self.slicer_dropdowns = {}  # column -> DropDown component
        self.current_task = None  # Background task for data loading

        # Load available tables
        self.load_tables()

    def load_tables(self):
        """Load list of dashboard tables into dropdown."""
        try:
            tables = anvil.server.call('get_dashboard_tables')
            self.dd_table.items = [
                (t['display_name'], t['name'])
                for t in tables
            ]
        except anvil.server.AppOfflineError as e:
            self.lbl_status.text = f'Server offline: {e}'
        except anvil.server.TimeoutError as e:
            self.lbl_status.text = f'Request timed out: {e}'
        except anvil.server.AnvilWrappedError as e:
            self.lbl_status.text = f'Server error: {e}'

    def dd_table_change(self, **event_args):
        """Handle table selection change."""
        table_name = self.dd_table.selected_value
        if not table_name:
            self.clear_dashboard()
            return

        self.current_table = table_name
        self.lbl_status.text = 'Loading schema...'

        try:
            # Get schema for this table
            schema = anvil.server.call('get_dashboard_schema', table_name)
            if schema.get('error'):
                self.lbl_status.text = f'Error: {schema["error"]}'
                return

            self.current_schema = schema
            self.lbl_table_desc.text = schema.get('description', '')

            # Render slicers based on schema
            self.render_slicers(schema['slicers'])

            # Set up group-by dropdown
            self.setup_groupby(schema['group_by_options'], schema['default_group_by'])

            # Load initial data
            self.load_data()

        except anvil.server.AppOfflineError as e:
            self.lbl_status.text = f'Server offline: {e}'
        except anvil.server.TimeoutError as e:
            self.lbl_status.text = f'Request timed out: {e}'
        except anvil.server.AnvilWrappedError as e:
            self.lbl_status.text = f'Server error: {e}'

    def render_slicers(self, slicers):
        """Dynamically create slicer dropdowns based on schema.

        Slicer values are populated later from loaded data to avoid
        multiple full table scans.

        Args:
            slicers: List of slicer definitions from schema
        """
        # Clear existing slicers
        self.slicers_panel.clear()
        self.slicer_dropdowns = {}

        for slicer in slicers:
            col = slicer['column']
            label = slicer['label']

            # Create container for label + dropdown
            container = FlowPanel()

            # Add label
            lbl = Label(text=f'{label}:', bold=True)
            container.add_component(lbl)

            # Create dropdown with just "All" initially
            # Values will be populated from loaded data
            dd = DropDown(
                include_placeholder=True,
                placeholder='All',
            )
            dd.items = [('All', None), ('Loading...', '__loading__')]

            # Bind change handler
            dd.tag = col  # Store column name in tag for handler
            dd.add_event_handler('change', self.slicer_change)

            container.add_component(dd)
            self.slicers_panel.add_component(container)
            self.slicer_dropdowns[col] = dd

        # Show slicers card
        self.slicers_card.visible = len(slicers) > 0

    def _populate_slicer_values(self, rows):
        """Populate slicer dropdowns with distinct values from loaded data.

        Args:
            rows: List of row dicts from which to extract distinct values
        """
        for col, dd in self.slicer_dropdowns.items():
            # Extract distinct values for this column
            values = set()
            for row in rows:
                val = row.get(col)
                if val is not None:
                    values.add(val)

            # Sort values (handle mixed types)
            try:
                sorted_values = sorted(values)
            except TypeError:
                sorted_values = sorted(values, key=str)

            # Update dropdown items
            dd.items = [('All', None)] + [(str(v), v) for v in sorted_values]

    def setup_groupby(self, group_by_options, default_group_by):
        """Set up the group-by dropdown.

        Args:
            group_by_options: List of column names that can be grouped by
            default_group_by: Default column to group by (or None)
        """
        if not group_by_options:
            self.groupby_card.visible = False
            return

        # Build dropdown items
        items = [('None', None)]
        for col in group_by_options:
            # Format column name for display
            display_name = col.replace('_', ' ').title()
            items.append((display_name, col))

        self.dd_groupby.items = items
        self.dd_groupby.selected_value = default_group_by
        self.groupby_card.visible = True

    def slicer_change(self, **event_args):
        """Handle slicer dropdown change."""
        self.load_data()

    def dd_groupby_change(self, **event_args):
        """Handle group-by dropdown change."""
        self.load_data()

    def get_current_filters(self):
        """Get current filter values from all slicers.

        Returns:
            Dict of column -> selected value
        """
        filters = {}
        for col, dd in self.slicer_dropdowns.items():
            val = dd.selected_value
            # Ignore None and placeholder values
            if val is not None and val != '__loading__':
                filters[col] = val
        return filters

    def load_data(self):
        """Load data based on current filters and group-by using background task."""
        if not self.current_table or not self.current_schema:
            return

        self.lbl_status.text = 'Starting data load...'

        try:
            filters = self.get_current_filters()
            group_by = self.dd_groupby.selected_value

            # Start background task for large table support
            self.current_task = anvil.server.call(
                'start_dashboard_data_load',
                self.current_table,
                filters,
                group_by,
            )

            # Store group_by for when results come back
            self._pending_group_by = group_by

            # Start polling for results
            self._poll_task()

        except anvil.server.AppOfflineError as e:
            self.lbl_status.text = f'Server offline: {e}'
        except anvil.server.TimeoutError as e:
            self.lbl_status.text = f'Request timed out: {e}'
        except anvil.server.AnvilWrappedError as e:
            self.lbl_status.text = f'Server error: {e}'

    def _poll_task(self):
        """Poll background task for completion."""
        if not hasattr(self, 'current_task') or self.current_task is None:
            return

        try:
            status = anvil.server.call('get_dashboard_task_status', self.current_task)

            if status['is_complete']:
                # Task finished - render results
                self.current_task = None
                result = status.get('result', {})

                if result.get('error'):
                    self.lbl_status.text = f'Error: {result["error"]}'
                    return

                # Populate slicer dropdowns from loaded data
                rows = result.get('rows', [])
                self._populate_slicer_values(rows)

                # Update summary cards
                self.render_summary(result.get('summary', {}))

                # Update grouped table
                group_by = getattr(self, '_pending_group_by', None)
                self.render_grouped(result.get('grouped', []), group_by)

                # Update detail table
                self.render_detail(result.get('rows', []))

                # Update status
                row_count = result.get('row_count', 0)
                self.lbl_status.text = f'{row_count} rows'
                self.lbl_row_count.text = f'({row_count} rows)'
            else:
                # Still loading - update progress and poll again
                progress = status.get('progress', 0)
                task_status = status.get('status', 'loading')
                self.lbl_status.text = f'{task_status.title()}... {progress}%'

                # Schedule next poll in 500ms
                self._schedule_poll(0.5)

        except anvil.server.AppOfflineError as e:
            self.lbl_status.text = f'Server offline: {e}'
            self.current_task = None
        except anvil.server.TimeoutError:
            # Polling timed out, try again
            self._schedule_poll(1.0)
        except anvil.server.AnvilWrappedError as e:
            self.lbl_status.text = f'Server error: {e}'
            self.current_task = None

    def _schedule_poll(self, delay_seconds):
        """Schedule next poll using Timer (one-shot)."""
        from anvil import Timer

        def on_tick(**event_args):
            # Stop and remove the timer
            self._poll_timer.interval = 0
            self._poll_timer.remove_from_parent()
            self._poll_timer = None
            # Do the poll
            self._poll_task()

        # Create timer and add to form (required for it to fire)
        self._poll_timer = Timer(interval=delay_seconds)
        self._poll_timer.set_event_handler('tick', on_tick)
        self.add_component(self._poll_timer)

    def render_summary(self, summary):
        """Render summary cards with aggregate values.

        Args:
            summary: Dict of label -> {value, format}
        """
        self.summary_panel.clear()

        for label, data in summary.items():
            value = data.get('value')
            fmt = data.get('format', 'number')

            # Format the value
            format_func = self.FORMAT_FUNCS.get(fmt, str)
            formatted = format_func(value)

            # Create a card-like container
            card = ColumnPanel(role='card')

            # Value label (large)
            lbl_value = Label(
                text=formatted,
                bold=True,
                font_size=24,
                align='center',
            )
            card.add_component(lbl_value)

            # Label (small, below)
            lbl_label = Label(
                text=label,
                foreground='#757575',
                align='center',
            )
            card.add_component(lbl_label)

            self.summary_panel.add_component(card)

        self.summary_card.visible = len(summary) > 0

    def render_grouped(self, grouped, group_by):
        """Render grouped summary table.

        Args:
            grouped: List of group dicts with aggregates
            group_by: Column that was grouped by
        """
        if not grouped or not group_by:
            self.grouped_card.visible = False
            return

        # Set up DataGrid columns with consistent widths
        group_label = group_by.replace('_', ' ').title()
        columns = [
            {'id': 'group_value', 'title': group_label, 'data_key': 'group_value', 'width': 180},
            {'id': 'row_count', 'title': 'Count', 'data_key': 'row_count', 'width': 100},
        ]

        # Add aggregate columns from schema
        if self.current_schema:
            for agg in self.current_schema.get('aggregates', [])[:4]:  # Limit to 4 aggs
                columns.append({
                    'id': agg['label'],
                    'title': agg['label'],
                    'data_key': agg['label'],
                    'width': 120,  # Currency/number columns
                })

        self.grouped_grid.columns = columns

        # Format the grouped data
        formatted_grouped = []
        for row in grouped:
            formatted_row = {'group_value': row.get('group_value', ''), 'row_count': row.get('row_count', 0)}
            if self.current_schema:
                for agg in self.current_schema.get('aggregates', [])[:4]:
                    label = agg['label']
                    fmt = agg.get('format', 'number')
                    value = row.get(label)
                    format_func = self.FORMAT_FUNCS.get(fmt, str)
                    formatted_row[label] = format_func(value)
            formatted_grouped.append(formatted_row)

        # Create row factory for DataGrid
        def create_row(**properties):
            drp = DataRowPanel(**properties)
            item = properties.get('item', {})
            for col in columns:
                col_id = col['id']
                val = item.get(col_id, '')
                lbl = Label(text=str(val) if val is not None else '')
                drp.add_component(lbl, column=col_id)
            return drp

        self.rp_grouped.item_template = create_row
        self.rp_grouped.items = formatted_grouped

        self.grouped_card.visible = True
        self.lbl_grouped.text = f'Breakdown by {group_label}'

    def render_detail(self, rows):
        """Render detail table using Tabulator.

        Args:
            rows: List of row dicts
        """
        if not rows:
            self.detail_card.visible = False
            return

        # Get column names from first row
        columns = list(rows[0].keys()) if rows else []

        # Build Tabulator column definitions
        tabulator_columns = []
        for col in columns:
            col_def = {
                'title': col.replace('_', ' ').title(),
                'field': col,
                'headerFilter': True,
                'headerFilterPlaceholder': 'Filter...',
            }

            # Infer type from first row value
            sample_value = rows[0].get(col) if rows else None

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
                col_def['headerFilterPlaceholder'] = 'Min...'
                if isinstance(sample_value, float):
                    col_def['formatter'] = 'money'
                    col_def['formatterParams'] = {
                        'precision': 2,
                        'thousand': ',',
                        'symbol': '',
                    }

            tabulator_columns.append(col_def)

        # Configure Tabulator
        self.tabulator.options = {
            'layout': 'fitColumns',
            'pagination': True,
            'paginationSize': 25,
            'paginationSizeSelector': [10, 25, 50, 100],
            'movableColumns': True,
            'resizableColumns': True,
            'headerSort': True,
            'height': '100%',
        }

        self.tabulator.columns = tabulator_columns
        self.tabulator.data = rows

        self.detail_card.visible = True

    def clear_dashboard(self):
        """Clear all dashboard components."""
        self.current_table = None
        self.current_schema = None
        self.slicer_dropdowns = {}
        self.current_task = None  # Cancel any pending background task

        self.lbl_table_desc.text = ''
        self.slicers_panel.clear()
        self.slicers_card.visible = False
        self.summary_panel.clear()
        self.summary_card.visible = False
        self.groupby_card.visible = False
        self.grouped_card.visible = False
        self.detail_card.visible = False
        self.lbl_status.text = 'Select a dataset to explore'
        self.lbl_row_count.text = ''

    def link_back_click(self, **event_args):
        """Navigate back to landing page."""
        open_form('DataExplorerHome')
