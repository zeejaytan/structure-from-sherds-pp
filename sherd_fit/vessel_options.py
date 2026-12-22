"""Shared model-size controls. No numeric dependencies on the laptop."""

DEFAULT_SIZES = (80, 90, 100, 110, 120)


def sizes_to_scales(sizes):
    """Accept percentages and retain the authored size as a comparison."""
    if isinstance(sizes, str):
        sizes = sizes.split(",")
    try:
        numbers = [float(value) for value in sizes]
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError("enter model sizes as percentages, for example 80,90,100,110,120") from error
    if (not numbers or not all(25 <= v <= 400 for v in numbers)
            or len(set(numbers) | {100}) > 21):
        raise ValueError("choose up to 21 sizes including 100%, from 25 to 400 percent")
    return [v/100 for v in sorted(set(numbers) | {100.})]
