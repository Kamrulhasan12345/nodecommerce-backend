"""Internal endpoints — not exposed publicly, no Bearer auth.

v3: spike retrigger endpoint removed — spikes are written as EKG
ActiveEvent nodes by the central agent. Retrigger table dropped.
"""

from fastapi import APIRouter

router = APIRouter(prefix="/internal", tags=["Internal"])
