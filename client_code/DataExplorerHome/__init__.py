from ._anvil_designer import DataExplorerHomeTemplate
from anvil import *
import anvil.server


class DataExplorerHome(DataExplorerHomeTemplate):
    """Landing page for Anvil Data Explorer.

    Provides navigation to:
    - Data Explorer: Browse tables with filtering and sorting
    - Dashboard Explorer: Schema-driven analytics with slicers and aggregates
    """

    def __init__(self, **properties):
        self.init_components(**properties)

        # Bind event handlers
        self.btn_data_explorer.add_event_handler('click', self.btn_data_explorer_click)
        self.btn_dashboard.add_event_handler('click', self.btn_dashboard_click)

        # Show table count
        self._load_table_count()

    def _load_table_count(self):
        """Load and display the number of available tables."""
        try:
            tables = anvil.server.call('get_available_tables')
            self.lbl_table_count.text = f'{len(tables)} tables available'
        except anvil.server.AppOfflineError:
            self.lbl_table_count.text = 'Server offline'
        except anvil.server.TimeoutError:
            self.lbl_table_count.text = 'Connection timed out'
        except anvil.server.AnvilWrappedError as e:
            self.lbl_table_count.text = f'Error: {e}'

    def btn_data_explorer_click(self, **event_args):
        """Navigate to Data Explorer."""
        open_form('DataExplorer')

    def btn_dashboard_click(self, **event_args):
        """Navigate to Dashboard Explorer."""
        open_form('DashboardExplorer')
