"""Optional configuration for Anvil Data Explorer.

Create this file to exclude tables from the explorer.
Delete or rename this file to use default behavior (all tables visible).
"""

# Tables to hide from explorers (e.g., internal/system tables)
# Add table names as strings to exclude them from both Data Explorer and Dashboard
EXCLUDED_TABLES: set[str] = set()

# Examples:
# EXCLUDED_TABLES = {'_migrations', '_sessions', 'audit_log'}
# EXCLUDED_TABLES = {'internal_config', 'system_logs', 'temp_data'}
