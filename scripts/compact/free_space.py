from image_space import reserve


def remaining(payload, block, copies, budget):
    return budget - reserve(payload, block, copies)
