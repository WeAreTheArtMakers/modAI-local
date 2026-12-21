"""Public requirements. The dependency order is intentionally unspecified."""
from ndjson.distinct import distinct
from ndjson.stream import normalize
from ndjson.record import canonical


def test_distinct():
    assert distinct(text='{"b": 2, "a": 1}\n{"a":1,"b":2}\n[3]') == '{"a":1,"b":2}\n[3]'
    assert distinct(text='2\n1\n2\nnull\n1') == '2\n1\nnull'
    assert distinct(text='[1, 2]\n[1,2]\nfalse') == '[1,2]\nfalse'
    assert distinct(text='\r\n  \ntrue\r\nfalse\n true ') == 'true\nfalse'
    assert distinct(text='') == ''


def test_stream():
    assert normalize(text='{"b": 2,"a":1}\n[1, 3]') == '{"a":1,"b":2}\n[1,3]'
    assert normalize(text='1\n2\n1\n') == '1\n2\n1'
    assert normalize(text='true\r\n[0, 1]\r\nnull') == 'true\n[0,1]\nnull'
    assert normalize(text=' \n \n {"foo": "a   b"}\n') == '{"foo":"a   b"}'
    assert normalize(text='') == ''


def test_record():
    assert canonical(text='{"y": 0,"a": 1}') == '{"a":1,"y":0}'
    assert canonical(text='[1, 2, true]') == '[1,2,true]'
    assert canonical(text='{"ü":"Ö"}') == '{"\\u00fc":"\\u00d6"}'
    assert canonical(text='  true ') == 'true'
    assert canonical(text='"Mixed  Case"') == '"Mixed  Case"'
