# Copyright © Veeam Software Group GmbH. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root for license information.

"""Request-body parts of `restore_vsphere_vm`."""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from vbr_mcp.models.shared import VmwareObjectModel


class RestoreProxySpec(BaseModel):
    """Backup proxies for VM data transport."""

    model_config = ConfigDict(
        extra="forbid",
    )
    autoSelectEnabled: Annotated[
        bool,
        Field(
            description="If `true`, Veeam Backup & Replication detects backup proxies that are connected to the source datastore and automatically assigns optimal proxy resources for processing VM data."
        ),
    ]
    proxyIds: Annotated[list[UUID] | None, Field(description="Array of backup proxy IDs.")] = None


class RestoreTargetDatastoreSpec(BaseModel):
    """Destination datastore."""

    model_config = ConfigDict(
        extra="forbid",
    )
    diskName: Annotated[
        str,
        Field(
            description="Disk as VBR names it in the restore point: the `name` of a row from "
            "`GET /api/v1/restorePoints/{id}/disks`. VBR matches it as an ID - not the .vmdk file name, "
            "device key or controller slot."
        ),
    ]
    datastore: VmwareObjectModel
    diskType: Annotated[
        Literal["Source", "Thick", "Thin", "ThickEagerZeroed"] | None,
        Field(description="Disk provisioning type for the recovered VM."),
    ] = None


class RestoreTargetDatastoresSpec(BaseModel):
    """Destination datastore."""

    model_config = ConfigDict(
        extra="forbid",
    )
    defaultDatastore: VmwareObjectModel | None = None
    configurationFileDatastore: VmwareObjectModel | None = None
    diskMappings: Annotated[
        list[RestoreTargetDatastoreSpec] | None,
        Field(description="Array of disks and their locations in the target datastore."),
    ] = None


class RestoreTargetFolderSpec(BaseModel):
    """Destination VM folder and the name of the restored VM. The two are independent of each other."""

    model_config = ConfigDict(
        extra="forbid",
    )
    vmName: Annotated[
        str | None,
        Field(
            description="Name of the restored VM. Note that if you do not specify a value for this property, Veeam Backup & Replication will use the original VM name."
        ),
    ] = None
    folder: Annotated[
        VmwareObjectModel | None,
        Field(description="Destination folder. If you do not specify it, the VM keeps the original folder."),
    ] = None
    restoreVmTags: Annotated[
        bool | None,
        Field(
            description="If `true`, Veeam Backup & Replication restores tags that were assigned to the original VMs, and assigns them to the restored VMs."
        ),
    ] = None


class ViRestoreSourceNetworkModel(BaseModel):
    """Source network, identified by the network name recorded in the restore point. The rule remaps every network adapter connected to this network."""

    model_config = ConfigDict(
        extra="forbid",
    )
    name: Annotated[
        str,
        Field(
            description="Name of the source network as recorded in the restore point: the `name` of a row from "
            "`POST /api/v1/restorePoints/{id}/networkInfo`."
        ),
    ]
    disconnect: Annotated[
        bool,
        Field(
            description="If `true`, the rule disconnects the restored VM's network adapters on this source network "
            "(the specification's text for this field says the VM is not connected to any virtual network). To "
            "disconnect the whole VM for certain, set `network.disconnected: true`."
        ),
    ] = False


class ViRestoreTargetNetworkMappingModel(BaseModel):
    """Network mapping rule for a single source network: pass `targetNetwork`, or disconnect the source network."""

    model_config = ConfigDict(
        extra="forbid",
    )
    sourceNetwork: ViRestoreSourceNetworkModel
    targetNetwork: VmwareObjectModel | None = None


class ViRestoreTargetNetworkSpec(BaseModel):
    """Networks to which the restored VM will be connected. To get a target network object, run the [Get Inventory Objects](#/Inventory-Browser/GetInventoryObjects) request."""

    model_config = ConfigDict(
        extra="forbid",
    )
    networks: Annotated[
        list[ViRestoreTargetNetworkMappingModel],
        Field(
            description="Array of network mapping rules. Each rule remaps a single source network, which can be specified only once. To get a target network object, run the [Get Inventory Objects](#/Inventory-Browser/GetInventoryObjects) request.",
            min_length=1,
        ),
    ]
    disconnected: Annotated[
        bool | None,
        Field(description="If `true`, the restored VMs are not connected to any virtual network."),
    ] = None
