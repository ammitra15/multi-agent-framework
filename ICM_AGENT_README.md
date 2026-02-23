# ICM MCP Agent Configuration

This agent connects to the ICM Assistant MCP server to interact with ICM incidents.

## Default Server Configuration

The agent is pre-configured to connect to the ICM PPE environment:
- **Server URL**: `https://icm-mcp-ppe.azure-api.net/v1/`
- **Connection Type**: HTTP/HTTPS (MCP over HTTP)

## Setup Instructions

1. **Authentication**: Ensure you have the proper authentication token or Azure credentials

2. **Run the Agent**:
   ```powershell
   agent chat agents/icm_agent.yaml
   # or
   agent ui agents/icm_agent.yaml
   ```

## Usage Examples

### Connect to Default PPE Server
```
"Connect to ICM MCP server"
"Connect to default ICM server"
```

### Connect to Custom Server
```
"Connect to ICM MCP server at https://custom-icm-server.com/v1/"
```

### Query Incidents
```
"Show me all active Sev1 incidents"
"Find incidents with keyword 'Azure Storage'"
"Get incidents created in the last 24 hours"
```

### Get Incident Details
```
"Get details for incident INC123456"
"Show me the history of incident INC789012"
```

### Create New Incident
```
"Create a new Sev2 incident titled 'API Gateway Timeout' with description '5xx errors increasing'"
```

### Update Incident
```
"Update incident INC123456 status to Resolved"
"Mark incident INC789012 as Mitigated with comment 'Temporary fix deployed'"
```

## Available Tools

1. **connect_icm_mcp**: Establish connection to ICM MCP server
2. **query_icm_incidents**: Search and filter ICM incidents  
3. **get_incident_details**: Get detailed incident information
4. **create_icm_incident**: Create new ICM incidents
5. **update_incident_status**: Update incident status and add comments

## Connection Methods

The agent supports both WebSocket and HTTP connections to the MCP server:
- WebSocket: For real-time updates (recommended)
- HTTP: For simple request/response interactions

## Customization

Update the tool implementations in `tools/icm_mcp.py` based on:
- Actual ICM MCP server API specification
- Required authentication methods
- Specific tool names and parameters from the ICM Assistant documentation