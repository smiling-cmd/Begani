from rest_framework import serializers

from .models import ChatMessage, ChatThread


class ChatMessageSerializer(serializers.ModelSerializer):
    sender_role = serializers.CharField(source="sender.role", read_only=True, allow_null=True)

    class Meta:
        model = ChatMessage
        fields = ("id", "sender_role", "body", "sent_at")


class ChatThreadSerializer(serializers.ModelSerializer):
    therapist_name = serializers.CharField(source="therapist.display_name", read_only=True)
    student_alias = serializers.CharField(source="student.alias", read_only=True)
    messages = ChatMessageSerializer(many=True, read_only=True)
    unread_count = serializers.IntegerField(read_only=True, default=0)

    chat_locked = serializers.SerializerMethodField()
    lock_reason = serializers.SerializerMethodField()
    free_messages_left = serializers.SerializerMethodField()
    free_messages_total = serializers.SerializerMethodField()

    class Meta:
        model = ChatThread
        fields = (
            "id", "therapist_name", "student_alias", "messages", "unread_count",
            "chat_locked", "lock_reason", "free_messages_left", "free_messages_total",
        )

    def _status(self, obj):
        cache = self.context.setdefault("_chat_status", {})
        if obj.pk not in cache:
            request = self.context.get("request")
            cache[obj.pk] = obj.chat_status(request.user) if request else {}
        return cache[obj.pk]

    def get_chat_locked(self, obj):
        return self._status(obj).get("chat_locked", False)

    def get_lock_reason(self, obj):
        return self._status(obj).get("lock_reason", "")

    def get_free_messages_left(self, obj):
        return self._status(obj).get("free_messages_left")

    def get_free_messages_total(self, obj):
        return self._status(obj).get("free_messages_total")


class SendMessageSerializer(serializers.Serializer):
    body = serializers.CharField(trim_whitespace=True, max_length=5000)

