from label_text import normalize_label
import json


def status_label(record):
    return normalize_label(json.loads(record)['status'])
