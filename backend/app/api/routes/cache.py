from fastapi import APIRouter, Depends
from app.core.cache import cache_manager
from app.core.security import require_admin
from app.models.user import User

router = APIRouter(prefix="/cache", tags=["Cache Management"])


@router.get("/stats", summary="Get cache system status and storage metrics")
def get_cache_statistics():
    """
    Returns diagnostic metrics for the local file cache system in
    documents/certificate_validation_portal_user_files.
    """
    return cache_manager.get_stats()


@router.post("/cleanup", summary="Trigger cleanup of expired files (> 10 days)")
def cleanup_expired_cache(current_user: User = Depends(require_admin)):
    """
    Scans the cache directory and removes files older than 10 days.
    """
    removed = cache_manager.cleanup_expired()
    return {
        "message": f"Successfully removed {removed} expired cache files.",
        "removed_count": removed,
    }


@router.post("/clear", summary="Flush all offline cached data")
def clear_all_cache(current_user: User = Depends(require_admin)):
    """
    Flushes all files in documents/certificate_validation_portal_user_files.
    """
    cleared = cache_manager.clear_all()
    return {
        "message": f"Successfully cleared {cleared} cached files.",
        "cleared_count": cleared,
    }
