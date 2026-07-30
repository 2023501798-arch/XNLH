import numpy as np

def main():
    print("=" * 85)
    print("      STATISTICAL DEMO: DISCRETE RATIO (20.8%) vs NP.PERCENTILE THRESHOLD      ")
    print("=" * 85)

    # Simulated 24 window factor values (sorted)
    window = np.sort(np.random.normal(0, 0.02, 24))
    
    # In a 24-element array, 20% rank is index 4.6 (between element 4 and element 5)
    p_low = np.percentile(window, 20)

    # Suppose current value is slightly below p_low (so current <= p_low -> SHORT)
    current = p_low - 1e-6

    # 1. Discrete ratio: count how many items in window are strictly less than current
    ratio = (window < current).mean()

    print(f"Window elements count : 24")
    print(f"20% Percentile (p_low): {p_low:.6f}")
    print(f"Current Value        : {current:.6f}")
    print(f"Is current <= p_low?  : {current <= p_low}  ---> Triggers SHORT!")
    print(f"Discrete ratio (pct)  : (window < current).mean() = {ratio*100:.2f}%")
    print(f"Explanation           : Exactly 5 out of 24 elements are smaller (5/24 = 20.83% -> 20.8%)")

if __name__ == '__main__':
    main()
