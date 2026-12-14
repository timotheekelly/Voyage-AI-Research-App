from typing import Annotated

from fastapi import APIRouter, Depends

from app.dependencies import CurrentUser, get_evaluation_service
from app.schemas.requests import EvaluationRequest
from app.schemas.responses import EvaluationResponse
from app.services.evaluation import EvaluationService

router = APIRouter(tags=["v5 · evaluation"])
EvaluationServiceDep = Annotated[EvaluationService, Depends(get_evaluation_service)]
_EXCLUDE_NONE = {"response_model_exclude_none": True}


@router.post("/evaluations", status_code=202, response_model=EvaluationResponse, **_EXCLUDE_NONE)
async def create_evaluation(body: EvaluationRequest, user: CurrentUser, evaluations: EvaluationServiceDep):
    """Starts an offline evaluation in the background (202). Poll GET /evaluations/{id} for status and results."""
    return await evaluations.submit(user, body)


@router.get("/evaluations", response_model=list[EvaluationResponse], **_EXCLUDE_NONE)
async def list_evaluations(user: CurrentUser, evaluations: EvaluationServiceDep):
    return await evaluations.list_evaluations(user)


@router.get("/evaluations/{evaluation_id}", response_model=EvaluationResponse, **_EXCLUDE_NONE)
async def get_evaluation(evaluation_id: str, user: CurrentUser, evaluations: EvaluationServiceDep):
    return await evaluations.get(user, evaluation_id)
