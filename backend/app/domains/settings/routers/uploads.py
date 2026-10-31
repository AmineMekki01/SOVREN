"""Admin upload settings API."""

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.api.deps import AIAdminUser, DbSession
from app.models import UploadSettings
from app.domains.settings.schemas import UploadSettingsOut, UploadSettingsUpdate

router = APIRouter(prefix="/admin/upload-settings", tags=["admin"])


@router.get("", response_model=UploadSettingsOut)
async def get_upload_settings(user: AIAdminUser, db: DbSession) -> UploadSettingsOut:
    """Return the singleton upload-settings row (create default if missing)."""
    row = await db.scalar(select(UploadSettings))
    if row is None:
        row = UploadSettings()
        db.add(row)
        await db.commit()
        await db.refresh(row)
    return UploadSettingsOut.model_validate(row)


@router.put("", response_model=UploadSettingsOut)
async def update_upload_settings(
    user: AIAdminUser,
    db: DbSession,
    body: UploadSettingsUpdate,
) -> UploadSettingsOut:
    """Update the singleton upload-settings row."""
    row = await db.scalar(select(UploadSettings))
    if row is None:
        row = UploadSettings()
        db.add(row)

    if row.enabled and 'enabled' in body.model_fields_set and body.enabled is False and not body.confirm_disable:
        raise HTTPException(
            409,
            'Disabling uploads also disables shared coding artifacts and new file uploads. '
            'Existing S3 objects are not deleted. Send confirm_disable=true after confirming the impact.',
        )
    data = body.model_dump(exclude_unset=True)
    data.pop('confirm_disable', None)
    for key, value in data.items():
        setattr(row, key, value)

    await db.commit()
    await db.refresh(row)
    return UploadSettingsOut.model_validate(row)
