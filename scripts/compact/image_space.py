from page_count import blocks


def reserve(payload, block, copies):
    return blocks(payload, block) * copies
