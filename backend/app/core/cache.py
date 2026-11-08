"""
Production-grade Local File Cache & Entity Version Token System (EVTS)
for ProEduvate Certificate Validation Portal.

Solves the multi-client / background mutation challenge:
- Assigns a dynamic version token to each entity and resource in PostgreSQL + Memory.
- When an intern submits forms/documents from another device or any session updates data,
  the backend version token for that entity is bumped immediately.
- Local cache files in documents/certificate_validation_portal_user_files store the version token.
- On GET requests, the cache verifies that the cached file's version token matches the current backend version.
  If a background change happened (different version ID), the stale cache is evicted instantly,
  fresh data is fetched from the DB, and re-cached with the new version token.
- Enforces a 10-day TTL expiration policy.
- Thread-safe and atomic writes (tmp write + os.replace) to eliminate file corruption.
"""

from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from app.core.config import settings

logger = logging.getLogger("cache")
logger.setLevel(logging.INFO)

# Default expiration: 10 days in seconds
DEFAULT_TTL_SECONDS = int(settings.CACHE_TTL_DAYS * 86400)


def _sanitize_filename(name: str) -> str:
    """Removes invalid characters for Windows and POSIX filesystems."""
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', str(name))


class CacheVersionManager:
    """
    Manages temporary version tokens for entities and resources.
    Synchronized between an in-memory thread-safe dictionary and PostgreSQL
    via the cache_version_tokens table.
    """

    def __init__(self):
        self._lock = threading.RLock()
        self._memory_versions: Dict[str, Tuple[str, float]] = {}

    def get_version(self, key: str) -> str:
        """
        Retrieves the current version token for a given key.
        Checks memory first if fresh (< 2.0s old).
        Otherwise checks database and caches in memory.
        """
        now = time.time()
        with self._lock:
            if key in self._memory_versions:
                tok, cached_at = self._memory_versions[key]
                if now - cached_at < 2.0:
                    return tok

        # Query database table for persistent cross-session version token
        try:
            from app.db.session import SessionLocal
            from app.models.cache_token import CacheVersionToken

            with SessionLocal() as db:
                row = db.query(CacheVersionToken).filter(CacheVersionToken.key == key).first()
                if row:
                    with self._lock:
                        self._memory_versions[key] = (row.version_token, now)
                    return row.version_token

                # Generate initial version token if not found
                token = f"v_{int(now * 1000)}_{os.urandom(3).hex()}"
                new_row = CacheVersionToken(key=key, version_token=token)
                db.add(new_row)
                db.commit()
                with self._lock:
                    self._memory_versions[key] = (token, now)
                return token
        except Exception as e:
            logger.warning(f"Cache version read fallback for '{key}': {e}")
            with self._lock:
                if key in self._memory_versions:
                    return self._memory_versions[key][0]
                token = f"v_{int(now * 1000)}_{os.urandom(3).hex()}"
                self._memory_versions[key] = (token, now)
                return token

    def bump_versions(self, keys: List[str]) -> Dict[str, str]:
        """
        Atomically generates and persists new version tokens for multiple keys
        in a single database transaction.
        """
        clean_keys = list(set(k for k in keys if k))
        if not clean_keys:
            return {}

        now_ts = int(time.time() * 1000)
        tokens = {k: f"v_{now_ts}_{os.urandom(3).hex()}" for k in clean_keys}
        now_time = time.time()

        with self._lock:
            for k, tok in tokens.items():
                self._memory_versions[k] = (tok, now_time)

        try:
            from app.db.session import SessionLocal
            from app.models.cache_token import CacheVersionToken

            with SessionLocal() as db:
                existing_rows = db.query(CacheVersionToken).filter(CacheVersionToken.key.in_(clean_keys)).all()
                existing_map = {r.key: r for r in existing_rows}

                for k, tok in tokens.items():
                    if k in existing_map:
                        existing_map[k].version_token = tok
                    else:
                        db.add(CacheVersionToken(key=k, version_token=tok))
                db.commit()
        except Exception as e:
            logger.warning(f"Error persisting batch version bump: {e}")

        return tokens

    def bump_version(self, key: str) -> str:
        """
        Generates and persists a new version token for a single key.
        """
        res = self.bump_versions([key])
        return res.get(key, f"v_{int(time.time() * 1000)}")

    def bump_entity(
        self,
        entity_type: str,
        entity_id: Any,
        additional_keys: Optional[List[str]] = None,
    ) -> List[str]:
        """
        Convenience method to bump versions for an entity, its parent collections (singular & plural),
        dashboard, and global state.
        """
        clean_type = entity_type.rstrip("s")
        keys_to_bump = [
            f"{clean_type}:{entity_id}",
            f"{clean_type}:list",
            f"{clean_type}s:list",
            "dashboard",
            "global",
        ]
        if additional_keys:
            for k in additional_keys:
                if k:
                    keys_to_bump.append(str(k))
                    keys_to_bump.append(f"{clean_type}:{k}")

        tokens = self.bump_versions(keys_to_bump)
        bumped = [f"{k}={v}" for k, v in tokens.items()]
        logger.info(f"[Version Bump on {clean_type} #{entity_id}]: {', '.join(bumped)}")
        return bumped


# Global Version Manager
version_manager = CacheVersionManager()


class ProductionCacheManager:
    """
    Manages reading, writing, expiring, and invalidating cached API data
    stored in documents/certificate_validation_portal_user_files.
    Integrates with version_manager to ensure zero stale data across devices and background submissions.
    """

    def __init__(self, base_dir: Optional[str] = None):
        self._lock = threading.RLock()
        self.base_dir = Path(base_dir or settings.cache_dir)
        self.enabled = getattr(settings, "CACHE_ENABLED", True)
        self.ttl_seconds = DEFAULT_TTL_SECONDS

        # Metrics for monitoring
        self.hits = 0
        self.misses = 0
        self.evictions = 0
        self.version_mismatches = 0

        self._ensure_directories()

    def _ensure_directories(self) -> None:
        """Create base cache directory and category folders if missing."""
        try:
            self.base_dir.mkdir(parents=True, exist_ok=True)
            for folder in [
                "interns",
                "certificates",
                "lors",
                "verification",
                "dashboard",
                "documents",
                "general",
            ]:
                (self.base_dir / folder).mkdir(parents=True, exist_ok=True)
        except Exception as e:
            logger.warning(f"Failed to initialize cache directories at {self.base_dir}: {e}")

    def _resolve_resource_and_filename(
        self, path: str, query_string: str = ""
    ) -> Tuple[str, str, str, List[str]]:
        """
        Derives an organized subdirectory, clean filename, primary version key,
        and dependency tags from an incoming API request path and query string.
        Returns: (subfolder, filename, primary_version_key, tags)
        """
        clean_path = path.strip("/")
        parts = clean_path.split("/")

        # Strip standard /api/v1 prefix
        if len(parts) >= 2 and parts[0] == "api" and parts[1] == "v1":
            parts = parts[2:]
        elif len(parts) >= 1 and parts[0] == "api":
            parts = parts[1:]

        if not parts:
            return "general", "root.json", "global", ["general"]

        resource = parts[0].lower()
        subfolder = (
            resource
            if resource
            in [
                "interns",
                "certificates",
                "lors",
                "verification",
                "dashboard",
                "documents",
            ]
            else "general"
        )

        tags = [resource]
        primary_version_key = resource

        # 1. Interns
        if resource == "interns":
            if len(parts) == 1:
                primary_version_key = "interns:list"
                if query_string:
                    q_hash = hashlib.md5(query_string.encode()).hexdigest()[:8]
                    q_slug = _sanitize_filename(query_string)[:24]
                    filename = f"list_{q_slug}_{q_hash}.json"
                else:
                    filename = "list_all.json"
                tags.append("interns:list")
            elif len(parts) == 2:
                intern_id = _sanitize_filename(parts[1])
                primary_version_key = f"intern:{intern_id}"
                filename = f"intern_{intern_id}.json"
                tags.extend([f"intern:{intern_id}", f"interns:detail:{intern_id}"])
            elif len(parts) >= 3 and parts[2] == "attendance":
                intern_id = _sanitize_filename(parts[1])
                primary_version_key = f"intern:{intern_id}"
                filename = f"attendance_{intern_id}.json"
                tags.extend([f"intern:{intern_id}", f"attendance:{intern_id}"])
            elif len(parts) >= 3 and parts[1] == "code":
                code = _sanitize_filename(parts[2])
                primary_version_key = f"intern:{code}"
                filename = f"code_{code}.json"
                tags.extend([f"intern:{code}"])
            elif len(parts) >= 3 and parts[1] == "verify":
                vid = _sanitize_filename(parts[2])
                primary_version_key = f"intern:{vid}"
                filename = f"verify_{vid}.json"
                tags.extend([f"intern:{vid}", "verification"])
            elif len(parts) >= 4 and parts[2] == "documents":
                intern_id = _sanitize_filename(parts[1])
                doc_type = _sanitize_filename(parts[3])
                primary_version_key = f"intern:{intern_id}"
                filename = f"doc_{intern_id}_{doc_type}.json"
                tags.extend([f"intern:{intern_id}", "documents"])
            else:
                tail = "_".join(_sanitize_filename(p) for p in parts[1:])
                filename = f"item_{tail}.json"

        # 2. Certificates
        elif resource == "certificates":
            if len(parts) == 1:
                primary_version_key = "certificates:list"
                if query_string:
                    q_hash = hashlib.md5(query_string.encode()).hexdigest()[:8]
                    filename = f"list_{q_hash}.json"
                else:
                    filename = "list_all.json"
                tags.append("certificates:list")
            elif len(parts) == 2:
                cert_id = _sanitize_filename(parts[1])
                primary_version_key = f"certificate:{cert_id}"
                filename = f"cert_{cert_id}.json"
                tags.append(f"cert:{cert_id}")
            elif len(parts) >= 3 and parts[1] == "number":
                num = _sanitize_filename(parts[2])
                primary_version_key = f"certificate:{num}"
                if len(parts) == 3:
                    filename = f"number_{num}.json"
                    tags.append(f"cert_number:{num}")
                elif parts[3] == "download":
                    filename = f"download_number_{num}.pdf"
                    tags.append(f"cert_number:{num}")
                elif parts[3] == "image":
                    filename = f"image_number_{num}.png"
                    tags.append(f"cert_number:{num}")
                else:
                    tail = "_".join(_sanitize_filename(p) for p in parts[2:])
                    filename = f"number_{tail}.json"
            elif len(parts) >= 3 and parts[1] == "verify":
                num = _sanitize_filename(parts[2])
                primary_version_key = f"certificate:{num}"
                filename = f"verify_{num}.json"
                tags.extend([f"cert_number:{num}", "verification"])
            elif len(parts) >= 3 and parts[2] == "download":
                cert_id = _sanitize_filename(parts[1])
                primary_version_key = f"certificate:{cert_id}"
                filename = f"download_{cert_id}.pdf"
                tags.append(f"cert:{cert_id}")
            elif len(parts) >= 3 and parts[2] == "image":
                cert_id = _sanitize_filename(parts[1])
                primary_version_key = f"certificate:{cert_id}"
                filename = f"image_{cert_id}.png"
                tags.append(f"cert:{cert_id}")
            else:
                tail = "_".join(_sanitize_filename(p) for p in parts[1:])
                filename = f"item_{tail}.json"

        # 3. LORs
        elif resource == "lors":
            if len(parts) == 1:
                primary_version_key = "lors:list"
                if query_string:
                    q_hash = hashlib.md5(query_string.encode()).hexdigest()[:8]
                    filename = f"list_{q_hash}.json"
                else:
                    filename = "list_all.json"
                tags.append("lors:list")
            elif len(parts) == 2:
                intern_id = _sanitize_filename(parts[1])
                primary_version_key = f"lor:{intern_id}"
                filename = f"lor_{intern_id}.json"
                tags.extend([f"lor:{intern_id}", f"intern:{intern_id}"])
            elif len(parts) >= 3 and parts[2] == "download":
                intern_id = _sanitize_filename(parts[1])
                primary_version_key = f"lor:{intern_id}"
                filename = f"download_{intern_id}.pdf"
                tags.append(f"lor:{intern_id}")
            elif len(parts) >= 3 and parts[2] == "image":
                intern_id = _sanitize_filename(parts[1])
                primary_version_key = f"lor:{intern_id}"
                filename = f"image_{intern_id}.png"
                tags.append(f"lor:{intern_id}")
            else:
                tail = "_".join(_sanitize_filename(p) for p in parts[1:])
                filename = f"item_{tail}.json"

        # 4. Documents
        elif resource == "documents":
            if len(parts) == 1:
                primary_version_key = "documents:list"
                if query_string:
                    q_hash = hashlib.md5(query_string.encode()).hexdigest()[:8]
                    filename = f"list_{q_hash}.json"
                else:
                    filename = "list_all.json"
                tags.append("documents:list")
            elif len(parts) >= 3 and parts[1] == "intern":
                intern_id = _sanitize_filename(parts[2])
                primary_version_key = f"intern:{intern_id}"
                filename = f"docs_intern_{intern_id}.json"
                tags.extend([f"intern:{intern_id}", "documents"])
            elif len(parts) == 2:
                doc_id = _sanitize_filename(parts[1])
                primary_version_key = f"document:{doc_id}"
                filename = f"doc_{doc_id}.json"
                tags.append(f"document:{doc_id}")
            else:
                tail = "_".join(_sanitize_filename(p) for p in parts[1:])
                filename = f"item_{tail}.json"

        # 5. Verification
        elif resource == "verification":
            tail = "_".join(_sanitize_filename(p) for p in parts[1:])
            primary_version_key = f"verification:{tail}" if tail else "verification"
            filename = f"verify_{tail}.json" if tail else "verify_root.json"
            tags.extend(["verification", f"verify:{tail}"])

        # 6. Dashboard
        elif resource == "dashboard":
            metric_type = _sanitize_filename(parts[1]) if len(parts) > 1 else "metrics"
            primary_version_key = "dashboard"
            filename = f"{metric_type}.json"
            tags.append("dashboard")

        # 7. Onboarding
        elif resource == "onboarding":
            if len(parts) == 1:
                primary_version_key = "onboarding:list"
                if query_string:
                    q_hash = hashlib.md5(query_string.encode()).hexdigest()[:8]
                    filename = f"list_{q_hash}.json"
                else:
                    filename = "list_all.json"
                tags.append("onboarding:list")
            elif len(parts) >= 2 and parts[1] == "stats":
                primary_version_key = "onboarding:stats"
                filename = "stats.json"
                tags.extend(["onboarding:stats", "onboarding:list"])
            elif len(parts) == 2:
                sub_id = _sanitize_filename(parts[1])
                primary_version_key = f"onboarding:{sub_id}"
                filename = f"submission_{sub_id}.json"
                tags.append(f"onboarding:{sub_id}")
            else:
                tail = "_".join(_sanitize_filename(p) for p in parts[1:])
                primary_version_key = f"onboarding:{tail}" if tail else "onboarding:list"
                filename = f"item_{tail}.json"

        # Fallback general
        else:
            tail = "_".join(_sanitize_filename(p) for p in parts[1:])
            primary_version_key = resource
            filename = f"{resource}_{tail}.json" if tail else f"{resource}.json"

        return subfolder, filename, primary_version_key, tags

    def get(self, request: Request) -> Optional[Tuple[bytes, str, Dict[str, Any]]]:
        """
        Retrieves cached data if available, not expired (< 10 days),
        AND matching the current backend version token.
        """
        if not self.enabled or request.method != "GET":
            return None

        path = request.url.path
        query = str(request.url.query)

        # Do not cache auth, health, live options search, or interactive public submission forms
        if any(
            path.startswith(p)
            for p in [
                "/api/v1/auth",
                "/health",
                "/docs",
                "/openapi.json",
                "/api/v1/interns/options",
                "/api/v1/interns/public-submission",
                "/api/v1/onboarding/submit",
            ]
        ):
            return None

        subfolder, filename, version_key, _ = self._resolve_resource_and_filename(
            path, query
        )
        target_file = self.base_dir / subfolder / filename

        with self._lock:
            if not target_file.exists():
                self.misses += 1
                return None

            try:
                # 1. Check current backend version token
                current_server_version = version_manager.get_version(version_key)

                # 2. Binary files (PDF/PNG)
                if filename.endswith((".pdf", ".png", ".jpg", ".jpeg")):
                    meta_file = target_file.with_name(f"{filename}.meta.json")
                    if not meta_file.exists():
                        self.misses += 1
                        return None

                    with open(meta_file, "r", encoding="utf-8") as mf:
                        meta = json.load(mf)

                    # A. 10-day expiration check
                    if time.time() > meta.get("expires_at_timestamp", 0):
                        logger.info(f"[Cache Expired (10 days)]: {target_file}")
                        target_file.unlink(missing_ok=True)
                        meta_file.unlink(missing_ok=True)
                        self.evictions += 1
                        self.misses += 1
                        return None

                    # B. Version token validation check (Background mutation detection)
                    cached_version = meta.get("version_token")
                    if cached_version and cached_version != current_server_version:
                        logger.info(
                            f"[Stale Version Evicted]: Cached {cached_version} != DB {current_server_version} for {target_file}"
                        )
                        target_file.unlink(missing_ok=True)
                        meta_file.unlink(missing_ok=True)
                        self.version_mismatches += 1
                        self.misses += 1
                        return None

                    with open(target_file, "rb") as bf:
                        binary_data = bf.read()

                    self.hits += 1
                    media_type = meta.get("media_type", "application/octet-stream")
                    return binary_data, media_type, meta

                # 3. JSON files
                with open(target_file, "r", encoding="utf-8") as jf:
                    envelope = json.load(jf)

                meta = envelope.get("_cache_meta", {})
                expires_at = meta.get("expires_at_timestamp", 0)

                # A. 10-day expiration check
                if time.time() > expires_at:
                    logger.info(f"[Cache Expired (10 days)]: {target_file}")
                    target_file.unlink(missing_ok=True)
                    self.evictions += 1
                    self.misses += 1
                    return None

                # B. Version token validation check (Background mutation detection)
                cached_version = meta.get("version_token")
                if cached_version and cached_version != current_server_version:
                    logger.info(
                        f"[Stale Version Evicted]: Cached {cached_version} != DB {current_server_version} for {target_file}"
                    )
                    target_file.unlink(missing_ok=True)
                    self.version_mismatches += 1
                    self.misses += 1
                    return None

                self.hits += 1
                data_payload = envelope.get("data")
                json_bytes = json.dumps(data_payload, default=str).encode("utf-8")
                return json_bytes, "application/json", meta

            except Exception as e:
                logger.warning(f"Error reading cache file {target_file}: {e}")
                self.misses += 1
                return None

    def set(
        self,
        request: Request,
        content: bytes,
        media_type: str = "application/json",
        status_code: int = 200,
        ttl_seconds: Optional[int] = None,
    ) -> None:
        """
        Stores response content atomically into documents/certificate_validation_portal_user_files,
        tagged with the current backend version token.
        """
        if not self.enabled or request.method != "GET" or status_code != 200:
            return

        path = request.url.path
        query = str(request.url.query)

        if any(
            path.startswith(p)
            for p in [
                "/api/v1/auth",
                "/health",
                "/docs",
                "/openapi.json",
                "/api/v1/interns/options",
                "/api/v1/interns/public-submission",
                "/api/v1/onboarding/submit",
            ]
        ):
            return

        ttl = ttl_seconds or self.ttl_seconds
        now_ts = time.time()
        expires_ts = now_ts + ttl

        now_iso = datetime.fromtimestamp(now_ts, timezone.utc).isoformat()
        expires_iso = datetime.fromtimestamp(expires_ts, timezone.utc).isoformat()

        subfolder, filename, version_key, tags = (
            self._resolve_resource_and_filename(path, query)
        )
        current_version_token = version_manager.get_version(version_key)

        target_dir = self.base_dir / subfolder
        target_dir.mkdir(parents=True, exist_ok=True)
        target_file = target_dir / filename

        meta = {
            "path": path,
            "query": query,
            "cached_at": now_iso,
            "expires_at": expires_iso,
            "cached_at_timestamp": now_ts,
            "expires_at_timestamp": expires_ts,
            "ttl_days": round(ttl / 86400, 1),
            "version_token": current_version_token,
            "version_key": version_key,
            "media_type": media_type,
            "file": str(target_file.relative_to(self.base_dir)),
            "tags": tags,
        }

        with self._lock:
            try:
                tmp_filename = f"{filename}.tmp_{int(now_ts * 1000)}"
                tmp_file = target_dir / tmp_filename

                if filename.endswith((".pdf", ".png", ".jpg", ".jpeg")):
                    with open(tmp_file, "wb") as bf:
                        bf.write(content)
                    os.replace(tmp_file, target_file)

                    meta_file = target_dir / f"{filename}.meta.json"
                    tmp_meta = target_dir / f"{filename}.meta.tmp_{int(now_ts * 1000)}"
                    with open(tmp_meta, "w", encoding="utf-8") as mf:
                        json.dump(meta, mf, indent=2)
                    os.replace(tmp_meta, meta_file)
                else:
                    try:
                        parsed_data = json.loads(content.decode("utf-8"))
                    except Exception:
                        parsed_data = content.decode("utf-8", errors="replace")

                    envelope = {
                        "_cache_meta": meta,
                        "data": parsed_data,
                    }

                    with open(tmp_file, "w", encoding="utf-8") as jf:
                        json.dump(envelope, jf, indent=2, default=str)
                    os.replace(tmp_file, target_file)

                logger.info(
                    f"[Cache Stored (10 days, token={current_version_token})]: {target_file}"
                )
            except Exception as e:
                logger.warning(f"Failed to write cache for {path}: {e}")

    def invalidate_for_mutation(self, request: Request, status_code: int) -> int:
        """
        Triggered when any update query happens (POST, PUT, PATCH, DELETE).
        Bumps the version token in the database and purges offline files.
        """
        if not self.enabled or request.method not in (
            "POST",
            "PUT",
            "PATCH",
            "DELETE",
        ):
            return 0

        if status_code >= 400:
            return 0

        path = request.url.path
        parts = path.strip("/").split("/")
        if len(parts) >= 2 and parts[0] == "api" and parts[1] == "v1":
            parts = parts[2:]
        elif len(parts) >= 1 and parts[0] == "api":
            parts = parts[1:]

        if not parts:
            return 0

        resource = parts[0].lower()
        entity_id = None
        for p in parts[1:]:
            if p.isdigit():
                entity_id = p
                break

        count = 0
        with self._lock:
            # 1. Interns mutation
            if resource == "interns":
                version_manager.bump_version("interns:list")
                version_manager.bump_version("dashboard")
                version_manager.bump_version("verification")
                count += self._purge_files("interns", prefix="list_")
                count += self._purge_files("dashboard")
                count += self._purge_files("verification")

                # Public submission route: /api/v1/interns/public-submission/{ref:path}
                if "public-submission" in parts:
                    count += self._purge_files("interns")
                elif entity_id:
                    version_manager.bump_version(f"intern:{entity_id}")
                    version_manager.bump_version(f"lor:{entity_id}")
                    version_manager.bump_version(f"certificate:{entity_id}")
                    count += self._purge_files("interns", contains=f"_{entity_id}.")
                    count += self._purge_files("lors", contains=f"_{entity_id}.")
                    count += self._purge_files("certificates", contains=f"_{entity_id}.")
                    count += self._purge_files("verification", contains=f"_{entity_id}.")
                else:
                    count += self._purge_files("lors", prefix="list_")
                    count += self._purge_files("certificates", prefix="list_")

            # 2. Certificates mutation
            elif resource == "certificates":
                version_manager.bump_version("certificates:list")
                version_manager.bump_version("interns:list")
                version_manager.bump_version("dashboard")
                version_manager.bump_version("verification")
                count += self._purge_files("certificates", prefix="list_")
                count += self._purge_files("interns", prefix="list_")
                count += self._purge_files("dashboard")
                count += self._purge_files("verification")
                if entity_id:
                    version_manager.bump_version(f"certificate:{entity_id}")
                    count += self._purge_files(
                        "certificates", contains=f"_{entity_id}."
                    )
                if "number" in parts:
                    try:
                        num_idx = parts.index("number") + 1
                        if num_idx < len(parts):
                            c_num = _sanitize_filename(parts[num_idx])
                            version_manager.bump_version(f"certificate:{c_num}")
                            count += self._purge_files("certificates", contains=c_num)
                    except Exception:
                        pass
                if "intern" in parts:
                    try:
                        int_idx = parts.index("intern") + 1
                        if int_idx < len(parts):
                            i_id = parts[int_idx]
                            version_manager.bump_version(f"intern:{i_id}")
                            count += self._purge_files("interns", contains=f"_{i_id}.")
                    except Exception:
                        pass

            # 3. LORs mutation
            elif resource == "lors":
                version_manager.bump_version("lors:list")
                version_manager.bump_version("interns:list")
                version_manager.bump_version("dashboard")
                version_manager.bump_version("verification")
                count += self._purge_files("lors", prefix="list_")
                count += self._purge_files("interns", prefix="list_")
                count += self._purge_files("dashboard")
                count += self._purge_files("verification")
                if entity_id:
                    version_manager.bump_version(f"lor:{entity_id}")
                    version_manager.bump_version(f"intern:{entity_id}")
                    count += self._purge_files("lors", contains=f"_{entity_id}.")
                    count += self._purge_files("interns", contains=f"_{entity_id}.")

            # 4. Documents mutation
            elif resource == "documents":
                version_manager.bump_version("documents:list")
                version_manager.bump_version("interns:list")
                version_manager.bump_version("dashboard")
                version_manager.bump_version("verification")
                count += self._purge_files("documents")
                count += self._purge_files("interns", prefix="list_")
                count += self._purge_files("dashboard")
                count += self._purge_files("verification")
                if entity_id:
                    version_manager.bump_version(f"document:{entity_id}")
                if "intern" in parts:
                    try:
                        int_idx = parts.index("intern") + 1
                        if int_idx < len(parts):
                            i_id = parts[int_idx]
                            version_manager.bump_version(f"intern:{i_id}")
                            count += self._purge_files("interns", contains=f"_{i_id}.")
                    except Exception:
                        pass

            # 5. Verification mutation
            elif resource == "verification":
                version_manager.bump_version("verification")
                version_manager.bump_version("interns:list")
                version_manager.bump_version("dashboard")
                count += self._purge_files("verification")
                count += self._purge_files("interns", prefix="list_")
                count += self._purge_files("dashboard")
                if "intern" in parts:
                    try:
                        int_idx = parts.index("intern") + 1
                        if int_idx < len(parts):
                            i_id = parts[int_idx]
                            version_manager.bump_version(f"intern:{i_id}")
                            count += self._purge_files("interns", contains=f"_{i_id}.")
                    except Exception:
                        pass
                elif entity_id:
                    version_manager.bump_version(f"intern:{entity_id}")
                    count += self._purge_files("interns", contains=f"_{entity_id}.")

            # 6. Onboarding mutation
            elif resource == "onboarding":
                version_manager.bump_version("onboarding:list")
                version_manager.bump_version("onboarding:stats")
                version_manager.bump_version("dashboard")
                count += self._purge_files("onboarding")
                count += self._purge_files("dashboard")
                if "onboard" in parts:
                    version_manager.bump_version("interns:list")
                    count += self._purge_files("interns", prefix="list_")

            # 7. General fallback
            else:
                version_manager.bump_version(resource)
                version_manager.bump_version("interns:list")
                version_manager.bump_version("dashboard")
                count += self._purge_files(resource)
                count += self._purge_files("interns", prefix="list_")
                count += self._purge_files("dashboard")

        if count > 0:
            logger.info(
                f"[Cache Invalidation on {request.method} {path}]: Purged {count} cached files."
            )
        return count

    def _purge_files(
        self,
        folder_name: str,
        prefix: Optional[str] = None,
        contains: Optional[str] = None,
    ) -> int:
        """Purges files in a subfolder matching prefix or containment filter."""
        folder = self.base_dir / folder_name
        if not folder.exists():
            return 0

        purged = 0
        try:
            for item in folder.iterdir():
                if item.is_file():
                    name = item.name
                    if prefix and not name.startswith(prefix):
                        continue
                    if contains and contains not in name:
                        continue
                    try:
                        item.unlink(missing_ok=True)
                        purged += 1
                        self.evictions += 1
                    except Exception as err:
                        logger.warning(f"Could not delete cache file {item}: {err}")
        except Exception as e:
            logger.warning(f"Error purging folder {folder}: {e}")

        return purged

    def cleanup_expired(self) -> int:
        """
        Scans all cache directories and removes files whose 10-day expiry has passed.
        """
        now = time.time()
        purged = 0
        with self._lock:
            for root, _, files in os.walk(self.base_dir):
                for f in files:
                    file_path = Path(root) / f
                    if f.endswith(".json") and not f.endswith(".meta.json"):
                        try:
                            with open(file_path, "r", encoding="utf-8") as jf:
                                env = json.load(jf)
                            exp = env.get("_cache_meta", {}).get(
                                "expires_at_timestamp", 0
                            )
                            if exp and now > exp:
                                file_path.unlink(missing_ok=True)
                                purged += 1
                                self.evictions += 1
                        except Exception:
                            pass
                    elif f.endswith(".meta.json"):
                        try:
                            with open(file_path, "r", encoding="utf-8") as mf:
                                meta = json.load(mf)
                            exp = meta.get("expires_at_timestamp", 0)
                            if exp and now > exp:
                                target_bin = file_path.with_name(f[:-10])
                                target_bin.unlink(missing_ok=True)
                                file_path.unlink(missing_ok=True)
                                purged += 1
                                self.evictions += 1
                        except Exception:
                            pass

        if purged > 0:
            logger.info(
                f"[Cache Cleanup]: Removed {purged} expired cache files (> 10 days)."
            )
        return purged

    def clear_all(self) -> int:
        """Completely flushes the entire offline cache directory."""
        cleared = 0
        with self._lock:
            for root, _, files in os.walk(self.base_dir):
                for f in files:
                    try:
                        (Path(root) / f).unlink(missing_ok=True)
                        cleared += 1
                    except Exception:
                        pass
        self._ensure_directories()
        logger.info(f"[Cache Flushed]: Cleared {cleared} files from {self.base_dir}")
        return cleared

    def get_stats(self) -> Dict[str, Any]:
        """Returns diagnostic statistics for the cache system."""
        total_files = 0
        total_size_bytes = 0
        categories: Dict[str, int] = {}

        for folder in self.base_dir.iterdir():
            if folder.is_dir():
                f_count = 0
                for item in folder.iterdir():
                    if item.is_file():
                        f_count += 1
                        total_files += 1
                        total_size_bytes += item.stat().st_size
                categories[folder.name] = f_count

        return {
            "status": "active" if self.enabled else "disabled",
            "cache_directory": str(self.base_dir),
            "ttl_days": settings.CACHE_TTL_DAYS,
            "total_cached_files": total_files,
            "total_size_kb": round(total_size_bytes / 1024, 2),
            "hits": self.hits,
            "misses": self.misses,
            "evictions": self.evictions,
            "version_mismatches": self.version_mismatches,
            "folders": categories,
        }


# Global Singleton Cache Manager Instance
cache_manager = ProductionCacheManager()


def setup_sqlalchemy_cache_listeners():
    """
    Registers SQLAlchemy event hooks on Intern, Certificate, and LOR.
    Whenever any record is created, modified, or deleted in the database
    (from public submissions, another session, background job, or direct commit),
    the version token is immediately bumped and offline cache is invalidated.
    """
    try:
        from sqlalchemy import event
        from app.models.intern import Intern
        from app.models.certificate import Certificate
        from app.models.lor import LOR
        from app.models.document import Document

        @event.listens_for(Intern, "after_insert")
        @event.listens_for(Intern, "after_update")
        @event.listens_for(Intern, "after_delete")
        def on_intern_change(mapper, connection, target):
            try:
                target_id = getattr(target, "id", None)
                target_code = getattr(target, "intern_id", None)
                target_email = getattr(target, "email", None)

                extra = [target_code, target_email]
                version_manager.bump_entity("intern", target_id, additional_keys=extra)
                version_manager.bump_version("interns:list")
                version_manager.bump_version("dashboard")
                version_manager.bump_version("verification")
                if target_id:
                    cache_manager._purge_files("interns", contains=f"_{target_id}.")
                    cache_manager._purge_files("lors", contains=f"_{target_id}.")
                    cache_manager._purge_files("certificates", contains=f"_{target_id}.")
                    cache_manager._purge_files("verification", contains=f"_{target_id}.")
                cache_manager._purge_files("interns", prefix="list_")
                cache_manager._purge_files("dashboard")
                cache_manager._purge_files("verification")
            except Exception as e:
                logger.warning(f"SQLAlchemy event error on Intern: {e}")

        @event.listens_for(Certificate, "after_insert")
        @event.listens_for(Certificate, "after_update")
        @event.listens_for(Certificate, "after_delete")
        def on_certificate_change(mapper, connection, target):
            try:
                target_id = getattr(target, "id", None)
                target_num = getattr(target, "certificate_number", None)
                target_intern = getattr(target, "intern_id", None)

                extra = [target_num]
                if target_intern:
                    extra.extend([f"intern:{target_intern}", "interns:list"])
                version_manager.bump_entity("certificate", target_id, additional_keys=extra)
                version_manager.bump_version("certificates:list")
                version_manager.bump_version("interns:list")
                version_manager.bump_version("dashboard")
                version_manager.bump_version("verification")
                if target_id:
                    cache_manager._purge_files("certificates", contains=f"_{target_id}.")
                if target_num:
                    cache_manager._purge_files("certificates", contains=str(target_num))
                if target_intern:
                    version_manager.bump_version(f"intern:{target_intern}")
                    cache_manager._purge_files("interns", contains=f"_{target_intern}.")
                    cache_manager._purge_files("verification", contains=f"_{target_intern}.")
                cache_manager._purge_files("certificates", prefix="list_")
                cache_manager._purge_files("interns", prefix="list_")
                cache_manager._purge_files("dashboard")
                cache_manager._purge_files("verification")
            except Exception as e:
                logger.warning(f"SQLAlchemy event error on Certificate: {e}")

        @event.listens_for(LOR, "after_insert")
        @event.listens_for(LOR, "after_update")
        @event.listens_for(LOR, "after_delete")
        def on_lor_change(mapper, connection, target):
            try:
                target_id = getattr(target, "id", None)
                target_intern = getattr(target, "intern_id", None)
                target_ref = getattr(target, "reference_number", None)

                extra = [target_ref]
                if target_intern:
                    extra.extend([f"intern:{target_intern}", "interns:list"])
                version_manager.bump_entity("lor", target_id, additional_keys=extra)
                version_manager.bump_version("lors:list")
                version_manager.bump_version("interns:list")
                version_manager.bump_version("dashboard")
                version_manager.bump_version("verification")
                if target_id:
                    cache_manager._purge_files("lors", contains=f"_{target_id}.")
                if target_intern:
                    version_manager.bump_version(f"intern:{target_intern}")
                    cache_manager._purge_files("lors", contains=f"_{target_intern}.")
                    cache_manager._purge_files("interns", contains=f"_{target_intern}.")
                    cache_manager._purge_files("verification", contains=f"_{target_intern}.")
                cache_manager._purge_files("lors", prefix="list_")
                cache_manager._purge_files("interns", prefix="list_")
                cache_manager._purge_files("dashboard")
                cache_manager._purge_files("verification")
            except Exception as e:
                logger.warning(f"SQLAlchemy event error on LOR: {e}")

        @event.listens_for(Document, "after_insert")
        @event.listens_for(Document, "after_update")
        @event.listens_for(Document, "after_delete")
        def on_document_change(mapper, connection, target):
            try:
                target_id = getattr(target, "id", None)
                target_intern = getattr(target, "intern_id", None)
                extra = [f"intern:{target_intern}", "interns:list"] if target_intern else ["interns:list"]
                version_manager.bump_entity("document", target_id, additional_keys=extra)
                version_manager.bump_version("documents:list")
                version_manager.bump_version("interns:list")
                version_manager.bump_version("dashboard")
                version_manager.bump_version("verification")
                if target_intern:
                    version_manager.bump_version(f"intern:{target_intern}")
                    cache_manager._purge_files("documents", contains=f"_{target_intern}.")
                    cache_manager._purge_files("interns", contains=f"_{target_intern}.")
                    cache_manager._purge_files("verification", contains=f"_{target_intern}.")
                cache_manager._purge_files("documents", prefix="list_")
                cache_manager._purge_files("interns", prefix="list_")
                cache_manager._purge_files("dashboard")
                cache_manager._purge_files("verification")
            except Exception as e:
                logger.warning(f"SQLAlchemy event error on Document: {e}")

        try:
            from app.models.onboarding import OnboardingSubmission

            @event.listens_for(OnboardingSubmission, "after_insert")
            @event.listens_for(OnboardingSubmission, "after_update")
            @event.listens_for(OnboardingSubmission, "after_delete")
            def on_onboarding_change(mapper, connection, target):
                try:
                    target_id = getattr(target, "id", None)
                    version_manager.bump_version("onboarding:list")
                    version_manager.bump_version("onboarding:stats")
                    version_manager.bump_version("dashboard")
                    if target_id:
                        version_manager.bump_version(f"onboarding:{target_id}")
                    cache_manager._purge_files("onboarding")
                    cache_manager._purge_files("dashboard")
                except Exception as e:
                    logger.warning(f"SQLAlchemy event error on OnboardingSubmission: {e}")
        except Exception as e:
            logger.warning(f"Failed to attach OnboardingSubmission listener: {e}")

        logger.info("SQLAlchemy cache event listeners successfully attached.")
    except Exception as e:
        logger.warning(f"Failed to attach SQLAlchemy cache listeners: {e}")


class CacheMiddleware(BaseHTTPMiddleware):
    """
    FastAPI HTTP Middleware that automatically serves all cacheable GET operations
    from documents/certificate_validation_portal_user_files, validates version tokens,
    and invalidates offline data upon any database updates.
    """

    async def dispatch(self, request: Request, call_next):
        if not cache_manager.enabled:
            return await call_next(request)

        method = request.method
        path = request.url.path

        # -------------------------------------------------------------
        # 1. GET Operation: Attempt to serve from local offline cache
        # -------------------------------------------------------------
        if method == "GET":
            # For secured endpoints, perform lightweight token validation first
            auth_header = request.headers.get("Authorization")
            if auth_header and auth_header.startswith("Bearer "):
                token = auth_header.split(" ", 1)[1]
                try:
                    from app.core.security import decode_token

                    decode_token(token, expected_type="access")
                except Exception:
                    # Token invalid or expired -> let FastAPI auth handle rejection
                    return await call_next(request)

            cached = cache_manager.get(request)
            if cached is not None:
                content_bytes, media_type, meta = cached
                version_token = meta.get("version_token", "")

                # Conditional ETag check (If-None-Match)
                if_none_match = request.headers.get("if-none-match")
                if if_none_match and version_token and (
                    if_none_match == f'"{version_token}"' or if_none_match == version_token
                ):
                    return Response(status_code=304, headers={"ETag": f'"{version_token}"'})

                headers = {
                    "X-Cache": "HIT",
                    "X-Cache-Path": meta.get("file", ""),
                    "X-Cache-Expires": meta.get("expires_at", ""),
                    "X-Version-ID": version_token,
                    "ETag": f'"{version_token}"',
                }
                if media_type == "application/pdf":
                    headers["Content-Disposition"] = (
                        'inline; filename="cached_document.pdf"'
                    )
                return Response(
                    content=content_bytes,
                    media_type=media_type,
                    status_code=200,
                    headers=headers,
                )

            # Cache Miss or Stale Version Evicted -> Execute DB call via route handler
            response = await call_next(request)

            if response.status_code == 200:
                response_body = [chunk async for chunk in response.body_iterator]
                full_content = b"".join(response_body)

                media_type = response.media_type or "application/json"
                cache_manager.set(
                    request=request,
                    content=full_content,
                    media_type=media_type,
                    status_code=response.status_code,
                )

                subfolder, filename, version_key, _ = (
                    cache_manager._resolve_resource_and_filename(
                        path, str(request.url.query)
                    )
                )
                current_ver = version_manager.get_version(version_key)

                new_headers = dict(response.headers)
                new_headers["X-Cache"] = "MISS"
                new_headers["X-Version-ID"] = current_ver
                new_headers["ETag"] = f'"{current_ver}"'
                new_headers.pop("content-length", None)

                return Response(
                    content=full_content,
                    status_code=response.status_code,
                    headers=new_headers,
                    media_type=media_type,
                )

            return response

        # -------------------------------------------------------------
        # 2. Mutation Operations (POST, PUT, PATCH, DELETE):
        #    Execute DB query directly, then erase offline cached data & bump version
        # -------------------------------------------------------------
        response = await call_next(request)

        if response.status_code < 400:
            cache_manager.invalidate_for_mutation(request, response.status_code)

        return response
