from abc import ABC, abstractmethod
from typing import Optional, Dict, Any
import pandas as pd
from app.models.signal import SignalCreate


class BaseStrategy(ABC):
    """
    Abstract base interface for all trading strategies.
    Strategies strictly compute market logic and output trade signals.
    Strategies are strictly isolated from order placement and broker execution.
    """
    def __init__(self, name: str, timeframe: str = "M15", parameters: Optional[Dict[str, Any]] = None):
        self.name = name
        self.timeframe = timeframe
        self.parameters = parameters or {}

    @abstractmethod
    def analyze(self, symbol: str, df: pd.DataFrame) -> Optional[SignalCreate]:
        """
        Analyze incoming OHLCV market data and generate a proposed Signal.
        Returns None if no signal conditions are met.
        """
        pass
