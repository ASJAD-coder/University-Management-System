from django.db import transaction
from django.db.models import ProtectedError
from rest_framework.exceptions import ValidationError

from .models import AuditLog
from .services import record_event


class AuditedViewSetMixin:
    """Writes an audit entry after every successful create, update and delete.

    List it first in a view's bases so it wraps the view's own save logic.
    Deleting a record that other records still reference returns a clear
    400 response instead of a server error.
    """

    def perform_create(self, serializer):
        super().perform_create(serializer)
        record_event(AuditLog.Action.CREATE, request=self.request, obj=serializer.instance)

    def perform_update(self, serializer):
        super().perform_update(serializer)
        record_event(AuditLog.Action.UPDATE, request=self.request, obj=serializer.instance)

    def perform_destroy(self, instance):
        object_type = instance._meta.verbose_name.title()
        object_id = str(instance.pk)
        summary = str(instance)
        try:
            with transaction.atomic():
                super().perform_destroy(instance)
        except ProtectedError as error:
            raise ValidationError(
                {
                    "detail": (
                        f"This {object_type.lower()} is used by other records and cannot be "
                        "deleted. Mark it inactive instead."
                    )
                }
            ) from error
        record_event(
            AuditLog.Action.DELETE,
            request=self.request,
            object_type=object_type,
            object_id=object_id,
            summary=summary,
        )
