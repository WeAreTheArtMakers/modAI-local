from label_text import normalize_label
import json


def model_label(record):
    return normalize_label(json.loads(record)['model'])
