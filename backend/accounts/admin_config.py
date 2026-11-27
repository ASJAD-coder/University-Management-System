from django.contrib.admin.apps import AdminConfig


class RoleBasedAdminConfig(AdminConfig):
    default_site = "accounts.admin_site.RoleBasedAdminSite"
