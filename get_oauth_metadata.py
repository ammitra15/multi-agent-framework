import httpx
import asyncio
import json

async def get_oauth_metadata():
    """Get OAuth metadata from ICM server."""
    url = "https://icmmcpppe-westus3.azurewebsites.net/.well-known/oauth-protected-resource"
    
    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(url)
            print(f"Status: {response.status_code}")
            print(f"Content-Type: {response.headers.get('content-type')}")
            print("OAuth Metadata:")
            print("=" * 50)
            
            if response.headers.get('content-type', '').startswith('application/json'):
                data = response.json()
                print(json.dumps(data, indent=2))
            else:
                print(response.text)
                
        except Exception as e:
            print(f"Error: {e}")

if __name__ == "__main__":
    asyncio.run(get_oauth_metadata())