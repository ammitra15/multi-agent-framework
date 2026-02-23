#!/usr/bin/env python3
"""Final test for ICM MCP server connection with proper authentication flow."""

import asyncio
import httpx
import json
import subprocess

async def final_icm_test():
    """Test ICM server with different authentication approaches."""
    server_url = "https://icm-mcp-ppe.azure-api.net/v1/"
    
    # Try to get an ICM-specific token using various methods
    print("=== ICM MCP Server Connection Test ===")
    
    # Method 1: Try with your current Azure CLI token but for different resources
    print("\nMethod 1: Azure CLI token for Azure Resource Manager")
    try:
        # Get Azure CLI token for standard Azure Resource Manager
        result = subprocess.run(
            ["az", "account", "get-access-token", "--resource", "https://management.azure.com/"],
            capture_output=True,
            text=True,
            timeout=30
        )
        
        if result.returncode == 0:
            token_info = json.loads(result.stdout)
            access_token = token_info['accessToken']
            print(f"Got management token (expires: {token_info.get('expiresOn', 'unknown')})")
            
            # Test with this token
            success = await test_icm_connection(server_url, access_token, "Azure Management")
            if success:
                return
        else:
            print(f"Failed to get CLI token: {result.stderr}")
            
    except Exception as e:
        print(f"Error getting CLI token: {e}")
    
    # Method 2: Try with no authentication but proper MCP headers
    print("\nMethod 2: No authentication (test if server provides challenge)")
    mcp_request = {
        "jsonrpc": "2.0",
        "method": "initialize",
        "params": {
            "protocolVersion": "2024-11-05",
            "capabilities": {
                "tools": {}
            },
            "clientInfo": {
                "name": "ICM-Agent-Test",
                "version": "1.0.0"
            }
        },
        "id": 1
    }
    
    async with httpx.AsyncClient() as client:
        try:
            response = await client.post(
                server_url,
                json=mcp_request,
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "User-Agent": "ICM-MCP-Client/1.0"
                }
            )
            
            print(f"Status: {response.status_code}")
            print(f"WWW-Authenticate: {response.headers.get('www-authenticate', 'None')}")
            if response.status_code == 401:
                print("Server requires authentication as expected")
                
                # Check if server provides specific auth requirements
                auth_header = response.headers.get('www-authenticate', '')
                if 'Bearer' in auth_header:
                    print(f"Bearer auth required: {auth_header}")
                    if 'resource_metadata' in auth_header:
                        print("Server uses OAuth - authentication configuration needed")
                        
        except Exception as e:
            print(f"Error testing no-auth: {e}")
    
    print("\n=== Summary ===")
    print("The ICM MCP server requires OAuth Bearer authentication.")
    print("You may need to:")
    print("1. Register your application with the ICM OAuth provider")
    print("2. Get proper scopes/permissions for ICM access")
    print("3. Use a service principal or app registration")
    print("4. Contact the ICM team for proper authentication setup")

async def test_icm_connection(server_url, token, method_name):
    """Test connection to ICM server with given token."""
    mcp_handshake = {
        "jsonrpc": "2.0",
        "method": "initialize",
        "params": {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "clientInfo": {"name": "ICM-Agent", "version": "1.0.0"}
        },
        "id": 1
    }
    
    async with httpx.AsyncClient() as client:
        try:
            response = await client.post(
                server_url,
                json=mcp_handshake,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/json"
                }
            )
            
            print(f"  Status: {response.status_code}")
            if response.status_code == 200:
                print(f"  SUCCESS with {method_name}!")
                try:
                    data = response.json()
                    print(f"  Response: {json.dumps(data, indent=2)}")
                except:
                    print(f"  Text response: {response.text[:500]}")
                return True
            elif response.status_code == 401:
                print(f"  Authentication failed with {method_name}")
                print(f"  WWW-Authenticate: {response.headers.get('www-authenticate', 'None')}")
            else:
                print(f"  Unexpected status {response.status_code}")
                print(f"  Response: {response.text[:200]}")
                
        except Exception as e:
            print(f"  Error testing {method_name}: {e}")
    
    return False

if __name__ == "__main__":
    asyncio.run(final_icm_test())