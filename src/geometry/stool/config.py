import math


def stoolSliderConfig():
    """Get the slider configuration specific to stoolGeometry."""
    return [
        ("Segment Count", (2, 9), 5),
        ("Object Width", (2, 3), 3),
        ("Twist Angle", (0, 45), 0.0),
        ("Twist Groove Depth", (0, 8), 5),
        ("Vertical Wave Frequency", (0,15), 3.6),
        ("Vertical Wave Depth", (0, 5), 2.9),
    ]

def stoolDefaults():
    """Default parameter values for Stool object."""
    return {
        "Segment Count": 5,
        "Object Width": 3,
        "Twist Angle": 0.0,
        "Twist Groove Depth": 5,
        "Vertical Wave Frequency": 3.6,
        "Vertical Wave Depth": 2.9,
    }

def stoolCameraConfig():
    """Get specialized camera configuration for stool objects."""
    return {
        "distance": 30.0,           # match vase camera
        "yaw": math.radians(0),
        "pitch": math.radians(20)
    }