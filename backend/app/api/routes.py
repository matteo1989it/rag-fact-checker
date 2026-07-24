from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile

from app.models.chat import ChatJobCreateResponse, ChatJobResponse, ChatResponse
from app.services.chat import ChatService

router = APIRouter()


def get_chat_service(request: Request) -> ChatService:
    return request.app.state.chat_service


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.post("/api/chat", response_model=ChatResponse)
async def chat(
    question: Annotated[str, Form()],
    user_id: Annotated[str | None, Form()] = None,
    files: Annotated[list[UploadFile] | None, File()] = None,
    chat_service: Annotated[ChatService, Depends(get_chat_service)] = None,
) -> ChatResponse:
    return await chat_service.ask(question=question, user_id=user_id, files=files or [])


@router.post("/api/chat/jobs", response_model=ChatJobCreateResponse, status_code=202)
async def create_chat_job(
    question: Annotated[str, Form()],
    user_id: Annotated[str | None, Form()] = None,
    files: Annotated[list[UploadFile] | None, File()] = None,
    chat_service: Annotated[ChatService, Depends(get_chat_service)] = None,
) -> ChatJobCreateResponse:
    return await chat_service.submit_job(question=question, user_id=user_id, files=files or [])


@router.get("/api/chat/jobs/{job_id}", response_model=ChatJobResponse)
async def get_chat_job(
    job_id: str,
    chat_service: Annotated[ChatService, Depends(get_chat_service)] = None,
) -> ChatJobResponse:
    return await chat_service.get_job(job_id)
