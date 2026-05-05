import logging
import os
import socket
import subprocess
import sys
from pathlib import Path

from django.apps import AppConfig
from django.conf import settings

logger = logging.getLogger(__name__)


class PaymentCardsConfig(AppConfig):
    """Integration with the external NFC payment-card network.

    The bank holds a fixed budget on the payment network (£100 by default).
    Cards are programmed via a separate USB NFC terminal app, and balances
    are queried back through this app's proxy views.

    No models — the payment network is the system of record for cards
    and balances. We only re-expose its data to authenticated bank staff.

    Auto-start: ``ready()`` will optionally spawn the local NFC terminal
    daemon (``bu_banking_terminal/local-terminal.py``) as a detached
    subprocess if it isn't already listening on its configured port. The
    user no longer has to remember to start it in a separate window —
    bringing Django up brings the daemon up with it.
    """

    default_auto_field = 'django.db.models.BigAutoField'
    name = 'payment_cards'

    def ready(self):
        # Defer to a small helper so the logic is testable + skippable.
        _maybe_autostart_nfc_terminal()


def _maybe_autostart_nfc_terminal():
    """Spawn ``local-terminal.py`` as a detached subprocess if appropriate.

    Skipped under several conditions:
      • ``NFC_TERMINAL_AUTOSTART = False`` (opt-out via env or settings)
      • Running tests (``manage.py test`` / ``pytest``)
      • Running a one-shot management command (migrate, makemigrations,
        shell, collectstatic, etc.) — only auto-start under runserver /
        gunicorn / uvicorn
      • The terminal is already listening on its port (idempotent)
      • The terminal source file isn't found

    Failures are swallowed and logged — we'd never want a missing NFC
    terminal to break Django boot.
    """
    if not getattr(settings, 'NFC_TERMINAL_AUTOSTART', True):
        logger.info('NFC terminal auto-start disabled via settings')
        return

    # Don't auto-start under tests or one-shot management commands.
    # `manage.py runserver` is the only command that should trigger this.
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd not in ('runserver', '') and 'gunicorn' not in sys.argv[0] \
            and 'uvicorn' not in sys.argv[0] and 'daphne' not in sys.argv[0]:
        return

    # Django's autoreloader spawns the app twice — only spawn the daemon
    # in the actual server child so we don't leak two terminals.
    if cmd == 'runserver' and os.environ.get('RUN_MAIN') == 'false':
        return

    # Already running? Skip — idempotent.
    host = '127.0.0.1'
    port = int(getattr(settings, 'NFC_TERMINAL_PORT', 47823))
    if _port_in_use(host, port):
        logger.info('NFC terminal already listening on %s:%s — skipping autostart', host, port)
        return

    # Locate the terminal source — defaults to the sibling
    # ``bu_banking_terminal`` repo, but ``NFC_TERMINAL_DIR`` setting
    # can override. ``or`` instead of getattr's default because the
    # setting is explicitly initialised to None when the env var isn't
    # set, which would otherwise crash Path(None).
    configured = getattr(settings, 'NFC_TERMINAL_DIR', None)
    terminal_dir = Path(configured) if configured else (
        Path(settings.BASE_DIR).parent / 'bu_banking_terminal'
    )
    terminal_script = terminal_dir / 'local-terminal.py'
    if not terminal_script.exists():
        logger.info(
            'NFC terminal source not found at %s — skipping autostart. '
            'Clone the bu_banking_terminal repo to enable card programming.',
            terminal_script,
        )
        return

    # Build environment for the child — inherit Django's env then layer
    # in the acquirer key so the /charge flow works without the user
    # exporting it manually.
    child_env = os.environ.copy()
    acquirer_key = getattr(settings, 'PAYMENT_API_KEY', '') or os.environ.get('ACQUIRER_API_KEY', '')
    if acquirer_key:
        child_env['ACQUIRER_API_KEY'] = acquirer_key

    try:
        # Detach so the daemon outlives Django reloads + so Django doesn't
        # block on its stdout. Windows uses CREATE_NEW_PROCESS_GROUP +
        # DETACHED_PROCESS; *nix forks normally with start_new_session.
        creationflags = 0
        start_new_session = False
        if sys.platform == 'win32':
            DETACHED_PROCESS = 0x00000008
            CREATE_NEW_PROCESS_GROUP = 0x00000200
            creationflags = DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        else:
            start_new_session = True

        # Pipe both stdout/stderr to a log file inside the terminal's
        # directory so we can grep it if anything goes wrong.
        log_path = terminal_dir / 'autostart.log'
        log_file = open(log_path, 'a', buffering=1)
        log_file.write(f'\n\n--- autostart {os.environ.get("USERNAME", "?")} ---\n')

        subprocess.Popen(
            [sys.executable, str(terminal_script)],
            cwd=str(terminal_dir),
            env=child_env,
            stdout=log_file,
            stderr=log_file,
            stdin=subprocess.DEVNULL,
            close_fds=True,
            creationflags=creationflags,
            start_new_session=start_new_session,
        )
        logger.info(
            'NFC terminal auto-started → %s (logs: %s)',
            terminal_script, log_path,
        )
    except Exception as exc:  # noqa: BLE001
        # Don't crash Django boot just because the daemon couldn't start.
        # The frontend already shows a "Daemon offline" badge in this case.
        logger.warning('NFC terminal autostart failed: %s', exc)


def _port_in_use(host: str, port: int, timeout: float = 0.3) -> bool:
    """Best-effort TCP check — does *something* answer on host:port?"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        return sock.connect_ex((host, port)) == 0
    finally:
        sock.close()
