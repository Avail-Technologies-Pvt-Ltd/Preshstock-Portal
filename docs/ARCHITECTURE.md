# FreshStock — Architecture, Sync Contract & Thermal Printing Guide

## 1. System Overview

- **Offline-First Tablet (`android/`)**: Kotlin + Jetpack Compose + Room (SQLite WAL). Records all supplier invoices, FIFO batches, product descriptions, multi-UoM conversions (prioritizing `KG`), POS sales, batch allocations, payments, and print jobs locally. **No synced data is ever discarded.**
- **Cloud Sync API (`online-portal/api/`)**: Multi-company, multi-branch REST API receiving **daily/shift summaries** and **branch FIFO stock valuations**, while allowing companies to push catalog/price updates down to their branches.
- **Online Portal (`online-portal/web/`)**: Multi-company dashboard where an owner/manager logs into their company, switches across all branches or a single branch, and inspects synced revenue, FIFO gross profit, payment mixes, and stock values.

## 2. Database Migration & Upgrade Guarantee

1. Never change `applicationId` (`com.freshstock.pos`) or the release signing keystore.
2. Never call `fallbackToDestructiveMigration()` in Room.
3. Before Room opens a newer `version` on an existing DB, `PreUpgradeBackupHelper` executes `VACUUM INTO` to save a compacted pre-upgrade snapshot.
4. Every schema change is implemented as a deterministic `Migration(oldVersion, newVersion)` step and verified with automated migration tests.

## 3. Sync API Contract

### `POST /api/v1/sync/summaries`
Uploads aggregated daily sales & FIFO profit summaries from a branch terminal (`company_id` & `branch_id` derived from authenticated `x-device-token`). Idempotent upsert by `(branch_id, terminal_id, business_date)`.

```json
{
  "summaries": [
    {
      "id": "uuid",
      "businessDate": "2026-12-04",
      "transactionCount": 42,
      "voidCount": 1,
      "grossSalesCents": 185400,
      "discountCents": 2500,
      "taxCents": 0,
      "netSalesCents": 182900,
      "fifoCogsCents": 124600,
      "grossProfitCents": 58300,
      "paymentBreakdown": { "CASH": 120900, "MOBILE_MONEY": 62000 },
      "categoryBreakdown": [
        { "category": "Beef", "qtyBaseMilli": 118500, "uom": "KG", "salesCents": 135000 }
      ]
    }
  ]
}
```

### `POST /api/v1/sync/stock-valuations`
Uploads current stock quantities and exact FIFO cost & retail values per product for the terminal's branch.

```json
{
  "asOfTimestamp": "2026-12-04T16:15:00Z",
  "valuations": [
    {
      "productId": "uuid",
      "productName": "Beef T-Bone Steak",
      "productDescription": "Grade A bone-in steak",
      "baseUom": "KG",
      "qtyOnHandMilli": 42500,
      "stockCostValueCents": 276250,
      "stockRetailValueCents": 425000,
      "activeBatchCount": 2
    }
  ]
}
```

### `GET /api/v1/sync/catalog?since=<epochMs>`
Returns updated categories, products (including `description` and `baseUom`), and users scoped to the tablet's `company_id`.

## 4. Thermal Receipt Printing (ESC/POS)

- **Paper Widths**:
  - `58mm`: 32 characters per normal line (`Font A`)
  - `80mm`: 48 characters per normal line (`Font A`)
- **Transports**:
  - Bluetooth Classic SPP (`RFCOMM` UUID `00001101-0000-1000-8000-00805F9B34FB`)
  - USB OTG (`Android UsbManager` bulk endpoint)
  - LAN / Wi-Fi TCP socket (port `9100`)
- **Key Commands**: `ESC @` (initialize), `ESC a n` (align), `ESC E n` (bold), `GS ! n` (text size), `GS V 66 0` (feed & partial cut), `ESC p 0 25 250` (optional cash drawer pulse).
