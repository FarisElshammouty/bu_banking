"""Tests for notifications app."""
import pytest
from django.urls import reverse
from rest_framework import status

from notifications.models import Notification, notify


@pytest.fixture
def auth_client(api_client, make_user):
    user = make_user('notif@example.com', role='customer')
    api_client.force_authenticate(user=user)
    return api_client, user


class TestNotificationModel:
    def test_notify_creates_notification(self, db, make_user):
        user = make_user('u1@example.com')
        n = notify(
            user=user,
            notification_type=Notification.NotificationType.TRANSFER_SENT,
            title='Test',
            message='Body',
        )
        assert n.pk is not None
        assert n.user == user
        assert n.is_read is False
        assert n.severity == 'info'

    def test_mark_read_sets_timestamp(self, db, make_user):
        user = make_user('u2@example.com')
        n = notify(user=user, notification_type=Notification.NotificationType.SYSTEM,
                   title='T', message='M')
        assert n.read_at is None
        n.mark_read()
        n.refresh_from_db()
        assert n.is_read is True
        assert n.read_at is not None

    def test_notify_captures_metadata(self, db, make_user):
        user = make_user('u3@example.com')
        n = notify(
            user=user,
            notification_type=Notification.NotificationType.FRAUD_FLAG,
            title='T', message='M',
            transaction_id='abc-123', amount='100.00',
        )
        assert n.metadata == {'transaction_id': 'abc-123', 'amount': '100.00'}


class TestNotificationAPI:
    def test_list_returns_user_notifications_only(self, auth_client, make_user):
        client, user = auth_client
        other = make_user('other@example.com')
        notify(user=user, notification_type=Notification.NotificationType.SYSTEM,
               title='Mine', message='x')
        notify(user=other, notification_type=Notification.NotificationType.SYSTEM,
               title='Not mine', message='x')
        resp = client.get('/api/v1/notifications/')
        assert resp.status_code == status.HTTP_200_OK
        data = resp.json()
        results = data.get('results', data) if isinstance(data, dict) else data
        assert len(results) == 1
        assert results[0]['title'] == 'Mine'

    def test_unread_count(self, auth_client):
        client, user = auth_client
        notify(user=user, notification_type=Notification.NotificationType.SYSTEM,
               title='A', message='x')
        notify(user=user, notification_type=Notification.NotificationType.SYSTEM,
               title='B', message='x')
        resp = client.get('/api/v1/notifications/unread-count/')
        assert resp.status_code == status.HTTP_200_OK
        assert resp.json()['unread_count'] == 2

    def test_mark_read(self, auth_client):
        client, user = auth_client
        n = notify(user=user, notification_type=Notification.NotificationType.SYSTEM,
                   title='A', message='x')
        resp = client.post(f'/api/v1/notifications/{n.id}/read/')
        assert resp.status_code == status.HTTP_200_OK
        n.refresh_from_db()
        assert n.is_read is True

    def test_mark_all_read(self, auth_client):
        client, user = auth_client
        for i in range(3):
            notify(user=user, notification_type=Notification.NotificationType.SYSTEM,
                   title=f'A{i}', message='x')
        resp = client.post('/api/v1/notifications/mark-all-read/')
        assert resp.status_code == status.HTTP_200_OK
        assert Notification.objects.filter(user=user, is_read=False).count() == 0

    def test_delete_notification(self, auth_client):
        client, user = auth_client
        n = notify(user=user, notification_type=Notification.NotificationType.SYSTEM,
                   title='A', message='x')
        resp = client.delete(f'/api/v1/notifications/{n.id}/')
        assert resp.status_code in (status.HTTP_200_OK, status.HTTP_204_NO_CONTENT)
        assert not Notification.objects.filter(pk=n.pk).exists()

    def test_cannot_mark_other_users_notification(self, auth_client, make_user):
        client, user = auth_client
        other = make_user('other2@example.com')
        n = notify(user=other, notification_type=Notification.NotificationType.SYSTEM,
                   title='Theirs', message='x')
        resp = client.post(f'/api/v1/notifications/{n.id}/read/')
        assert resp.status_code == status.HTTP_404_NOT_FOUND


class TestSecurityEmails:
    """notify() should dispatch emails for high-value events only."""

    def test_security_notification_sends_email(self, db, make_user, mailoutbox):
        user = make_user('sec@example.com')
        notify(
            user=user,
            notification_type=Notification.NotificationType.SECURITY,
            severity='warning',
            title='New sign-in',
            message='From IP 1.2.3.4',
        )
        assert len(mailoutbox) == 1
        assert mailoutbox[0].to == ['sec@example.com']
        assert 'New sign-in' in mailoutbox[0].subject

    def test_info_system_notification_does_not_email(
        self, db, make_user, mailoutbox,
    ):
        user = make_user('quiet@example.com')
        notify(
            user=user,
            notification_type=Notification.NotificationType.SYSTEM,
            severity='info',
            title='Welcome',
            message='Hi',
        )
        assert mailoutbox == []

    def test_critical_fraud_alert_always_emails(self, db, make_user, mailoutbox):
        user = make_user('victim@example.com')
        notify(
            user=user,
            notification_type=Notification.NotificationType.FRAUD_FLAG,
            severity='info',  # even at info, fraud type still emails
            title='Suspicious transfer blocked',
            message='Details...',
        )
        assert len(mailoutbox) == 1
        assert 'Suspicious transfer blocked' in mailoutbox[0].subject

    def test_email_html_alternative_attached(self, db, make_user, mailoutbox):
        user = make_user('html@example.com')
        notify(
            user=user,
            notification_type=Notification.NotificationType.SECURITY,
            severity='critical',
            title='2FA turned off',
            message='Your account is less protected.',
            link='/settings/security',
        )
        assert len(mailoutbox) == 1
        # EmailMultiAlternatives stores HTML variant in .alternatives
        alts = mailoutbox[0].alternatives
        assert any(mimetype == 'text/html' for _, mimetype in alts)

    def test_missing_email_is_silent(self, db, make_user, mailoutbox):
        user = make_user('x@example.com')
        user.email = ''
        user.save(update_fields=['email'])
        # Should not raise even though user has no address
        notify(
            user=user,
            notification_type=Notification.NotificationType.SECURITY,
            severity='warning',
            title='T', message='M',
        )
        assert mailoutbox == []
