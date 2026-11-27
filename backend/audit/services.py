from .models import AuditLog


def client_ip(request):
    if request is None:
        return None
    return request.META.get("REMOTE_ADDR") or None


def record_event(
    action,
    *,
    request=None,
    actor=None,
    username="",
    obj=None,
    object_type="",
    object_id="",
    summary="",
):
    if actor is None and request is not None:
        request_user = getattr(request, "user", None)
        if request_user is not None and request_user.is_authenticated:
            actor = request_user
    if obj is not None:
        object_type = object_type or obj._meta.verbose_name.title()
        object_id = object_id or str(obj.pk)
        summary = summary or str(obj)

    return AuditLog.objects.create(
        actor=actor if actor is not None and actor.pk else None,
        actor_username=(actor.get_username() if actor is not None else username)[:150],
        action=action,
        object_type=object_type[:60],
        object_id=str(object_id)[:64],
        summary=summary[:255],
        ip_address=client_ip(request),
    )
