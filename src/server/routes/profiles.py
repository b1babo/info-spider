"""连接路由：GET /profiles · POST /profiles/{name}/check"""
from fastapi import APIRouter, Depends

from src.server.deps import get_profiles
from src.profiles.manager import ProfileManager
from src.server import errors
from src.server.schemas import ProfilesResponse

router = APIRouter(tags=["profiles"])


@router.get("/profiles", response_model=ProfilesResponse)
async def list_profiles(profiles: ProfileManager = Depends(get_profiles)):
    return {"profiles": profiles.list_profiles()}


@router.get("/profiles/{name}")
async def get_profile(name: str, profiles: ProfileManager = Depends(get_profiles)):
    for p in profiles.list_profiles():
        if p["name"] == name:
            return p
    raise errors.ProfileNotFound(f"Profile not found: {name}")


@router.post("/profiles/{name}/check")
async def check_profile(name: str, profiles: ProfileManager = Depends(get_profiles)):
    if not profiles.get(name):
        raise errors.ProfileNotFound(f"Profile not found: {name}")
    return await profiles.check(name)
