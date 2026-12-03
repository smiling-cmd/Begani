from typing import cast

from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from counsellors.models import TherapistProfile
from notifications.models import Notification
from .models import ChatMessage, ChatThread
from .serializers import ChatThreadSerializer, SendMessageSerializer


def visible_threads(user):
    if user.role == "student":
        return ChatThread.objects.filter(student__user=user)
    if user.role == "therapist":
        return ChatThread.objects.filter(therapist__user=user)
    return ChatThread.objects.none()


def thread_queryset(user, since=None):
    messages = ChatMessage.objects.select_related("sender").order_by("sent_at")
    if since is not None:
        messages = messages.filter(sent_at__gt=since)
    return (
        visible_threads(user)
        .select_related("student", "therapist")
        .prefetch_related(Prefetch("messages", queryset=messages))
        .annotate(unread_count=Count("messages", filter=unread_filter(user)))
    )


def unread_filter(user, prefix="messages__"):
    """Messages from the other person (not system notes) that this user has not opened yet."""
    return (
        Q(**{f"{prefix}read_at__isnull": True})
        & Q(**{f"{prefix}sender__isnull": False})
        & ~Q(**{f"{prefix}sender": user})
        & Q(**{f"{prefix}kind__in": [ChatMessage.Kind.TEXT, ChatMessage.Kind.BOOKING_INVITE]})
    )


class StartChatView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        student = getattr(request.user, "student_profile", None)
        if not student:
            return Response({"error": "Only students can start a chat."}, status=status.HTTP_403_FORBIDDEN)
        therapist_id = request.data.get("therapist_id")
        therapist = get_object_or_404(TherapistProfile, id=therapist_id, status=TherapistProfile.Status.APPROVED)
        thread, _ = ChatThread.objects.get_or_create(
            student=student,
            therapist=therapist,
            defaults={"intro_limit": 10 if therapist.type == TherapistProfile.Type.PRIVATE else None},
        )
        return Response({"thread_id": str(thread.id)}, status=status.HTTP_200_OK)


class ChatThreadListView(generics.ListAPIView):
    serializer_class = ChatThreadSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return thread_queryset(self.request.user)


class ChatDetailView(generics.RetrieveAPIView):
    serializer_class = ChatThreadSerializer
    permission_classes = [IsAuthenticated]
    lookup_url_kwarg = "pk"

    def get_queryset(self):
        return thread_queryset(self.request.user, since=self.get_since())

    def get_since(self):
        """Allow polling clients to request only messages newer than a timestamp."""
        raw = self.request.query_params.get("after")
        if not raw:
            return None
        parsed = parse_datetime(raw)
        if parsed is None:
            return None
        if timezone.is_naive(parsed):
            parsed = timezone.make_aware(parsed)
        return parsed


class SendMessageView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, thread_id):
        serializer = SendMessageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated_data = cast(dict[str, str], serializer.validated_data)
        thread = get_object_or_404(visible_threads(request.user), id=thread_id)
        if thread.lock_state(request.user) == "locked":
            return Response({"error": "Chat is locked. You must book a session to continue."}, status=status.HTTP_403_FORBIDDEN)
        recipient = thread.therapist.user if request.user.role == "student" else thread.student.user
        with transaction.atomic():
            message = ChatMessage.objects.create(
                thread=thread,
                sender=request.user,
                body=validated_data["body"],
                kind=ChatMessage.Kind.TEXT,
            )
            Notification.objects.create(
                user=recipient,
                type="new_message",
                body="You have a new message in your Begani chat.",
            )
        return Response({"id": str(message.id), "status": "sent"}, status=status.HTTP_201_CREATED)


class UnreadSummaryView(APIView):
    """How many unread messages the signed-in person has. Cheap enough to poll for the menu dot."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        threads = visible_threads(request.user).annotate(unread=Count("messages", filter=unread_filter(request.user)))
        counts = {str(t.pk): t.unread for t in threads if t.unread}
        return Response({"total": sum(counts.values()), "threads": counts})


class MarkThreadReadView(APIView):
    """Opening a chat marks the other person's messages as read."""

    permission_classes = [IsAuthenticated]

    def post(self, request, thread_id):
        thread = get_object_or_404(visible_threads(request.user), id=thread_id)
        updated = (
            ChatMessage.objects.filter(thread=thread)
            .filter(unread_filter(request.user, prefix=""))
            .update(read_at=timezone.now())
        )
        return Response({"marked": updated})
