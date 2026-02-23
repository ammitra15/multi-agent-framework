#!/usr/bin/env python3
"""Test ICM MCP server responses to understand authentication requirements."""

import asyncio
import httpx
import json

async def test_icm_server():
    """Test different approaches to understand what authentication the ICM server needs."""
    server_url = "https://icm-mcp-ppe.azure-api.net/v1/"
    
    async with httpx.AsyncClient() as client:
        
        # Test 1: Basic GET health request  
        print("=== Test 1: Health Check (GET) ===")
        try:
            response = await client.get(f"{server_url}health")
            print(f"Status: {response.status_code}")
            print(f"Headers: {dict(response.headers)}")
            print(f"Body: {response.text[:500]}")
        except Exception as e:
            print(f"Error: {e}")
        print()
        
        # Test 2: Basic POST to root
        print("=== Test 2: Root endpoint (POST) ===")
        try:
            response = await client.post(server_url, json={"test": "basic"})
            print(f"Status: {response.status_code}")
            print(f"Headers: {dict(response.headers)}")
            print(f"Body: {response.text[:500]}")
        except Exception as e:
            print(f"Error: {e}")
        print()
        
        # Test 3: MCP handshake without authentication
        print("=== Test 3: MCP handshake (no auth) ===")
        handshake = {
            "jsonrpc": "2.0",
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "clientInfo": {"name": "ICM-Test", "version": "1.0.0"}
            },
            "id": 1
        }
        try:
            response = await client.post(
                server_url,
                json=handshake,
                headers={"Content-Type": "application/json"}
            )
            print(f"Status: {response.status_code}")
            print(f"Headers: {dict(response.headers)}")
            print(f"Body: {response.text[:1000]}")
        except Exception as e:
            print(f"Error: {e}")
        print()
        
        # Test 4: OPTIONS request 
        print("=== Test 4: OPTIONS request ===")
        try:
            response = await client.options(server_url)
            print(f"Status: {response.status_code}")
            print(f"Headers: {dict(response.headers)}")
            print(f"Body: {response.text[:500]}")
        except Exception as e:
            print(f"Error: {e}")
        print()
        
        # Test 5: Check common ICM paths
        print("=== Test 5: Common ICM paths ===")
        paths = [
            "",
            "api",
            "icm", 
            "mcp",
            "server/info",
            ".well-known/mcp-server"
        ]
        
        for path in paths:
            try:
                response = await client.get(f"{server_url.rstrip('/')}/{path}")
                print(f"Path /{path}: {response.status_code}")
                if response.status_code != 404:
                    print(f"  Headers: {dict(response.headers)}")
                    print(f"  Body: {response.text[:200]}")
            except Exception as e:
                print(f"Path /{path}: Error - {e}")
        
        print("\n=== Summary ===")
        print("Testing complete. Check responses for authentication requirements.")

if __name__ == "__main__":
    asyncio.run(test_icm_server())