"""
Store in-memory isolato per sessione per la Modalità Demo (`JUNTO_DEMO_MODE=1`).

- Carica una volta da disco `demo_data/snapshot.json` (o `.json.gz`), mantenendo in
  memoria condivisa gli embedding in sola lettura degli annunci per risparmiare RAM.
- Ogni sessione browser riceve una propria istanza `DemoStore` dentro `st.session_state`,
  con date idratate a runtime rispetto a `now(UTC)` così tutti gli annunci superano
  sempre i filtri di freschezza (`ranking/freshness.py`) senza disabilitarli.
- Scoring cosine similarity e aggiornamento Rocchio girano realmente in `numpy`.
"""
from __future__ import annotations

import copy
from datetime import date, datetime, timedelta, timezone
import gzip
import json
import logging
from pathlib import Path
import random
from typing import Any

import numpy as np

from app_config import load_settings
from ranking.filters import matches_filters, normalize as normalize_filters
from ranking.freshness import is_job_fresh

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SNAPSHOT_PATH = ROOT / "demo_data" / "snapshot.json"
DEMO_STORE_KEY = "_junto_demo_store"

_SNAPSHOT_CACHE: dict[tuple[str, float], dict] = {}


def resolve_snapshot_path(path: Path | str | None = None) -> Path:
    if path is not None:
        return Path(path)
    if DEFAULT_SNAPSHOT_PATH.exists():
        return DEFAULT_SNAPSHOT_PATH
    gz_path = DEFAULT_SNAPSHOT_PATH.with_suffix(".json.gz")
    if gz_path.exists():
        return gz_path
    return DEFAULT_SNAPSHOT_PATH


def load_snapshot_raw(path: Path | str | None = None) -> dict:
    """Carica e mette in cache lo snapshot demo da disco con embedding `numpy` read-only."""
    target = resolve_snapshot_path(path)
    if not target.exists():
        raise FileNotFoundError(
            f"Snapshot demo non trovato in {target}. Esegui `python tools/export_demo_data.py`."
        )
    mtime = target.stat().st_mtime
    cache_key = (str(target.resolve()), mtime)
    if cache_key in _SNAPSHOT_CACHE:
        return _SNAPSHOT_CACHE[cache_key]

    if target.suffix == ".gz":
        with gzip.open(target, "rt", encoding="utf-8") as f:
            data = json.load(f)
    else:
        with open(target, encoding="utf-8") as f:
            data = json.load(f)

    # Pre-converte gli embedding degli annunci in array numpy immutabili (condivisi tra sessioni)
    for job in data.get("jobs", []):
        emb = job.get("embedding")
        if emb is not None and not isinstance(emb, np.ndarray):
            arr = np.asarray(emb, dtype=np.float32)
            arr.flags.writeable = False
            job["embedding"] = arr

    _SNAPSHOT_CACHE.clear()
    _SNAPSHOT_CACHE[cache_key] = data
    return data


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    a64 = np.asarray(a, dtype=np.float64)
    b64 = np.asarray(b, dtype=np.float64)
    denom = float(np.linalg.norm(a64) * np.linalg.norm(b64))
    return float(np.dot(a64, b64) / denom) if denom > 0 else 0.0


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class DemoStore:
    """Archivio in-memory isolato per una singola sessione demo."""

    def __init__(self, snapshot_data: dict, *, now_utc: datetime | None = None) -> None:
        self._fixed_now = now_utc.replace(tzinfo=None) if now_utc is not None else None
        ref_now = self.now()
        ref_today = ref_now.date()

        self.metadata: dict = copy.deepcopy(snapshot_data.get("metadata", {}))
        self.jobs: dict[int, dict] = {}
        self.profiles: dict[int, dict] = {}
        self.profile_jobs: dict[int, dict[int, dict]] = {}
        self.feedback: dict[tuple[int, int], dict] = {}
        self.ranking_sessions: list[dict] = []
        self._next_profile_id = 1
        self._next_session_id = 1

        # 1. Idrata gli annunci con date relative a oggi (UTC)
        for raw_job in snapshot_data.get("jobs", []):
            jid = int(raw_job["id"])
            posted_ago = int(raw_job.get("posted_days_ago", 3))
            last_seen_ago = int(raw_job.get("last_seen_days_ago", 0))
            enriched_ago = int(raw_job.get("enriched_days_ago", 0))

            emb = raw_job.get("embedding")
            if emb is not None and not isinstance(emb, np.ndarray):
                emb = np.asarray(emb, dtype=np.float32)
                emb.flags.writeable = False

            self.jobs[jid] = {
                "id": jid,
                "source": raw_job.get("source") or "linkedin",
                "external_id": raw_job.get("external_id") or f"demo_job_{jid}",
                "title": raw_job.get("title") or "",
                "company": raw_job.get("company") or "",
                "location": raw_job.get("location") or "",
                "is_remote": raw_job.get("is_remote"),
                "job_type": raw_job.get("job_type"),
                "salary_min": raw_job.get("salary_min"),
                "salary_max": raw_job.get("salary_max"),
                "salary_currency": raw_job.get("salary_currency"),
                "description": raw_job.get("description") or "",
                "url": raw_job.get("url") or "",
                "date_posted": ref_today - timedelta(days=posted_ago),
                "scraped_at": ref_now - timedelta(days=posted_ago),
                "last_seen_at": ref_now - timedelta(days=last_seen_ago),
                "enriched_at": ref_now - timedelta(days=enriched_ago),
                "embedding": emb,
                "metadata": copy.deepcopy(raw_job.get("metadata") or {}),
                "heuristic_tags": copy.deepcopy(raw_job.get("heuristic_tags") or {}),
                "enriched_keypoints": list(raw_job.get("enriched_keypoints") or []),
                "sector": raw_job.get("sector") or "",
            }

        # 2. Idrata i profili demo pre-popolati, i loro annunci, voti e sessioni
        for raw_prof in snapshot_data.get("profiles", []):
            pid = int(raw_prof["id"])
            self._next_profile_id = max(self._next_profile_id, pid + 1)
            created_ago = int(raw_prof.get("created_days_ago", 10))
            updated_ago = int(raw_prof.get("updated_days_ago", 1))
            emb = np.asarray(raw_prof.get("profile_embedding") or [], dtype=np.float64)

            self.profiles[pid] = {
                "id": pid,
                "name": raw_prof.get("name") or f"Profilo {pid}",
                "onboarding_answers": copy.deepcopy(raw_prof.get("onboarding_answers") or {}),
                "profile_text": raw_prof.get("profile_text") or "",
                "profile_embedding": emb,
                "model_phase": "rocchio",
                "digest_filters": normalize_filters(raw_prof.get("digest_filters")),
                "created_at": ref_now - timedelta(days=created_ago),
                "updated_at": ref_now - timedelta(days=updated_ago),
                "last_active_at": ref_now - timedelta(hours=pid),
                "last_refreshed_at": ref_now - timedelta(hours=2),
            }

            pj_map: dict[int, dict] = {}
            for jid in raw_prof.get("initial_job_ids", []):
                jid_int = int(jid)
                job = self.jobs.get(jid_int)
                if job is not None:
                    pj_map[jid_int] = {
                        "found_at": job["scraped_at"],
                        "last_seen_at": job["last_seen_at"],
                    }
            self.profile_jobs[pid] = pj_map

            # Sessioni storiche
            session_id_by_day: dict[int, int] = {}
            for sess in raw_prof.get("sessions", []):
                day_ago = int(sess.get("session_days_ago", 1))
                sid = self._next_session_id
                self._next_session_id += 1
                session_id_by_day[day_ago] = sid
                self.ranking_sessions.append({
                    "id": sid,
                    "profile_id": pid,
                    "session_date": ref_today - timedelta(days=day_ago),
                    "model_phase": sess.get("model_phase") or "rocchio",
                    "jobs_shown": int(sess.get("jobs_shown", 10)),
                    "jobs_rated": int(sess.get("jobs_rated", 0)),
                    "profile_version": self.profiles[pid]["updated_at"],
                })

            # Feedback storici
            for idx, fb in enumerate(raw_prof.get("feedback", [])):
                jid = int(fb["job_id"])
                if jid not in self.jobs:
                    continue
                if jid not in self.profile_jobs[pid]:
                    job = self.jobs[jid]
                    self.profile_jobs[pid][jid] = {
                        "found_at": job["scraped_at"],
                        "last_seen_at": job["last_seen_at"],
                    }
                rated_ago = int(fb.get("rated_days_ago", 1))
                rated_at = ref_now - timedelta(days=rated_ago, minutes=idx * 7)
                self.feedback[(pid, jid)] = {
                    "job_id": jid,
                    "profile_id": pid,
                    "rating": fb.get("rating"),
                    "was_opened": bool(fb.get("was_opened", True)),
                    "was_bookmarked": bool(fb.get("was_bookmarked", False)),
                    "was_applied": bool(fb.get("was_applied", False)),
                    "was_skipped": bool(fb.get("was_skipped", False)),
                    "rated_at": rated_at,
                    "session_id": session_id_by_day.get(rated_ago),
                    "like_reason": fb.get("like_reason"),
                    "like_reason_embedding": None,
                    "dislike_reason": fb.get("dislike_reason"),
                    "dislike_reason_embedding": None,
                }

    @classmethod
    def from_snapshot(
        cls,
        path: Path | str | None = None,
        *,
        now_utc: datetime | None = None,
    ) -> "DemoStore":
        return cls(load_snapshot_raw(path), now_utc=now_utc)

    def now(self) -> datetime:
        return self._fixed_now if self._fixed_now is not None else _utc_now_naive()

    def today(self) -> date:
        return self.now().date()

    # ─── profili ─────────────────────────────────────────────────────────────

    def list_profile_records(self) -> list[dict]:
        return [self.profiles[pid] for pid in sorted(self.profiles)]

    def get_profile_record(self, profile_id: int) -> dict | None:
        return self.profiles.get(int(profile_id))

    def create_profile(
        self,
        name: str,
        answers: dict,
        profile_text: str,
        embedding,
        filters: dict | None = None,
        *,
        initial_batch_size: int = 36,
    ) -> int:
        now = self.now()
        pid = self._next_profile_id
        self._next_profile_id += 1
        vec = np.asarray(embedding, dtype=np.float64)
        norm_filters = normalize_filters(filters)

        self.profiles[pid] = {
            "id": pid,
            "name": name.strip() or f"Profilo {pid}",
            "onboarding_answers": copy.deepcopy(answers or {}),
            "profile_text": profile_text or "",
            "profile_embedding": vec,
            "model_phase": "rocchio",
            "digest_filters": norm_filters,
            "created_at": now,
            "updated_at": now,
            "last_active_at": now,
            "last_refreshed_at": now,
        }
        self.profile_jobs[pid] = {}

        # Associa subito un primo lotto coerente dallo snapshot così il Digest è pronto al volo,
        # lasciando comunque il resto del catalogo disponibile per "Cerca nuovi annunci".
        self.sample_new_jobs(pid, batch_size=initial_batch_size)
        return pid

    def update_name(self, profile_id: int, name: str) -> None:
        p = self.profiles.get(int(profile_id))
        if p is not None:
            p["name"] = name.strip() or "Nuovo profilo"
            p["updated_at"] = self.now()

    def update_filters(self, profile_id: int, filters: dict, *, search_again: bool = False) -> None:
        p = self.profiles.get(int(profile_id))
        if p is not None:
            p["digest_filters"] = normalize_filters(filters)
            p["updated_at"] = self.now()
            if search_again:
                p["last_refreshed_at"] = None

    def mark_stale(self, profile_id: int) -> None:
        p = self.profiles.get(int(profile_id))
        if p is not None:
            p["last_refreshed_at"] = None

    def update_answers(self, profile_id: int, answers: dict, profile_text: str, embedding) -> None:
        p = self.profiles.get(int(profile_id))
        if p is not None:
            p["onboarding_answers"] = copy.deepcopy(answers or {})
            p["profile_text"] = profile_text or ""
            p["profile_embedding"] = np.asarray(embedding, dtype=np.float64)
            p["updated_at"] = self.now()

    def update_profile_text(self, profile_id: int, profile_text: str) -> None:
        p = self.profiles.get(int(profile_id))
        if p is not None:
            p["profile_text"] = profile_text or ""
            p["updated_at"] = self.now()

    def delete_profile(self, profile_id: int) -> None:
        pid = int(profile_id)
        self.profiles.pop(pid, None)
        self.profile_jobs.pop(pid, None)
        for key in [k for k in self.feedback if k[0] == pid]:
            del self.feedback[key]
        self.ranking_sessions = [s for s in self.ranking_sessions if s["profile_id"] != pid]

    def touch_active(self, profile_id: int) -> None:
        p = self.profiles.get(int(profile_id))
        if p is not None:
            p["last_active_at"] = self.now()

    def set_model_phase(self, profile_id: int, phase: str) -> None:
        p = self.profiles.get(int(profile_id))
        if p is not None:
            # In demo resta attivo Rocchio (nessun checkpoint LightGBM)
            p["model_phase"] = "rocchio" if phase != "rocchio" else phase
            p["updated_at"] = self.now()

    def mark_refreshed(self, profile_id: int) -> None:
        p = self.profiles.get(int(profile_id))
        if p is not None:
            p["last_refreshed_at"] = self.now()

    def get_last_refreshed(self, profile_id: int):
        p = self.profiles.get(int(profile_id))
        return p["last_refreshed_at"] if p is not None else None

    def active_profiles(self, days: int) -> list[tuple]:
        cutoff = self.now() - timedelta(days=int(days))
        rows = [
            p for p in self.profiles.values()
            if p.get("last_active_at") is not None and p["last_active_at"] >= cutoff
        ]
        rows.sort(key=lambda p: p["last_active_at"], reverse=True)
        return [(p["id"], p["name"], p["profile_text"], p["onboarding_answers"]) for p in rows]

    # ─── candidati, scoring e Rocchio ────────────────────────────────────────

    def candidate_job_ids(self, profile_id: int, cfg: dict | None = None) -> list[int]:
        """
        Seleziona i job candidati per il profilo applicando realmente sia
        `ranking/freshness.py` sia `ranking/filters.py`, oltre al cooldown dei rimandati.
        """
        pid = int(profile_id)
        profile = self.profiles.get(pid)
        if profile is None:
            return []
        settings = cfg or load_settings()
        cooldown_days = int(settings.get("digest", {}).get("skip_cooldown_days", 7))
        now = self.now()
        today = now.date()
        cooldown_cutoff = now - timedelta(days=cooldown_days)
        filters = profile.get("digest_filters")

        candidates: list[int] = []
        for jid, pj in self.profile_jobs.get(pid, {}).items():
            job = self.jobs.get(jid)
            if job is None or job.get("embedding") is None:
                continue

            fb = self.feedback.get((pid, jid))
            if fb is not None:
                if fb.get("rating") is not None or fb.get("was_bookmarked"):
                    continue
                if fb.get("was_skipped"):
                    rated_at = fb.get("rated_at")
                    if rated_at is None or rated_at >= cooldown_cutoff:
                        continue
                else:
                    continue

            if not is_job_fresh(
                job,
                last_seen_at=pj.get("last_seen_at"),
                found_at=pj.get("found_at"),
                now_utc=now,
                cfg=settings,
            ):
                continue

            if not matches_filters(job, filters, today=today):
                continue

            candidates.append(jid)
        return candidates

    def get_scores_with_phase(self, profile_id: int, cfg: dict | None = None) -> tuple[dict[int, float], str]:
        pid = int(profile_id)
        profile = self.profiles.get(pid)
        if profile is None:
            return {}, "rocchio"
        prof_vec = profile.get("profile_embedding")
        if prof_vec is None or len(prof_vec) == 0:
            return {}, "rocchio"

        job_ids = self.candidate_job_ids(pid, cfg=cfg)
        scores: dict[int, float] = {}
        for jid in job_ids:
            emb = self.jobs[jid].get("embedding")
            if emb is not None:
                scores[jid] = _cosine(prof_vec, emb)
        return scores, "rocchio"

    def get_selector_meta(self, profile_id: int, job_ids: list[int]) -> tuple[dict, dict[int, dict]]:
        profile = self.profiles.get(int(profile_id))
        filters = normalize_filters(profile.get("digest_filters") if profile else None)
        meta: dict[int, dict] = {}
        for jid in job_ids:
            job = self.jobs.get(int(jid))
            if job is not None:
                meta[int(jid)] = {
                    "title": job.get("title"),
                    "location": job.get("location"),
                    "is_remote": job.get("is_remote"),
                }
        return filters, meta

    def update_profile_embedding(
        self,
        profile_id: int,
        *,
        alpha: float = 1.0,
        beta: float = 0.8,
        gamma: float = 0.5,
        delta: float = 0.8,
        epsilon: float = 0.5,
    ) -> np.ndarray:
        pid = int(profile_id)
        profile = self.profiles.get(pid)
        if profile is None or profile.get("profile_embedding") is None:
            raise ValueError(f"Nessun profile_embedding per profile_id={pid}")

        seed_vec = np.asarray(profile["profile_embedding"], dtype=np.float64)
        pos_vecs: list[np.ndarray] = []
        neg_vecs: list[np.ndarray] = []
        like_vecs: list[np.ndarray] = []
        dislike_vecs: list[np.ndarray] = []

        for (fb_pid, jid), fb in self.feedback.items():
            if fb_pid != pid:
                continue
            rating = fb.get("rating")
            job = self.jobs.get(jid)
            emb = job.get("embedding") if job else None
            if rating is not None and emb is not None:
                if rating >= 4:
                    pos_vecs.append(np.asarray(emb, dtype=np.float64))
                elif rating <= 2:
                    neg_vecs.append(np.asarray(emb, dtype=np.float64))
            if fb.get("like_reason_embedding") is not None:
                like_vecs.append(np.asarray(fb["like_reason_embedding"], dtype=np.float64))
            if fb.get("dislike_reason_embedding") is not None:
                dislike_vecs.append(np.asarray(fb["dislike_reason_embedding"], dtype=np.float64))

        new_vec = alpha * seed_vec
        if pos_vecs:
            new_vec = new_vec + beta * np.mean(pos_vecs, axis=0)
        if neg_vecs:
            new_vec = new_vec - gamma * np.mean(neg_vecs, axis=0)
        if like_vecs:
            new_vec = new_vec + delta * np.mean(like_vecs, axis=0)
        if dislike_vecs:
            new_vec = new_vec - epsilon * np.mean(dislike_vecs, axis=0)

        norm = float(np.linalg.norm(new_vec))
        if norm > 0:
            new_vec = new_vec / norm

        profile["profile_embedding"] = new_vec
        profile["updated_at"] = self.now()
        return new_vec

    # ─── campionamento nuovi annunci ("Cerca nuovi annunci" in demo) ─────────

    def sample_new_jobs(
        self,
        profile_id: int,
        *,
        batch_size: int = 20,
        cfg: dict | None = None,
        rng: random.Random | None = None,
    ) -> dict[str, int]:
        """
        Campiona dal bacino dello snapshot un nuovo lotto di annunci non ancora
        associati al profilo, rispettando freschezza e filtri attivi:
        ~80% più affini al vettore profilo aggiornato + ~20% varietà.
        """
        pid = int(profile_id)
        profile = self.profiles.get(pid)
        if profile is None:
            return {"added": 0, "remaining_catalog": 0, "total_catalog": len(self.jobs)}

        settings = cfg or load_settings()
        now = self.now()
        today = now.date()
        filters = profile.get("digest_filters")
        prof_vec = profile.get("profile_embedding")
        already = self.profile_jobs.setdefault(pid, {})

        eligible: list[tuple[int, float]] = []
        for jid, job in self.jobs.items():
            if jid in already:
                continue
            if job.get("embedding") is None:
                continue
            if not is_job_fresh(job, last_seen_at=now, found_at=now, now_utc=now, cfg=settings):
                continue
            if not matches_filters(job, filters, today=today):
                continue
            score = _cosine(prof_vec, job["embedding"]) if prof_vec is not None and len(prof_vec) > 0 else 0.0
            eligible.append((jid, score))

        if not eligible:
            return {"added": 0, "remaining_catalog": 0, "total_catalog": len(self.jobs)}

        eligible.sort(key=lambda x: x[1], reverse=True)
        take = min(batch_size, len(eligible))
        n_top = max(1, int(round(take * 0.8))) if take > 1 else take
        n_var = take - n_top

        picked_ids = [jid for jid, _ in eligible[:n_top]]
        tail = [jid for jid, _ in eligible[n_top:]]
        if n_var > 0 and tail:
            sampler = rng if rng is not None else random
            picked_ids.extend(sampler.sample(tail, min(n_var, len(tail))))

        for jid in picked_ids:
            already[jid] = {"found_at": now, "last_seen_at": now}

        profile["last_refreshed_at"] = now
        return {
            "added": len(picked_ids),
            "remaining_catalog": max(0, len(eligible) - len(picked_ids)),
            "total_catalog": len(self.jobs),
        }

    # ─── lettura job, feedback, salvati, storico, stats ──────────────────────

    def load_jobs(self, job_ids: list[int]) -> list[dict]:
        rows: list[dict] = []
        for jid in job_ids:
            job = self.jobs.get(int(jid))
            if job is None:
                continue
            rows.append({
                "id": job["id"],
                "title": job["title"],
                "company": job["company"],
                "location": job["location"],
                "is_remote": job["is_remote"],
                "job_type": job["job_type"],
                "salary_min": job["salary_min"],
                "salary_max": job["salary_max"],
                "salary_currency": job["salary_currency"],
                "description": job["description"],
                "url": job["url"],
                "date_posted": job["date_posted"],
                "source": job["source"],
                "heuristic_tags": copy.deepcopy(job["heuristic_tags"]),
                "enriched_keypoints": list(job["enriched_keypoints"]),
                "enriched_at": job["enriched_at"],
            })
        return rows

    def snapshot_feedback(self, job_id: int, profile_id: int) -> dict | None:
        fb = self.feedback.get((int(profile_id), int(job_id)))
        if fb is None:
            return None
        return {
            "rating": fb["rating"],
            "was_bookmarked": fb["was_bookmarked"],
            "was_skipped": fb["was_skipped"],
            "was_opened": fb["was_opened"],
            "rated_at": fb["rated_at"],
            "like_reason": fb["like_reason"],
            "like_reason_embedding": (
                list(fb["like_reason_embedding"]) if fb["like_reason_embedding"] is not None else None
            ),
            "dislike_reason": fb["dislike_reason"],
            "dislike_reason_embedding": (
                list(fb["dislike_reason_embedding"]) if fb["dislike_reason_embedding"] is not None else None
            ),
            "session_id": fb["session_id"],
        }

    def restore_feedback(
        self,
        job_id: int,
        profile_id: int,
        snap: dict | None,
        session_id: int,
        was_new_rating: bool,
    ) -> None:
        key = (int(profile_id), int(job_id))
        if snap is None:
            self.feedback.pop(key, None)
        else:
            existing = self.feedback.get(key, {})
            self.feedback[key] = {
                "job_id": int(job_id),
                "profile_id": int(profile_id),
                "rating": snap["rating"],
                "was_bookmarked": snap["was_bookmarked"],
                "was_skipped": snap["was_skipped"],
                "was_opened": snap["was_opened"],
                "was_applied": existing.get("was_applied", False),
                "rated_at": snap["rated_at"],
                "like_reason": snap["like_reason"],
                "like_reason_embedding": snap["like_reason_embedding"],
                "dislike_reason": snap["dislike_reason"],
                "dislike_reason_embedding": snap["dislike_reason_embedding"],
                "session_id": snap.get("session_id", session_id),
            }
        if was_new_rating:
            for sess in self.ranking_sessions:
                if sess["id"] == session_id:
                    sess["jobs_rated"] = max(0, int(sess["jobs_rated"]) - 1)
                    break

    def save_rating(
        self,
        job_id: int,
        rating: int,
        session_id: int,
        profile_id: int,
        like_reason: str = "",
        dislike_reason: str = "",
        like_emb: list[float] | None = None,
        dislike_emb: list[float] | None = None,
    ) -> bool:
        key = (int(profile_id), int(job_id))
        prev = self.feedback.get(key)
        is_new = prev is None or prev.get("rating") is None
        now = self.now()
        self.feedback[key] = {
            "job_id": int(job_id),
            "profile_id": int(profile_id),
            "rating": int(rating),
            "was_opened": True,
            "was_bookmarked": prev["was_bookmarked"] if prev else False,
            "was_applied": prev["was_applied"] if prev else False,
            "was_skipped": prev["was_skipped"] if prev else False,
            "rated_at": now,
            "session_id": session_id,
            "like_reason": like_reason or None,
            "like_reason_embedding": like_emb,
            "dislike_reason": dislike_reason or None,
            "dislike_reason_embedding": dislike_emb,
        }
        if is_new:
            for sess in self.ranking_sessions:
                if sess["id"] == session_id:
                    sess["jobs_rated"] = int(sess["jobs_rated"]) + 1
                    break
        return is_new

    def save_bookmark(self, job_id: int, session_id: int, profile_id: int) -> None:
        key = (int(profile_id), int(job_id))
        prev = self.feedback.get(key)
        if prev is None:
            self.feedback[key] = {
                "job_id": int(job_id),
                "profile_id": int(profile_id),
                "rating": None,
                "was_opened": True,
                "was_bookmarked": True,
                "was_applied": False,
                "was_skipped": False,
                "rated_at": self.now(),
                "session_id": session_id,
                "like_reason": None,
                "like_reason_embedding": None,
                "dislike_reason": None,
                "dislike_reason_embedding": None,
            }
        else:
            prev["was_bookmarked"] = True

    def save_skip(self, job_id: int, profile_id: int) -> None:
        key = (int(profile_id), int(job_id))
        prev = self.feedback.get(key)
        now = self.now()
        if prev is None:
            self.feedback[key] = {
                "job_id": int(job_id),
                "profile_id": int(profile_id),
                "rating": None,
                "was_opened": False,
                "was_bookmarked": False,
                "was_applied": False,
                "was_skipped": True,
                "rated_at": now,
                "session_id": None,
                "like_reason": None,
                "like_reason_embedding": None,
                "dislike_reason": None,
                "dislike_reason_embedding": None,
            }
        else:
            prev["was_skipped"] = True
            prev["rated_at"] = now

    def get_or_create_session(self, profile_id: int, model_phase: str, n_jobs: int) -> int:
        pid = int(profile_id)
        today = self.today()
        for sess in self.ranking_sessions:
            if sess["profile_id"] == pid and sess["session_date"] == today:
                return sess["id"]
        sid = self._next_session_id
        self._next_session_id += 1
        prof = self.profiles.get(pid)
        self.ranking_sessions.append({
            "id": sid,
            "profile_id": pid,
            "session_date": today,
            "model_phase": model_phase,
            "jobs_shown": int(n_jobs),
            "jobs_rated": 0,
            "profile_version": prof["updated_at"] if prof else self.now(),
        })
        return sid

    def count_today_ratings(self, profile_id: int) -> dict[int, int]:
        pid = int(profile_id)
        today = self.today()
        counts: dict[int, int] = {}
        for (fb_pid, _), fb in self.feedback.items():
            if fb_pid != pid or fb.get("rating") is None:
                continue
            rated_at = fb.get("rated_at")
            if rated_at is not None and rated_at.date() == today:
                r = int(fb["rating"])
                counts[r] = counts.get(r, 0) + 1
        return counts

    def count_ratings(self, profile_id: int) -> int:
        pid = int(profile_id)
        return sum(
            1 for (fb_pid, _), fb in self.feedback.items()
            if fb_pid == pid and fb.get("rating") is not None
        )

    def get_likes_and_dislikes(self, profile_id: int, limit: int = 12) -> tuple[list[dict], list[dict]]:
        pid = int(profile_id)
        likes_raw: list[tuple[bool, datetime, dict]] = []
        dislikes_raw: list[tuple[bool, datetime, dict]] = []
        epoch = datetime(1970, 1, 1)

        for (fb_pid, jid), fb in self.feedback.items():
            if fb_pid != pid or jid not in self.jobs:
                continue
            job = self.jobs[jid]
            rated_at = fb.get("rated_at") or epoch
            rating = fb.get("rating")
            like_reason = (fb.get("like_reason") or "").strip()
            dislike_reason = (fb.get("dislike_reason") or "").strip()

            if (rating is not None and rating >= 4) or like_reason:
                likes_raw.append((
                    bool(like_reason),
                    rated_at,
                    {"titolo": job["title"], "azienda": job["company"], "mi_piace_perche": like_reason or None},
                ))
            if (rating is not None and rating <= 2) or dislike_reason:
                dislikes_raw.append((
                    bool(dislike_reason),
                    rated_at,
                    {"titolo": job["title"], "azienda": job["company"], "non_mi_piace_perche": dislike_reason or None},
                ))

        likes_raw.sort(key=lambda x: (x[0], x[1]), reverse=True)
        dislikes_raw.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return (
            [item for _, _, item in likes_raw[:limit]],
            [item for _, _, item in dislikes_raw[:limit]],
        )

    def load_bookmarked(self, profile_id: int) -> list[dict]:
        pid = int(profile_id)
        items: list[tuple[datetime, dict]] = []
        epoch = datetime(1970, 1, 1)
        for (fb_pid, jid), fb in self.feedback.items():
            if fb_pid != pid or not fb.get("was_bookmarked"):
                continue
            job = self.jobs.get(jid)
            if job is None:
                continue
            row = self.load_jobs([jid])[0]
            row["was_applied"] = bool(fb.get("was_applied"))
            row["rating"] = fb.get("rating")
            items.append((fb.get("rated_at") or epoch, row))
        items.sort(key=lambda x: x[0], reverse=True)
        return [row for _, row in items]

    def toggle_applied(self, job_id: int, profile_id: int, current: bool) -> None:
        fb = self.feedback.get((int(profile_id), int(job_id)))
        if fb is not None:
            fb["was_applied"] = not bool(current)

    def remove_bookmark(self, job_id: int, profile_id: int) -> None:
        key = (int(profile_id), int(job_id))
        fb = self.feedback.get(key)
        if fb is None:
            return
        fb["was_bookmarked"] = False
        if fb.get("rating") is None and not fb.get("was_skipped"):
            del self.feedback[key]

    def load_history(
        self,
        profile_id: int,
        rating_filter: list[int] | None,
        source_filter: str,
        limit: int,
    ) -> list[dict]:
        pid = int(profile_id)
        items = self._filtered_history(pid, rating_filter, source_filter)
        items.sort(key=lambda x: x[0], reverse=True)
        return [row for _, row in items[:limit]]

    def count_history(
        self,
        profile_id: int,
        rating_filter: list[int] | None,
        source_filter: str,
    ) -> int:
        return len(self._filtered_history(int(profile_id), rating_filter, source_filter))

    def _filtered_history(
        self,
        profile_id: int,
        rating_filter: list[int] | None,
        source_filter: str,
    ) -> list[tuple[datetime, dict]]:
        epoch = datetime(1970, 1, 1)
        out: list[tuple[datetime, dict]] = []
        src_low = (source_filter or "").strip().lower()
        for (fb_pid, jid), fb in self.feedback.items():
            if fb_pid != profile_id or fb.get("rating") is None:
                continue
            if rating_filter and int(fb["rating"]) not in rating_filter:
                continue
            job = self.jobs.get(jid)
            if job is None:
                continue
            if src_low and src_low != "tutte" and (job.get("source") or "").lower() != src_low:
                continue
            row = self.load_jobs([jid])[0]
            row["rating"] = fb["rating"]
            row["was_bookmarked"] = fb["was_bookmarked"]
            row["was_applied"] = fb["was_applied"]
            row["rated_at"] = fb["rated_at"]
            out.append((fb.get("rated_at") or epoch, row))
        return out

    def load_feedback_rows(self, profile_id: int) -> list[dict]:
        pid = int(profile_id)
        epoch = datetime(1970, 1, 1)
        rows: list[tuple[datetime, dict]] = []
        for (fb_pid, jid), fb in self.feedback.items():
            if fb_pid != pid or fb.get("rating") is None:
                continue
            job = self.jobs.get(jid)
            if job is None:
                continue
            rated_at = fb.get("rated_at") or epoch
            rows.append((
                rated_at,
                {
                    "rating": int(fb["rating"]),
                    "rated_date": rated_at.date(),
                    "source": job.get("source") or "",
                    "is_remote": job.get("is_remote"),
                    "job_type": job.get("job_type"),
                    "was_bookmarked": bool(fb.get("was_bookmarked")),
                    "was_applied": bool(fb.get("was_applied")),
                },
            ))
        rows.sort(key=lambda x: x[0])
        return [r for _, r in rows]

    def load_session_rows(self, profile_id: int) -> list[dict]:
        pid = int(profile_id)
        rows = [
            {
                "session_date": s["session_date"],
                "jobs_shown": s["jobs_shown"],
                "jobs_rated": s["jobs_rated"],
                "model_phase": s["model_phase"],
            }
            for s in self.ranking_sessions
            if s["profile_id"] == pid
        ]
        rows.sort(key=lambda r: r["session_date"])
        return rows


def _streamlit_session_state() -> Any | None:
    try:
        import streamlit as st
        return st.session_state
    except Exception:  # noqa: BLE001
        return None


def get_demo_store() -> DemoStore:
    """Restituisce il `DemoStore` isolato della sessione corrente, creandolo se manca."""
    state = _streamlit_session_state()
    if state is not None:
        store = state.get(DEMO_STORE_KEY)
        if isinstance(store, DemoStore):
            return store
        store = DemoStore.from_snapshot()
        state[DEMO_STORE_KEY] = store
        return store
    return DemoStore.from_snapshot()


def get_demo_metadata() -> dict:
    """Metadati sintetici dello snapshot demo (numero annunci e macro-settori)."""
    try:
        return dict(get_demo_store().metadata)
    except Exception:  # noqa: BLE001
        return {"total_jobs": 0, "sectors": [], "sector_names": []}


def reset_demo_session() -> DemoStore:
    """
    Azzera lo stato della sessione demo corrente e ricarica uno snapshot pulito.
    Pensato per essere collegato direttamente al pulsante '↺ Ripristina demo'.
    """
    fresh = DemoStore.from_snapshot()
    state = _streamlit_session_state()
    if state is not None:
        from db.profiles import clear_active_profile
        clear_active_profile()
        prefixes = ("ob_", "det_", "name_", "history_", "demo_")
        for key in [k for k in list(state.keys()) if isinstance(k, str) and (
            k.startswith(prefixes) or k in ("settings_flash", "delete_profile_confirm")
        )]:
            state.pop(key, None)
        state[DEMO_STORE_KEY] = fresh
        state["flash"] = "Demo ripristinata: sei ripartito dallo stato iniziale."
    return fresh
