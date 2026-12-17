# Copyright © Veeam Software Group GmbH. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root for license information.

import json

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError
from pytest_httpx import HTTPXMock

BASE = "https://localhost:9419"


def _add_token_response(httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=f"{BASE}/api/oauth2/token", json={"access_token": "t", "refresh_token": "r"})


async def test_api_get_sends_the_path_and_query_params(mcp_client: Client, httpx_mock: HTTPXMock):
    _add_token_response(httpx_mock)
    httpx_mock.add_response(
        url=f"{BASE}/api/v1/restorePoints/rp-1/disks?limit=5", json={"data": [{"name": "web01"}], "pagination": {}}
    )

    result = await mcp_client.call_tool("api_get", {"path": "/api/v1/restorePoints/rp-1/disks", "params": {"limit": 5}})

    assert result.structured_content == {"data": [{"name": "web01"}], "pagination": {}}


@pytest.mark.parametrize(
    "path",
    [
        "/api/oauth2/token",
        "https://evil.example.com/api/v1/jobs",
        "/api/v1/../oauth2/token",
        "/api/v1/jobs?limit=1",
        "/api/v1//jobs",
        # Encoded dot segments: VBR decodes a percent-encoded segment (`%6A` reads as `j`), so these are refused.
        "/api/v1/%2e%2e/oauth2/token",
        "/api/v1/jobs/%2E%2E/serverInfo",
        "/api/v1/jobs%2Fjob-1",
        "/api/v1/jobs%5Cjob-1",
    ],
)
async def test_api_get_refuses_paths_outside_the_rest_api(mcp_client: Client, path: str):
    with pytest.raises(ToolError, match=r"Path must start with /api/v1/|Invalid path"):
        await mcp_client.call_tool("api_get", {"path": path})


async def test_api_get_refusal_names_encoded_separators(mcp_client: Client):
    # The caller cannot see which rule refused `%2F`: the message has to name it.
    with pytest.raises(ToolError, match=r"encoded '/' or '\\' such as `%2F` or `%5C`"):
        await mcp_client.call_tool("api_get", {"path": "/api/v1/jobs%2Fjob-1"})


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/inventory",
        "/api/v1/inventory/vc01.lab.local",
        "/api/v1/inventory/physical/all",
        "/api/v1/inventory/retrieveMachineDetails",
        "/api/v1/restorePoints/rp-1/networkInfo",
        "/api/v1/acl",
    ],
)
async def test_api_post_query_allows_read_only_query_endpoints(mcp_client: Client, httpx_mock: HTTPXMock, path: str):
    _add_token_response(httpx_mock)
    httpx_mock.add_response(url=f"{BASE}{path}", json={"data": []})

    await mcp_client.call_tool("api_post_query", {"path": path, "body": {"pagination": {"limit": 1}}})

    posted = next(r for r in httpx_mock.get_requests() if r.url.path == path)
    assert json.loads(posted.read()) == {"pagination": {"limit": 1}}


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/jobs/job-1/start",
        "/api/v1/restore/vmRestore/vSphere",
        # Matches the `{hostname}` shape, but adds an unstructured data server.
        "/api/v1/inventory/unstructuredDataServers",
        # Same shape, assigns tags (1.3-rev3).
        "/api/v1/inventory/resourceTags",
        # VBR routes in any letter case and decodes the path first.
        "/api/v1/inventory/UnstructuredDataServers",
        "/api/v1/inventory/RESOURCETAGS",
        "/api/v1/inventory/ReSoUrCeTaGs",
        "/api/v1/inventory/ActiveDirectory",
        "/api/v1/inventory/ENTRAID",
        "/api/v1/inventory/resource%54ags",
        "/api/v1/inventory/%75nstructuredDataServers",
        "/api/v1/inventory/%72%65%73%6f%75%72%63%65%74%61%67%73",
        "/api/v1/inventory/%41ctive%64irectory",
        "/api/v1/inventory/resourceTags/unassign",
        "/api/v1/inventory/activeDirectory/forests",
        "/api/v1/inventory/vSphere/constructMultitag",
        "/api/v1/inventory/vc01.lab.local/rescan",
        "/api/v1/automation/credentials/export",
        "/api/v1/cloudBrowser",
    ],
)
async def test_api_post_query_refuses_endpoints_that_change_state(mcp_client: Client, path: str):
    with pytest.raises(ToolError, match="not an allowed read-only query endpoint"):
        await mcp_client.call_tool("api_post_query", {"path": path})


@pytest.mark.parametrize(
    ("tool", "path", "sent"),
    [
        # A `%` that starts no escape goes out as `%25`, so VBR cannot read an escape the checks did not decode.
        ("api_get", "/api/v1/%u006Aobs", "/api/v1/%25u006Aobs"),
        ("api_post_query", "/api/v1/inventory/%u0072esourceTags", "/api/v1/inventory/%25u0072esourceTags"),
        # An escaped character that needs no escape goes out as itself: what is sent is what was checked.
        ("api_get", "/api/v1/%6Aobs", "/api/v1/jobs"),
        ("api_post_query", "/api/v1/inventory/vc01%2Elab%2elocal", "/api/v1/inventory/vc01.lab.local"),
        # Characters a path segment may hold as they are stay so; others are escaped.
        ("api_post_query", "/api/v1/inventory/host%40lab:9419", "/api/v1/inventory/host@lab:9419"),
        ("api_get", "/api/v1/jobs/a b%3F", "/api/v1/jobs/a%20b%3F"),
    ],
)
async def test_api_tools_send_the_checked_path_canonically_encoded(
    mcp_client: Client, httpx_mock: HTTPXMock, tool: str, path: str, sent: str
):
    _add_token_response(httpx_mock)
    httpx_mock.add_response(url=f"{BASE}{sent}", json={"data": []})

    await mcp_client.call_tool(tool, {"path": path})

    request = next(r for r in httpx_mock.get_requests() if not r.url.path.startswith("/api/oauth2"))
    assert request.url.raw_path == sent.encode()


async def test_api_post_query_description_names_the_allowed_endpoints(mcp_client: Client):
    # The caller cannot see the code: the allowlist has to reach it through the tool description.
    tools = {tool.name: tool for tool in await mcp_client.list_tools()}
    description = tools["api_post_query"].description or ""

    for path in ("/api/v1/inventory/{hostname}", "/api/v1/acl", "/api/v1/restorePoints/{id}/networkInfo"):
        assert f"`{path}`" in description
    assert "_READ_ONLY_POST_PATHS" not in description
