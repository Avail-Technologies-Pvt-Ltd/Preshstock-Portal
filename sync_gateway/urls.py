from django.urls import path
from .views import (
    PairTerminalView,
    RedeemSubscriptionKeyView,
    SyncCatalogDeltaView,
    SyncCompletePasswordResetView,
    SyncDatabaseBackupView,
    SyncExpensesView,
    SyncOtpVerifyView,
    SyncStaffView,
    SyncStockValuationsView,
    SyncSubscriptionView,
    SyncSummariesView,
    SyncTransactionsView,
)

urlpatterns = [
    path("pair", PairTerminalView.as_view(), name="sync-pair"),
    path("summaries", SyncSummariesView.as_view(), name="sync-summaries"),
    path("stock-valuations", SyncStockValuationsView.as_view(), name="sync-stock-valuations"),
    path("expenses", SyncExpensesView.as_view(), name="sync-expenses"),
    path("transactions", SyncTransactionsView.as_view(), name="sync-transactions"),
    path("catalog", SyncCatalogDeltaView.as_view(), name="sync-catalog"),
    path("otp-verify", SyncOtpVerifyView.as_view(), name="sync-otp-verify"),
    path("staff", SyncStaffView.as_view(), name="sync-staff"),
    path("staff/complete-reset", SyncCompletePasswordResetView.as_view(), name="sync-staff-complete-reset"),
    path("backup", SyncDatabaseBackupView.as_view(), name="sync-backup"),
    path("subscription", SyncSubscriptionView.as_view(), name="sync-subscription"),
    path("subscription/redeem", RedeemSubscriptionKeyView.as_view(), name="sync-subscription-redeem"),
]
