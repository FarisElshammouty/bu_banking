"""Notification views - list, mark-read, unread count."""
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Notification
from .serializers import NotificationSerializer


@extend_schema(tags=['Notifications'])
class NotificationListView(generics.ListAPIView):
    """List all notifications for the authenticated user.

    Supports filters:
    - ?is_read=true/false
    - ?severity=info|success|warning|critical
    - ?limit=N (default 50)
    """
    serializer_class = NotificationSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        qs = Notification.objects.filter(user=self.request.user)
        is_read = self.request.query_params.get('is_read')
        if is_read is not None:
            qs = qs.filter(is_read=is_read.lower() in ('true', '1', 'yes'))
        severity = self.request.query_params.get('severity')
        if severity:
            qs = qs.filter(severity=severity)
        try:
            limit = int(self.request.query_params.get('limit', 50))
            qs = qs[:max(1, min(limit, 200))]
        except (ValueError, TypeError):
            qs = qs[:50]
        return qs


@extend_schema(tags=['Notifications'])
class NotificationUnreadCountView(APIView):
    """Return the count of unread notifications for polling."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        count = Notification.objects.filter(
            user=request.user, is_read=False,
        ).count()
        return Response({'unread_count': count})


@extend_schema(tags=['Notifications'])
class NotificationMarkReadView(APIView):
    """Mark a single notification as read."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        try:
            notif = Notification.objects.get(pk=pk, user=request.user)
        except Notification.DoesNotExist:
            return Response(
                {'detail': 'Notification not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        notif.mark_read()
        return Response(NotificationSerializer(notif).data)


@extend_schema(tags=['Notifications'])
class NotificationMarkAllReadView(APIView):
    """Mark all unread notifications as read."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        now = timezone.now()
        updated = Notification.objects.filter(
            user=request.user, is_read=False,
        ).update(is_read=True, read_at=now)
        return Response({'marked_read': updated})


@extend_schema(tags=['Notifications'])
class NotificationDeleteView(APIView):
    """Delete a notification."""
    permission_classes = [permissions.IsAuthenticated]

    def delete(self, request, pk):
        try:
            notif = Notification.objects.get(pk=pk, user=request.user)
        except Notification.DoesNotExist:
            return Response(
                {'detail': 'Notification not found.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        notif.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
