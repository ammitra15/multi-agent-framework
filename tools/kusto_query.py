"""
Kusto (Azure Data Explorer) query tool — execute KQL queries against ADX clusters.

Tools exposed:
  query_kusto(cluster_url, database, kql_query)           Execute KQL query and return results
  list_tables(cluster_url, database)                      List all tables in a database
  describe_table(cluster_url, database, table_name)       Get table schema information
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from agent_framework.core.tool_registry import register_tool

try:
    from azure.kusto.data import KustoClient, KustoConnectionStringBuilder
    from azure.kusto.data.exceptions import KustoServiceError
    from azure.identity import DefaultAzureCredential, InteractiveBrowserCredential, DeviceCodeCredential
    import os
except ImportError:
    raise ImportError("Install Kusto dependencies: pip install azure-kusto-data azure-identity")


# Cache for Kusto clients to avoid recreating connections
_client_cache: Dict[str, KustoClient] = {}


def _get_kusto_client(cluster_url: str, auth_method: str = "default") -> KustoClient:
    """Get or create a cached Kusto client for the specified cluster."""
    cache_key = f"{cluster_url}_{auth_method}"
    
    if cache_key not in _client_cache:
        try:
            if auth_method == "device_code":
                # Device code flow - good for interactive scenarios
                credential = DeviceCodeCredential()
                kcsb = KustoConnectionStringBuilder.with_azure_token_credential(cluster_url, credential)
            elif auth_method == "browser":
                # Interactive browser authentication
                credential = InteractiveBrowserCredential()
                kcsb = KustoConnectionStringBuilder.with_azure_token_credential(cluster_url, credential)
            elif auth_method == "aad_app" and os.environ.get("AZURE_CLIENT_ID"):
                # AAD Application authentication (if environment variables are set)
                from azure.identity import ClientSecretCredential
                credential = ClientSecretCredential(
                    tenant_id=os.environ.get("AZURE_TENANT_ID"),
                    client_id=os.environ.get("AZURE_CLIENT_ID"),
                    client_secret=os.environ.get("AZURE_CLIENT_SECRET")
                )
                kcsb = KustoConnectionStringBuilder.with_azure_token_credential(cluster_url, credential)
            else:
                # Default Azure credentials (managed identity, Azure CLI, etc.)
                credential = DefaultAzureCredential()
                kcsb = KustoConnectionStringBuilder.with_azure_token_credential(cluster_url, credential)
            
            _client_cache[cache_key] = KustoClient(kcsb)
            
        except Exception as e:
            raise Exception(f"Failed to create Kusto client for {cluster_url}: {str(e)}")
    
    return _client_cache[cache_key]


@register_tool
def test_kusto_connection(cluster_url: str, database: str) -> Dict[str, Any]:
    """
    Test connectivity to a Kusto cluster and database.
    
    Args:
        cluster_url: ADX cluster URL
        database: Database name to test
    
    Returns a dict:
      {
        "success": bool,
        "message": str,
        "auth_methods_tried": List[str],
        "error": str | None
      }
    """
    auth_methods = ["default", "device_code", "browser"]
    results = []
    
    for auth_method in auth_methods:
        try:
            client = _get_kusto_client(cluster_url, auth_method)
            # Try a simple query to test connectivity
            response = client.execute(database, ".show version")
            if response.primary_results:
                return {
                    "success": True,
                    "message": f"Successfully connected using {auth_method} authentication",
                    "auth_methods_tried": [auth_method],
                    "error": None
                }
        except Exception as e:
            results.append(f"{auth_method}: {str(e)}")
            # Clear cache entry for failed attempts
            cache_key = f"{cluster_url}_{auth_method}"
            if cache_key in _client_cache:
                del _client_cache[cache_key]
    
    return {
        "success": False,
        "message": "All authentication methods failed",
        "auth_methods_tried": auth_methods,
        "error": "; ".join(results)
    }


@register_tool
def query_kusto(
    cluster_url: str,
    database: str,
    kql_query: str,
    max_rows: int = 1000,
    auth_method: str = "default"
) -> Dict[str, Any]:
    """
    Execute a KQL (Kusto Query Language) query against Azure Data Explorer.
    
    Args:
        cluster_url: ADX cluster URL (e.g., "https://mycluster.kusto.windows.net")
        database: Database name to query
        kql_query: KQL query to execute
        max_rows: Maximum number of rows to return (default 1000)
        auth_method: Authentication method ("default", "device_code", "browser")
    
    Returns a dict:
      {
        "success": bool,
        "rows": List[Dict],     # Query results as list of dictionaries
        "columns": List[str],   # Column names
        "row_count": int,       # Number of rows returned
        "error": str | None     # Error message if any
      }
    """
    try:
        # Add row limit to query if not already present
        limited_query = kql_query.strip()
        if not any(keyword in limited_query.lower() for keyword in ['take', 'limit', 'top']):
            limited_query = f"{limited_query} | take {max_rows}"
        
        client = _get_kusto_client(cluster_url, auth_method)
        response = client.execute(database, limited_query)
        
        # Extract results
        results = []
        columns = []
        
        if response.primary_results:
            primary_result = response.primary_results[0]
            columns = [col.column_name for col in primary_result.columns]
            
            for row in primary_result:
                row_dict = {}
                for i, value in enumerate(row):
                    col_name = columns[i] if i < len(columns) else f"column_{i}"
                    # Convert values to JSON-serializable types
                    if hasattr(value, 'isoformat'):  # datetime objects
                        row_dict[col_name] = value.isoformat()
                    elif value is None:
                        row_dict[col_name] = None
                    else:
                        row_dict[col_name] = str(value)
                results.append(row_dict)
        
        return {
            "success": True,
            "rows": results,
            "columns": columns,
            "row_count": len(results),
            "error": None
        }
        
    except KustoServiceError as e:
        # Try alternative authentication if default fails
        if auth_method == "default":
            return query_kusto(cluster_url, database, kql_query, max_rows, "device_code")
        
        return {
            "success": False,
            "rows": [],
            "columns": [],
            "row_count": 0,
            "error": f"Kusto service error: {str(e)}. Try running test_kusto_connection first."
        }
    except Exception as e:
        # Try alternative authentication if default fails
        if auth_method == "default":
            return query_kusto(cluster_url, database, kql_query, max_rows, "device_code")
            
        return {
            "success": False,
            "rows": [],
            "columns": [],
            "row_count": 0,
            "error": f"Error executing query: {str(e)}. Authentication issue? Try test_kusto_connection."
        }


@register_tool
def list_tables(cluster_url: str, database: str) -> Dict[str, Any]:
    """
    List all tables in the specified Kusto database.
    
    Args:
        cluster_url: ADX cluster URL
        database: Database name
    
    Returns a dict with table information:
      {
        "success": bool,
        "tables": List[Dict],  # List of table info with name, size, etc.
        "error": str | None
      }
    """
    kql_query = ".show tables details"
    
    try:
        client = _get_kusto_client(cluster_url)
        response = client.execute(database, kql_query)
        
        tables = []
        if response.primary_results:
            primary_result = response.primary_results[0]
            columns = [col.column_name for col in primary_result.columns]
            
            for row in primary_result:
                table_info = {}
                for i, value in enumerate(row):
                    col_name = columns[i] if i < len(columns) else f"column_{i}"
                    if hasattr(value, 'isoformat'):
                        table_info[col_name] = value.isoformat()
                    else:
                        table_info[col_name] = str(value) if value is not None else None
                tables.append(table_info)
        
        return {
            "success": True,
            "tables": tables,
            "error": None
        }
        
    except Exception as e:
        return {
            "success": False,
            "tables": [],
            "error": f"Error listing tables: {str(e)}"
        }


@register_tool
def describe_table(cluster_url: str, database: str, table_name: str) -> Dict[str, Any]:
    """
    Get detailed schema information for a specific table.
    
    Args:
        cluster_url: ADX cluster URL
        database: Database name
        table_name: Name of the table to describe
    
    Returns a dict with schema information:
      {
        "success": bool,
        "columns": List[Dict],  # Column details with name, type, etc.
        "table_name": str,
        "error": str | None
      }
    """
    kql_query = f".show table ['{table_name}'] schema as json"
    
    try:
        client = _get_kusto_client(cluster_url)
        response = client.execute(database, kql_query)
        
        schema_info = []
        if response.primary_results:
            primary_result = response.primary_results[0]
            for row in primary_result:
                # The schema is returned as JSON in the first column
                schema_json = json.loads(str(row[0]))
                if 'OrderedColumns' in schema_json:
                    schema_info = schema_json['OrderedColumns']
                    break
        
        return {
            "success": True,
            "table_name": table_name,
            "columns": schema_info,
            "error": None
        }
        
    except Exception as e:
        return {
            "success": False,
            "table_name": table_name,
            "columns": [],
            "error": f"Error describing table: {str(e)}"
        }


@register_tool
def get_recent_incidents(
    cluster_url: str,
    database: str,
    days_back: int = 1
) -> Dict[str, Any]:
    """
    Get recent incidents from the last N days with Azure service correlation.
    
    Fetches incidents from CRE/Forerunner or Ratio/Forerunner routing in PROD environment,
    extracts Azure service information from correlation ID.
    
    Args:
        cluster_url: ADX cluster URL
        database: Database name
        days_back: Number of days to look back (default 1)
    
    Returns a dict:
      {
        "success": bool,
        "incidents": List[Dict],  # Incident data with Azure service info
        "row_count": int,
        "error": str | None
      }
    """
    kql_query = f"""
    Incidents
    | where CreateDate>=ago({days_back}d)
    | where RoutingId == "CRE/Forerunner" or RoutingId == "Ratio/Forerunner"
    | where OccurringEnvironment == "PROD"
    | summarize arg_max(ModifiedDate,*) by IncidentId
    | project AzureService=split(CorrelationId,"//")[2], *
    """
    
    try:
        client = _get_kusto_client(cluster_url)
        response = client.execute(database, kql_query)
        
        # Extract results
        results = []
        columns = []
        
        if response.primary_results:
            primary_result = response.primary_results[0]
            columns = [col.column_name for col in primary_result.columns]
            
            for row in primary_result:
                row_dict = {}
                for i, value in enumerate(row):
                    col_name = columns[i] if i < len(columns) else f"column_{i}"
                    # Convert values to JSON-serializable types
                    if hasattr(value, 'isoformat'):  # datetime objects
                        row_dict[col_name] = value.isoformat()
                    elif value is None:
                        row_dict[col_name] = None
                    else:
                        row_dict[col_name] = str(value)
                results.append(row_dict)
        
        return {
            "success": True,
            "incidents": results,
            "row_count": len(results),
            "error": None
        }
        
    except KustoServiceError as e:
        return {
            "success": False,
            "incidents": [],
            "row_count": 0,
            "error": f"Kusto service error: {str(e)}"
        }
    except Exception as e:
        return {
            "success": False,
            "incidents": [],
            "row_count": 0,
            "error": f"Error fetching incidents: {str(e)}"
        }


@register_tool
def get_icm_incidents(days_back: int = 1) -> Dict[str, Any]:
    """
    Get recent ICM incidents using default cluster and database settings.
    
    Convenience function that fetches incidents from CRE/Forerunner or Ratio/Forerunner 
    routing in PROD environment from the ICM data warehouse.
    
    Args:
        days_back: Number of days to look back (default 1)
    
    Returns a dict:
      {
        "success": bool,
        "incidents": List[Dict],  # Incident data with Azure service info
        "row_count": int,
        "error": str | None
      }
    """
    # Use default ICM cluster and database
    cluster_url = "https://icmcluster.kusto.windows.net"
    database = "IcmDataWarehouse"
    
    return get_recent_incidents(cluster_url, database, days_back)