"""
ICM MCP (Model Context Protocol) client tool — interact with ICM Assistant MCP server.

Tools exposed:
  connect_icm_mcp(server_url)                             Connect to ICM MCP server
  query_icm_incidents(filters)                            Query ICM incidents via MCP
  get_incident_details(incident_id)                       Get detailed incident information
  create_icm_incident(title, description, severity)       Create new ICM incident
  update_incident_status(incident_id, status)             Update incident status
"""

from __future__ import annotations

import json
import asyncio
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from agent_framework.core.tool_registry import register_tool

try:
    import httpx
    import websockets
except ImportError:
    raise ImportError("Install MCP dependencies: pip install httpx websockets")


# Global MCP client instance
_mcp_client: Optional["ICMMCPClient"] = None


class ICMMCPClient:
    """Client for interacting with ICM MCP server."""
    
    def __init__(self, server_url: str, auth_token: Optional[str] = None):
        self.server_url = server_url
        self.auth_token = auth_token
        self.session = httpx.AsyncClient()
        self.websocket = None
        self.connected = False
        
    async def connect(self) -> Dict[str, Any]:
        """Establish connection to MCP server."""
        try:
            # For Azure-based MCP servers, try to get Azure token
            if not self.auth_token and "azure" in self.server_url.lower():
                try:
                    from azure.identity import DefaultAzureCredential
                    from azure.core.credentials import AccessToken
                    
                    credential = DefaultAzureCredential()
                    # Try to get token for ICM scope (may need adjustment)
                    token = credential.get_token("https://management.azure.com/.default")
                    self.auth_token = token.token
                except Exception as token_error:
                    logger.warning(f"Failed to get Azure token: {token_error}")
            
            # Parse URL to determine connection type
            parsed = urlparse(self.server_url)
            
            if parsed.scheme in ['ws', 'wss']:
                # WebSocket connection (not used for this server)
                headers = {}
                if self.auth_token:
                    headers['Authorization'] = f'Bearer {self.auth_token}'
                
                self.websocket = await websockets.connect(
                    self.server_url,
                    extra_headers=headers
                )
                self.connected = True
                
                return {
                    "success": True,
                    "message": "Connected via WebSocket",
                    "response": {"status": "connected"}
                }
                
            else:
                # HTTP connection - try MCP handshake directly
                headers = {
                    "Content-Type": "application/json"
                }
                if self.auth_token:
                    headers['Authorization'] = f'Bearer {self.auth_token}'
                
                # Try MCP initialize method
                handshake = {
                    "jsonrpc": "2.0",
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {
                            "tools": {}
                        },
                        "clientInfo": {
                            "name": "ICM-Agent",
                            "version": "1.0.0"
                        }
                    },
                    "id": 1
                }
                
                response = await self.session.post(
                    self.server_url.rstrip('/'),
                    json=handshake,
                    headers=headers
                )
                
                if response.status_code == 200:
                    self.connected = True
                    try:
                        response_data = response.json()
                        return {
                            "success": True,
                            "message": "Connected via MCP protocol",
                            "response": response_data
                        }
                    except:
                        return {
                            "success": True,
                            "message": "Connected (non-JSON response)",
                            "response": response.text
                        }
                elif response.status_code == 401:
                    return {
                        "success": False,
                        "message": f"Authentication failed (401). Check credentials.",
                        "response": f"Headers tried: {headers}"
                    }
                else:
                    # Try without handshake - just test basic connectivity
                    test_response = await self.session.get(
                        f"{self.server_url.rstrip('/')}/health",
                        headers=headers
                    )
                    if test_response.status_code == 200:
                        self.connected = True
                        return {
                            "success": True,
                            "message": f"Connected (health check passed), MCP handshake failed with {response.status_code}",
                            "response": {"health": test_response.text, "handshake_error": response.text}
                        }
                    else:
                        return {
                            "success": False,
                            "message": f"Connection failed: {response.status_code}",
                            "response": response.text
                        }
                    
        except Exception as e:
            return {
                "success": False,
                "message": f"Connection failed: {str(e)}",
                "response": None
            }
    
    async def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """Call a tool on the MCP server."""
        if not self.connected:
            return {"success": False, "error": "Not connected to MCP server"}
        
        try:
            request = {
                "jsonrpc": "2.0",
                "method": "tools/call",
                "params": {
                    "name": tool_name,
                    "arguments": arguments
                },
                "id": 2
            }
            
            if self.websocket:
                # WebSocket call
                await self.websocket.send(json.dumps(request))
                response = await self.websocket.recv()
                result = json.loads(response)
            else:
                # HTTP call
                headers = {
                    "Content-Type": "application/json"
                }
                if self.auth_token:
                    headers['Authorization'] = f'Bearer {self.auth_token}'
                
                tool_url = f"{self.server_url}/tools/call"
                response = await self.session.post(tool_url, json=request, headers=headers)
                result = response.json()
            
            if "result" in result:
                return {
                    "success": True,
                    "data": result["result"],
                    "error": None
                }
            elif "error" in result:
                return {
                    "success": False,
                    "data": None,
                    "error": result["error"]["message"]
                }
            else:
                return {
                    "success": False,
                    "data": None,
                    "error": "Unexpected response format"
                }
                
        except Exception as e:
            return {
                "success": False,
                "data": None,
                "error": f"Tool call failed: {str(e)}"
            }
    
    async def disconnect(self):
        """Close connection to MCP server."""
        if self.websocket:
            await self.websocket.close()
        await self.session.aclose()
        self.connected = False


@register_tool
def connect_icm_mcp(
    server_url: str,
    auth_token: Optional[str] = None
) -> Dict[str, Any]:
    """
    Connect to ICM MCP server.
    
    Args:
        server_url: MCP server URL (HTTP or WebSocket)
        auth_token: Authentication token (optional)
    
    Returns a dict:
      {
        "success": bool,
        "message": str,
        "server_info": Dict | None,
        "error": str | None
      }
    """
    global _mcp_client
    
    try:
        # Create new client
        _mcp_client = ICMMCPClient(server_url, auth_token)
        
        # Use asyncio to run the async connect method
        result = asyncio.run(_mcp_client.connect())
        
        return {
            "success": result["success"],
            "message": result["message"],
            "server_info": result.get("response"),
            "error": None if result["success"] else result["message"]
        }
        
    except Exception as e:
        return {
            "success": False,
            "message": f"Failed to connect: {str(e)}",
            "server_info": None,
            "error": str(e)
        }


@register_tool
def connect_icm_mcp_default(auth_token: Optional[str] = None) -> Dict[str, Any]:
    """
    Connect to the default ICM MCP server (PPE environment).
    
    Convenience function that connects to https://icm-mcp-ppe.azure-api.net/v1/
    
    Args:
        auth_token: Authentication token (optional, will try Azure default credentials if not provided)
    
    Returns a dict:
      {
        "success": bool,
        "message": str,
        "server_info": Dict | None,
        "error": str | None
      }
    """
    default_server_url = "https://icm-mcp-ppe.azure-api.net/v1/"
    return connect_icm_mcp(default_server_url, auth_token)


@register_tool
def discover_icm_mcp_server(server_url: str = "https://icm-mcp-ppe.azure-api.net/v1/") -> Dict[str, Any]:
    """
    Discover MCP server capabilities, tools, and requirements.
    
    Args:
        server_url: MCP server URL to probe
    
    Returns a dict:
      {
        "success": bool,
        "server_info": Dict | None,
        "capabilities": Dict | None,
        "tools": List[str] | None,
        "error": str | None
      }
    """
    try:
        import httpx
        import asyncio
        
        async def probe_server():
            async with httpx.AsyncClient(timeout=10.0) as client:
                results = {}
                
                # Try common MCP endpoints
                endpoints_to_try = [
                    ("Server Info", ""),
                    ("Health Check", "health"),
                    ("Server Capabilities", "capabilities"), 
                    ("Tools List", "tools"),
                    ("Schema", "schema"),
                    ("OpenAPI", "openapi.json"),
                    ("MCP Initialize", "initialize")
                ]
                
                for name, endpoint in endpoints_to_try:
                    try:
                        url = f"{server_url.rstrip('/')}/{endpoint}" if endpoint else server_url.rstrip('/')
                        response = await client.get(url)
                        
                        if response.status_code == 200:
                            try:
                                data = response.json()
                                results[name] = {
                                    "status_code": response.status_code,
                                    "content_type": response.headers.get("content-type"),
                                    "data": data
                                }
                            except:
                                results[name] = {
                                    "status_code": response.status_code,
                                    "content_type": response.headers.get("content-type"),
                                    "data": response.text[:500]  # First 500 chars
                                }
                        elif response.status_code == 401:
                            results[name] = {
                                "status_code": 401,
                                "message": "Authentication required",
                                "auth_header": response.headers.get("www-authenticate")
                            }
                        else:
                            results[name] = {
                                "status_code": response.status_code,
                                "message": f"HTTP {response.status_code}"
                            }
                    except Exception as e:
                        results[name] = {"error": str(e)}
                
                # Try MCP protocol handshake
                try:
                    handshake = {
                        "jsonrpc": "2.0",
                        "method": "initialize",
                        "params": {
                            "protocolVersion": "2024-11-05",
                            "capabilities": {"tools": {}},
                            "clientInfo": {"name": "ICM-Agent-Discovery", "version": "1.0.0"}
                        },
                        "id": 1
                    }
                    
                    mcp_response = await client.post(
                        server_url.rstrip('/'),
                        json=handshake,
                        headers={"Content-Type": "application/json"}
                    )
                    
                    results["MCP Handshake"] = {
                        "status_code": mcp_response.status_code,
                        "data": mcp_response.json() if mcp_response.status_code == 200 else mcp_response.text
                    }
                except Exception as e:
                    results["MCP Handshake"] = {"error": str(e)}
                
                return results
        
        probe_results = asyncio.run(probe_server())
        
        # Analyze results
        server_info = None
        capabilities = None
        tools = None
        
        # Extract useful information from successful responses
        for endpoint_name, result in probe_results.items():
            if isinstance(result.get("data"), dict):
                if "capabilities" in result["data"]:
                    capabilities = result["data"]["capabilities"]
                if "tools" in result["data"]:
                    tools = result["data"]["tools"]
                if "serverInfo" in result["data"] or "name" in result["data"]:
                    server_info = result["data"]
        
        return {
            "success": True,
            "server_info": server_info,
            "capabilities": capabilities,
            "tools": tools,
            "probe_results": probe_results,
            "error": None
        }
        
    except Exception as e:
        return {
            "success": False,
            "server_info": None,
            "capabilities": None,
            "tools": None,
            "error": f"Discovery failed: {str(e)}"
        }


@register_tool
def query_icm_incidents(
    filters: Optional[Dict[str, Any]] = None,
    max_results: int = 50
) -> Dict[str, Any]:
    """
    Query ICM incidents via MCP server.
    
    Args:
        filters: Query filters (e.g., {"severity": "Sev1", "status": "Active"})
        max_results: Maximum number of results to return
    
    Returns a dict:
      {
        "success": bool,
        "incidents": List[Dict],
        "count": int,
        "error": str | None
      }
    """
    global _mcp_client
    
    if not _mcp_client or not _mcp_client.connected:
        return {
            "success": False,
            "incidents": [],
            "count": 0,
            "error": "Not connected to ICM MCP server. Use connect_icm_mcp first."
        }
    
    try:
        # Prepare arguments for MCP tool call
        arguments = {
            "filters": filters or {},
            "max_results": max_results
        }
        
        result = asyncio.run(_mcp_client.call_tool("query_incidents", arguments))
        
        if result["success"]:
            incidents = result["data"].get("incidents", [])
            return {
                "success": True,
                "incidents": incidents,
                "count": len(incidents),
                "error": None
            }
        else:
            return {
                "success": False,
                "incidents": [],
                "count": 0,
                "error": result["error"]
            }
            
    except Exception as e:
        return {
            "success": False,
            "incidents": [],
            "count": 0,
            "error": f"Query failed: {str(e)}"
        }


@register_tool
def get_incident_details(incident_id: str) -> Dict[str, Any]:
    """
    Get detailed information for a specific ICM incident.
    
    Args:
        incident_id: ICM incident ID
    
    Returns a dict:
      {
        "success": bool,
        "incident": Dict | None,
        "error": str | None
      }
    """
    global _mcp_client
    
    if not _mcp_client or not _mcp_client.connected:
        return {
            "success": False,
            "incident": None,
            "error": "Not connected to ICM MCP server. Use connect_icm_mcp first."
        }
    
    try:
        arguments = {"incident_id": incident_id}
        result = asyncio.run(_mcp_client.call_tool("get_incident", arguments))
        
        if result["success"]:
            return {
                "success": True,
                "incident": result["data"],
                "error": None
            }
        else:
            return {
                "success": False,
                "incident": None,
                "error": result["error"]
            }
            
    except Exception as e:
        return {
            "success": False,
            "incident": None,
            "error": f"Failed to get incident details: {str(e)}"
        }


@register_tool
def create_icm_incident(
    title: str,
    description: str,
    severity: str,
    routing_id: Optional[str] = None,
    keywords: Optional[List[str]] = None
) -> Dict[str, Any]:
    """
    Create a new ICM incident.
    
    Args:
        title: Incident title
        description: Incident description
        severity: Incident severity (e.g., "Sev1", "Sev2", "Sev3", "Sev4")
        routing_id: Routing ID for assignment (optional)
        keywords: Keywords for categorization (optional)
    
    Returns a dict:
      {
        "success": bool,
        "incident_id": str | None,
        "incident": Dict | None,
        "error": str | None
      }
    """
    global _mcp_client
    
    if not _mcp_client or not _mcp_client.connected:
        return {
            "success": False,
            "incident_id": None,
            "incident": None,
            "error": "Not connected to ICM MCP server. Use connect_icm_mcp first."
        }
    
    try:
        arguments = {
            "title": title,
            "description": description,
            "severity": severity,
            "routing_id": routing_id,
            "keywords": keywords or []
        }
        
        result = asyncio.run(_mcp_client.call_tool("create_incident", arguments))
        
        if result["success"]:
            incident_data = result["data"]
            return {
                "success": True,
                "incident_id": incident_data.get("id"),
                "incident": incident_data,
                "error": None
            }
        else:
            return {
                "success": False,
                "incident_id": None,
                "incident": None,
                "error": result["error"]
            }
            
    except Exception as e:
        return {
            "success": False,
            "incident_id": None,
            "incident": None,
            "error": f"Failed to create incident: {str(e)}"
        }


@register_tool
def update_incident_status(
    incident_id: str,
    status: str,
    comment: Optional[str] = None
) -> Dict[str, Any]:
    """
    Update the status of an ICM incident.
    
    Args:
        incident_id: ICM incident ID
        status: New status (e.g., "Active", "Resolved", "Closed")
        comment: Optional comment for the status change
    
    Returns a dict:
      {
        "success": bool,
        "updated_incident": Dict | None,
        "error": str | None
      }
    """
    global _mcp_client
    
    if not _mcp_client or not _mcp_client.connected:
        return {
            "success": False,
            "updated_incident": None,
            "error": "Not connected to ICM MCP server. Use connect_icm_mcp first."
        }
    
    try:
        arguments = {
            "incident_id": incident_id,
            "status": status,
            "comment": comment
        }
        
        result = asyncio.run(_mcp_client.call_tool("update_incident_status", arguments))
        
        if result["success"]:
            return {
                "success": True,
                "updated_incident": result["data"],
                "error": None
            }
        else:
            return {
                "success": False,
                "updated_incident": None,
                "error": result["error"]
            }
            
    except Exception as e:
        return {
            "success": False,
            "updated_incident": None,
            "error": f"Failed to update incident status: {str(e)}"
        }


async def connect_icm_with_azure_auth() -> Dict[str, Any]:
    """Try to connect to ICM MCP with Azure authentication."""
    try:
        # Use various Azure auth methods
        server_url = "https://icm-mcp-ppe.azure-api.net/v1/"
        
        # Method 1: Default Azure Credential
        try:
            from azure.identity import DefaultAzureCredential
            credential = DefaultAzureCredential()
            
            # Try different scopes
            scopes = [
                "https://management.azure.com/.default",
                "https://icm.microsoft.com/.default", 
                "https://graph.microsoft.com/.default",
                "https://outlook.azure-api.net/.default"
            ]
            
            for scope in scopes:
                try:
                    token = credential.get_token(scope)
                    client = ICMMCPClient(server_url, token.token)
                    result = await client.connect()
                    
                    if result["success"]:
                        return {
                            "success": True,
                            "message": f"Connected with scope: {scope}",
                            "token_length": len(token.token),
                            "connection": result
                        }
                except Exception as scope_error:
                    print(f"Scope {scope} failed: {scope_error}")
                    
        except Exception as cred_error:
            print(f"Azure credential error: {cred_error}")
        
        # Method 2: CLI credential specifically
        try:
            from azure.identity import AzureCliCredential
            cli_cred = AzureCliCredential()
            
            for scope in scopes:
                try:
                    token = cli_cred.get_token(scope)
                    client = ICMMCPClient(server_url, token.token)
                    result = await client.connect()
                    
                    if result["success"]:
                        return {
                            "success": True,
                            "message": f"Connected with CLI credential and scope: {scope}",
                            "token_length": len(token.token),
                            "connection": result
                        }
                except Exception as cli_scope_error:
                    print(f"CLI scope {scope} failed: {cli_scope_error}")
                    
        except Exception as cli_error:
            print(f"CLI credential error: {cli_error}")
        
        # Method 3: No auth - test if server is publicly accessible
        try:
            client = ICMMCPClient(server_url)
            result = await client.connect()
            
            if result["success"]:
                return {
                    "success": True,
                    "message": "Connected without authentication",
                    "connection": result
                }
        except Exception as no_auth_error:
            print(f"No auth failed: {no_auth_error}")
        
        return {
            "success": False,
            "message": "All authentication methods failed",
            "details": "Tried DefaultAzureCredential, AzureCliCredential, and no auth"
        }
        
    except Exception as e:
        print(f"Failed to connect with Azure auth: {e}")
        return {
            "success": False,
            "message": f"Connection error: {str(e)}"
        }


async def list_mcp_servers() -> Dict[str, Any]:
    """List all known MCP servers and their status."""
    servers = {
        "ICM MCP Server (PPE)": {
            "url": "https://icm-mcp-ppe.azure-api.net/v1/",
            "description": "ICM Incident Management MCP Server (Pre-Production Environment)",
            "auth_required": True,
            "auth_type": "OAuth Bearer",
            "auth_realm": "McpAuth",
            "oauth_metadata": "https://icmmcpppe-westus3.azurewebsites.net/.well-known/oauth-protected-resource",
            "status": "configured_but_not_authenticated"
        }
    }
    
    server_status = {}
    
    for name, config in servers.items():
        print(f"\n=== {name} ===")
        print(f"URL: {config['url']}")
        print(f"Description: {config['description']}")
        print(f"Authentication Required: {config['auth_required']}")
        if config['auth_required']:
            print(f"Auth Type: {config['auth_type']}")
            if 'auth_realm' in config:
                print(f"Auth Realm: {config['auth_realm']}")
            if 'oauth_metadata' in config:
                print(f"OAuth Metadata: {config['oauth_metadata']}")
        
        # Test server health
        try:
            async with httpx.AsyncClient() as client:
                health_response = await client.get(f"{config['url']}health", timeout=10)
                if health_response.status_code == 200:
                    health_status = "healthy"
                    print("Health Status: ✅ Healthy")
                else:
                    health_status = f"unhealthy_{health_response.status_code}"
                    print(f"Health Status: ❌ Unhealthy ({health_response.status_code})")
        except Exception as e:
            health_status = f"error_{str(e)[:50]}"
            print(f"Health Status: ❌ Error: {e}")
        
        # Test authentication
        auth_status = "not_tested"
        if config['auth_required']:
            try:
                async with httpx.AsyncClient() as client:
                    test_response = await client.post(
                        config['url'],
                        json={"jsonrpc": "2.0", "method": "initialize", "id": 1, "params": {}},
                        headers={"Content-Type": "application/json"},
                        timeout=10
                    )
                    if test_response.status_code == 401:
                        auth_status = "requires_auth_as_expected"
                        print("Auth Status: ⚠️  Requires authentication (as expected)")
                    elif test_response.status_code == 200:
                        auth_status = "authenticated"
                        print("Auth Status: ✅ Authenticated")
                    else:
                        auth_status = f"unexpected_{test_response.status_code}"
                        print(f"Auth Status: ❓ Unexpected response ({test_response.status_code})")
            except Exception as e:
                auth_status = f"test_error_{str(e)[:50]}"
                print(f"Auth Status: ❌ Test error: {e}")
        else:
            print("Auth Status: ➖ No authentication required")
        
        server_status[name] = {
            **config,
            "health_status": health_status,
            "auth_status": auth_status,
            "last_checked": "now"
        }
    
    return {
        "servers": server_status,
        "summary": {
            "total_servers": len(servers),
            "healthy_servers": len([s for s in server_status.values() if s["health_status"] == "healthy"]),
            "authenticated_servers": len([s for s in server_status.values() if s["auth_status"] == "authenticated"]),
            "configuration_needed": len([s for s in server_status.values() if s["auth_status"] == "requires_auth_as_expected"])
        }
    }