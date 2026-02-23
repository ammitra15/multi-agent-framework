#!/usr/bin/env python3
"""Check which MCP servers are currently running."""

import asyncio
import httpx
import json
import subprocess
import psutil
from typing import Dict, Any, List

async def list_running_mcp_servers() -> Dict[str, Any]:
    """List MCP servers that are currently running and accessible."""
    
    # Read MCP configuration
    try:
        with open('.vscode/mcp.json', 'r') as f:
            mcp_config = json.load(f)
    except FileNotFoundError:
        mcp_config = {"servers": {}}
    
    running_servers = {}
    configured_servers = mcp_config.get("servers", {})
    
    print("=== MCP Server Status Check ===\n")
    
    for server_name, config in configured_servers.items():
        print(f"Checking: {server_name}")
        server_status = {
            "name": server_name,
            "config": config,
            "running": False,
            "accessible": False,
            "status": "unknown",
            "details": {}
        }
        
        if config.get("type") == "http":
            # HTTP-based MCP server
            url = config.get("url", "")
            print(f"  Type: HTTP")
            print(f"  URL: {url}")
            
            try:
                async with httpx.AsyncClient(timeout=5.0) as client:
                    # Test health endpoint
                    health_url = f"{url.rstrip('/')}/health"
                    response = await client.get(health_url)
                    
                    if response.status_code == 200:
                        server_status["running"] = True
                        server_status["accessible"] = True
                        server_status["status"] = "healthy"
                        server_status["details"]["health_response"] = response.text.strip()
                        print(f"  Status: ✅ Running and healthy")
                    else:
                        server_status["status"] = f"unhealthy_http_{response.status_code}"
                        print(f"  Status: ⚠️ Responding but unhealthy ({response.status_code})")
                        
                    # Test main endpoint
                    main_response = await client.post(
                        url,
                        json={"jsonrpc": "2.0", "method": "ping", "id": 1},
                        headers={"Content-Type": "application/json"}
                    )
                    server_status["details"]["main_endpoint_status"] = main_response.status_code
                    
            except httpx.ConnectError:
                server_status["status"] = "connection_refused"
                print(f"  Status: ❌ Connection refused - server not running")
            except httpx.TimeoutException:
                server_status["status"] = "timeout"
                print(f"  Status: ⏱️ Timeout - server may be slow or unreachable")
            except Exception as e:
                server_status["status"] = f"error_{str(e)[:30]}"
                print(f"  Status: ❌ Error: {e}")
                
        elif config.get("type") == "stdio":
            # STDIO-based MCP server
            command = config.get("command", "")
            args = config.get("args", [])
            print(f"  Type: STDIO")
            print(f"  Command: {command}")
            print(f"  Args: {args}")
            
            # Check if process is running
            process_found = False
            for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
                try:
                    cmdline = proc.info['cmdline'] or []
                    if any(command in arg for arg in cmdline):
                        process_found = True
                        server_status["running"] = True
                        server_status["accessible"] = True
                        server_status["status"] = "running_stdio" 
                        server_status["details"]["pid"] = proc.info['pid']
                        server_status["details"]["cmdline"] = ' '.join(cmdline)
                        print(f"  Status: ✅ Process running (PID: {proc.info['pid']})")
                        break
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
            
            if not process_found:
                server_status["status"] = "not_running"
                print(f"  Status: ❌ Process not found")
        
        running_servers[server_name] = server_status
        print()
    
    # Summary
    total_configured = len(configured_servers)
    total_running = len([s for s in running_servers.values() if s["running"]])
    total_accessible = len([s for s in running_servers.values() if s["accessible"]])
    
    print("=== Summary ===")
    print(f"Configured servers: {total_configured}")
    print(f"Running servers: {total_running}")
    print(f"Accessible servers: {total_accessible}")
    
    if total_running > 0:
        print("\n✅ Running MCP Servers:")
        for name, status in running_servers.items():
            if status["running"]:
                print(f"  • {name} ({status['config'].get('type', 'unknown')})")
    else:
        print("\n❌ No MCP servers currently running")
    
    return {
        "configured_servers": configured_servers,
        "running_servers": running_servers,
        "summary": {
            "total_configured": total_configured,
            "total_running": total_running,
            "total_accessible": total_accessible
        }
    }

if __name__ == "__main__":
    asyncio.run(list_running_mcp_servers())