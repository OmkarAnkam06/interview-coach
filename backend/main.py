import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from openai.types.chat import ChatCompletionMessageParam
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from llm_service import (
    LLMConfigurationError,
    LLMServiceError,
    LLMTimeoutError,
    LLMUnavailableError,
    complete,
)
from prompts import INTERVIEWER_PROMPT, REPORT_PROMPT

logger = logging.getLogger(__name__)
app = FastAPI(title="AI Interview Coach API")

MAX_QUESTIONS = 6
Difficulty = Literal["Easy", "Medium", "Hard"]
Verdict = Literal["PASS", "FAIL"]


class StartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic: str
    difficulty: Difficulty

    @field_validator("topic", mode="before")
    @classmethod
    def validate_topic(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("Topic must be between 1 and 80 characters.")
        topic = value.strip()
        if not 1 <= len(topic) <= 80:
            raise ValueError("Topic must be between 1 and 80 characters.")
        return topic


class SessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sessionId: str

    @field_validator("sessionId", mode="before")
    @classmethod
    def validate_session_id(cls, value: object) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("A valid sessionId is required.")
        return value.strip()


class AnswerRequest(SessionRequest):
    answer: str

    @field_validator("answer", mode="before")
    @classmethod
    def validate_answer(cls, value: object) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Answer cannot be empty.")
        answer = value.strip()
        if len(answer) > 10000:
            raise ValueError("Answer cannot exceed 10000 characters.")
        return answer


class StartResponse(BaseModel):
    sessionId: str
    question: str


class AnswerResponse(BaseModel):
    feedback: str
    nextQuestion: str | None


class AnswerTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    feedback: str = Field(min_length=1)
    nextQuestion: str | None

    @field_validator("feedback", mode="before")
    @classmethod
    def validate_feedback(cls, value: object) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("feedback must be a non-empty string.")
        return value.strip()

    @field_validator("nextQuestion", mode="before")
    @classmethod
    def validate_next_question(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str) or not value.strip():
            raise ValueError("nextQuestion must be a non-empty string or null.")
        return value.strip()


class ReportResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    score: int = Field(ge=0, le=100)
    verdict: Verdict
    summary: str = Field(min_length=1)
    description: str = Field(min_length=1)
    strengths: list[str] = Field(min_length=1)
    improvements: list[str] = Field(min_length=1)
    topics: list[str] = Field(min_length=1)

    @field_validator("summary", "description", mode="before")
    @classmethod
    def validate_text(cls, value: object) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Report text fields must not be empty.")
        return value.strip()

    @field_validator("strengths", "improvements", "topics", mode="before")
    @classmethod
    def validate_lists(cls, value: object) -> list[str]:
        if not isinstance(value, list) or not value:
            raise ValueError("Report lists must contain at least one item.")
        if any(not isinstance(item, str) or not item.strip() for item in value):
            raise ValueError("Report list items must be non-empty strings.")
        return [item.strip() for item in value]


@dataclass
class InterviewSession:
    topic: str
    difficulty: Difficulty
    question_count: int
    messages: list[ChatCompletionMessageParam]
    answered_count: int = 0
    finished: bool = False
    report: ReportResponse | None = None
    lock: Lock = field(default_factory=Lock, repr=False)


sessions: dict[str, InterviewSession] = {}


@app.exception_handler(RequestValidationError)
async def handle_request_validation(
    _request: Request, exception: RequestValidationError
) -> JSONResponse:
    errors = exception.errors()
    first_error = errors[0] if errors else {}
    location = first_error.get("loc", ())
    field_name = location[-1] if location else ""
    error_type = first_error.get("type", "")

    if error_type == "json_invalid":
        message = "The request was not valid JSON. Please check it and try again."
    elif field_name == "topic":
        message = "Topic must be between 1 and 80 characters."
    elif field_name == "difficulty":
        message = "Choose Easy, Medium, or Hard."
    elif field_name == "answer":
        message = "Enter an answer of 1 to 10000 characters."
    elif field_name == "sessionId":
        message = "A valid sessionId is required."
    else:
        message = "The request is missing information or contains invalid fields."

    return JSONResponse(status_code=422, content={"detail": message})


def call_llm(
    messages: list[ChatCompletionMessageParam], failure_message: str
) -> str:
    try:
        return complete(messages)
    except LLMConfigurationError as error:
        raise HTTPException(
            status_code=503,
            detail=(
                "The interviewer service is not configured. Set LLM_API_KEY, "
                "LLM_BASE_URL, and LLM_MODEL in the service environment."
            ),
        ) from error
    except LLMTimeoutError as error:
        raise HTTPException(
            status_code=504,
            detail="The interviewer took too long to respond. Please try again.",
        ) from error
    except LLMUnavailableError as error:
        raise HTTPException(
            status_code=503,
            detail="The interviewer is busy right now. Please try again in a moment.",
        ) from error
    except LLMServiceError as error:
        logger.warning("LLM request failed: %s", error)
        raise HTTPException(status_code=502, detail=failure_message) from error


def get_session(session_id: str) -> InterviewSession:
    session = sessions.get(session_id)
    if session is None:
        raise HTTPException(
            status_code=404,
            detail="This interview session is no longer available. Start a new interview to continue.",
        )
    return session


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/start", response_model=StartResponse)
def start_interview(request: StartRequest) -> StartResponse:
    messages: list[ChatCompletionMessageParam] = [
        {"role": "system", "content": INTERVIEWER_PROMPT},
        {
            "role": "user",
            "content": (
                "Start a new interview. Ask the first question now.\n"
                f"Topic: {request.topic}\n"
                f"Difficulty: {request.difficulty}"
            ),
        },
    ]
    question = call_llm(
        messages,
        "The interviewer couldn't provide a question. Please try starting again.",
    ).strip()
    if not question:
        raise HTTPException(
            status_code=502,
            detail="The interviewer couldn't provide a question. Please try starting again.",
        )

    session_id = str(uuid4())
    sessions[session_id] = InterviewSession(
        topic=request.topic,
        difficulty=request.difficulty,
        question_count=1,
        messages=[{"role": "assistant", "content": question}],
    )
    return StartResponse(sessionId=session_id, question=question)


@app.post("/api/answer", response_model=AnswerResponse)
def submit_answer(request: AnswerRequest) -> AnswerResponse:
    session = get_session(request.sessionId)
    with session.lock:
        if session.finished:
            raise HTTPException(
                status_code=409,
                detail="This interview is already finished. Start a new interview to practice again.",
            )

        messages: list[ChatCompletionMessageParam] = [
            {"role": "system", "content": INTERVIEWER_PROMPT},
            *session.messages,
            {"role": "user", "content": request.answer},
        ]
        raw_reply = call_llm(
            messages,
            "The interviewer returned an unreadable reply. Please send your answer again.",
        )
        try:
            turn = AnswerTurn.model_validate_json(raw_reply)
        except ValidationError as error:
            logger.warning("Interviewer returned an invalid answer response.")
            raise HTTPException(
                status_code=502,
                detail="The interviewer returned an unreadable reply. Please send your answer again.",
            ) from error

        session.answered_count += 1
        session.messages.extend(
            [
                {"role": "user", "content": request.answer},
                {"role": "assistant", "content": raw_reply},
            ]
        )

        if turn.nextQuestion is None or session.answered_count >= MAX_QUESTIONS:
            session.finished = True
            next_question = None
        else:
            session.question_count += 1
            next_question = turn.nextQuestion

        return AnswerResponse(feedback=turn.feedback, nextQuestion=next_question)


@app.post("/api/report", response_model=ReportResponse)
def create_report(request: SessionRequest) -> ReportResponse:
    session = get_session(request.sessionId)
    with session.lock:
        if not session.finished:
            raise HTTPException(
                status_code=409,
                detail="Complete the interview before requesting your report.",
            )
        if session.report is not None:
            return session.report

        transcript = {
            "topic": session.topic,
            "difficulty": session.difficulty,
            "questions": session.question_count,
            "conversation": session.messages,
        }
        messages: list[ChatCompletionMessageParam] = [
            {"role": "system", "content": REPORT_PROMPT},
            {
                "role": "user",
                "content": json.dumps(transcript, ensure_ascii=False),
            },
        ]
        raw_report = call_llm(
            messages,
            "The report couldn't be prepared because the interviewer returned invalid JSON. Please try again.",
        )
        try:
            report = ReportResponse.model_validate_json(raw_report)
        except ValidationError as error:
            logger.warning("Interviewer returned an invalid report.")
            raise HTTPException(
                status_code=502,
                detail="The report couldn't be prepared because the interviewer returned invalid JSON. Please try again.",
            ) from error

        session.report = report
        return report


app.mount(
    "/",
    StaticFiles(directory=Path(__file__).resolve().parent.parent / "frontend", html=True),
    name="frontend",
)
