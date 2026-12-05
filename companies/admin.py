from django.contrib import admin
from .models import Branch, PairingCode, TabletStaff, Terminal


@admin.register(Branch)
class BranchAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "is_active")


@admin.register(Terminal)
class TerminalAdmin(admin.ModelAdmin):
    list_display = ("branch", "code", "device_name", "last_seen_at")


@admin.register(PairingCode)
class PairingCodeAdmin(admin.ModelAdmin):
    list_display = ("code", "branch", "terminal_code", "expires_at", "used_at")


@admin.register(TabletStaff)
class TabletStaffAdmin(admin.ModelAdmin):
    list_display = ("full_name", "role", "branch", "is_active")
