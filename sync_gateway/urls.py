from django.urls import path
from .views import (
    PairTerminalView,
    SyncCatalogDeltaView,
    SyncExpensesView,
    SyncStockValuationsView,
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
]
