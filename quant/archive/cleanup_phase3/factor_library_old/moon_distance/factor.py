"""
Moon Distance Factor
====================
Factor based on lunar distance (perigee/apogee).
"""
import math
from datetime import datetime
from typing import Dict


class MoonDistance:
    """
    月球距离因子

    远地点时收益更好，近地点时收益更差
    """

    def __init__(self):
        self.name = 'moon_distance'
        self.version = '1.0'
        self.anomalistic_month = 27.554549  # 近地点周期(天)
        self.reference_date = datetime(2000, 1, 10, 0, 0)

    def calculate(self, dt: datetime) -> float:
        """
        Calculate lunar distance for given datetime.

        Args:
            dt: datetime to calculate for

        Returns:
            distance between 0 and 1 (0=closest/perigee, 1=farthest/apogee)
        """
        delta = dt - self.reference_date
        days = delta.total_seconds() / 86400
        phase = (days % self.anomalistic_month) / self.anomalistic_month
        distance = 0.5 + 0.5 * math.cos(2 * math.pi * phase)
        return distance

    def get_signal(self, dt: datetime) -> int:
        """
        Get trading signal for given datetime.

        Args:
            dt: datetime to get signal for

        Returns:
            1 for long (apogee), -1 for short (perigee)
        """
        distance = self.calculate(dt)
        # Far (apogee) = long, Close (perigee) = short
        return 1 if distance > 0.5 else -1

    def get_phase_name(self, dt: datetime) -> str:
        """
        Get phase name.

        Args:
            dt: datetime to get phase for

        Returns:
            phase name: 'perigee', 'middle', or 'apogee'
        """
        distance = self.calculate(dt)
        if distance < 0.3:
            return 'perigee'
        elif distance > 0.7:
            return 'apogee'
        else:
            return 'middle'

    def get_details(self, dt: datetime) -> Dict:
        """
        Get detailed information about the factor at given time.

        Args:
            dt: datetime to get details for

        Returns:
            dict with distance, signal, phase
        """
        distance = self.calculate(dt)
        signal = self.get_signal(dt)
        phase = self.get_phase_name(dt)

        return {
            'factor': self.name,
            'timestamp': dt.isoformat(),
            'distance': round(distance, 4),
            'signal': signal,
            'phase': phase,
        }


def get_factor():
    """Get factor instance."""
    return MoonDistance()


# Example usage
if __name__ == '__main__':
    factor = MoonDistance()

    # Test with current time
    now = datetime.now()
    details = factor.get_details(now)
    print(f"Current lunar distance: {details}")

    # Test with multiple dates
    test_dates = [
        datetime(2024, 1, 1),
        datetime(2024, 4, 1),
        datetime(2024, 7, 1),
        datetime(2024, 10, 1),
    ]

    print("\nLunar distance by quarter:")
    for dt in test_dates:
        details = factor.get_details(dt)
        print(f"  {dt.strftime('%Y-%m-%d')}: dist={details['distance']:.4f} signal={details['signal']:>2} phase={details['phase']}")
