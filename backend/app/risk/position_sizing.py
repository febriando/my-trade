import math
from app.models.risk import SymbolSpec
from app.core.logging import logger


class PositionSizer:
    """
    Calculates precise order volume (lot size) based on account equity,
    risk percentage, stop loss distance, and broker symbol specifications.
    """

    @staticmethod
    def calculate_lot_size(
        equity: float,
        risk_pct: float,
        entry_price: float,
        stop_loss: float,
        spec: SymbolSpec,
        max_allowed_volume: float | None = None
    ) -> tuple[float, float]:
        """
        Calculates position volume.
        Returns tuple: (volume, risk_amount_currency)
        """
        if equity <= 0:
            return 0.0, 0.0

        sl_distance = abs(entry_price - stop_loss)
        if sl_distance <= 0:
            return 0.0, 0.0

        if spec.tick_size <= 0 or spec.tick_value <= 0 or spec.lot_step <= 0:
            logger.error(f"Invalid symbol specification for {spec.name}: tick_size={spec.tick_size}, tick_value={spec.tick_value}")
            return 0.0, 0.0

        # Maximum cash risk allowed for this trade
        max_risk_amount = equity * risk_pct

        # Ticks in stop loss distance
        ticks_at_risk = sl_distance / spec.tick_size

        # Cash loss per 1.0 standard lot
        loss_per_lot = ticks_at_risk * spec.tick_value

        if loss_per_lot <= 0:
            return 0.0, 0.0

        raw_lot = max_risk_amount / loss_per_lot

        # Round down to nearest lot_step to never exceed risk threshold
        steps = math.floor(raw_lot / spec.lot_step)
        quantized_lot = round(steps * spec.lot_step, 4)

        # Apply maximum allowed exposure cap if configured (firm-wide or symbol limit)
        if max_allowed_volume is not None:
            if max_allowed_volume <= 0:
                return 0.0, 0.0
            if quantized_lot > max_allowed_volume:
                steps_capped = math.floor(max_allowed_volume / spec.lot_step)
                quantized_lot = round(steps_capped * spec.lot_step, 4)

        # Apply broker min and max boundaries
        if quantized_lot < spec.min_lot:
            # If minimum lot exceeds permissible risk by more than 20%, reject trade
            min_lot_loss = spec.min_lot * loss_per_lot
            if min_lot_loss > (max_risk_amount * 1.2):
                return 0.0, max_risk_amount
            quantized_lot = spec.min_lot

        if quantized_lot > spec.max_lot:
            quantized_lot = spec.max_lot

        actual_risk = quantized_lot * loss_per_lot
        return quantized_lot, actual_risk
