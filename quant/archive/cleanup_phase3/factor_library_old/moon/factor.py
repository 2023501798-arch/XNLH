"""
Moon Lunar Declination Factor
==============================
Factor based on lunar declination (north/south of equator).
"""
import math
from datetime import datetime
from typing import List, Dict


class MoonLunarDeclination:
    """
    月球赤纬因子

    月球在北半球时做多，南半球时做空
    """

    def __init__(self):
        self.name = 'moon_lunar_declination'
        self.version = '1.0'
        self.tropical_month =27.321661  # 月球回归周期(天)
        self.max_declination =28.5      # 最大赤纬(度)
        self.reference_date = datetime(2000,1,1,0,0)

    def calculate(self, dt: datetime) -> float:
        """
        Calculate lunar declination for given datetime.

        Args:
            dt: datetime to calculate for

        Returns:
            declination in degrees (-28.5 to +28.5)
        """
        delta = dt - self.reference_date
        days = delta.total_seconds() /86400
        declination = self.max_declination * math.sin(
            2 * math.pi * days / self.tropical_month
        )
        return declination

    def get_signal(self, dt: datetime) -> int:
        """
        Get trading signal for given datetime.

        Args:
            dt: datetime to get signal for

        Returns:
            1 for long (moon north), -1 for short (moon south)
        """
        declination = self.calculate(dt)
        return 1 if declination > 0 else -1

    def get_signal_strength(self, dt: datetime) -> float:
        """
        Get signal strength (0 to 1) based on declination magnitude.

        Args:
            dt: datetime to get signal strength for

        Returns:
            strength between 0 and 1
        """
        declination = abs(self.calculate(dt))
        return declination / self.max_declination

    def get_details(self, dt: datetime) -> Dict:
        """
        Get detailed information about the factor at given time.

        Args:
            dt: datetime to get details for

        Returns:
            dict with declination, signal, strength, phase
        """
        declination = self.calculate(dt)
        signal = self.get_signal(dt)
        strength = self.get_signal_strength(dt)

        # Determine phase
        if declination > 20:
            phase = 'extreme_north'
        elif declination > 10:
            phase = 'north'
        elif declination > 0:
            phase = 'slight_north'
        elif declination > -10:
            phase = 'slight_south'
        elif declination > -20:
            phase = 'south'
        else:
            phase = 'extreme_south'

        return {
            'factor': self.name,
            'timestamp': dt.isoformat(),
            'declination': round(declination, 4),
            'signal': signal,
            'strength': round(strength, 4),
            'phase': phase,
        }


def get_factor():
    """Get factor instance."""
    return MoonLunarDeclination()


# Example usage
if __name__ == '__main__':
    factor = MoonLunarDeclination()

    # Test with current time
    now = datetime.now()
    details = factor.get_details(now)
    print(f"Current lunar declination: {details}")

    # Test with multiple dates
    test_dates = [
        datetime(2024,1,1),
        datetime(2024,4,1),
        datetime(2024,7,1),
        datetime(2024,10,1),
    ]

    print("\nLunar declination by quarter:")
    for dt in test_dates:
        details = factor.get_details(dt)
        print(f"  {dt.strftime('%Y-%m-%d')}: decl={details['declination']:>7.2f}° signal={details['signal']:>2} phase={details['phase']}")
