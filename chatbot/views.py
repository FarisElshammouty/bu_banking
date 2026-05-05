"""
Chatbot views — single endpoint that proxies to Ollama.

POST /api/v1/chatbot/ask/   {"message": "..."}
    → 200 { reply, route?, ctaLabel?, via: "llm" }
    → 503 { detail, via: "fallback_required" }   when Ollama is down

The 503 path is the contract that lets the frontend silently fall
back to its local heuristic matcher, so users never see a hard error
just because the LLM daemon isn't running.
"""
from __future__ import annotations

import logging

from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema, OpenApiExample

from .services import (
    OllamaError, OllamaUnavailable,
    build_system_prompt, build_user_context, chat,
)

logger = logging.getLogger(__name__)


@extend_schema(
    tags=['Chatbot'],
    summary='Ask the AI assistant',
    description=(
        'Sends the user\'s message to a locally-running Ollama instance '
        '(default model: llama3.1:8b) along with a system prompt that '
        'embeds the user\'s role, available routes, and a snapshot of '
        'their banking data. Returns the LLM\'s reply plus an optional '
        'route + button label for one-click navigation.\n\n'
        'If Ollama isn\'t reachable, returns 503 with '
        '``via: "fallback_required"`` so the frontend can fall back '
        'to its built-in heuristic matcher without surfacing an error '
        'to the user.'
    ),
    examples=[
        OpenApiExample(
            'Request',
            value={'message': "What's my balance?"},
            request_only=True,
        ),
        OpenApiExample(
            'Response (LLM available)',
            value={
                'reply': 'You have **£4,108.50** total — £4,100.50 in your current account plus £8.00 on Card ····3728.',
                'route': '/accounts',
                'ctaLabel': 'Open Accounts',
                'via': 'llm',
            },
            response_only=True,
        ),
        OpenApiExample(
            'Response (LLM down — frontend should fall back)',
            value={
                'detail': 'Ollama is not running locally.',
                'via': 'fallback_required',
            },
            response_only=True,
            status_codes=['503'],
        ),
    ],
)
class ChatbotAskView(APIView):
    """POST /api/v1/chatbot/ask/"""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        message = (request.data.get('message') or '').strip()
        if not message:
            return Response(
                {'detail': 'message is required'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(message) > 600:
            return Response(
                {'detail': 'message is too long (600 char max)'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ctx = build_user_context(request.user)
        system = build_system_prompt(ctx)

        try:
            llm_reply = chat(system=system, user_message=message)
        except OllamaUnavailable as exc:
            # Frontend reads "fallback_required" as a signal to use
            # the local heuristic matcher silently. We don't surface
            # the raw error message to the user — that would break the
            # illusion of "AI assistant just works".
            return Response(
                {'detail': str(exc), 'via': 'fallback_required'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        except OllamaError as exc:
            logger.warning('Ollama failed: %s', exc)
            return Response(
                {'detail': str(exc), 'via': 'fallback_required'},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        return Response({
            'reply': llm_reply.get('reply') or 'Sorry, I lost my train of thought.',
            'route': llm_reply.get('route') or None,
            'ctaLabel': llm_reply.get('ctaLabel') or llm_reply.get('cta_label') or None,
            'via': 'llm',
        })
