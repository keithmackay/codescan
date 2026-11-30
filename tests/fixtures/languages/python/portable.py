def decide(a, b, values):
    if a and b:
        for item in values:
            if item:
                return item
    return None
