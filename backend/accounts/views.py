from allauth.socialaccount.views import login_cancelled as allauth_login_cancelled

from .google_linking import GOOGLE_LINK_SESSION_KEY


def google_link_cancelled(request):
    request.session.pop(GOOGLE_LINK_SESSION_KEY, None)
    return allauth_login_cancelled(request)
