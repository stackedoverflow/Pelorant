"""Every endpoint under Documents, Jobs and Releases."""

from fastapi import APIRouter

from pelorant_platform.releases.api import router as releases

from .api import router as documents

router = APIRouter()
router.include_router(documents)
router.include_router(releases)
