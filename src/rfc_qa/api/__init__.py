"""The HTTP API: the query over HTTP, for a browser.

Needs the ``api`` extra (``pip install 'rfc-qa[api]'``). :func:`create_app` builds the FastAPI
application, and :func:`main` is the ``rfc-serve`` command. This package imports FastAPI only when
the application is built, so that ``rfc-serve`` can say which extra to install when it's missing.
"""

import os
from typing import TYPE_CHECKING

from rfc_qa.api.command import main
from rfc_qa.generation.answer_generator import AnswerModel, MemoryModel

if TYPE_CHECKING:
    from fastapi import FastAPI

    from rfc_qa.api.visitors import RegionList

__all__ = ["create_app", "main"]


def create_app(
    config_dir: str | None = None,
    data_dir: str | None = None,
    answer_model: AnswerModel | None = None,
    timeout_seconds: float | None = None,
    max_in_flight: int | None = None,
    memory_answers: int | None = None,
    memory_model: MemoryModel | None = None,
    web_dir: str | os.PathLike[str] | None = None,
    log_questions: bool = False,
    api_docs: bool = True,
    behind_proxy: bool = False,
    region_list: "RegionList | None" = None,
    visitor_limits: bool = False,
) -> "FastAPI":
    """Build the API's FastAPI application. See :func:`rfc_qa.api.app.create_app`."""
    from rfc_qa.api import app

    return app.create_app(
        config_dir=config_dir,
        data_dir=data_dir,
        answer_model=answer_model,
        timeout_seconds=timeout_seconds,
        max_in_flight=max_in_flight,
        memory_answers=memory_answers,
        memory_model=memory_model,
        web_dir=web_dir,
        log_questions=log_questions,
        api_docs=api_docs,
        behind_proxy=behind_proxy,
        region_list=region_list,
        visitor_limits=visitor_limits,
    )
