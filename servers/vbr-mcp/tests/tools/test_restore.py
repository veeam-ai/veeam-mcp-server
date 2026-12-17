# Copyright © Veeam Software Group GmbH. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root for license information.

import json

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError
from pytest_httpx import HTTPXMock

from tests.conftest import tool_data

BASE = "https://localhost:9419"
MOUNT_PATH = "/api/v1/restore/instantRecovery/vSphere/vm"
RESTORE_POINT_ID = "00000000-0000-4000-8000-000000000014"
MOUNT_ID = "00000000-0000-4000-8000-000000000015"
HOST = {"hostName": "vc01.lab.local", "name": "esx01.lab.local", "type": "Host", "objectId": "host-12"}
DATASTORE = {"hostName": "vc01.lab.local", "name": "ds01", "type": "Datastore", "objectId": "datastore-7"}
NETWORK = {"hostName": "vc01.lab.local", "name": "VM Network", "type": "Network", "objectId": "network-9"}


def _add_token_response(httpx_mock: HTTPXMock):
    httpx_mock.add_response(url=f"{BASE}/api/oauth2/token", json={"access_token": "t", "refresh_token": "r"})


async def test_start_instant_recovery_vsphere_vm_posts_the_mount_spec(mcp_client: Client, httpx_mock: HTTPXMock):
    _add_token_response(httpx_mock)
    httpx_mock.add_response(url=f"{BASE}{MOUNT_PATH}", json={"id": "session-1"})

    result = await mcp_client.call_tool(
        "start_instant_recovery_vsphere_vm", {"restore_point_id": RESTORE_POINT_ID, "reason": "test"}
    )

    assert result.data == {"id": "session-1"}
    posted = next(r for r in httpx_mock.get_requests() if r.url.path == MOUNT_PATH and r.method == "POST")
    body = json.loads(posted.read())
    assert body["restorePointId"] == RESTORE_POINT_ID
    assert body["type"] == "OriginalLocation"
    assert body["reason"] == "test"
    assert body["secureRestore"] == {"antivirusScanEnabled": False, "yaraScanEnabled": False}


async def test_get_instant_recovery_mount_status_by_id(mcp_client: Client, httpx_mock: HTTPXMock):
    _add_token_response(httpx_mock)
    httpx_mock.add_response(url=f"{BASE}{MOUNT_PATH}/{MOUNT_ID}", json={"id": MOUNT_ID, "state": "Mounted"})

    result = await mcp_client.call_tool("get_instant_recovery_mount_status", {"mount_id": MOUNT_ID})

    assert result.data == {"id": MOUNT_ID, "state": "Mounted"}


async def test_get_instant_recovery_mount_status_lists_by_vm_name(mcp_client: Client, httpx_mock: HTTPXMock):
    _add_token_response(httpx_mock)
    httpx_mock.add_response(
        url=f"{BASE}{MOUNT_PATH}?vmNameFilter=fileserver01&skip=0&limit=200",
        json={"data": [{"id": MOUNT_ID, "vmName": "fileserver01"}], "pagination": {"total": 1}},
    )

    result = await mcp_client.call_tool("get_instant_recovery_mount_status", {"vm_name_filter": "fileserver01"})

    assert tool_data(result) == [{"id": MOUNT_ID, "vmName": "fileserver01"}]


async def test_unmount_instant_recovery_vsphere_vm(mcp_client: Client, httpx_mock: HTTPXMock):
    _add_token_response(httpx_mock)
    httpx_mock.add_response(url=f"{BASE}{MOUNT_PATH}/{MOUNT_ID}/unmount", status_code=204)

    await mcp_client.call_tool("unmount_instant_recovery_vsphere_vm", {"mount_id": MOUNT_ID})

    posted = next(r for r in httpx_mock.get_requests() if r.url.path.endswith("/unmount"))
    assert posted.method == "POST"


async def test_restore_vsphere_vm_posts_the_restore_spec(mcp_client: Client, httpx_mock: HTTPXMock):
    _add_token_response(httpx_mock)
    httpx_mock.add_response(url=f"{BASE}/api/v1/restore/vmRestore/vSphere", json={"id": "session-2"})

    result = await mcp_client.call_tool("restore_vsphere_vm", {"restore_point_id": RESTORE_POINT_ID, "overwrite": True})

    assert result.data == {"id": "session-2"}
    posted = next(r for r in httpx_mock.get_requests() if r.url.path == "/api/v1/restore/vmRestore/vSphere")
    body = json.loads(posted.read())
    assert body["overwrite"] is True
    assert body["type"] == "OriginalLocation"
    assert "quickRollback" not in body  # VBR's REST API ignores it for vSphere: every restore is a full one


async def test_restore_vsphere_vm_offers_no_quick_rollback(mcp_client: Client):
    tools = {tool.name: tool for tool in await mcp_client.list_tools()}

    assert "quick_rollback" not in tools["restore_vsphere_vm"].input_schema["properties"]


def _posted_body(httpx_mock: HTTPXMock, path: str) -> dict:
    return json.loads(next(r for r in httpx_mock.get_requests() if r.url.path == path and r.method == "POST").read())


async def test_start_instant_recovery_customized_posts_typed_placement(mcp_client: Client, httpx_mock: HTTPXMock):
    _add_token_response(httpx_mock)
    httpx_mock.add_response(url=f"{BASE}{MOUNT_PATH}", json={"id": "session-1"})

    await mcp_client.call_tool(
        "start_instant_recovery_vsphere_vm",
        {
            "restore_point_id": RESTORE_POINT_ID,
            "mode": "Customized",
            "destination": {"restoredVmName": "web01-ir", "destinationHost": HOST},
            "datastore": {"redirectEnabled": True, "cacheDatastore": DATASTORE},
        },
    )

    body = _posted_body(httpx_mock, MOUNT_PATH)
    assert body["type"] == "Customized"
    assert body["destination"] == {"restoredVmName": "web01-ir", "destinationHost": {**HOST, "platform": "VSphere"}}
    assert body["datastore"] == {"redirectEnabled": True, "cacheDatastore": {**DATASTORE, "platform": "VSphere"}}


async def test_start_instant_recovery_customized_without_destination_host_is_rejected(mcp_client: Client):
    with pytest.raises(ToolError, match=r'mode="Customized" requires: destination.destinationHost'):
        await mcp_client.call_tool(
            "start_instant_recovery_vsphere_vm", {"restore_point_id": RESTORE_POINT_ID, "mode": "Customized"}
        )


async def test_start_instant_recovery_original_location_rejects_placement(mcp_client: Client):
    with pytest.raises(ToolError, match=r'mode="OriginalLocation" does not accept: datastore'):
        await mcp_client.call_tool(
            "start_instant_recovery_vsphere_vm",
            {"restore_point_id": RESTORE_POINT_ID, "datastore": {"redirectEnabled": False}},
        )


async def test_start_instant_recovery_rejects_unknown_nested_fields(mcp_client: Client):
    with pytest.raises(ToolError, match="restoredVmNam"):
        await mcp_client.call_tool(
            "start_instant_recovery_vsphere_vm",
            {
                "restore_point_id": RESTORE_POINT_ID,
                "mode": "Customized",
                "destination": {"restoredVmNam": "typo"},
                "datastore": {"redirectEnabled": False},
            },
        )


async def test_migrate_instant_recovery_posts_inventory_object_as_destination_host(
    mcp_client: Client, httpx_mock: HTTPXMock
):
    _add_token_response(httpx_mock)
    httpx_mock.add_response(url=f"{BASE}{MOUNT_PATH}/{MOUNT_ID}/migrate", json={"id": "session-3"})

    await mcp_client.call_tool(
        "migrate_instant_recovery_vsphere_vm",
        {"mount_id": MOUNT_ID, "destination_host": HOST, "veeam_quick_migration_enabled": True},
    )

    body = _posted_body(httpx_mock, f"{MOUNT_PATH}/{MOUNT_ID}/migrate")
    assert body == {"destinationHost": {**HOST, "platform": "VSphere"}, "VeeamQMEnabled": True}


async def test_restore_file_share_posts_typed_destination(mcp_client: Client, httpx_mock: HTTPXMock):
    _add_token_response(httpx_mock)
    path = "/api/v1/restore/unstructuredData/fileShare"
    httpx_mock.add_response(url=f"{BASE}{path}", json={"id": "session-4"})
    server_id = "6a7b3f1e-2c3d-4e5f-8a9b-0c1d2e3f4a5b"

    await mcp_client.call_tool(
        "restore_file_share",
        {
            "restore_point_id": RESTORE_POINT_ID,
            "destination": {"unstructuredDataServerId": server_id, "path": "\\\\nas01\\restore"},
            "restore_options": {"overwriteMode": "ReplaceOlder", "restorePermissions": True},
        },
    )

    body = _posted_body(httpx_mock, path)
    assert body == {
        "restorePointId": RESTORE_POINT_ID,
        "destination": {"unstructuredDataServerId": server_id, "path": "\\\\nas01\\restore"},
        "restoreOptions": {"overwriteMode": "ReplaceOlder", "restorePermissions": True},
    }


async def test_restore_vsphere_vm_customized_posts_placement(mcp_client: Client, httpx_mock: HTTPXMock):
    _add_token_response(httpx_mock)
    _add_network_info(httpx_mock, SOURCE_NETWORK_INFO)
    path = "/api/v1/restore/vmRestore/vSphere"
    httpx_mock.add_response(url=f"{BASE}{path}", json={"id": "session-5"})

    await mcp_client.call_tool(
        "restore_vsphere_vm",
        {
            "restore_point_id": RESTORE_POINT_ID,
            "mode": "Customized",
            "destination_host": HOST,
            "datastore": {"defaultDatastore": DATASTORE},
            "network": {"networks": [{"sourceNetwork": {"name": "VM Network"}, "targetNetwork": NETWORK}]},
            "restore_proxies": {"autoSelectEnabled": True},
        },
    )

    body = _posted_body(httpx_mock, path)
    assert body["destinationHost"] == {**HOST, "platform": "VSphere"}
    assert body["datastore"] == {"defaultDatastore": {**DATASTORE, "platform": "VSphere"}}
    assert body["restoreProxies"] == {"autoSelectEnabled": True}


async def test_restore_vsphere_vm_original_location_rejects_placement(mcp_client: Client):
    with pytest.raises(ToolError, match=r"does not accept: destination_host"):
        await mcp_client.call_tool(
            "restore_vsphere_vm", {"restore_point_id": RESTORE_POINT_ID, "destination_host": HOST}
        )


async def test_restore_tools_publish_concrete_nested_schemas(mcp_client: Client):
    tools = {tool.name: tool for tool in await mcp_client.list_tools()}

    destination = tools["start_instant_recovery_vsphere_vm"].input_schema["properties"]["destination"]
    model = next(option for option in destination["anyOf"] if option.get("type") == "object")
    assert {"restoredVmName", "destinationHost", "folder", "resourcePool"} <= model["properties"].keys()

    host = tools["migrate_instant_recovery_vsphere_vm"].input_schema["properties"]["destination_host"]
    assert {"hostName", "name", "type"} <= set(host["required"])


async def test_restore_tool_schemas_stay_within_budget(mcp_client: Client):
    # FastMCP inlines every $ref, so each nested vSphere object is repeated in full; catch a model change that
    # balloons the tool list a client has to load into context.
    restore_tools = {
        "start_instant_recovery_vsphere_vm",
        "migrate_instant_recovery_vsphere_vm",
        "restore_file_share",
        "restore_object_storage",
        "restore_vsphere_vm",
    }
    sizes = {t.name: len(json.dumps(t.input_schema)) for t in await mcp_client.list_tools() if t.name in restore_tools}

    assert sizes.keys() == restore_tools
    assert all(size < 30_000 for size in sizes.values()), sizes


async def test_migrate_accepts_a_full_inventory_row_and_drops_response_only_fields(
    mcp_client: Client, httpx_mock: HTTPXMock
):
    _add_token_response(httpx_mock)
    httpx_mock.add_response(url=f"{BASE}{MOUNT_PATH}/{MOUNT_ID}/migrate", json={"id": "session-6"})
    inventory_row = {**HOST, "platform": "VSphere", "size": "1.2 TB", "metadata": [{"field": "a", "data": "b"}]}

    await mcp_client.call_tool(
        "migrate_instant_recovery_vsphere_vm", {"mount_id": MOUNT_ID, "destination_host": inventory_row}
    )

    body = _posted_body(httpx_mock, f"{MOUNT_PATH}/{MOUNT_ID}/migrate")
    assert body == {"destinationHost": {**HOST, "platform": "VSphere"}}


# Inventory rows as VBR 13.1 returned them for a standalone ESXi host (lab), and the requests it accepted with them.
ESXI = "esx02.lab.local"
ESXI_HOST_ROW = {
    "type": "Host",
    "hostName": ESXI,
    "name": ESXI,
    "objectId": ESXI,
    "urn": f"esx:{ESXI}",
    "platform": "VSphere",
    "size": "17.2 TB",
}
ESXI_HA_HOST_ROW = {**ESXI_HOST_ROW, "objectId": "ha-host", "urn": f"esx:{ESXI};datacenter:ha-datacenter;esx:ha-host"}
RESOURCE_POOL_ROW = {
    "type": "ResourcePool",
    "hostName": ESXI,
    "name": "RP1",
    "objectId": "pool2",
    "platform": "VSphere",
}
DATACENTER_ROW = {
    "type": "Datacenter",
    "hostName": ESXI,
    "name": "ha-datacenter",
    "objectId": "ha-datacenter",
    "platform": "VSphere",
}
DATASTORE_ROW = {
    "type": "Datastore",
    "hostName": ESXI,
    "name": "ydd1",
    "objectId": "62225a70-7bb70406-feb2-3cecef88e5ec",
    "platform": "VSphere",
    "metadata": [{"field": "freeSpace", "data": "27.1 TB"}],
}
NETWORK_ROW = {
    "type": "Network",
    "hostName": ESXI,
    "name": "VM Network",
    "objectId": "VM Network",
    "platform": "VSphere",
}
# The same network as the restore point's `networkInfo` names it: its id is not the inventory objectId.
SOURCE_NETWORK_INFO = {
    "id": "192",
    "name": "VM Network",
    "additionalInfo": [{"field": "macAddress", "data": "00:50:56:00:00:01"}],
}
# How a customized VM restore names it (1.3-rev3), and how Instant Recovery of another platform's backup does.
SOURCE_NETWORK = {"name": "VM Network", "disconnect": False}
SOURCE_ADAPTER = {"network": SOURCE_NETWORK_INFO, "disconnect": False}


def _ref(row: dict) -> dict:
    """What a restore tool sends for an inventory row: its identifying fields only."""
    return {key: row[key] for key in ("platform", "type", "hostName", "name", "objectId", "urn") if key in row}


async def test_start_instant_recovery_customized_sends_the_lab_accepted_spec(mcp_client: Client, httpx_mock: HTTPXMock):
    _add_token_response(httpx_mock)
    httpx_mock.add_response(url=f"{BASE}{MOUNT_PATH}", json={"id": MOUNT_ID})

    result = await mcp_client.call_tool(
        "start_instant_recovery_vsphere_vm",
        {
            "restore_point_id": RESTORE_POINT_ID,
            "mode": "Customized",
            "power_up": False,
            "nics_enabled": False,
            "destination": {
                "restoredVmName": "ydwin16vc-mcp-ir",
                "destinationHost": ESXI_HOST_ROW,
                "resourcePool": RESOURCE_POOL_ROW,
            },
        },
    )

    assert result.data == {"id": MOUNT_ID}
    assert _posted_body(httpx_mock, MOUNT_PATH) == {
        "restorePointId": RESTORE_POINT_ID,
        "type": "Customized",
        "secureRestore": {"antivirusScanEnabled": False, "yaraScanEnabled": False},
        "powerUp": False,
        "nicsEnabled": False,
        "overwrite": False,
        "destination": {
            "restoredVmName": "ydwin16vc-mcp-ir",
            "destinationHost": _ref(ESXI_HOST_ROW),
            "resourcePool": _ref(RESOURCE_POOL_ROW),
        },
        # VBR requires a datastore object for Customized; without a cache datastore redo logs stay in vPower NFS.
        "datastore": {"redirectEnabled": False},
    }


async def test_start_instant_recovery_sends_the_callers_overwrite_choice(mcp_client: Client, httpx_mock: HTTPXMock):
    _add_token_response(httpx_mock)
    httpx_mock.add_response(url=f"{BASE}{MOUNT_PATH}", json={"id": MOUNT_ID})

    await mcp_client.call_tool(
        "start_instant_recovery_vsphere_vm", {"restore_point_id": RESTORE_POINT_ID, "overwrite": True}
    )

    assert _posted_body(httpx_mock, MOUNT_PATH)["overwrite"] is True


@pytest.mark.parametrize(
    ("destination", "datastore", "error"),
    [
        # VBR: "Host esx02.lab.local cannot be found in the configuration database".
        ({"destinationHost": ESXI_HA_HOST_ROW}, None, r"objectId 'ha-host', which VBR cannot resolve"),
        # VBR accepts the request but silently drops the folder.
        (
            {"destinationHost": ESXI_HOST_ROW, "folder": DATACENTER_ROW},
            None,
            "Datacenter row, which VBR silently ignores",
        ),
        ({"destinationHost": DATASTORE_ROW}, None, r"`destination.destinationHost` must be a Cluster or Host"),
        ({"destinationHost": ESXI_HOST_ROW, "resourcePool": DATASTORE_ROW}, None, "must be a ResourcePool"),
        (
            {"destinationHost": ESXI_HOST_ROW, "resourcePool": {**RESOURCE_POOL_ROW, "hostName": "vc01.lab.local"}},
            None,
            "belongs to managed server 'vc01.lab.local'",
        ),
        ({"destinationHost": ESXI_HOST_ROW}, {"cacheDatastore": DATASTORE_ROW}, "go together"),
        ({"destinationHost": ESXI_HOST_ROW}, {"redirectEnabled": True}, "go together"),
    ],
)
async def test_start_instant_recovery_rejects_bad_placement_before_calling_vbr(
    mcp_client: Client, destination: dict, datastore: dict | None, error: str
):
    arguments = {"restore_point_id": RESTORE_POINT_ID, "mode": "Customized", "destination": destination}
    if datastore is not None:
        arguments["datastore"] = datastore

    with pytest.raises(ToolError, match=error):
        await mcp_client.call_tool("start_instant_recovery_vsphere_vm", arguments)


async def test_start_instant_recovery_other_platform_sends_its_destination(mcp_client: Client, httpx_mock: HTTPXMock):
    _add_token_response(httpx_mock)
    _add_network_info(httpx_mock, SOURCE_NETWORK_INFO)
    httpx_mock.add_response(url=f"{BASE}{MOUNT_PATH}", json={"id": MOUNT_ID})

    await mcp_client.call_tool(
        "start_instant_recovery_vsphere_vm",
        {
            "restore_point_id": RESTORE_POINT_ID,
            "mode": "OtherPlatform",
            "other_platform_destination": {
                "destinationHost": ESXI_HOST_ROW,
                "networkMapping": [
                    {"sourceNetworkAdapter": {"network": SOURCE_NETWORK_INFO}, "targetNetwork": NETWORK_ROW}
                ],
            },
        },
    )

    body = _posted_body(httpx_mock, MOUNT_PATH)
    assert body["type"] == "OtherPlatform"
    assert body["destination"] == {
        "destinationHost": _ref(ESXI_HOST_ROW),
        "networkMapping": [{"sourceNetworkAdapter": SOURCE_ADAPTER, "targetNetwork": _ref(NETWORK_ROW)}],
    }
    assert body["datastore"] == {"redirectEnabled": False}  # VBR requires one; redo logs stay in vPower NFS


@pytest.mark.parametrize(
    ("arguments", "error"),
    [
        ({"mode": "OtherPlatform"}, r'mode="OtherPlatform" requires: other_platform_destination'),
        (
            {
                "mode": "OtherPlatform",
                "other_platform_destination": {"destinationHost": ESXI_HOST_ROW},
                "destination": {},
            },
            r'mode="OtherPlatform" does not accept: destination',
        ),
        (
            {
                "mode": "OtherPlatform",
                "other_platform_destination": {"destinationHost": ESXI_HOST_ROW},
                "vm_tags_restore_enabled": True,
            },
            "does not accept: vm_tags_restore_enabled",
        ),
        (
            {
                "mode": "OtherPlatform",
                "other_platform_destination": {"destinationHost": ESXI_HOST_ROW, "folder": DATACENTER_ROW},
            },
            r"`other_platform_destination.folder` is a Datacenter row",
        ),
        (
            {
                "mode": "OtherPlatform",
                "other_platform_destination": {
                    "destinationHost": ESXI_HOST_ROW,
                    "networkMapping": [{"sourceNetworkAdapter": SOURCE_ADAPTER, "targetNetwork": DATASTORE_ROW}],
                },
            },
            r"`other_platform_destination.networkMapping\[0\].targetNetwork` must be a DVSNetwork or Network",
        ),
        (
            {
                "mode": "OtherPlatform",
                "other_platform_destination": {
                    "destinationHost": ESXI_HOST_ROW,
                    "resourcePool": {**RESOURCE_POOL_ROW, "hostName": "vc01.lab.local"},
                },
            },
            "belongs to managed server 'vc01.lab.local'",
        ),
        (
            {
                "mode": "Customized",
                "destination": {"destinationHost": ESXI_HOST_ROW},
                "other_platform_destination": {"destinationHost": ESXI_HOST_ROW},
            },
            r'mode="Customized" does not accept: other_platform_destination',
        ),
        (
            {"other_platform_destination": {"destinationHost": ESXI_HOST_ROW}},
            r'mode="OriginalLocation" does not accept: other_platform_destination',
        ),
    ],
)
async def test_start_instant_recovery_checks_the_other_platform_destination(
    mcp_client: Client, arguments: dict, error: str
):
    with pytest.raises(ToolError, match=error):
        await mcp_client.call_tool(
            "start_instant_recovery_vsphere_vm", {"restore_point_id": RESTORE_POINT_ID, **arguments}
        )


def _add_restore_point_disks(httpx_mock: HTTPXMock, *names: str):
    httpx_mock.add_response(
        url=f"{BASE}/api/v1/restorePoints/{RESTORE_POINT_ID}/disks?skip=0&limit=200",
        json={"data": [{"name": name, "type": "Vi"} for name in names], "pagination": {"total": len(names)}},
    )


async def test_restore_vsphere_vm_customized_sends_the_spec(mcp_client: Client, httpx_mock: HTTPXMock):
    # The network rule follows the 1.3-rev3 specification.
    _add_token_response(httpx_mock)
    _add_network_info(httpx_mock, SOURCE_NETWORK_INFO)
    _add_restore_point_disks(httpx_mock, "ydwin16vc")
    path = "/api/v1/restore/vmRestore/vSphere"
    httpx_mock.add_response(url=f"{BASE}{path}", json={"id": "session-7"})

    await mcp_client.call_tool(
        "restore_vsphere_vm",
        {
            "restore_point_id": RESTORE_POINT_ID,
            "mode": "Customized",
            "power_up": False,
            "restore_proxies": {"autoSelectEnabled": True},
            "destination_host": ESXI_HOST_ROW,
            "resource_pool": RESOURCE_POOL_ROW,
            "datastore": {
                "defaultDatastore": DATASTORE_ROW,
                "diskMappings": [{"diskName": "ydwin16vc", "datastore": DATASTORE_ROW, "diskType": "Thin"}],
            },
            "folder": {"folder": DATACENTER_ROW, "vmName": "ydwin16vc-mcp-restore", "restoreVmTags": True},
            "network": {
                "networks": [{"sourceNetwork": SOURCE_NETWORK, "targetNetwork": NETWORK_ROW}],
                "disconnected": True,
            },
        },
    )

    assert _posted_body(httpx_mock, path) == {
        "restorePointId": RESTORE_POINT_ID,
        "type": "Customized",
        "secureRestore": {"antivirusScanEnabled": False, "yaraScanEnabled": False},
        "powerUp": False,
        "overwrite": False,
        "restoreProxies": {"autoSelectEnabled": True},
        "destinationHost": _ref(ESXI_HOST_ROW),
        "resourcePool": _ref(RESOURCE_POOL_ROW),
        "datastore": {
            "defaultDatastore": _ref(DATASTORE_ROW),
            "diskMappings": [{"diskName": "ydwin16vc", "datastore": _ref(DATASTORE_ROW), "diskType": "Thin"}],
        },
        "folder": {"folder": _ref(DATACENTER_ROW), "vmName": "ydwin16vc-mcp-restore", "restoreVmTags": True},
        "network": {
            "networks": [{"sourceNetwork": SOURCE_NETWORK, "targetNetwork": _ref(NETWORK_ROW)}],
            "disconnected": True,
        },
    }


async def test_restore_vsphere_vm_rejects_a_disk_name_the_restore_point_does_not_have(
    mcp_client: Client, httpx_mock: HTTPXMock
):
    # VBR answers "Cannot find virtual disk with ID 'ydwin16vc.vmdk'" - it matches diskName against these names.
    _add_token_response(httpx_mock)
    _add_network_info(httpx_mock, SOURCE_NETWORK_INFO)
    _add_restore_point_disks(httpx_mock, "ydwin16vc")

    with pytest.raises(ToolError, match=r"Unknown .*'ydwin16vc\.vmdk'.*'ydwin16vc'"):
        await mcp_client.call_tool(
            "restore_vsphere_vm",
            {
                "restore_point_id": RESTORE_POINT_ID,
                "mode": "Customized",
                "destination_host": ESXI_HOST_ROW,
                "datastore": {
                    "defaultDatastore": DATASTORE_ROW,
                    "diskMappings": [{"diskName": "ydwin16vc.vmdk", "datastore": DATASTORE_ROW}],
                },
                "network": {"networks": [{"sourceNetwork": SOURCE_NETWORK, "targetNetwork": NETWORK_ROW}]},
            },
        )

    assert not any(r.url.path == "/api/v1/restore/vmRestore/vSphere" for r in httpx_mock.get_requests())


@pytest.mark.parametrize(
    ("arguments", "error"),
    [
        (
            {
                "destination_host": ESXI_HOST_ROW,
                "network": {"networks": [{"sourceNetwork": SOURCE_NETWORK, "targetNetwork": NETWORK_ROW}]},
            },
            "requires: datastore.defaultDatastore",
        ),
        (
            {
                "destination_host": ESXI_HA_HOST_ROW,
                "datastore": {"defaultDatastore": DATASTORE_ROW},
                "network": {"networks": [{"sourceNetwork": SOURCE_NETWORK, "targetNetwork": NETWORK_ROW}]},
            },
            "which VBR cannot resolve",
        ),
        (
            {
                "destination_host": ESXI_HOST_ROW,
                "datastore": {"defaultDatastore": DATASTORE_ROW},
                "network": {"networks": [{"sourceNetwork": SOURCE_NETWORK, "targetNetwork": DATASTORE_ROW}]},
            },
            r"targetNetwork` must be a DVSNetwork or Network",
        ),
        (
            {
                "destination_host": ESXI_HOST_ROW,
                "datastore": {"defaultDatastore": DATASTORE_ROW},
                "folder": {"folder": RESOURCE_POOL_ROW},
                "network": {"networks": [{"sourceNetwork": SOURCE_NETWORK, "targetNetwork": NETWORK_ROW}]},
            },
            r"`folder.folder` must be a Datacenter or Folder",
        ),
        (
            {
                "destination_host": ESXI_HOST_ROW,
                "datastore": {"defaultDatastore": DATASTORE_ROW},
                "network": {"networks": [{"sourceNetwork": SOURCE_NETWORK, "targetNetwork": NETWORK_ROW}]},
                "restore_proxies": {"autoSelectEnabled": False},
            },
            "needs `proxyIds`",
        ),
    ],
)
async def test_restore_vsphere_vm_customized_rejects_incomplete_or_wrong_placement(
    mcp_client: Client, arguments: dict, error: str
):
    with pytest.raises(ToolError, match=error):
        await mcp_client.call_tool(
            "restore_vsphere_vm", {"restore_point_id": RESTORE_POINT_ID, "mode": "Customized", **arguments}
        )


def _add_network_info(httpx_mock: HTTPXMock, *networks: dict):
    httpx_mock.add_response(
        url=f"{BASE}/api/v1/restorePoints/{RESTORE_POINT_ID}/networkInfo",
        json={"data": list(networks), "pagination": {"total": len(networks)}},
    )


async def test_restore_vsphere_vm_customized_without_network_is_rejected_for_a_vm_with_networks(
    mcp_client: Client, httpx_mock: HTTPXMock
):
    # VBR accepts the request and silently keeps the source network settings.
    _add_token_response(httpx_mock)
    _add_network_info(httpx_mock, SOURCE_NETWORK_INFO, {"id": "193"})

    with pytest.raises(
        ToolError, match=r"requires: network\. The VM was backed up with networks 'VM Network', \(unnamed, id 193\),"
    ):
        await mcp_client.call_tool(
            "restore_vsphere_vm",
            {
                "restore_point_id": RESTORE_POINT_ID,
                "mode": "Customized",
                "destination_host": ESXI_HOST_ROW,
                "datastore": {"defaultDatastore": DATASTORE_ROW},
            },
        )

    assert not any(r.url.path == "/api/v1/restore/vmRestore/vSphere" for r in httpx_mock.get_requests())


async def test_restore_vsphere_vm_customized_without_network_restores_a_vm_without_networks(
    mcp_client: Client, httpx_mock: HTTPXMock
):
    _add_token_response(httpx_mock)
    _add_network_info(httpx_mock)
    path = "/api/v1/restore/vmRestore/vSphere"
    httpx_mock.add_response(url=f"{BASE}{path}", json={"id": "session-10"})

    await mcp_client.call_tool(
        "restore_vsphere_vm",
        {
            "restore_point_id": RESTORE_POINT_ID,
            "mode": "Customized",
            "destination_host": ESXI_HOST_ROW,
            "datastore": {"defaultDatastore": DATASTORE_ROW},
        },
    )

    assert "network" not in _posted_body(httpx_mock, path)


def _add_ir_vm_lookup(httpx_mock: HTTPXMock, disks: list[dict]):
    httpx_mock.add_response(
        url=f"{BASE}{MOUNT_PATH}/{MOUNT_ID}",
        json={
            "id": MOUNT_ID,
            "state": "Mounted",
            "vmName": "ydwin16vc-mcp-ir",
            "hostName": ESXI,
            "spec": {"destination": {"destinationHost": ESXI_HOST_ROW}},
        },
    )
    httpx_mock.add_response(
        url=f"{BASE}/api/v1/inventory/{ESXI}",
        json={
            "data": [
                {"type": "VirtualMachine", "hostName": ESXI, "name": "ydwin16vc-mcp-ir", "objectId": "243"},
            ],
            "pagination": {"total": 1},
        },
    )
    httpx_mock.add_response(url=f"{BASE}/api/v1/inventory/retrieveMachineDetails", json={"disks": disks})


async def test_migrate_fills_the_ir_vms_current_disk_name(mcp_client: Client, httpx_mock: HTTPXMock):
    # A failed migration left a snapshot behind, renaming the disk: the caller's id is enough, the name is read fresh.
    _add_token_response(httpx_mock)
    _add_ir_vm_lookup(httpx_mock, [{"id": 2000, "name": "ydwin16vc-000002.vmdk", "capacity": 48318382080.0}])
    httpx_mock.add_response(url=f"{BASE}{MOUNT_PATH}/{MOUNT_ID}/migrate", json={"id": "session-8"})

    await mcp_client.call_tool(
        "migrate_instant_recovery_vsphere_vm",
        {
            "mount_id": MOUNT_ID,
            "destination_host": ESXI_HOST_ROW,
            "resource_pool": RESOURCE_POOL_ROW,
            "datastore": {
                "defaultDatastore": DATASTORE_ROW,
                "diskMappings": [
                    {
                        "disk": {"id": 2000, "name": "ydwin16vc-000001.vmdk"},
                        "datastore": DATASTORE_ROW,
                        "diskType": "Thin",
                    }
                ],
            },
            "veeam_quick_migration_enabled": True,
            "delete_source_vm_files": False,
        },
    )

    assert _posted_body(httpx_mock, f"{MOUNT_PATH}/{MOUNT_ID}/migrate") == {
        "destinationHost": _ref(ESXI_HOST_ROW),
        "resourcePool": _ref(RESOURCE_POOL_ROW),
        "datastore": {
            "defaultDatastore": _ref(DATASTORE_ROW),
            "diskMappings": [
                {
                    "disk": {"id": 2000, "name": "ydwin16vc-000002.vmdk"},
                    "datastore": _ref(DATASTORE_ROW),
                    "diskType": "Thin",
                }
            ],
        },
        "VeeamQMEnabled": True,
        "DeleteSourceVmsFiles": False,
    }
    details = _posted_body(httpx_mock, "/api/v1/inventory/retrieveMachineDetails")
    assert details["object"]["objectId"] == "243"


async def test_migrate_rejects_a_disk_id_the_ir_vm_does_not_have(mcp_client: Client, httpx_mock: HTTPXMock):
    _add_token_response(httpx_mock)
    _add_ir_vm_lookup(httpx_mock, [{"id": 2000, "name": "ydwin16vc-000001.vmdk"}])

    with pytest.raises(ToolError, match=r"no disk with id 2001; its disks are: 2000 \(ydwin16vc-000001\.vmdk\)"):
        await mcp_client.call_tool(
            "migrate_instant_recovery_vsphere_vm",
            {
                "mount_id": MOUNT_ID,
                "destination_host": ESXI_HOST_ROW,
                "datastore": {"diskMappings": [{"disk": {"id": 2001}, "datastore": DATASTORE_ROW}]},
            },
        )

    assert not any(r.url.path.endswith("/migrate") for r in httpx_mock.get_requests())


def _add_same_named_vms(httpx_mock: HTTPXMock):
    httpx_mock.add_response(
        url=f"{BASE}{MOUNT_PATH}/{MOUNT_ID}",
        json={"id": MOUNT_ID, "state": "Mounted", "vmName": "ydwin16vc", "hostName": ESXI},
    )
    rows = [
        {"type": "VirtualMachine", "hostName": ESXI, "name": "ydwin16vc", "objectId": object_id}
        for object_id in ("12", "243")  # the original, still registered, and the Instant Recovery VM
    ]
    httpx_mock.add_response(url=f"{BASE}/api/v1/inventory/{ESXI}", json={"data": rows, "pagination": {"total": 2}})


async def test_migrate_does_not_guess_between_same_named_vms(mcp_client: Client, httpx_mock: HTTPXMock):
    _add_token_response(httpx_mock)
    _add_same_named_vms(httpx_mock)

    with pytest.raises(ToolError, match=r"2 VMs in the inventory are named 'ydwin16vc'.*disk\.name` yourself"):
        await mcp_client.call_tool(
            "migrate_instant_recovery_vsphere_vm",
            {
                "mount_id": MOUNT_ID,
                "destination_host": ESXI_HOST_ROW,
                "datastore": {"diskMappings": [{"disk": {"id": 2000}, "datastore": DATASTORE_ROW}]},
            },
        )

    requests = httpx_mock.get_requests()
    assert not any(r.url.path.endswith(("/retrieveMachineDetails", "/migrate")) for r in requests)


async def test_migrate_sends_the_callers_disk_names_when_the_vm_is_ambiguous(mcp_client: Client, httpx_mock: HTTPXMock):
    _add_token_response(httpx_mock)
    _add_same_named_vms(httpx_mock)
    httpx_mock.add_response(url=f"{BASE}{MOUNT_PATH}/{MOUNT_ID}/migrate", json={"id": "session-11"})
    disk = {"id": 2000, "name": "ydwin16vc-000001.vmdk"}

    await mcp_client.call_tool(
        "migrate_instant_recovery_vsphere_vm",
        {
            "mount_id": MOUNT_ID,
            "destination_host": ESXI_HOST_ROW,
            "datastore": {"diskMappings": [{"disk": disk, "datastore": DATASTORE_ROW}]},
        },
    )

    assert _posted_body(httpx_mock, f"{MOUNT_PATH}/{MOUNT_ID}/migrate")["datastore"]["diskMappings"][0]["disk"] == disk


async def test_migrate_rejects_a_resource_pool_from_another_server(mcp_client: Client):
    with pytest.raises(ToolError, match="belongs to managed server 'other-vc'"):
        await mcp_client.call_tool(
            "migrate_instant_recovery_vsphere_vm",
            {
                "mount_id": MOUNT_ID,
                "destination_host": ESXI_HOST_ROW,
                "resource_pool": {**RESOURCE_POOL_ROW, "hostName": "other-vc"},
            },
        )


async def test_restore_object_storage_refuses_overwrite_options_for_a_new_bucket(mcp_client: Client):
    with pytest.raises(ToolError, match="do not apply to a new bucket"):
        await mcp_client.call_tool(
            "restore_object_storage",
            {
                "restore_point_id": RESTORE_POINT_ID,
                "destination": {"newBucketName": "restored"},
                "restore_options": {"overwriteMode": "Overwrite"},
            },
        )


async def test_restore_file_share_defaults_the_target_path_to_the_share_root(mcp_client: Client, httpx_mock: HTTPXMock):
    _add_token_response(httpx_mock)
    server_id = "6a7b3f1e-2c3d-4e5f-8a9b-0c1d2e3f4a5b"
    httpx_mock.add_response(
        url=f"{BASE}/api/v1/inventory/unstructuredDataServers/{server_id}",
        json={"id": server_id, "path": "\\\\nas02\\share"},
    )
    path = "/api/v1/restore/unstructuredData/fileShare"
    httpx_mock.add_response(url=f"{BASE}{path}", json={"id": "session-9"})

    await mcp_client.call_tool(
        "restore_file_share",
        {"restore_point_id": RESTORE_POINT_ID, "destination": {"unstructuredDataServerId": server_id}},
    )

    assert _posted_body(httpx_mock, path)["destination"] == {
        "unstructuredDataServerId": server_id,
        "path": "\\\\nas02\\share",
    }


def _customized(networks: list[dict], **network: object) -> dict:
    return {
        "restore_point_id": RESTORE_POINT_ID,
        "mode": "Customized",
        "destination_host": ESXI_HOST_ROW,
        "datastore": {"defaultDatastore": DATASTORE_ROW},
        "network": {"networks": networks, **network},
    }


@pytest.mark.parametrize(
    ("networks", "error"),
    [
        ([{"sourceNetwork": SOURCE_NETWORK}], r"networks\[0\]` needs a `targetNetwork`"),
        (
            [{"sourceNetwork": {**SOURCE_NETWORK, "disconnect": True}, "targetNetwork": NETWORK_ROW}],
            r"networks\[0\]` has both",
        ),
        ([{"sourceNetwork": SOURCE_NETWORK, "targetNetwork": NETWORK_ROW}] * 2, "maps the same source network more"),
    ],
)
async def test_restore_vsphere_vm_rejects_an_ambiguous_network_rule(
    mcp_client: Client, networks: list[dict], error: str
):
    with pytest.raises(ToolError, match=error):
        await mcp_client.call_tool("restore_vsphere_vm", _customized(networks))


async def test_restore_vsphere_vm_rejects_a_source_network_the_restore_point_does_not_have(
    mcp_client: Client, httpx_mock: HTTPXMock
):
    _add_token_response(httpx_mock)
    _add_network_info(httpx_mock, SOURCE_NETWORK_INFO)

    with pytest.raises(ToolError, match=r"Unknown .*'VM network'.*networks are 'VM Network'"):
        await mcp_client.call_tool(
            "restore_vsphere_vm",
            _customized([{"sourceNetwork": {"name": "VM network"}, "targetNetwork": NETWORK_ROW}]),
        )

    assert not any(r.url.path == "/api/v1/restore/vmRestore/vSphere" for r in httpx_mock.get_requests())


@pytest.mark.parametrize(
    ("networks", "network"),
    [
        ([{"sourceNetwork": {"name": "VM Network", "disconnect": True}}], {}),
        ([{"sourceNetwork": SOURCE_NETWORK}], {"disconnected": True}),
    ],
)
async def test_restore_vsphere_vm_can_leave_the_vm_disconnected(
    mcp_client: Client, httpx_mock: HTTPXMock, networks: list[dict], network: dict
):
    _add_token_response(httpx_mock)
    _add_network_info(httpx_mock, SOURCE_NETWORK_INFO)
    path = "/api/v1/restore/vmRestore/vSphere"
    httpx_mock.add_response(url=f"{BASE}{path}", json={"id": "session-11"})

    await mcp_client.call_tool("restore_vsphere_vm", _customized(networks, **network))

    assert _posted_body(httpx_mock, path)["network"] == {"networks": networks, **network}


async def test_restore_vsphere_vm_renames_without_moving(mcp_client: Client, httpx_mock: HTTPXMock):
    _add_token_response(httpx_mock)
    _add_network_info(httpx_mock, SOURCE_NETWORK_INFO)
    path = "/api/v1/restore/vmRestore/vSphere"
    httpx_mock.add_response(url=f"{BASE}{path}", json={"id": "session-12"})

    await mcp_client.call_tool(
        "restore_vsphere_vm",
        {
            **_customized([{"sourceNetwork": SOURCE_NETWORK, "targetNetwork": NETWORK_ROW}]),
            "folder": {"vmName": "copy"},
        },
    )

    assert _posted_body(httpx_mock, path)["folder"] == {"vmName": "copy"}


async def test_start_instant_recovery_rejects_an_adapter_rule_without_a_target(mcp_client: Client):
    with pytest.raises(ToolError, match=r"networkMapping\[0\]` needs a `targetNetwork`"):
        await mcp_client.call_tool(
            "start_instant_recovery_vsphere_vm",
            {
                "restore_point_id": RESTORE_POINT_ID,
                "mode": "OtherPlatform",
                "other_platform_destination": {
                    "destinationHost": ESXI_HOST_ROW,
                    "networkMapping": [{"sourceNetworkAdapter": SOURCE_ADAPTER}],
                },
            },
        )


_RULE = {"sourceNetwork": SOURCE_NETWORK, "targetNetwork": NETWORK_ROW}


_CONSOLE = "On VBR 13.1, do this in the VBR console or with an earlier vbr-mcp release."
_PASS_FOLDER = "VBR 13.1 takes `folder` only with `folder.folder` set: pass `folder.folder` too."


def _without_network(arguments: dict, **extra: object) -> dict:
    return {**{key: value for key, value in arguments.items() if key != "network"}, **extra}


@pytest.mark.parametrize(
    ("tool", "arguments", "field", "advice"),
    [
        ("restore_vsphere_vm", _customized([_RULE]), "`network`", _CONSOLE),
        (
            "restore_vsphere_vm",
            _without_network(_customized([_RULE]), folder={"vmName": "copy"}),
            "`folder` without `folder.folder`",
            _PASS_FOLDER,
        ),
        # Not only a rename: VBR 13.1 takes no `folder` at all without `folder.folder`.
        (
            "restore_vsphere_vm",
            _without_network(_customized([_RULE]), folder={"restoreVmTags": True}),
            "`folder` without `folder.folder`",
            _PASS_FOLDER,
        ),
        (
            "start_instant_recovery_vsphere_vm",
            {
                "restore_point_id": RESTORE_POINT_ID,
                "mode": "OtherPlatform",
                "other_platform_destination": {
                    "destinationHost": ESXI_HOST_ROW,
                    "networkMapping": [{"sourceNetworkAdapter": SOURCE_ADAPTER, "targetNetwork": NETWORK_ROW}],
                },
            },
            "`networkMapping`",
            _CONSOLE,
        ),
    ],
)
async def test_placement_an_older_api_version_takes_differently_is_not_sent_to_it(
    mcp_client: Client,
    httpx_mock: HTTPXMock,
    monkeypatch: pytest.MonkeyPatch,
    tool: str,
    arguments: dict,
    field: str,
    advice: str,
):
    from vbr_mcp.server import vbr_client

    monkeypatch.setattr(vbr_client, "_api_version", "1.3-rev2")

    with pytest.raises(ToolError) as refused:
        await mcp_client.call_tool(tool, arguments)

    assert str(refused.value) == (
        f"{field} needs VBR 13.2 (REST API 1.3-rev3), but VBR_API_VERSION is 1.3-rev2, and this version of vbr-mcp "
        "cannot send it to VBR 13.1. Nothing was sent to VBR. On VBR 13.2, set `VBR_API_VERSION=1.3-rev3`. "
        f"{advice}"
    )
    assert not httpx_mock.get_requests()


def _on_api_version(monkeypatch: pytest.MonkeyPatch, api_version: str) -> None:
    from vbr_mcp.server import vbr_client

    monkeypatch.setattr(vbr_client, "_api_version", api_version)


async def test_placement_refusal_on_an_older_api_version_names_every_argument_and_the_folder_fix(
    mcp_client: Client, httpx_mock: HTTPXMock, monkeypatch: pytest.MonkeyPatch
):
    _on_api_version(monkeypatch, "1.3-rev2")

    with pytest.raises(ToolError) as refused:
        await mcp_client.call_tool("restore_vsphere_vm", {**_customized([_RULE]), "folder": {"vmName": "copy"}})

    assert str(refused.value) == (
        "`network` and `folder` without `folder.folder` need VBR 13.2 (REST API 1.3-rev3), but VBR_API_VERSION is "
        "1.3-rev2, and this version of vbr-mcp cannot send them to VBR 13.1. Nothing was sent to VBR. On VBR 13.2, set "
        f"`VBR_API_VERSION=1.3-rev3`. {_CONSOLE} {_PASS_FOLDER}"
    )
    assert not httpx_mock.get_requests()


@pytest.mark.parametrize(
    ("api_version", "named"),
    [
        # Only 1.3-rev2 is VBR 13.1; an older version is named as itself.
        ("1.3-rev1", "REST API 1.3-rev1"),
        ("1.2-rev9", "REST API 1.2-rev9"),
        # VBR reads the version in any letter case.
        ("1.3-REV2", "VBR 13.1"),
    ],
)
async def test_placement_refusal_names_the_configured_older_api_version(
    mcp_client: Client, httpx_mock: HTTPXMock, monkeypatch: pytest.MonkeyPatch, api_version: str, named: str
):
    _on_api_version(monkeypatch, api_version)

    with pytest.raises(ToolError) as refused:
        await mcp_client.call_tool("restore_vsphere_vm", _customized([_RULE]))

    assert str(refused.value) == (
        f"`network` needs VBR 13.2 (REST API 1.3-rev3), but VBR_API_VERSION is {api_version}, and this version of "
        f"vbr-mcp cannot send it to {named}. Nothing was sent to VBR. On VBR 13.2, set `VBR_API_VERSION=1.3-rev3`. "
        f"On {named}, do this in the VBR console or with an earlier vbr-mcp release."
    )
    assert not httpx_mock.get_requests()


async def test_an_empty_network_mapping_is_not_sent_to_an_older_api_version(
    mcp_client: Client, httpx_mock: HTTPXMock, monkeypatch: pytest.MonkeyPatch
):
    # An empty list is a `networkMapping` too: past the version check, it would be told to add the rules it refuses.
    _on_api_version(monkeypatch, "1.3-rev2")

    with pytest.raises(ToolError, match=r"^`networkMapping` needs VBR 13\.2 .* cannot send it to VBR 13\.1\."):
        await mcp_client.call_tool("start_instant_recovery_vsphere_vm", _other_platform())

    assert not httpx_mock.get_requests()


async def test_placement_refusal_on_an_unrecognised_api_version_says_so(
    mcp_client: Client, httpx_mock: HTTPXMock, monkeypatch: pytest.MonkeyPatch
):
    _on_api_version(monkeypatch, "garbage")

    with pytest.raises(ToolError) as refused:
        await mcp_client.call_tool("restore_vsphere_vm", _customized([_RULE]))

    assert "VBR_API_VERSION 'garbage' is not a recognised REST API version (e.g. `1.3-rev3`)" in str(refused.value)
    assert "VBR 13.1" not in str(refused.value)
    assert not httpx_mock.get_requests()


async def test_customized_restore_of_a_vm_without_networks_is_still_sent_on_api_version_1_3_rev2(
    mcp_client: Client, httpx_mock: HTTPXMock, monkeypatch: pytest.MonkeyPatch
):
    # The one customized restore this version sends at 1.3-rev2: no networks to map, and a rename with a folder.
    _on_api_version(monkeypatch, "1.3-rev2")
    _add_token_response(httpx_mock)
    _add_network_info(httpx_mock)
    path = "/api/v1/restore/vmRestore/vSphere"
    httpx_mock.add_response(url=f"{BASE}{path}", json={"id": "session-13"})

    await mcp_client.call_tool(
        "restore_vsphere_vm",
        {
            "restore_point_id": RESTORE_POINT_ID,
            "mode": "Customized",
            "destination_host": ESXI_HOST_ROW,
            "datastore": {"defaultDatastore": DATASTORE_ROW},
            "folder": {"folder": DATACENTER_ROW, "vmName": "copy"},
        },
    )

    body = _posted_body(httpx_mock, path)
    assert body["folder"] == {"folder": _ref(DATACENTER_ROW), "vmName": "copy"}
    assert "network" not in body


# A second network the VM was backed up on, as the restore point's `networkInfo` lists it.
BACKUP_NETWORK_INFO = {"id": "193", "name": "Backup Network"}


@pytest.mark.parametrize(
    ("recorded", "error"),
    [
        # vbr-mcp needs a rule for every recorded network.
        (
            [SOURCE_NETWORK_INFO, BACKUP_NETWORK_INFO],
            (
                r"`network\.networks` has no rule for the restore point's networks 'Backup Network': .*"
                r"`network\.disconnected: true`"
            ),
        ),
        # No rule can name a network recorded without a name.
        (
            [SOURCE_NETWORK_INFO, {"id": "193"}],
            r"networks without a name: \(unnamed, id 193\)\. .*pass `network\.disconnected: true`",
        ),
    ],
)
async def test_restore_vsphere_vm_rejects_a_network_left_without_a_rule(
    mcp_client: Client, httpx_mock: HTTPXMock, recorded: list[dict], error: str
):
    _add_token_response(httpx_mock)
    _add_network_info(httpx_mock, *recorded)

    with pytest.raises(ToolError, match=error):
        await mcp_client.call_tool("restore_vsphere_vm", _customized([_RULE]))

    assert not any(r.url.path == "/api/v1/restore/vmRestore/vSphere" for r in httpx_mock.get_requests())


@pytest.mark.parametrize(
    "recorded",
    [[SOURCE_NETWORK_INFO, BACKUP_NETWORK_INFO], [SOURCE_NETWORK_INFO, {"id": "193"}]],
    ids=["unmapped network", "nameless network"],
)
async def test_restore_vsphere_vm_disconnected_needs_no_rule_for_every_network(
    mcp_client: Client, httpx_mock: HTTPXMock, recorded: list[dict]
):
    _add_token_response(httpx_mock)
    _add_network_info(httpx_mock, *recorded)
    path = "/api/v1/restore/vmRestore/vSphere"
    httpx_mock.add_response(url=f"{BASE}{path}", json={"id": "session-14"})

    await mcp_client.call_tool(
        "restore_vsphere_vm", _customized([{"sourceNetwork": SOURCE_NETWORK}], disconnected=True)
    )

    assert _posted_body(httpx_mock, path)["network"] == {
        "networks": [{"sourceNetwork": SOURCE_NETWORK}],
        "disconnected": True,
    }


async def test_restore_vsphere_vm_maps_a_network_once_for_all_its_adapters(mcp_client: Client, httpx_mock: HTTPXMock):
    # Two adapters on the same network are two rows with one name: one rule, per source network, covers both.
    _add_token_response(httpx_mock)
    _add_network_info(httpx_mock, SOURCE_NETWORK_INFO, {**SOURCE_NETWORK_INFO, "id": "194"}, BACKUP_NETWORK_INFO)
    path = "/api/v1/restore/vmRestore/vSphere"
    httpx_mock.add_response(url=f"{BASE}{path}", json={"id": "session-15"})
    rules = [_RULE, {"sourceNetwork": {"name": "Backup Network", "disconnect": True}}]

    await mcp_client.call_tool("restore_vsphere_vm", _customized(rules))

    assert [rule["sourceNetwork"]["name"] for rule in _posted_body(httpx_mock, path)["network"]["networks"]] == [
        "VM Network",
        "Backup Network",
    ]


_RESTORE_PATH = "/api/v1/restore/vmRestore/vSphere"
_NAMELESS = (
    "The restore point records the VM's networks without names: (unnamed, id 193), (unnamed, id 194). vbr-mcp cannot "
    "map networks recorded without names, so it cannot do a customized restore of this VM: use the VBR console."
)


@pytest.mark.parametrize("nameless", [{"id": "193"}, {"id": "193", "name": ""}], ids=["no name", "empty name"])
@pytest.mark.parametrize(
    "network",
    [None, {"networks": [_RULE]}, {"networks": [{"sourceNetwork": SOURCE_NETWORK}], "disconnected": True}],
    ids=["without network", "with a rule", "disconnected"],
)
async def test_restore_vsphere_vm_refuses_a_vm_whose_networks_all_lack_a_name(
    mcp_client: Client, httpx_mock: HTTPXMock, nameless: dict, network: dict | None
):
    # No rule can name such a network, and `network.networks` needs a rule even with `network.disconnected: true`.
    _add_token_response(httpx_mock)
    _add_network_info(httpx_mock, nameless, {**nameless, "id": "194"})
    arguments = _without_network(_customized([]))
    if network is not None:
        arguments["network"] = network

    with pytest.raises(ToolError) as refused:
        await mcp_client.call_tool("restore_vsphere_vm", arguments)

    assert str(refused.value) == _NAMELESS
    assert not any(r.url.path == _RESTORE_PATH for r in httpx_mock.get_requests())


async def test_restore_vsphere_vm_refuses_a_vm_whose_networks_all_lack_a_name_on_an_older_api_version(
    mcp_client: Client, httpx_mock: HTTPXMock, monkeypatch: pytest.MonkeyPatch
):
    # For networks recorded without names, only the VBR console is offered.
    _on_api_version(monkeypatch, "1.3-rev2")
    _add_token_response(httpx_mock)
    _add_network_info(httpx_mock, {"id": "193"}, {"id": "194"})

    with pytest.raises(ToolError) as refused:
        await mcp_client.call_tool("restore_vsphere_vm", _without_network(_customized([])))

    assert str(refused.value) == _NAMELESS


@pytest.mark.parametrize(
    ("api_version", "error"),
    [
        (
            "1.3-rev2",
            (
                "The VM was backed up with networks 'VM Network', so a customized restore of it needs `network`, and "
                "with it VBR 13.2 (REST API 1.3-rev3), but VBR_API_VERSION is 1.3-rev2: this version of vbr-mcp cannot "
                "send a network mapping to VBR 13.1, so it cannot do a customized restore of this VM there. On VBR "
                "13.2, set `VBR_API_VERSION=1.3-rev3`. On VBR 13.1, do this restore in the VBR console or with an "
                "earlier vbr-mcp release."
            ),
        ),
        (
            "garbage",
            (
                "The VM was backed up with networks 'VM Network', so a customized restore of it needs `network`, and "
                "with it VBR 13.2 (REST API 1.3-rev3), but VBR_API_VERSION 'garbage' is not a recognised REST API "
                "version (e.g. `1.3-rev3`): set it to `1.3-rev3` for VBR 13.2."
            ),
        ),
    ],
)
async def test_restore_vsphere_vm_does_not_ask_an_older_api_version_for_the_network_it_refuses(
    mcp_client: Client, httpx_mock: HTTPXMock, monkeypatch: pytest.MonkeyPatch, api_version: str, error: str
):
    # "requires: network" would only have the next call refused on the API version.
    _on_api_version(monkeypatch, api_version)
    _add_token_response(httpx_mock)
    _add_network_info(httpx_mock, SOURCE_NETWORK_INFO)

    with pytest.raises(ToolError) as refused:
        await mcp_client.call_tool("restore_vsphere_vm", _without_network(_customized([])))

    assert str(refused.value) == error
    assert not any(r.url.path == _RESTORE_PATH for r in httpx_mock.get_requests())


@pytest.mark.parametrize("network", [{}, {"disconnected": True}], ids=["mapped", "disconnected"])
async def test_restore_vsphere_vm_tells_to_leave_network_out_for_a_vm_backed_up_without_networks(
    mcp_client: Client, httpx_mock: HTTPXMock, network: dict
):
    _add_token_response(httpx_mock)
    _add_network_info(httpx_mock)

    with pytest.raises(ToolError) as refused:
        await mcp_client.call_tool("restore_vsphere_vm", _customized([_RULE], **network))

    assert str(refused.value) == (
        "The VM was backed up without networks, so `network` has nothing to map: leave `network` out."
    )
    assert not any(r.url.path == _RESTORE_PATH for r in httpx_mock.get_requests())


async def test_restore_vsphere_vm_refuses_a_disk_mapped_twice_before_calling_vbr(
    mcp_client: Client, httpx_mock: HTTPXMock
):
    mapping = {"diskName": "ydwin16vc", "datastore": DATASTORE_ROW}
    arguments = {
        **_customized([_RULE]),
        "datastore": {"defaultDatastore": DATASTORE_ROW, "diskMappings": [mapping, mapping]},
    }

    with pytest.raises(ToolError, match=r"^`datastore\.diskMappings` maps the same disk more than once\.$"):
        await mcp_client.call_tool("restore_vsphere_vm", arguments)

    assert not httpx_mock.get_requests()


# Two network adapters of a Proxmox VM, as VBR 13.2 lists them in its restore point's `networkInfo`: keyed by MAC.
PVE_ADAPTER_1 = {"id": "BC:24:11:59:2F:01", "name": "BC:24:11:59:2F:01"}
PVE_ADAPTER_2 = {"id": "BC:24:11:59:2F:02", "name": "BC:24:11:59:2F:02"}


def _other_platform(*rules: dict) -> dict:
    return {
        "restore_point_id": RESTORE_POINT_ID,
        "mode": "OtherPlatform",
        "other_platform_destination": {"destinationHost": ESXI_HOST_ROW, "networkMapping": list(rules)},
    }


def _adapter_rule(adapter: dict, *, disconnect: bool = False, target: dict | None = NETWORK_ROW) -> dict:
    rule: dict = {"sourceNetworkAdapter": {"network": adapter, "disconnect": disconnect}}
    if target is not None:
        rule["targetNetwork"] = target
    return rule


async def test_start_instant_recovery_maps_every_adapter_and_can_disconnect_one(
    mcp_client: Client, httpx_mock: HTTPXMock
):
    _add_token_response(httpx_mock)
    _add_network_info(httpx_mock, PVE_ADAPTER_1, PVE_ADAPTER_2)
    httpx_mock.add_response(url=f"{BASE}{MOUNT_PATH}", json={"id": MOUNT_ID})

    await mcp_client.call_tool(
        "start_instant_recovery_vsphere_vm",
        _other_platform(_adapter_rule(PVE_ADAPTER_1), _adapter_rule(PVE_ADAPTER_2, disconnect=True, target=None)),
    )

    assert _posted_body(httpx_mock, MOUNT_PATH)["destination"]["networkMapping"] == [
        {"sourceNetworkAdapter": {"network": PVE_ADAPTER_1, "disconnect": False}, "targetNetwork": _ref(NETWORK_ROW)},
        {"sourceNetworkAdapter": {"network": PVE_ADAPTER_2, "disconnect": True}},
    ]


@pytest.mark.parametrize(
    ("rules", "error"),
    [
        (
            [_adapter_rule(PVE_ADAPTER_1), _adapter_rule(PVE_ADAPTER_2), _adapter_rule({"id": "999", "name": "eth9"})],
            (
                r"Unknown `other_platform_destination\.networkMapping\[\]\.sourceNetworkAdapter\.network\.id` '999': "
                r"the restore point's network adapters are 'BC:24:11:59:2F:01' \(id BC:24:11:59:2F:01\), "
                r"'BC:24:11:59:2F:02' \(id BC:24:11:59:2F:02\)"
            ),
        ),
        # vbr-mcp needs a rule for every recorded adapter.
        (
            [_adapter_rule(PVE_ADAPTER_1)],
            (
                r"`other_platform_destination\.networkMapping` has no rule for the restore point's network adapters "
                r"'BC:24:11:59:2F:02' \(id BC:24:11:59:2F:02\)"
            ),
        ),
    ],
)
async def test_start_instant_recovery_checks_adapter_rules_against_the_restore_point(
    mcp_client: Client, httpx_mock: HTTPXMock, rules: list[dict], error: str
):
    _add_token_response(httpx_mock)
    _add_network_info(httpx_mock, PVE_ADAPTER_1, PVE_ADAPTER_2)

    with pytest.raises(ToolError, match=error):
        await mcp_client.call_tool("start_instant_recovery_vsphere_vm", _other_platform(*rules))

    assert not any(r.url.path == MOUNT_PATH for r in httpx_mock.get_requests())


@pytest.mark.parametrize(
    ("rules", "error"),
    [
        # The specification takes each source adapter once.
        (
            [_adapter_rule(PVE_ADAPTER_1), _adapter_rule(PVE_ADAPTER_1, disconnect=True, target=None)],
            (
                r"maps the same source network adapter more than once \(`sourceNetworkAdapter\.network\.id` "
                r"'BC:24:11:59:2F:01'\)"
            ),
        ),
        (
            [_adapter_rule(PVE_ADAPTER_1, disconnect=True)],
            (
                r"`other_platform_destination\.networkMapping\[0\]` has both a `targetNetwork` and "
                r"`sourceNetworkAdapter\.disconnect: true`"
            ),
        ),
    ],
)
async def test_start_instant_recovery_rejects_conflicting_adapter_rules_before_calling_vbr(
    mcp_client: Client, httpx_mock: HTTPXMock, rules: list[dict], error: str
):
    with pytest.raises(ToolError, match=error):
        await mcp_client.call_tool("start_instant_recovery_vsphere_vm", _other_platform(*rules))

    assert not httpx_mock.get_requests()


async def test_start_instant_recovery_refuses_an_adapter_rule_named_otherwise_than_recorded(
    mcp_client: Client, httpx_mock: HTTPXMock
):
    _add_token_response(httpx_mock)
    _add_network_info(httpx_mock, PVE_ADAPTER_1, PVE_ADAPTER_2)

    with pytest.raises(ToolError) as refused:
        await mcp_client.call_tool(
            "start_instant_recovery_vsphere_vm",
            _other_platform(_adapter_rule({**PVE_ADAPTER_1, "name": "made-up"}), _adapter_rule(PVE_ADAPTER_2)),
        )

    assert str(refused.value) == (
        "`other_platform_destination.networkMapping[0].sourceNetworkAdapter.network.name` is 'made-up', but the "
        "restore point records network adapter 'BC:24:11:59:2F:01' as 'BC:24:11:59:2F:01': pass its `networkInfo` row "
        "as-is."
    )
    assert not any(r.url.path == MOUNT_PATH for r in httpx_mock.get_requests())


async def test_start_instant_recovery_does_not_compare_an_adapters_additional_info(
    mcp_client: Client, httpx_mock: HTTPXMock
):
    _add_token_response(httpx_mock)
    _add_network_info(httpx_mock, {**PVE_ADAPTER_1, "additionalInfo": [{"field": "macAddress", "data": "x"}]})
    httpx_mock.add_response(url=f"{BASE}{MOUNT_PATH}", json={"id": MOUNT_ID})

    await mcp_client.call_tool("start_instant_recovery_vsphere_vm", _other_platform(_adapter_rule(PVE_ADAPTER_1)))

    mapping = _posted_body(httpx_mock, MOUNT_PATH)["destination"]["networkMapping"]
    assert [rule["sourceNetworkAdapter"]["network"] for rule in mapping] == [PVE_ADAPTER_1]


async def test_start_instant_recovery_other_platform_without_network_mapping_reads_no_network_info(
    mcp_client: Client, httpx_mock: HTTPXMock
):
    # Without `networkMapping` the request goes out as before: nothing is checked against the restore point.
    _add_token_response(httpx_mock)
    httpx_mock.add_response(url=f"{BASE}{MOUNT_PATH}", json={"id": MOUNT_ID})

    await mcp_client.call_tool(
        "start_instant_recovery_vsphere_vm",
        {
            "restore_point_id": RESTORE_POINT_ID,
            "mode": "OtherPlatform",
            "other_platform_destination": {"destinationHost": ESXI_HOST_ROW},
        },
    )

    assert _posted_body(httpx_mock, MOUNT_PATH)["destination"] == {"destinationHost": _ref(ESXI_HOST_ROW)}
    assert not any(r.url.path.endswith("/networkInfo") for r in httpx_mock.get_requests())
