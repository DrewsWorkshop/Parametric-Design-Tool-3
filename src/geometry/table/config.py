import math


def tableSliderConfig():
    """Get the slider configuration specific to tableGeometry."""
    return [
        ("Segment Count", (2, 9), 3.6),
        ("Object Width", (2, 3), 2.8),
        ("Twist Angle", (0, 45), 31.7),
        ("Twist Groove Depth", (0, 8), 5.3),
        ("Vertical Wave Frequency", (0, 15), 7),
        ("Vertical Wave Depth", (0, 5), 2),
    ]

def tableDefaults():
    """Default parameter values for Table object."""
    return {
        "Segment Count": 3.6,
        "Object Width": 2.5,
        "Twist Angle": 31.7,
        "Twist Groove Depth": 5.3,
        "Vertical Wave Frequency": 7,
        "Vertical Wave Depth": 2,
    }

def tableCameraConfig():
    """Get specialized camera configuration for table objects."""
    return {
        "distance": 30.0,           # match vase camera
        "yaw": math.radians(0),
        "pitch": math.radians(20)
    }