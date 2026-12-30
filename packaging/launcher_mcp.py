"""Punto de entrada de crAIX-MCP.exe (servidor MCP; ver docs/mcp.md)."""

import sys

from craix.mcp_server.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
