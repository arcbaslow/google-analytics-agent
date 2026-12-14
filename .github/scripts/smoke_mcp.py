"""Check tool discovery through the installed ga4-mcp console script."""

import asyncio

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    async with stdio_client(StdioServerParameters(command="ga4-mcp")) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            result = await session.list_tools()
            report = next(tool for tool in result.tools if tool.name == "report")
            assert report.model_dump(by_alias=True)["annotations"]["readOnlyHint"] is True


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(main(), timeout=30))
