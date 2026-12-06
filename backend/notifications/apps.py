from django.apps import AppConfig


class NotificationsConfig(AppConfig):
    name = 'notifications'

    def ready(self):
        from django.db.models.signals import post_save

        from .emailer import on_notification_created
        from .models import Notification

        post_save.connect(on_notification_created, sender=Notification, dispatch_uid="notification_email")
