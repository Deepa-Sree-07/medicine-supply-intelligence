"""Module A: Predictive Demand Forecasting, Walk-Forward Backtesting & Stockout Risk Engine."""

from dataclasses import asdict, dataclass
from datetime import date, timedelta
import math

import numpy as np
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import REFERENCE_DATE
from app.models import (
    ConsumptionRecord,
    Facility,
    FacilityMedicineConfig,
    Medicine,
    MedicineBatch,
    ProcurementOrder,
    Supplier,
)

BACKTEST_DAYS = 14
DEFAULT_HORIZON_DAYS = 30
Z_80 = 1.2816
Z_95 = 1.9600


@dataclass
class BacktestPoint:
    date: str
    actual: float
    baseline_pred: float
    holt_pred: float
    ridge_pred: float
    selected_pred: float


@dataclass
class ForecastPoint:
    day_index: int
    date: str
    predicted_demand: float
    lower_80: float
    upper_80: float
    lower_95: float
    upper_95: float
    projected_available_stock: float


@dataclass
class FacilityMedicineForecast:
    facility_id: int
    facility_code: str
    facility_name: str
    medicine_id: int
    sku_code: str
    medicine_name: str
    unit: str
    storage_requirement: str
    criticality_tier: str
    criticality_weight: float
    min_safety_days: int
    reorder_point_days: int
    avg_daily_consumption: float
    forecasted_daily_demand: float
    forecasted_14d_demand: float
    total_on_hand: int
    total_reserved: int
    total_available: int
    days_of_stock_remaining: float
    predicted_stockout_date: str | None
    supplier_lead_time_days: int
    earliest_po_arrival_date: str | None
    open_po_qty: int
    stockout_before_po_arrival: bool
    stockout_risk: str
    priority_score: float
    selected_model: str
    model_mae: float
    model_rmse: float
    baseline_mae: float
    baseline_rmse: float
    holt_mae: float
    holt_rmse: float
    ridge_mae: float
    ridge_rmse: float
    mae_vs_baseline_pct: float
    residual_std: float
    backtest_series: list[dict]
    forecast_series: list[dict]

    def to_dict(self) -> dict:
        return asdict(self)


def _metrics(actual: np.ndarray, pred: np.ndarray) -> tuple[float, float]:
    err = actual - pred
    mae = float(np.mean(np.abs(err)))
    rmse = float(np.sqrt(np.mean(err ** 2)))
    return round(mae, 3), round(rmse, 3)


def _predict_baseline_7d(history: np.ndarray) -> float:
    window = history[-7:] if len(history) >= 7 else history
    return float(np.mean(window))


def _fit_predict_holt(history: np.ndarray, steps: int = 1) -> list[float]:
    """Double exponential smoothing (Holt's linear trend with damped trend)."""
    if len(history) < 2:
        val = float(history[-1]) if len(history) else 0.0
        return [max(0.0, val)] * steps

    alpha = 0.28
    beta = 0.08
    phi = 0.90  # Mild damping prevents runaway linear extrapolation over 30 days
    level = float(history[0])
    trend = float(history[1] - history[0]) * 0.5

    for val in history[1:]:
        prev_level = level
        level = alpha * float(val) + (1.0 - alpha) * (level + phi * trend)
        trend = beta * (level - prev_level) + (1.0 - beta) * (phi * trend)

    preds = []
    damp_sum = 0.0
    for h in range(1, steps + 1):
        damp_sum += phi ** h
        preds.append(max(0.0, level + damp_sum * trend))
    return preds


def _build_ridge_row(series: list[float], idx: int, target_date: date, total_len: int) -> list[float]:
    lag_1 = series[idx - 1]
    lag_7 = series[idx - 7] if idx >= 7 else series[0]
    w7 = series[max(0, idx - 7) : idx]
    w14 = series[max(0, idx - 14) : idx]
    roll_mean_7 = float(np.mean(w7))
    roll_std_7 = float(np.std(w7)) if len(w7) > 1 else 0.0
    roll_mean_14 = float(np.mean(w14))
    dow = target_date.weekday()
    dow_sin = math.sin(2.0 * math.pi * dow / 7.0)
    dow_cos = math.cos(2.0 * math.pi * dow / 7.0)
    is_weekend = 1.0 if dow >= 5 else 0.0
    trend_idx = idx / max(1.0, float(total_len))
    return [lag_1, lag_7, roll_mean_7, roll_std_7, roll_mean_14, dow_sin, dow_cos, is_weekend, trend_idx]


def _build_ridge_matrix(series: list[float], dates: list[date]) -> tuple[np.ndarray, np.ndarray]:
    """Pre-compute feature matrix X and target vector y once per series."""
    total_len = len(series)
    rows = []
    targets = []
    for i in range(14, total_len):
        rows.append(_build_ridge_row(series, i, dates[i], total_len))
        targets.append(series[i])
    return np.asarray(rows, dtype=float), np.asarray(targets, dtype=float)


def _fit_predict_ridge_slice(
    X_full: np.ndarray,
    y_full: np.ndarray,
    split_row_idx: int,
) -> float:
    """Fit Ridge on pre-built prefix rows [:split_row_idx] and predict row [split_row_idx]."""
    X_train = X_full[:split_row_idx]
    y_train = y_full[:split_row_idx]
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X_train)
    model = Ridge(alpha=2.0)
    model.fit(X_scaled, y_train)
    return max(0.0, float(model.predict(scaler.transform(X_full[split_row_idx : split_row_idx + 1]))[0]))


def _fit_ridge_model(history: list[float], dates: list[date]) -> tuple[Ridge, StandardScaler] | None:
    if len(history) < 21:
        return None
    X_arr, y_arr = _build_ridge_matrix(history, dates)
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X_arr)
    model = Ridge(alpha=2.0)
    model.fit(X_scaled, y_arr)
    return model, scaler


def _forecast_ridge_steps(
    history: list[float],
    dates: list[date],
    steps: int,
) -> list[float]:
    fitted = _fit_ridge_model(history, dates)
    if fitted is None:
        base = _predict_baseline_7d(np.asarray(history, dtype=float))
        return [base] * steps

    model, scaler = fitted
    extended = list(history)
    base_total = len(history)
    last_date = dates[-1]
    preds = []
    for h in range(1, steps + 1):
        target_d = last_date + timedelta(days=h)
        idx = len(extended)
        row = np.asarray([_build_ridge_row(extended, idx, target_d, base_total)], dtype=float)
        pred = float(model.predict(scaler.transform(row))[0])
        pred = max(0.0, pred)
        preds.append(pred)
        extended.append(pred)
    return preds


def _simulate_fefo_stock_curve(
    batches: list[MedicineBatch],
    daily_demand: list[float],
    reference_date: date,
) -> tuple[list[float], float, str | None]:
    """Simulate day-by-day FEFO consumption over non-expired unreserved batches."""
    pool = [
        {"expiry_date": b.expiry_date, "qty": float(b.available_qty)}
        for b in sorted(batches, key=lambda x: x.expiry_date)
        if b.status == "ACTIVE" and b.expiry_date > reference_date and b.available_qty > 0
    ]

    stock_curve: list[float] = []
    stockout_day: int | None = None
    total_initial = sum(item["qty"] for item in pool)
    avg_demand = float(np.mean(daily_demand)) if daily_demand else 0.0

    for day_idx, demand in enumerate(daily_demand, start=1):
        current_date = reference_date + timedelta(days=day_idx - 1)
        # Drop batches expired by current_date
        for item in pool:
            if item["expiry_date"] <= current_date:
                item["qty"] = 0.0

        remaining_need = demand
        for item in pool:
            if item["qty"] <= 0 or remaining_need <= 0:
                continue
            used = min(item["qty"], remaining_need)
            item["qty"] -= used
            remaining_need -= used

        end_of_day_stock = sum(item["qty"] for item in pool)
        stock_curve.append(round(end_of_day_stock, 2))
        if remaining_need > 1e-6 and stockout_day is None:
            stockout_day = day_idx

    if avg_demand <= 1e-6:
        dosr = 999.0 if total_initial > 0 else 0.0
        return stock_curve, dosr, None

    if stockout_day is not None:
        # Fractional precision on stockout day
        prev_stock = total_initial if stockout_day == 1 else stock_curve[stockout_day - 2]
        day_demand = max(1e-6, daily_demand[stockout_day - 1])
        dosr = round((stockout_day - 1) + min(1.0, prev_stock / day_demand), 2)
        stockout_date_str = (reference_date + timedelta(days=stockout_day - 1)).isoformat()
    else:
        tail_stock = stock_curve[-1] if stock_curve else total_initial
        dosr = round(len(daily_demand) + (tail_stock / avg_demand), 2)
        stockout_date_str = None

    return stock_curve, dosr, stockout_date_str


def evaluate_and_forecast_pair(
    session: Session,
    facility: Facility,
    medicine: Medicine,
    config: FacilityMedicineConfig,
    suppliers_by_id: dict[int, Supplier],
    horizon_days: int = DEFAULT_HORIZON_DAYS,
    reference_date: date = REFERENCE_DATE,
    *,
    preloaded_records: list[ConsumptionRecord] | None = None,
    preloaded_batches: list[MedicineBatch] | None = None,
    preloaded_open_pos: list[ProcurementOrder] | None = None,
) -> FacilityMedicineForecast:
    """Run walk-forward backtest + forecast + FEFO stockout risk for one (facility, medicine)."""
    if preloaded_records is not None:
        records = preloaded_records
    else:
        records = session.execute(
            select(ConsumptionRecord)
            .where(
                ConsumptionRecord.facility_id == facility.id,
                ConsumptionRecord.medicine_id == medicine.id,
                ConsumptionRecord.record_date <= reference_date,
            )
            .order_by(ConsumptionRecord.record_date.asc())
        ).scalars().all()

    dates = [r.record_date for r in records]
    series = [float(r.quantity_consumed) for r in records]
    arr = np.asarray(series, dtype=float)

    if preloaded_batches is not None:
        batches = preloaded_batches
    else:
        batches = session.execute(
            select(MedicineBatch).where(
                MedicineBatch.facility_id == facility.id,
                MedicineBatch.medicine_id == medicine.id,
            )
        ).scalars().all()

    active_batches = [
        b for b in batches if b.status == "ACTIVE" and b.expiry_date > reference_date
    ]
    total_on_hand = sum(b.quantity_on_hand for b in active_batches)
    total_reserved = sum(b.reserved_qty for b in active_batches)
    total_available = sum(b.available_qty for b in active_batches)

    # Supplier lead time from stocked batches or compatible vendor
    supplier_ids = [b.supplier_id for b in batches if b.supplier_id is not None]
    if supplier_ids:
        lead_time = suppliers_by_id[supplier_ids[0]].base_lead_time_days
    else:
        compatible = [
            s.base_lead_time_days
            for s in suppliers_by_id.values()
            if medicine.storage_requirement != "COLD_CHAIN_2_8C" or s.supports_cold_chain
        ]
        lead_time = min(compatible) if compatible else 7

    if preloaded_open_pos is not None:
        open_pos = preloaded_open_pos
    else:
        open_pos = session.execute(
            select(ProcurementOrder)
            .where(
                ProcurementOrder.facility_id == facility.id,
                ProcurementOrder.medicine_id == medicine.id,
                ProcurementOrder.status.in_(["APPROVED", "IN_TRANSIT"]),
                ProcurementOrder.expected_arrival_date > reference_date,
            )
            .order_by(ProcurementOrder.expected_arrival_date.asc())
        ).scalars().all()
    open_po_qty = sum(po.quantity_ordered for po in open_pos)
    earliest_po_date = open_pos[0].expected_arrival_date if open_pos else None

    # Zero-demand case (e.g., cold-chain SKU at non-cold-chain clinic)
    if len(arr) == 0 or float(np.sum(arr)) == 0.0:
        return FacilityMedicineForecast(
            facility_id=facility.id,
            facility_code=facility.code,
            facility_name=facility.name,
            medicine_id=medicine.id,
            sku_code=medicine.sku_code,
            medicine_name=medicine.generic_name,
            unit=medicine.unit,
            storage_requirement=medicine.storage_requirement,
            criticality_tier=config.criticality_tier,
            criticality_weight=config.criticality_weight,
            min_safety_days=config.min_safety_days,
            reorder_point_days=config.reorder_point_days,
            avg_daily_consumption=0.0,
            forecasted_daily_demand=0.0,
            forecasted_14d_demand=0.0,
            total_on_hand=total_on_hand,
            total_reserved=total_reserved,
            total_available=total_available,
            days_of_stock_remaining=999.0 if total_available > 0 else 0.0,
            predicted_stockout_date=None,
            supplier_lead_time_days=lead_time,
            earliest_po_arrival_date=earliest_po_date.isoformat() if earliest_po_date else None,
            open_po_qty=open_po_qty,
            stockout_before_po_arrival=False,
            stockout_risk="LOW",
            priority_score=0.0,
            selected_model="ZeroDemandPolicy",
            model_mae=0.0,
            model_rmse=0.0,
            baseline_mae=0.0,
            baseline_rmse=0.0,
            holt_mae=0.0,
            holt_rmse=0.0,
            ridge_mae=0.0,
            ridge_rmse=0.0,
            mae_vs_baseline_pct=0.0,
            residual_std=0.0,
            backtest_series=[],
            forecast_series=[],
        )

    # Walk-forward backtesting over last BACKTEST_DAYS
    bt_len = min(BACKTEST_DAYS, max(5, len(series) // 5))
    split_start = len(series) - bt_len
    X_full, y_full = _build_ridge_matrix(series, dates) if len(series) >= 21 else (None, None)

    actuals_bt, base_preds, holt_preds, ridge_preds = [], [], [], []
    for t in range(split_start, len(series)):
        prefix_vals = series[:t]
        actuals_bt.append(series[t])
        base_preds.append(_predict_baseline_7d(np.asarray(prefix_vals, dtype=float)))
        holt_preds.append(_fit_predict_holt(np.asarray(prefix_vals, dtype=float), steps=1)[0])
        if X_full is not None and (t - 14) >= 7:
            ridge_preds.append(_fit_predict_ridge_slice(X_full, y_full, t - 14))
        else:
            ridge_preds.append(base_preds[-1])

    actual_arr = np.asarray(actuals_bt, dtype=float)
    base_arr = np.asarray(base_preds, dtype=float)
    holt_arr = np.asarray(holt_preds, dtype=float)
    ridge_arr = np.asarray(ridge_preds, dtype=float)

    base_mae, base_rmse = _metrics(actual_arr, base_arr)
    holt_mae, holt_rmse = _metrics(actual_arr, holt_arr)
    ridge_mae, ridge_rmse = _metrics(actual_arr, ridge_arr)

    candidates = [
        ("RidgeLagForecaster", ridge_mae, ridge_rmse, ridge_arr),
        ("HoltLinearTrend", holt_mae, holt_rmse, holt_arr),
        ("Baseline7dMA", base_mae, base_rmse, base_arr),
    ]
    selected_name, sel_mae, sel_rmse, sel_bt_arr = min(candidates, key=lambda c: (c[1], c[2]))

    if base_mae > 1e-6:
        mae_improvement_pct = round(((base_mae - sel_mae) / base_mae) * 100.0, 2)
    else:
        mae_improvement_pct = 0.0

    residuals = actual_arr - sel_bt_arr
    residual_std = max(0.5, float(np.std(residuals, ddof=1)) if len(residuals) > 1 else sel_rmse)

    # Generate future horizon forecasts from full history using selected model
    if selected_name == "RidgeLagForecaster":
        future_mean = _forecast_ridge_steps(series, dates, steps=horizon_days)
    elif selected_name == "HoltLinearTrend":
        future_mean = _fit_predict_holt(arr, steps=horizon_days)
    else:
        b_val = _predict_baseline_7d(arr)
        future_mean = [b_val] * horizon_days

    stock_curve, dosr, stockout_date_str = _simulate_fefo_stock_curve(
        active_batches, future_mean, reference_date
    )

    backtest_series = [
        asdict(
            BacktestPoint(
                date=dates[split_start + i].isoformat(),
                actual=round(actuals_bt[i], 2),
                baseline_pred=round(base_preds[i], 2),
                holt_pred=round(holt_preds[i], 2),
                ridge_pred=round(ridge_preds[i], 2),
                selected_pred=round(float(sel_bt_arr[i]), 2),
            )
        )
        for i in range(bt_len)
    ]

    forecast_series = []
    for h in range(horizon_days):
        sigma_h = residual_std * math.sqrt(1.0 + 0.04 * h)
        yhat = future_mean[h]
        forecast_series.append(
            asdict(
                ForecastPoint(
                    day_index=h + 1,
                    date=(reference_date + timedelta(days=h + 1)).isoformat(),
                    predicted_demand=round(yhat, 2),
                    lower_80=round(max(0.0, yhat - Z_80 * sigma_h), 2),
                    upper_80=round(yhat + Z_80 * sigma_h, 2),
                    lower_95=round(max(0.0, yhat - Z_95 * sigma_h), 2),
                    upper_95=round(yhat + Z_95 * sigma_h, 2),
                    projected_available_stock=stock_curve[h],
                )
            )
        )

    avg_hist = float(np.mean(arr[-30:])) if len(arr) >= 30 else float(np.mean(arr))
    avg_forecast = float(np.mean(future_mean[:14]))

    stockout_before_po = False
    if stockout_date_str is not None:
        so_date = date.fromisoformat(stockout_date_str)
        if earliest_po_date is not None:
            stockout_before_po = so_date < earliest_po_date
        else:
            stockout_before_po = dosr <= lead_time

    if dosr <= max(2.0, config.min_safety_days * 0.5) or (dosr <= lead_time and stockout_before_po):
        risk = "CRITICAL"
        risk_base = 100.0
    elif dosr <= lead_time + (config.min_safety_days * 0.5) or (
        earliest_po_date is not None and stockout_before_po
    ):
        risk = "HIGH"
        risk_base = 75.0
    elif dosr <= lead_time + config.min_safety_days:
        risk = "MODERATE"
        risk_base = 45.0
    else:
        risk = "LOW"
        risk_base = 15.0

    urgency_bonus = max(0.0, 20.0 - min(20.0, dosr))
    priority_score = round((risk_base + urgency_bonus) * config.criticality_weight, 2)

    return FacilityMedicineForecast(
        facility_id=facility.id,
        facility_code=facility.code,
        facility_name=facility.name,
        medicine_id=medicine.id,
        sku_code=medicine.sku_code,
        medicine_name=medicine.generic_name,
        unit=medicine.unit,
        storage_requirement=medicine.storage_requirement,
        criticality_tier=config.criticality_tier,
        criticality_weight=config.criticality_weight,
        min_safety_days=config.min_safety_days,
        reorder_point_days=config.reorder_point_days,
        avg_daily_consumption=round(avg_hist, 2),
        forecasted_daily_demand=round(avg_forecast, 2),
        forecasted_14d_demand=round(sum(future_mean[:14]), 1),
        total_on_hand=total_on_hand,
        total_reserved=total_reserved,
        total_available=total_available,
        days_of_stock_remaining=dosr,
        predicted_stockout_date=stockout_date_str,
        supplier_lead_time_days=lead_time,
        earliest_po_arrival_date=earliest_po_date.isoformat() if earliest_po_date else None,
        open_po_qty=open_po_qty,
        stockout_before_po_arrival=stockout_before_po,
        stockout_risk=risk,
        priority_score=priority_score,
        selected_model=selected_name,
        model_mae=sel_mae,
        model_rmse=sel_rmse,
        baseline_mae=base_mae,
        baseline_rmse=base_rmse,
        holt_mae=holt_mae,
        holt_rmse=holt_rmse,
        ridge_mae=ridge_mae,
        ridge_rmse=ridge_rmse,
        mae_vs_baseline_pct=mae_improvement_pct,
        residual_std=round(residual_std, 3),
        backtest_series=backtest_series,
        forecast_series=forecast_series,
    )


def run_network_forecasts(
    session: Session,
    *,
    facility_id: int | None = None,
    medicine_id: int | None = None,
    horizon_days: int = DEFAULT_HORIZON_DAYS,
    reference_date: date = REFERENCE_DATE,
) -> list[FacilityMedicineForecast]:
    """Compute forecasts and stockout risk across the facility-medicine matrix, sorted by priority."""
    fac_stmt = select(Facility)
    if facility_id is not None:
        fac_stmt = fac_stmt.where(Facility.id == facility_id)
    facilities = session.execute(fac_stmt.order_by(Facility.id)).scalars().all()

    med_stmt = select(Medicine)
    if medicine_id is not None:
        med_stmt = med_stmt.where(Medicine.id == medicine_id)
    medicines = session.execute(med_stmt.order_by(Medicine.id)).scalars().all()

    configs = {
        (c.facility_id, c.medicine_id): c
        for c in session.execute(select(FacilityMedicineConfig)).scalars().all()
    }
    suppliers_by_id = {s.id: s for s in session.execute(select(Supplier)).scalars().all()}

    # Batch-load records, batches, and open POs in 3 queries instead of 240
    rec_stmt = select(ConsumptionRecord).where(ConsumptionRecord.record_date <= reference_date)
    if facility_id is not None:
        rec_stmt = rec_stmt.where(ConsumptionRecord.facility_id == facility_id)
    if medicine_id is not None:
        rec_stmt = rec_stmt.where(ConsumptionRecord.medicine_id == medicine_id)
    records_by_pair: dict[tuple[int, int], list[ConsumptionRecord]] = {}
    for rec in session.execute(rec_stmt.order_by(ConsumptionRecord.record_date.asc())).scalars().all():
        records_by_pair.setdefault((rec.facility_id, rec.medicine_id), []).append(rec)

    batch_stmt = select(MedicineBatch)
    if facility_id is not None:
        batch_stmt = batch_stmt.where(MedicineBatch.facility_id == facility_id)
    if medicine_id is not None:
        batch_stmt = batch_stmt.where(MedicineBatch.medicine_id == medicine_id)
    batches_by_pair: dict[tuple[int, int], list[MedicineBatch]] = {}
    for b in session.execute(batch_stmt).scalars().all():
        batches_by_pair.setdefault((b.facility_id, b.medicine_id), []).append(b)

    po_stmt = select(ProcurementOrder).where(
        ProcurementOrder.status.in_(["APPROVED", "IN_TRANSIT"]),
        ProcurementOrder.expected_arrival_date > reference_date,
    )
    if facility_id is not None:
        po_stmt = po_stmt.where(ProcurementOrder.facility_id == facility_id)
    if medicine_id is not None:
        po_stmt = po_stmt.where(ProcurementOrder.medicine_id == medicine_id)
    pos_by_pair: dict[tuple[int, int], list[ProcurementOrder]] = {}
    for po in session.execute(po_stmt.order_by(ProcurementOrder.expected_arrival_date.asc())).scalars().all():
        pos_by_pair.setdefault((po.facility_id, po.medicine_id), []).append(po)

    results: list[FacilityMedicineForecast] = []
    for fac in facilities:
        for med in medicines:
            cfg = configs.get((fac.id, med.id))
            if cfg is None:
                continue
            results.append(
                evaluate_and_forecast_pair(
                    session,
                    fac,
                    med,
                    cfg,
                    suppliers_by_id,
                    horizon_days=horizon_days,
                    reference_date=reference_date,
                    preloaded_records=records_by_pair.get((fac.id, med.id), []),
                    preloaded_batches=batches_by_pair.get((fac.id, med.id), []),
                    preloaded_open_pos=pos_by_pair.get((fac.id, med.id), []),
                )
            )

    results.sort(key=lambda r: (-r.priority_score, r.days_of_stock_remaining))
    return results
