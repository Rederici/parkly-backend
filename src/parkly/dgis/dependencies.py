from typing import Annotated

from fastapi import Depends

from parkly.core.dependencies import SettingsDep
from parkly.dgis.dgis import DgisAdapter


async def get_dgis_adapter(settings: SettingsDep):
    return DgisAdapter(
        base_url=settings.dgis.api_base_url,
        api_key=settings.dgis.api_key.get_secret_value(),
        default_region_id=settings.dgis.default_region_id,
    )


type DgisAdapterDep = Annotated[DgisAdapter, Depends(get_dgis_adapter)]
