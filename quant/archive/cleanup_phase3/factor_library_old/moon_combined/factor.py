"""
Moon Combined Factor
====================
Combined factor using lunar declination and lunar distance.
"""
import math
from datetime import datetime
from typing import Dict


class MoonCombined:
    """
    月球组合因子

    结合月球赤纬和月球距离
    月球北+远地点时最佳，月球南+近地点时最差
    """

    def __init__(self):
        self.name = 'moon_combined'
        self.version = '1.0'
        self.tropical_month = 27.321661      # 赤纬周期
        self.anomalistic_month = 27.554549   # 近地点周期
        self.reference_date = datetime(2000, 1, 6, 18, 14)

    def calculate_declination(self, dt: datetime) -> float:
        """Calculate lunar declination."""
        delta = dt - self.reference_date
        days = delta.total_seconds() / 86400
        return 28.5 * math.sin(2 * math.pi * days / self.tropical_month)

    def calculate_distance(self, dt: datetime) -> float:
        """Calculate lunar distance (0=perigee, 1=apogee)."""
        delta = dt - self.reference_date
        days = delta.total_seconds() / 86400
        phase = (days % self.anomalistic_month) / self.anomalistic_month
        return 0.5 + 0.5 * math.cos(2 * math.pi * phase)

    def get_signal(self, dt: datetime) -> int:
        """
        Get trading signal for given datetime.

        Args:
            dt: datetime to get signal for

        Returns:
            1 for long, -1 for short, 0 for neutral
        """
        declination = self.calculate_declination(dt)
        distance = self.calculate_distance(dt)

        # Moon north + far (apogee) = strong long
        if declination > 0 and distance > 0.5:
            return 1
        # Moon north + close (perigee) = long
        elif declination > 0:
            return 1
        # Moon south + far (apogee) = neutral
        elif distance > 0.5:
            return 0
        # Moon south + close (perigee) = strong short
        else:
            return -1

    def get_signal_strength(self, dt: datetime) -> float:
        """
        Get signal strength (0 to 1).

        Args:
            dt: datetime to get strength for

        Returns:
            strength between 0 and 1
        """
        declination = abs(self.calculate_declination(dt))
        distance = self.calculate_distance(dt)

        # Normalize declination (0-28.5 -> 0-1)
        decl_strength = declination / 28.5

        # Distance strength (far = strong)
        dist_strength = distance

        # Combined strength
        return (decl_strength + dist_strength) / 2

    def get_details(self, dt: datetime) -> Dict:
        """
        Get detailed information about the factor at given time.

        Args:
            dt: datetime to get details for

        Returns:
            dict with declination, distance, signal, strength, condition
        """
        declination = self.calculate_declination(dt)
        distance = self.calculate_distance(dt)
        signal = self.get_signal(dt)
        strength = self.get_signal_strength(dt)

        # Determine condition
        if declination > 10 and distance > 0.7:
            condition = 'best'      # Moon north + far
        elif declination > 10:
            condition = 'good'      # Moon north
        elif declination < -10 and distance < 0.3:
            condition = 'worst'     # Moon south + close
        elif declination < -10:
            condition = 'bad'       # Moon south
        else:
            condition = 'neutral'

        return {
            'factor': self.name,
            'timestamp': dt.isoformat(),
            'declination': round(declination, 4),
            'distance': round(distance, 4),
            'signal': signal,
            'strength': round(strength, 4),
            'condition': condition,
        }


def get_factor():
    """Get factor instance."""
    return MoonCombined()


# Example usage
if __name__ == '__main__':
    factor = MoonCombined()

    # Test with current time
    now = datetime.now()
    details = factor.get_details(now)
    print(f"Current combined moon: {details}")

    # Test with multiple dates
    test_dates = [
        datetime(2024, 1, 1),
        datetime(2024, 4, 1),
        datetime(2024, 7, 1),
        datetime(2024, 10, 1),
    ]

    print("\nCombined moon by quarter:")
    for dt in test_dates:
        details = factor.get_details(dt)
        print(f"  {dt.strftime('%Y-%m-%d')}: decl={details['declination']:>7.2f}° dist={details['distance']:.4f} signal={details['signal']:>2} condition={details['condition']}")
