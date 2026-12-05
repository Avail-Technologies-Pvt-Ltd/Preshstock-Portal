from django.urls import path
from .views import (
    PairTerminalView,
    SyncCatalogDeltaView,
    SyncStockValuationsView,
    SyncSummariesView,
)

urlpatterns = [
    path("pair", PairTerminalView.as_view(), name="sync-pair"),
    path("summaries", SyncSummariesView.as_view(), name="sync-summaries"),
    path("stock-valuations", SyncStockValuationsView.as_view(), name="sync-stock-valuations"),
    path("catalog", SyncCatalogDeltaView.as_view(), name="sync-catalog"),
]
