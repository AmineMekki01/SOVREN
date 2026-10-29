"""One-time legacy data migration; runtime lookups never read this seed."""
import json
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.models.model_catalogue import CatalogueModel, CatalogueSettings


def seed_catalogue(connection):
    """Insert missing legacy rows without overwriting staff edits or deleting data."""
    data = json.loads((Path(__file__).parent.parent / "model_catalogue_seed.json").read_text())
    had_settings = connection.scalar(select(CatalogueSettings.id).where(CatalogueSettings.id == 1).with_for_update())
    changed = False
    insert = pg_insert if connection.dialect.name == "postgresql" else sqlite_insert
    for item in data["models"]:
        provider, external = item["litellm_model"].split("/", 1)
        configuration = {key: value for key, value in item.items()
                         if key not in {"id", "label", "litellm_model", "api_key_setting", "profile", "jurisdiction"}}
        configuration["supports_tools"] = True
        configuration["supports_images"] = provider in {"openai", "anthropic"}
        connection.execute(insert(CatalogueModel).values(
            id=item["id"], provider=provider, provider_model_id=external,
            label=item["label"], status="active", configuration=configuration, revision=1,
        ).on_conflict_do_nothing(index_elements=["id"]))
        existing = connection.scalar(select(CatalogueModel.configuration).where(CatalogueModel.id == item["id"]))
        if "supports_images" not in existing:
            connection.execute(update(CatalogueModel).where(CatalogueModel.id == item["id"]).values(
                configuration={**existing, "supports_images": configuration["supports_images"]},
            ))
            changed = True
    if had_settings and changed:
        connection.execute(update(CatalogueSettings).where(CatalogueSettings.id == 1).values(
            generation=CatalogueSettings.generation + 1,
        ))
    if connection.scalar(select(CatalogueSettings.id).where(CatalogueSettings.id == 1)) is None:
        connection.execute(insert(CatalogueSettings).values(
            id=1, generation=1, default_model_id=data["default_model_id"], provider_sync={},
        ).on_conflict_do_nothing(index_elements=["id"]))
