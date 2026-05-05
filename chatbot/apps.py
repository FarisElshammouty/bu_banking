import logging
import os
import threading

from django.apps import AppConfig
from django.conf import settings

logger = logging.getLogger(__name__)


class ChatbotConfig(AppConfig):
    """Chatbot — LLM-backed customer assistant.

    Stateless: no models, no migrations. Every request is fielded by
    proxying to a locally-running Ollama instance with a system prompt
    that injects the user's role, the app's navigation surface, and a
    small snapshot of the user's own banking data so the model can
    answer factual questions without leaking other customers' info.

    Falls back gracefully to the frontend's heuristic matcher when
    Ollama isn't reachable — so the chat never hard-breaks if you
    haven't started the daemon yet.

    Cold-start mitigation: ``ready()`` fires a tiny pre-warm request
    in a background thread so the model is already loaded into Ollama's
    RAM by the time the first user message arrives. Without this, the
    first chat after a server restart times out at the 30-60 s cold
    load and falls back to the heuristic matcher.
    """
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'chatbot'

    def ready(self):
        # Skip pre-warm under common "we're not actually serving" paths
        # (migrations, tests, autoreloader's parent process, makemigrations).
        if not getattr(settings, 'OLLAMA_PREWARM', False):
            return
        if os.environ.get('RUN_MAIN') == 'false':
            # Django dev server's autoreloader spawns the app twice; only
            # warm in the actual server child.
            return

        def _warm():
            try:
                # Local import — services depends on Django being ready.
                from .services import chat
                # Tiny prompt → Ollama loads weights into RAM but won't
                # generate much. Enough to escape cold-start.
                chat(
                    system='You are a helper. Reply with the single word "ok".',
                    user_message='ping',
                )
                logger.info('chatbot: Ollama pre-warm complete')
            except Exception as exc:  # noqa: BLE001
                # Don't let a pre-warm failure break boot — Ollama might
                # not be installed, that's fine, we just won't have the
                # model warm when the first user asks.
                logger.info('chatbot: pre-warm skipped (%s)', exc.__class__.__name__)

        t = threading.Thread(target=_warm, daemon=True, name='ollama-prewarm')
        t.start()
